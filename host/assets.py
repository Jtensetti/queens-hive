"""Fetch bounded assets under the active TLS policy, with anonymous www image support."""
from concurrent.futures import ThreadPoolExecutor
from http.client import HTTPException
from threading import Lock
from time import monotonic
from urllib.parse import urljoin

from transport import context, fetch, origin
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


def assets(refs, base, page, mode, cafile, *, media, count, size, jar=None):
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
    deadline = monotonic() + 4

    def load(url):
        try:
            target = origin(url)
            reply = fetch(url,mode,cafile,within=target,deadline=deadline,media_types=media,max_bytes=size,_batch=tls,
                          _pool=connections,
                          **({"jar":jar} if jar and target==site else {}))
            if media==IMAGES and (reply.media=="image/svg+xml" or reply.body.lstrip().startswith(b"<")):
                return svg_paths(reply.body)
            return reply.body
        except (OSError, ValueError, HTTPException):
            return None

    results = {}
    try:
        with ThreadPoolExecutor(max_workers=4) as pool:
            for url, data in zip(urls, pool.map(load, urls)):
                if data is not None:
                    for key in urls[url]:
                        results[key] = data
    finally:
        connections.close()
    return results
