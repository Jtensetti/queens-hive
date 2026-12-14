"""Paired local HTTPS navigation with the same Bee and JS executables.
python3.15 tests/bench_style_connections.py /path/to/old-checkout output.json
"""
from contextlib import closing
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import threading
import time

ROOT = Path(__file__).resolve().parents[1]
SCRIPT = b'document.addEventListener("DOMContentLoaded",()=>document.title="Ready");'
FILES = {f"/{n}.js": ("text/javascript",SCRIPT) for n in range(8)}
FILES.update({f"/{n}.css": ("text/css",f"p{{color:#11223{n}}}".encode()) for n in range(7)})
HTML = ("".join(f'<link rel="stylesheet" href="/{n}.css">' for n in range(7))
        + "".join(f'<script src="/{n}.js"></script>' for n in range(8))
        + '<p><a href="/visit">Bibliotek</a></p><p>Content</p>')
FILES["/"] = ("text/html", HTML.encode())


class HTTPS(ThreadingHTTPServer):
    request_queue_size = 32

    def finish_request(self, request, client_address):
        if self.delay:
            time.sleep(self.delay)
        with self.context.wrap_socket(request,server_side=True) as tls:
            self.RequestHandlerClass(tls, client_address, self)


class Handler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def do_GET(self):
        media, body = FILES[self.path]
        with self.server.lock:
            self.server.visits.append((self.client_address,self.path))
        self.send_response(200)
        self.send_header("Content-Type",media)
        self.send_header("Content-Length",str(len(body)))
        self.end_headers()
        self.wfile.write(body)

    def log_message(self, *args):
        pass


def visit(tree, port, cert):
    sys.path.insert(0,str(Path(tree)/"host"))
    from browser import Session
    base = f"https://localhost:{port}"
    start = time.perf_counter_ns()
    with closing(Session(base+"/","compatible",ROOT/".build/hive-page",cafile=cert)) as session:
        page = session.render()
        elapsed = (time.perf_counter_ns()-start)/1e6
        if not (page["title"]=="Ready" and page["scriptErrors"]==0 and len(session.sheets)==7 and
                any(r["href"]==base+"/visit" and r["data"]=="Bibliotek" for r in page["runs"]) and
                any(r["color"]=="#112236" and r["data"]=="Content" for r in page["runs"])):
            raise ValueError("Unexpected document")
        print(json.dumps(dict(ms=round(elapsed,3), handoffs=getattr(session,"style_handoffs",0),
                              host_peak_rss=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss)))


def measure(before, output):
    from test_transport import TLS
    TLS.setUpClass()
    variants = [("base",Path(before).resolve()), ("candidate",ROOT)]
    result = dict(platform=platform.system(),machine=platform.machine(),python=platform.python_version(),
                  requests=len(FILES),pairs=30,summary={},rows=[])
    try:
        with HTTPS(("127.0.0.1",0),Handler) as server:
            server.lock = threading.Lock()
            server.context = TLS().server_context("X25519")
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            try:
                for pair in range(31):
                    for delay in ([0,35] if pair%2 else [35,0]):
                        for name,tree in (variants if pair%2 else reversed(variants)):
                            server.visits = []
                            server.delay = delay/1000
                            row = json.loads(subprocess.check_output([sys.executable,"-B",__file__,
                                             "visit",str(tree),str(server.server_port),TLS.cert]))
                            if sorted(path for _,path in server.visits)!=sorted(FILES):
                                raise ValueError("Missing or repeated request")
                            if pair:
                                row.update(pair=pair,delay_ms=delay,variant=name,
                                           connections=len({addr for addr,_ in server.visits}))
                                result["rows"].append(row)
            finally:
                server.shutdown()
                thread.join(3)
    finally:
        TLS.doClassCleanups()
    for delay in (0,35):
        summary = result["summary"][str(delay)] = {}
        for variant,_ in variants:
            rows = [r for r in result["rows"] if r["delay_ms"]==delay and r["variant"]==variant]
            summary[variant] = {key:dict(median=statistics.median(r[key] for r in rows),
                                         p95=sorted(r[key] for r in rows)[28])
                                for key in ("ms","host_peak_rss","connections","handoffs")}
    print(json.dumps(result["summary"]))
    Path(output).write_text(json.dumps(result,indent=2)+"\n")


if __name__=="__main__":
    if len(sys.argv)==5 and sys.argv[1]=="visit":
        visit(*sys.argv[2:])
    elif len(sys.argv)==3:
        measure(*sys.argv[1:])
    else:
        raise SystemExit(__doc__)
