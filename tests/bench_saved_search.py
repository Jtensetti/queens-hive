"""Isolated replay of the public homepage, scripts and styles. Linux, Python 3.15.

python3.15 tests/bench_saved_search.py --capture .cache/town
python3.15 tests/bench_saved_search.py .cache/town ../baseline .build/town.json

Only capture touches the internet. Keep the fixture private. Both host versions
use the current Bee and QuickJS executables; the search is intercepted before I/O.
This is a diagnostic, excluding images, app launch, native paint and live results.
"""
from contextlib import closing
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


def capture(directory):
    sys.path.insert(0,str(ROOT/"host"))
    from document import Document
    from csp import NoncePolicy, split_policies
    from script import scripts
    directory.mkdir(mode=0o700,parents=True,exist_ok=False)
    files = {}

    def get(url):
        # Direct 200 responses only. No cookies, credentials, curlrc or redirects.
        path = url[len(SITE)-1:]
        index = len(files)
        headers = subprocess.check_output([
            "curl","-q","--globoff","--proto","=https","--max-filesize","4194304",
            "--connect-timeout","10","--max-time","40","--compressed","-fsS","-D","-",
            "-o",str(directory/str(index)),url]).decode("latin-1").splitlines()
        status = [line.split()[1] for line in headers if line.startswith("HTTP/")]
        media = [line.partition(":")[2].strip() for line in headers if line.lower().startswith("content-type:")]
        if not status or status[-1]!="200" or len(media)!=1:
            raise ValueError(f"Missing direct response for item {index}")
        files[path] = media[0]
        return [v.partition(":")[2].strip() for v in headers if v.lower().startswith("content-security-policy:")]

    headers = get(SITE)
    tree = Document(SITE)
    tree.feed((directory/"0").read_text(encoding="utf-8"))
    tree.close()
    policy = NoncePolicy.from_headers(split_policies(headers),tree)
    if not policy:
        raise ValueError("This capture requires an admitted script policy")

    def resources(refs, *args, count, **kwargs):
        urls = dict.fromkeys(urljoin(tree.base,ref) for _,ref in refs)
        for url in [u for u in urls if u.startswith(SITE)][:count]:
            if url[len(SITE)-1:] not in files:
                get(url)
        return {}

    with patch("script.assets",side_effect=resources):
        scripts(tree,SITE,"compatible",None,policy=policy)
    if policy.allows("style-src-elem"):
        resources(((kind,ref) for kind,ref in tree.styles if kind=="url"), count=10)
    (directory/"fixture.json").write_text(json.dumps(dict(files=files,csp=headers)))


def visit(tree, port, cert, activate):
    sys.path.insert(0,str(Path(tree)/"host"))
    import browser, forms, transport
    from session_cookies import Cookies

    def connection(host, *, port=None, **options):
        if host!=urlsplit(SITE).hostname or port not in (443,None):
            raise ValueError("Outside replay origin")
        return HTTPSConnection("localhost",port=local_port,**options)

    local_port = int(port)
    transport.HTTPSConnection = connection
    resources = browser.Session.resources

    def no_images(self, refs, cache, media, *args, **kwargs):
        if media==browser.IMAGES:
            return {}
        return resources(self,refs,cache,media,*args,**kwargs)

    browser.Session.resources = no_images
    cpu = time.process_time_ns()
    wall = time.perf_counter_ns()
    with closing(browser.Session(SITE,"compatible",ROOT/".build/hive-page",cafile=cert,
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


def measure(directory, baseline, output):
    from bench_style_connections import HTTPS
    from test_transport import TLS
    fixture = json.loads((directory/"fixture.json").read_bytes())
    raw = [(directory/str(i)).read_bytes() for i in range(len(fixture["files"]))]
    report = dict(home_sha256=sha256(raw[0]).hexdigest(),resource_sha256=sha256(
        "".join(sha256(data).hexdigest() for data in raw[1:]).encode()).hexdigest(),rows=[],activation={})
    TLS.setUpClass()
    try:
        with HTTPS(("127.0.0.1",0),Handler) as server:
            server.lock = threading.Lock()
            server.context = TLS().server_context("X25519")
            server.assets = {path:(media,gzip.compress(data,mtime=0))
                             for (path,media),data in zip(fixture["files"].items(),raw)}
            server.policies = fixture["csp"]
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            variants = [("baseline",baseline),("candidate",ROOT)]

            def run(tree,delay,test):
                server.delay = delay/1000
                server.visits = []
                row = json.loads(subprocess.check_output([sys.executable,"-B",__file__,"visit",str(tree),
                                                          str(server.server_port),TLS.cert,test]))
                if sorted(path for _,path in server.visits)!=sorted(server.assets):
                    raise ValueError("Unexpected, missing or repeated request in replay")
                row["tls"] = len({peer for peer,_ in server.visits})
                return row

            try:
                for pair in range(31):
                    for delay in ([0,75] if pair%2 else [75,0]):
                        for name,tree in (variants if pair%2 else reversed(variants)):
                            row = run(tree,delay,"measure")
                            if pair:
                                report["rows"].append(dict(row,variant=name,pair=pair,delay=delay))
                for name,tree in variants:
                    report["activation"][name] = run(tree,0,"click")
            finally:
                server.shutdown()
                thread.join(3)
    finally:
        TLS.doClassCleanups()
    output.write_text(json.dumps(report,indent=2)+"\n")


if __name__=="__main__":
    if len(sys.argv)==6 and sys.argv[1]=="visit":
        visit(*sys.argv[2:])
    elif len(sys.argv)==3 and sys.argv[1]=="--capture":
        capture(Path(sys.argv[2]))
    elif len(sys.argv)==4:
        measure(*map(Path,sys.argv[1:]))
    else:
        raise SystemExit(__doc__)
