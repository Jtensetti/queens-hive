"""Fetch bounded assets under the active TLS policy."""
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from http.client import HTTPException
from threading import Condition, Lock
from time import monotonic
from urllib.parse import urljoin

from network_phase import network_phase
from transport import ResponseRejected, context, decode_text, fetch, idle_usable, origin
from visuals import svg_paths

IMAGES = ("image/png", "image/jpeg", "image/gif", "image/webp", "image/svg+xml")
JS_MEDIA = ("text/javascript", "application/javascript", "text/ecmascript", "application/ecmascript",
            "application/x-javascript")


class AssetPool:
    """One batch, or the initial script and stylesheet batches of one document."""
    def __init__(self):
        self.lock = Lock()
        self.idle = {}
        self.scope = None
        self.batch = 0
        self.handoffs = 0

    def begin(self, page, mode, cafile, jar, media):
        # Called between batches, with every previous worker joined. Only one
        # transition is eligible. A different document always owns a new pool.
        if self.scope is None:
            self.scope = (page,mode,cafile,jar,media)
            self.tls = context(mode,cafile)
        elif (self.batch!=1 or self.scope[:3]!=(page,mode,cafile) or self.scope[3] is not jar
              or self.scope[4]!=JS_MEDIA or media!=("text/css",)):
            raise ValueError("Invalid asset pool transition.")
        self.batch += 1
        return self.tls

    def take(self, key):
        with self.lock:
            sockets = self.idle.get(key)
            while sockets:
                conn, batch, since = sockets.pop()
                if batch == self.batch:
                    return conn
                if idle_usable(conn,since):
                    self.handoffs += 1
                    return conn
                conn.close()
            return None

    def put(self, key, conn):
        with self.lock:
            self.idle.setdefault(key, []).append((conn,self.batch,monotonic()))

    def close(self):
        # The executor has already joined every worker.
        for sockets in self.idle.values():
            for conn, _, _ in sockets:
                conn.close()
        self.idle.clear()


class _ScriptBudget:
    """Reserve each unique URL's original share before any worker starts."""
    def __init__(self, spare):
        self.lock = Lock()
        self.spare = spare

    def grow(self, current, ceiling, required):
        # Cover a known length up front. For an unframed stream
        # borrow at most one more chunk at a time, never wait on other tasks.
        with self.lock:
            available = min(ceiling-current,self.spare)
            if available < required-current:
                raise ResponseRejected("file-limit" if required > ceiling else "shared-limit",
                                       "Script response exceeds the available budget.")
            grant = min(available,max(required-current,65536))
            self.spare -= grant
            return current+grant

    def release(self, unused):
        # Only a successfully read and decoded response gives bytes back.
        # A failed transfer keeps its reservation, including any extension.
        with self.lock:
            self.spare += unused


class _OrderedScriptBudget:
    """Bound accepted resource representations and publish credit in document order."""
    def __init__(self, count, total, base, deadline):
        if count<1 or total<count*base:
            raise ValueError("Invalid script budget.")
        self.condition = Condition()
        self.base = base
        self.limit = total//base
        self.spare = total-count*base
        self.done = [False]*count
        self.credits = [0]*count
        self.prefix = 0
        self.deadline = deadline
        self.on_wait = None
        self.replaced = set()

    def append(self):
        """Reserve one later BFS resource from this same fixed batch."""
        with self.condition:
            if len(self.done)>=self.limit or self.spare<self.base:
                return None
            rank = len(self.done)
            self.spare -= self.base
            self.done.append(False)
            self.credits.append(0)
            return _OrderedScriptShare(self,rank)

    def share(self, rank):
        return _OrderedScriptShare(self,rank)

    def grow(self, rank, current, ceiling, required):
        with self.condition:
            while True:
                remaining = self.deadline-monotonic()
                if remaining<=0:
                    raise TimeoutError("Script budget deadline reached.")
                if self.prefix >= rank:
                    break
                if rank not in self.replaced:
                    self.replaced.add(rank)
                    if self.on_wait is not None:
                        self.on_wait()
                    remaining = self.deadline-monotonic()
                    if remaining<=0:
                        raise TimeoutError("Script budget deadline reached.")
                self.condition.wait(remaining)
            available = min(ceiling-current,self.spare)
            if available < required-current:
                raise ResponseRejected("file-limit" if required > ceiling else "shared-limit",
                                       "Script response exceeds the available budget.")
            grant = min(available,max(required-current,65536))
            self.spare -= grant
            return current+grant

    def finish(self, rank, unused):
        with self.condition:
            if self.done[rank]:
                return
            self.done[rank] = True
            self.credits[rank] = unused
            while self.prefix<len(self.done) and self.done[self.prefix]:
                self.spare += self.credits[self.prefix]
                self.prefix += 1
            self.condition.notify_all()


class _OrderedScriptShare:
    def __init__(self, budget, rank):
        self.budget, self.rank = budget, rank
        self.unused = None
        self.finished = False

    def grow(self, current, ceiling, required):
        return self.budget.grow(self.rank,current,ceiling,required)

    def release(self, unused):
        # Transport has completed, but the caller still validates status.
        self.unused = unused

    def accept(self):
        if not self.finished:
            self.finished = True
            self.budget.finish(self.rank,self.unused if self.unused is not None else 0)

    def reject(self):
        if not self.finished:
            self.finished = True
            self.budget.finish(self.rank,0)


def assets(refs, base, page, mode, cafile, *, media, count, size, jar=None, preview=None, raw_keys=(), startup=None,
           observations=None, module_keys=(), module_ceiling=0, module_addresses=None,
           expanded_keys=(), expanded_ceiling=0, anonymous_keys=(), source_keys=(), url_policy=None,
           key_ceilings=None, aggregate_size=None, accepted_costs=None, expand=None,
           dependency_keys=None, direct_anonymous=False):
    site = origin(page)
    # These sets grow only between joined rounds when ``expand`` discovers a
    # static module dependency. Workers therefore always see a stable view.
    anonymous_keys = set(anonymous_keys)
    source_keys = set(source_keys)
    expanded_keys = set(expanded_keys)
    module_keys = set(module_keys)
    raw_keys = set(raw_keys)
    dependency_keys = set() if dependency_keys is None else dependency_keys
    urls = {}
    for key, href in refs:
        try:
            url = urljoin(base, href)
            target = origin(url)
            # Passive images may use a CDN or a dedicated media origin. They
            # are fetched without cookies, stay on that exact origin through
            # redirects, and remain subject to CSP and CORP below.
            passive = media == IMAGES
            anonymous = media==JS_MEDIA and key in anonymous_keys
            if (target == site or passive or anonymous) and (url in urls or len(urls) < count):
                urls.setdefault(url, []).append(key)
        except (ValueError, UnicodeError):
            continue
    if not urls:
        return {}
    # Every aggregate-budgeted URL keeps one ``size`` reservation. An
    # expandable URL may reuse only spare capacity and unused reservations
    # from a completed prefix in document order. Network timing cannot choose
    # a winner, failures return nothing and duplicates cost one reservation.
    connections = startup if startup is not None else AssetPool()
    tls = connections.begin(page,mode,cafile,jar,media)
    progressive = media == IMAGES and preview is not None
    queued = monotonic()
    deadline = queued + (8 if progressive else 4)
    total = count*size if media==JS_MEDIA else aggregate_size
    resource_budget = (_OrderedScriptBudget(len(urls),total,size,deadline)
                       if total is not None else None)
    shares = ({url:resource_budget.share(index) for index,url in enumerate(urls)}
              if resource_budget else {})

    def key_ceiling(key):
        if key_ceilings is not None:
            return key_ceilings.get(key,size)
        if key in expanded_keys:
            return expanded_ceiling
        if key in module_keys:
            return module_ceiling
        return size

    def load(url, row):
        share = shares.get(url)
        if row is not None:
            started = monotonic()
            row["queued_ms"] = round((started-queued)*1000,1)
        try:
            target = origin(url)
            raw = raw_keys and any(key in raw_keys for key in urls[url])
            constrained = any(key in source_keys for key in urls[url])
            limit = max(size,*(key_ceiling(key) for key in urls[url]))
            reply = fetch(url,mode,cafile,within=target,deadline=deadline,media_types=media,max_bytes=size if share else limit,_batch=tls,
                          _pool=connections, **({"raw_body":True} if raw else {}),
                          **({"jar":jar} if jar and target==site and not direct_anonymous else {}),
                          **({"url_policy":url_policy} if constrained and url_policy else {}),
                          **({"resource_origin":site} if target!=site else {}),
                          **({"allow_redirects":False} if direct_anonymous or any(key in dependency_keys for key in urls[url]) else {}),
                          **({"_budget":share,"_ceiling":limit} if share else {}))
            if row is not None:
                row["status"] = reply.status
            # Script bodies execute only after a complete successful response.
            # Do not let a partial body bypass the per-element CSP decision.
            if media==JS_MEDIA and reply.status != 200:
                return {}
            if share:
                share.accept()
            body_bytes = (len(reply.body) if isinstance(reply.body,bytes)
                          else len(reply.body.encode("utf-8")))
            resource_bytes = reply.resource_bytes or body_bytes
            if module_addresses is not None and reply.status == 200 and reply.address == url:
                # Only a direct response can bind its original import path.
                # The caller still has to admit the bytes for each individual tag.
                with connections.lock:
                    module_addresses.update(dict.fromkeys(urls[url],url))
            if raw:
                if not isinstance(reply.body,bytes):
                    return {}
                # One download can serve tags with different integrity metadata,
                # and ordinary scripts which keep their existing charset handling.
                # A stricter tag sharing a URL cannot inherit another
                # element's larger per-file allowance.
                keys = ([key for key in urls[url] if resource_bytes<=key_ceiling(key)]
                        if media==JS_MEDIA else urls[url])
                plain = [key for key in keys if key not in raw_keys]
                batch = dict.fromkeys(plain, decode_text(reply.body,reply.charset)) if plain else {}
                if reply.status == 200:
                    batch.update((key,reply.body) for key in keys if key in raw_keys)
                return batch
            data = reply.body
            if media==IMAGES and (reply.media=="image/svg+xml" or data.lstrip().startswith(b"<")):
                data = svg_paths(data)
            keys = ([key for key in urls[url] if resource_bytes<=key_ceiling(key)]
                    if media==JS_MEDIA else urls[url])
            batch = dict.fromkeys(keys,data) if data is not None else {}
            if batch and accepted_costs is not None:
                with connections.lock:
                    accepted_costs.update(dict.fromkeys(batch,resource_bytes))
            return batch
        except (OSError, ValueError, HTTPException) as exc:
            if row is not None:
                row.update(error=type(exc).__name__,network_phase=network_phase(exc))
                if media==JS_MEDIA and isinstance(exc,ResponseRejected) and exc.limit_detail:
                    row["limit"] = exc.limit_detail
                if media==IMAGES and isinstance(exc,ResponseRejected) and exc.status is not None:
                    row["status"]=exc.status
            return {}
        finally:
            if share:
                share.reject()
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

    observed_count = 0
    def make_queue(urls_to_load):
        nonlocal observed_count
        queue = deque()
        for url in urls_to_load:
            # Only expose an ordinal in the admitted, deduplicated batch.
            row = None
            if observations is not None:
                observed_count += 1
                row = {"id":observed_count}
                observations.append(row)
            queue.append((url,row))
        return queue

    def run(urls_to_load):
        queue = make_queue(urls_to_load)
        # Keep each of the first four script workers busy without waiting on
        # the caller. Add up to two ordinary backlog workers after 25 ms. A
        # worker that waits for document-order budget credit gets one bounded
        # replacement, so it cannot starve a later small script. Ordinary
        # batches therefore retain 4--6 workers; the hard ceiling is one per
        # admitted URL.
        if resource_budget is not None and len(queue)>4:
            def drain():
                loaded = {}
                while True:
                    try:
                        url, row = queue.popleft()
                    except IndexError:
                        return loaded
                    loaded[url] = load(url, row)
            worker_limit = min(count,len(queue))
            with ThreadPoolExecutor(max_workers=worker_limit) as pool:
                workers = []
                worker_lock = Lock()
                def replace_waiter():
                    with worker_lock:
                        if queue and len(workers)<worker_limit:
                            workers.append(pool.submit(drain))
                resource_budget.on_wait = replace_waiter
                for _ in range(4):
                    replace_waiter()
                with worker_lock:
                    initial = list(workers)
                wait(initial,timeout=max(0,queued+0.025-monotonic()),return_when=FIRST_COMPLETED)
                for _ in range(2):
                    replace_waiter()
                merged = {}
                index = 0
                while True:
                    with worker_lock:
                        if index==len(workers):
                            break
                        worker = workers[index]
                        index += 1
                    merged.update(worker.result())
                resource_budget.on_wait = None
                return {key:value for url in urls_to_load for key,value in merged[url].items()}

        with ThreadPoolExecutor(max_workers=4) as pool:
            jobs = {url:pool.submit(load, url, row) for url,row in queue}
            if progressive:
                ready, pending = wait(jobs.values(), timeout=0.350)
                if pending:
                    preview(collect(jobs, ready))
            return collect(jobs)

    try:
        found = {}
        pending = list(urls)
        while pending:
            batch = run(pending)
            found.update(batch)
            if expand is None:
                break
            # All workers are joined. Count unsuccessful URLs too, and only
            # slots that can still reserve a full share in this same batch.
            slots = count-len(urls)
            if resource_budget is not None:
                slots = min(slots,resource_budget.spare//size)
            discovered = expand(batch,deadline,frozenset(urls),slots)
            pending = []
            for key, href in discovered or ():
                try:
                    url = urljoin(base,href)
                    # Expansion is deliberately narrower than ordinary
                    # scripts: static dependencies are canonical same-origin
                    # HTTPS resources only and never follow redirects.
                    if origin(url)!=site or url in urls or len(urls)>=count:
                        continue
                except (ValueError,UnicodeError):
                    continue
                share = resource_budget.append() if resource_budget else None
                if resource_budget is not None and share is None:
                    break
                urls[url] = [key]
                if share is not None:
                    shares[url] = share
                dependency_keys.add(key)
                module_keys.add(key)
                expanded_keys.add(key)
                if url_policy is not None:
                    source_keys.add(key)
                if key_ceilings is not None:
                    key_ceilings[key] = module_ceiling
                pending.append(url)
        return found
    finally:
        if startup is None:
            connections.close()
