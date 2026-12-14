"""Isolated replay of the public homepage, scripts and styles. Linux, Python 3.15.

python3.15 tests/bench_saved_search.py --capture .cache/town
python3.15 tests/bench_saved_search.py .cache/town ../baseline .build/town.json
python3.15 tests/bench_saved_search.py --paired-engines .cache/town ../baseline .build/town.json

Only capture touches the internet. Keep the fixture private. By default both hosts
use current binaries. --paired-engines requires each tree's own built executables.
The search is intercepted before I/O.
This is a diagnostic, excluding images, app launch, native paint and live results.
"""
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing, contextmanager
import gzip
from hashlib import sha256
from http.client import HTTPSConnection
from http.server import BaseHTTPRequestHandler
import json
from pathlib import Path
import resource
import subprocess
import sys
import threading
import time
from unittest.mock import patch
from urllib.parse import parse_qs, urljoin, urlsplit

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://www.trelleborg.se/"


def capture(directory, *, engine=ROOT/".build/hive-page"):
    sys.path.insert(0,str(ROOT/"host"))
    from document import Document
    from browser import _STYLE_URLS
    from csp import NoncePolicy, document_policies
    from script import MAX_EXTERNAL_SCRIPTS, scripts
    from transport import origin
    directory.mkdir(mode=0o700,parents=True,exist_ok=False)
    files = {}

    def get(url, index):
        # Direct 200 responses only. No cookies, credentials, curlrc or redirects.
        if not url.startswith(SITE) or origin(url)!=origin(SITE):
            raise ValueError("Outside capture origin")
        headers = subprocess.check_output([
            "curl","-q","--globoff","--proto","=https","--max-filesize","4194304",
            "--connect-timeout","10","--max-time","40","--compressed","-fsS","-D","-",
            "-o",str(directory/str(index)),url]).decode("latin-1").splitlines()
        status = [line.split()[1] for line in headers if line.startswith("HTTP/")]
        media = [line.partition(":")[2].strip() for line in headers if line.lower().startswith("content-type:")]
        if not status or status[-1]!="200" or len(media)!=1:
            raise ValueError(f"Missing direct response for item {index}")
        return media[0], [v.partition(":")[2].strip() for v in headers if v.lower().startswith("content-security-policy:")]

    files["/"], headers = get(SITE, 0)
    tree = Document(SITE)
    tree.feed((directory/"0").read_text(encoding="utf-8"))
    tree.close()
    policy = NoncePolicy.from_headers(document_policies(headers,tree),tree)
    if not policy:
        raise ValueError("This capture requires an admitted script policy")

    def collect(paths):
        pending = list(dict.fromkeys(p for p in paths if p not in files))
        with ThreadPoolExecutor(4) as pool:
            tasks = [(p,pool.submit(get,SITE[:-1]+p,i)) for i,p in enumerate(pending,len(files))]
            for path,task in tasks:
                files[path] = task.result()[0]

    # Discover only requests issued by the script planner, never by page
    # code. Replay captured modules through the normal MIME, SRI, CSP and
    # byte checks before asking the parse-only helper for static imports.
    with replay_server(headers) as (server,cert), patch(
            "transport.HTTPSConnection",local_connection(server.server_port)):
        while True:
            server.visits = []
            scripts(tree,SITE,"compatible",cert,policy=policy,engine=engine)
            missing = sorted({p for _,p in server.visits if p not in files})
            if not missing:
                break
            if len(files)-1+len(missing)>MAX_EXTERNAL_SCRIPTS:
                raise ValueError("Unstable script plan")
            collect(missing)
            for index,(path,media) in enumerate(files.items()):
                if path in missing:
                    server.assets[path] = media,gzip.compress((directory/str(index)).read_bytes(),mtime=0)

    styles = dict.fromkeys(urljoin(tree.base,v) for kind,v in tree.styles if kind=="url")
    allowed = [url[len(SITE)-1:] for url in styles if url.startswith(SITE) and
               policy.permits_url("style-src-elem",SITE,url)]
    collect(allowed[:_STYLE_URLS])
    (directory/"fixture.json").write_text(json.dumps(dict(files=files,csp=headers)))


def local_connection(local_port):
    def connection(host, *, port=None, **options):
        if host!=urlsplit(SITE).hostname or port not in (443,None):
            raise ValueError("Outside replay origin")
        return HTTPSConnection("localhost",port=local_port,**options)
    return connection


def visit(tree, port, cert, activate, build):
    sys.path.insert(0,str(Path(tree)/"host"))
    import browser, forms, transport
    from session_cookies import Cookies

    transport.HTTPSConnection = local_connection(int(port))
    resources = browser.Session.resources

    def no_images(self, refs, cache, media, *args, **kwargs):
        if media==browser.IMAGES:
            return {}
        return resources(self,refs,cache,media,*args,**kwargs)

    browser.Session.resources = no_images
    cpu = time.process_time_ns()
    wall = time.perf_counter_ns()
    with closing(browser.Session(SITE,"compatible",Path(build)/"hive-page",cafile=cert,
                                 jar=Cookies(),width=1280,height=800)) as session:
        ready = time.perf_counter_ns()
        page = session.render()
        paint = time.perf_counter_ns()
        elapsed_cpu = time.process_time_ns()-cpu
        rss = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        links = {r["href"] for r in page["runs"] if r["href"].startswith("https://")}
        words = " ".join(r["data"] for r in page["runs"] if r["kind"]=="text").casefold()
        for key,control in page["controls"].items():
            if control["kind"]!="search" or not control["name"]:
                continue
            target = page["submitTargets"].get(str(control["form"]))
            if target not in session.form_buttons:
                continue
            url, body = forms.request(session.tree,control["form"],session.form_buttons[target],
                                      session.document_url,{key:"bibliotek"})
            parts = urlsplit(url)
            if (body is None and parts.scheme=="https" and parts.netloc==urlsplit(SITE).netloc
                    and parse_qs(parts.query).get(control["name"])==["bibliotek"]):
                break
        else:
            raise ValueError("Missing same-origin GET search")
        if activate=="click":
            class Intercepted(Exception):
                pass

            def intercept(conn,pool,path,method,payload,*args):
                if (conn[2]==urlsplit(SITE).hostname and path==(parts.path or "/")+"?"+parts.query
                        and method=="GET" and payload is None):
                    raise Intercepted
                raise RuntimeError("Unexpected search request")

            transport._exchange = intercept
            try:
                session.click(target,{key:"bibliotek"})
            except Intercepted:
                print(json.dumps({"submitted_get":True}))
                return
            raise ValueError("No GET after activation")
        probe = dict(matches="trelleborg" in words,links=len(links),runs=len(page["runs"]),
                     javascript=page["javascript"],errors=page["scriptErrors"],style_count=len(session.sheets),
                     script_200=sum(r.get("status")==200 for r in session.script_loads),
                     paint_sha256=sha256(json.dumps(page["runs"],sort_keys=True).encode()).hexdigest())
        print(json.dumps(dict(host_ms=round((paint-wall)/1e6,3),ready_ms=round((ready-wall)/1e6,3),
                              host_cpu_ms=round(elapsed_cpu/1e6,3),host_rss_kib=rss,probe=probe,
                              handoffs=getattr(session,"style_handoffs",0))))


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def do_GET(self):
        with self.server.lock:
            self.server.visits.append((self.client_address,self.path))
        if self.path not in self.server.assets:
            self.send_error(404)
            return
        media, body = self.server.assets[self.path]
        self.send_response(200)
        self.send_header("Content-Type",media)
        self.send_header("Content-Encoding","gzip")
        self.send_header("Content-Length",str(len(body)))
        if self.path=="/":
            for value in self.server.policies:
                self.send_header("Content-Security-Policy",value)
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


@contextmanager
def replay_server(policies):
    from bench_style_connections import HTTPS
    from test_transport import TLS
    TLS.setUpClass()
    try:
        with HTTPS(("127.0.0.1",0),Handler) as server:
            server.lock = threading.Lock()
            server.context = TLS().server_context("X25519")
            server.assets = {}
            server.delay = 0
            server.visits = []
            server.policies = policies
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                yield server,TLS.cert
            finally:
                server.shutdown()
                thread.join(3)
    finally:
        TLS.doClassCleanups()


def builds(baseline, paired):
    for name, tree in (("baseline",baseline),("candidate",ROOT)):
        build = (tree if paired else ROOT)/".build"
        hashes = {binary:sha256((build/binary).read_bytes()).hexdigest()
                  for binary in ("hive-page","crownboard-js")}
        yield name,tree,build,hashes


def measure(directory, baseline, output, *, paired=False):
    fixture = json.loads((directory/"fixture.json").read_bytes())
    raw = [(directory/str(i)).read_bytes() for i in range(len(fixture["files"]))]
    report = dict(home_sha256=sha256(raw[0]).hexdigest(),resource_sha256=sha256(
        "".join(sha256(data).hexdigest() for data in raw[1:]).encode()).hexdigest(),rows=[],activation={})
    variants = list(builds(baseline,paired))
    report["paired_engines"] = paired
    report["binaries"] = {name:hashes for name,_,_,hashes in variants}
    with replay_server(fixture["csp"]) as (server,cert):
        server.assets = {path:(media,gzip.compress(data,mtime=0))
                         for (path,media),data in zip(fixture["files"].items(),raw)}
        def run(tree,build,delay,test):
            server.delay = delay/1000
            server.visits = []
            row = json.loads(subprocess.check_output([sys.executable,"-B",__file__,"visit",str(tree),
                                                      str(server.server_port),cert,test,str(build)]))
            if sorted(path for _,path in server.visits)!=sorted(server.assets):
                raise ValueError("Unexpected, missing or repeated request in replay")
            row["tls"] = len({peer for peer,_ in server.visits})
            return row

        for pair in range(31):
            for delay in ([0,75] if pair%2 else [75,0]):
                for name,tree,build,_ in (variants if pair%2 else reversed(variants)):
                    row = run(tree,build,delay,"measure")
                    if pair:
                        report["rows"].append(dict(row,variant=name,pair=pair,delay=delay))
        for name,tree,build,_ in variants:
            report["activation"][name] = run(tree,build,0,"click")
    if list(builds(baseline,paired)) != variants:
        raise ValueError("An engine executable changed during the replay")
    output.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    if len(sys.argv)==7 and sys.argv[1]=="visit":
        visit(*sys.argv[2:])
    elif len(sys.argv)==3 and sys.argv[1]=="--capture":
        capture(Path(sys.argv[2]))
    elif len(sys.argv)==5 and sys.argv[1]=="--paired-engines":
        measure(*map(Path,sys.argv[2:]),paired=True)
    elif len(sys.argv)==4:
        measure(*map(Path,sys.argv[1:]))
    else:
        raise SystemExit(__doc__)
