"""Fetch bounded assets under the active TLS policy, with anonymous www image support."""
from concurrent.futures import ThreadPoolExecutor, wait
from http.client import HTTPException
from threading import Lock
from time import monotonic
from urllib.parse import urljoin

from transport import context, decode_text, fetch, origin
from visuals import svg_paths

IMAGES = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml")


class _AssetPool:
    """One bounded batch, one TLS context. Each open socket has just one owner."""
    def __init__(self):
        self.lock = Lock()
        self.idle = {}

    def take(self, key):
        with self.lock:
            sockets = self.idle.get(key)
            return sockets.pop() if sockets else None

    def put(self, key, conn):
        with self.lock:
            self.idle.setdefault(key, []).append(conn)

    def close(self):
        # The executor has already joined every worker.
        for sockets in self.idle.values():
            for conn in sockets:
                conn.close()
        self.idle.clear()


def assets(refs, base, page, mode, cafile, *, media, count, size, jar=None, preview=None, raw_keys=()):
    site = origin(page)
    urls = {}
    for key, href in refs:
        try:
            url = urljoin(base, href)
            target = origin(url)
            # Passive media may be hosted on the www counterpart. Do not send cookies across origins.
            counterpart = (media == IMAGES and target[1]==site[1]==443 and
                           (target[0]=="www."+site[0] or site[0]=="www."+target[0]))
            if (target == site or counterpart) and (url in urls or len(urls) < count):
                urls.setdefault(url, []).append(key)
        except (ValueError, UnicodeError):
            continue
    if not urls:
        return {}
    # Load trust roots once per batch. Never reuse connections, cookies or policies
    # across batches. SSLContext is configured before the workers start.
    tls = context(mode,cafile)
    connections = _AssetPool()
    progressive = media == IMAGES and preview is not None
    deadline = monotonic() + (8 if progressive else 4)

    def load(url):
        try:
            target = origin(url)
            raw = raw_keys and any(key in raw_keys for key in urls[url])
            reply = fetch(url,mode,cafile,within=target,deadline=deadline,media_types=media,max_bytes=size,_batch=tls,
                          _pool=connections, **({"raw_body":True} if raw else {}),
                          **({"jar":jar} if jar and target==site else {}))
            if raw:
                if not isinstance(reply.body,bytes):
                    return {}
                # One download can serve tags with different integrity metadata,
                # and ordinary scripts which keep their existing charset handling.
                keys = urls[url]
                plain = [key for key in keys if key not in raw_keys]
                batch = dict.fromkeys(plain, decode_text(reply.body,reply.charset)) if plain else {}
                if reply.status == 200:
                    batch.update((key,reply.body) for key in keys if key in raw_keys)
                return batch
            data = reply.body
            if media==IMAGES and (reply.media=="image/svg+xml" or data.lstrip().startswith(b"<")):
                data = svg_paths(data)
            return dict.fromkeys(urls[url],data) if data is not None else {}
        except (OSError, ValueError, HTTPException):
            return {}

    def collect(jobs, ready=None):
        # Keep document order, even when the first URL is the last to finish.
        results = {}
        for job in jobs.values():
            if ready is not None and job not in ready:
                continue
            results.update(job.result())
        return results

    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = {url:pool.submit(load, url) for url in urls}
            if progressive:
                ready, pending = wait(jobs.values(), timeout=0.350)
                if pending:
                    preview(collect(jobs, ready))
            return collect(jobs)
    finally:
        connections.close()
