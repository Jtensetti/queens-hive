"""Fetch bounded assets under the active TLS policy, with anonymous www image support."""
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from http.client import HTTPException
from threading import Lock
from time import monotonic
from urllib.parse import urljoin

from network_phase import network_phase
from transport import context, decode_text, fetch, origin
from visuals import svg_paths

IMAGES = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml")
JS_MEDIA = ("text/javascript", "application/javascript", "text/ecmascript", "application/ecmascript",
            "application/x-javascript")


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


def assets(refs, base, page, mode, cafile, *, media, count, size, jar=None, preview=None, raw_keys=(),
           observations=None):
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
    queued = monotonic()
    deadline = queued + (8 if progressive else 4)

    def load(url, row):
        if row is not None:
            started = monotonic()
            row["queued_ms"] = round((started-queued)*1000,1)
        try:
            target = origin(url)
            raw = raw_keys and any(key in raw_keys for key in urls[url])
            reply = fetch(url,mode,cafile,within=target,deadline=deadline,media_types=media,max_bytes=size,_batch=tls,
                          _pool=connections, **({"raw_body":True} if raw else {}),
                          **({"jar":jar} if jar and target==site else {}))
            if row is not None:
                row["status"] = reply.status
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
        except (OSError, ValueError, HTTPException) as exc:
            if row is not None:
                row.update(error=type(exc).__name__,network_phase=network_phase(exc))
            return {}
        finally:
            if row is not None:
                row["ms"] = round((monotonic()-started)*1000,1)

    def collect(jobs, ready=None):
        # Keep document order, even when the first URL is the last to finish.
        results = {}
        for job in jobs.values():
            if ready is not None and job not in ready:
                continue
            results.update(job.result())
        return results

    queue = deque()
    for index,url in enumerate(urls,1):
        # Only expose an ordinal in the admitted, deduplicated batch.
        row = None
        if observations is not None:
            row = {"id":index}
            observations.append(row)
        queue.append((url,row))

    try:
        # Keep each of the first four script workers busy without waiting on
        # the caller. Only add workers if a backlog remains after 25 ms.
        if media==JS_MEDIA and len(queue)>4:
            def drain():
                loaded = {}
                while True:
                    try:
                        url, row = queue.popleft()
                    except IndexError:
                        return loaded
                    loaded[url] = load(url, row)
            with ThreadPoolExecutor(max_workers=6) as pool:
                workers = [pool.submit(drain) for _ in range(4)]
                wait(workers,timeout=max(0,queued+0.025-monotonic()),return_when=FIRST_COMPLETED)
                if queue:
                    workers.extend(pool.submit(drain) for _ in range(min(2,len(queue))))
                merged = {}
                for worker in workers:
                    merged.update(worker.result())
                return {key:value for url in urls for key,value in merged[url].items()}

        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = {url:pool.submit(load, url, row) for url,row in queue}
            if progressive:
                ready, pending = wait(jobs.values(), timeout=0.350)
                if pending:
                    preview(collect(jobs, ready))
            return collect(jobs)
    finally:
        connections.close()
