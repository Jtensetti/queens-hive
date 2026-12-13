"""Compare two host trees with the same Bee and JS binaries on a local HTTPS search.
python3.15 tests/bench_fetch_pairs.py ../previous . --report .build/fetch-pairs.json
"""
import argparse
from contextlib import closing
import hashlib
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
import json
from math import ceil
import os
from pathlib import Path
import platform
import resource
import ssl
import statistics
import subprocess
import sys
import tempfile
import threading
import time

CASES = {"promise_all": "await Promise.all([find(1),find(2)])",
         "sequential": "[await find(1),await find(2)]"}
DELAYS = [40,25]
TITLES = ["Bibliotekets öppettider","Låna böcker"]
PAGE = """<main><h1>Bibliotek</h1><ol></ol></main>
<script nonce="Y29kZQ==">
async function find(page) {
    const body = new URLSearchParams({q:"bibliotek",page});
    return (await fetch("/find",{method:"POST",body})).json();
}
(async () => {
    const hits = RESULTS;
    for (const hit of hits) {
        const a = document.createElement("a");
        a.href=hit.path; a.textContent=hit.title;
        const li = document.createElement("li");
        li.appendChild(a); document.querySelector("ol").appendChild(li);
    }
})();
</script>"""


class Search(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def log_message(self,*args):
        pass

    def send(self,data,media):
        self.send_response(200)
        self.send_header("Content-Security-Policy","script-src 'nonce-Y29kZQ=='; connect-src 'self'")
        self.send_header("Content-Type",media)
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

    def do_GET(self):
        self.server.visits.append(self.path)
        self.send(PAGE.replace("RESULTS",CASES[self.path[1:]]).encode(),"text/html")

    def do_POST(self):
        body = self.rfile.read(int(self.headers["Content-Length"]))
        page = [b"q=bibliotek&page=1",b"q=bibliotek&page=2"].index(body)+1
        self.server.visits.append(self.path+str(page))
        start=time.perf_counter()
        time.sleep(DELAYS[page-1]/1000)
        self.server.spans.append((start,time.perf_counter()))
        self.send(json.dumps(dict(path=f"/result/{page}",title=TITLES[page-1])).encode(),"application/json")


def once(root,engine,case,port,cert):
    # A fresh interpreter keeps the versions' module caches independent.
    sys.path.insert(0,str(root/"host"))
    import browser
    if Path(browser.__file__).resolve()!=root/"host/browser.py":
        raise RuntimeError("Unexpected host module")
    base=f"https://localhost:{int(port)}"
    cpu=time.process_time()
    start=time.perf_counter()
    with closing(browser.Session(base+"/"+case,"compatible",engine,cafile=cert)) as session:
        page=session.render()
        elapsed=time.perf_counter()-start
        host=time.process_time()-cpu
        hits=[(r["data"],r["href"]) for r in page["runs"] if r["href"]]
        expected=[(label,base+f"/result/{i}") for i,label in enumerate(TITLES,1)]
        if session.fetch_count!=2 or page["javascript"]!="active" or page["scriptErrors"] or hits!=expected:
            raise RuntimeError(f"Incorrect search response: {hits}")
    children=resource.getrusage(resource.RUSAGE_CHILDREN)
    wire=json.dumps(page["runs"],sort_keys=True).replace(base,"https://localhost")
    return dict(browser_sha256=hashlib.sha256(Path(browser.__file__).read_bytes()).hexdigest(),
                wall_ms=round(elapsed*1000,3),host_cpu_ms=round(host*1000,3),
                child_cpu_ms=round((children.ru_utime+children.ru_stime)*1000,3),
                digest=hashlib.sha256(wire.encode()).hexdigest())


def measure(opts,server,cert,engine):
    rows={case:{"previous":[],"current":[]} for case in CASES}
    versions=[hashlib.sha256((root/"host/browser.py").read_bytes()).hexdigest() for root in opts.roots]
    digest=None
    for turn in range(opts.rounds+1):
        for case in list(CASES)[::(-1 if turn%2 else 1)]:
            for j in ((1,0) if turn%2 else (0,1)):
                server.visits,server.spans=[],[]
                output=subprocess.check_output([sys.executable,"-B",__file__,opts.roots[j],
                    "--engine",engine,"--sample",case,str(server.server_port),cert],timeout=30)
                if sorted(server.visits)!=sorted(["/"+case,"/find1","/find2"]):
                    raise RuntimeError(f"Unexpected requests: {server.visits}")
                sample=json.loads(output)
                if sample.pop("browser_sha256")!=versions[j]:
                    raise RuntimeError("Host changed during measurement")
                current=sample.pop("digest")
                if digest and digest!=current:
                    raise RuntimeError("Rendered output changed")
                digest=current
                starts,ends=zip(*server.spans)
                sample["overlap_ms"]=round(1000*max(0,min(ends)-max(starts)),3)
                if case=="sequential" and sample["overlap_ms"]:
                    raise RuntimeError("Sequential requests overlapped")
                if turn:
                    rows[case][("previous","current")[j]].append(sample)
    for variants in rows.values():
        for name,samples in variants.items():
            summary=variants[name]=dict(samples=samples)
            for key in samples[0]:
                values=sorted(s[key] for s in samples)
                summary[key]=dict(median=round(statistics.median(values),3),p95=values[ceil(.95*len(values))-1])
    return dict(system=platform.system(),kernel=platform.release(),machine=platform.machine(),python=platform.python_version(),
                rounds=opts.rounds,warmup=1,delays_ms=DELAYS,tls="compatible / TLSv1.3 X25519",
                browser_sha256=dict(zip(("previous","current"),versions)),
                engine_sha256=hashlib.sha256(engine.read_bytes()).hexdigest(),
                js_sha256=hashlib.sha256(engine.with_name("crownboard-js").read_bytes()).hexdigest(),
                timing="Session start through render. Child CPU includes shutdown. Server excluded.",
                runs_sha256=digest,results=rows)


if __name__=="__main__":
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("roots",nargs="+",type=Path)
    parser.add_argument("--rounds",type=int,default=30)
    parser.add_argument("--engine",type=Path)
    parser.add_argument("--sample",nargs=3,help=argparse.SUPPRESS)
    parser.add_argument("--report",type=Path)
    opts=parser.parse_args()
    engine=(opts.engine or opts.roots[-1]/".build/hive-page").resolve()
    if opts.sample:
        print(json.dumps(once(opts.roots[0].resolve(),engine,*opts.sample)))
        sys.exit()
    if len(opts.roots)!=2 or not 1<=opts.rounds<=200:
        parser.error("Pass previous and current roots and 1 to 200 rounds")
    with tempfile.TemporaryDirectory() as temp, ThreadingHTTPServer(("127.0.0.1",0),Search) as server:
        cert,key=Path(temp)/"cert.pem",Path(temp)/"key.pem"
        subprocess.run([os.environ.get("OPENSSL_BIN","openssl"),"req","-x509","-newkey","rsa:2048","-nodes",
                        "-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost","-days","1",
                        "-keyout",key,"-out",cert],check=True,capture_output=True,timeout=10)
        tls=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        tls.minimum_version=tls.maximum_version=ssl.TLSVersion.TLSv1_3
        tls.set_groups("X25519")
        tls.load_cert_chain(cert,key)
        server.socket=tls.wrap_socket(server.socket,server_side=True)
        worker=threading.Thread(target=server.serve_forever,daemon=True)
        worker.start()
        try:
            result=measure(opts,server,cert,engine)
        finally:
            server.shutdown()
            worker.join(3)
    output=json.dumps(result,indent=2)
    if opts.report:
        opts.report.write_text(output+"\n")
    else:
        print(output)
