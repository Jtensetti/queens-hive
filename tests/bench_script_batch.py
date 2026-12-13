"""Compare a previous script loader and the current one over local HTTPS.
python3.15 tests/bench_script_batch.py /path/to/old-checkout .build/script-batch.json
"""
from hashlib import sha256
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import json, math, os, platform, resource, ssl, statistics, subprocess, sys, threading, time
from pathlib import Path

if len(sys.argv) not in (3,6):
    raise SystemExit(__doc__)
here=Path(__file__).resolve().parents[1]
trees={"baseline":Path(sys.argv[1]).resolve(),"adaptive":here}
tree=trees[sys.argv[3] if len(sys.argv)>3 else "baseline"]
sys.path[:0]=[str(tree/"host"),str(tree/"tests")]
files={f"/{n}.js":f"window.item{n}={n}; // ".encode().ljust(8192,b"a") for n in range(8)}
checksum=sha256(b"".join(files.values())).hexdigest()
cases={"fast":[0]*8,"delayed":[35]*6+[0]*2}
if len(sys.argv)>3:
    from document import Document
    from csp import NoncePolicy
    from script import scripts
    workers,port,cert=sys.argv[3:]
    addr=f"https://localhost:{port}/"
    t=Document(addr)
    t.feed("".join(f'<script nonce="Y29kZQ==" src="{path}"></script>' for path in files))
    t.close()
    policy=NoncePolicy.from_headers(["script-src 'nonce-Y29kZQ=='"],t)
    assert policy
    cpu=time.process_time_ns()
    start=time.perf_counter_ns()
    obs=[]
    plan,handlers=scripts(t,addr,"compatible",cert,policy=policy,**({"observations":obs} if workers=="adaptive" else {}))
    elapsed=time.perf_counter_ns()-start
    cpu=time.process_time_ns()-cpu
    if workers=="adaptive":
        assert len(obs)==8 and all(o["status"]==200 for o in obs)
    assert not handlers and plan==[("s",f.decode()) for f in files.values()],plan
    raw="".join(s for _,s in plan).encode()
    digest=sha256(raw).hexdigest()
    assert digest==checksum
    print(json.dumps(dict(wall_ms=round(elapsed/1e6,3),cpu_ms=round(cpu/1e6,3),peak_rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,
                          sources=len(plan),bytes=len(raw),sha256=digest,queued_ms=[o["queued_ms"] for o in obs])))
    sys.exit()

from test_transport import TLS

class HTTPS(ThreadingHTTPServer):
    request_queue_size=64
    def finish_request(self, request, client_address):
        with self.context.wrap_socket(request,server_side=True) as tls:
            self.RequestHandlerClass(tls, client_address, self)

class Scripts(BaseHTTPRequestHandler):
    protocol_version="HTTP/1.1"
    disable_nagle_algorithm=True
    def log_message(self,*a):
        pass
    def do_GET(self):
        num=int(self.path[1:-3])
        with self.server.lock:
            self.server.visits.append((self.client_address,num))
            delay=self.server.delays[num]
        if delay:
            time.sleep(delay/1000)
        data=files[self.path]
        self.send_response(200)
        self.send_header("Content-Type","text/javascript; charset=utf-8")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)

def metrics(values):
    return {"median":statistics.median(values),"p95":sorted(values)[math.ceil(len(values)*.95)-1],"min":min(values),"max":max(values)}

data=dict(
          host_hashes={tag:{p.name:sha256(p.read_bytes()).hexdigest() for p in (root/"host").glob("*.py") if p.stem in ("assets","script","transport")} for tag,root in trees.items()},
          python=platform.python_version(),system=platform.platform(),cpu_count=os.cpu_count(),tls=ssl.OPENSSL_VERSION,
          method="script.scripts() for eight unique nonce-admitted 8192-byte classic JS files. Prior checkout with 4 workers vs adaptive scheduling (worker-driven queue, 4 initial slots, up to 6 after 25 ms when queued) and per-script diagnostics enabled. No executor overrides. Separate fresh client per sample; readings cover loader only, excluding process startup, document parse and JS execution. Peak RSS covers whole Linux client process including imports. No external traffic or DNS names except localhost. Fresh batch, HTTP/1.1 persistent, simultaneous TLS 1.3 handshakes, X25519, compatible with same test_transport.TLS certificate, loopback backlog 64. One excluded warmup per case/worker count then 30 alternating pairs per case. p95 nearest rank. No discarded runs. Validates source bytes and order, server retrieval of every URL exactly once. No simulated cache; final two endpoints have no artificial delay.",
          delay_ms=cases, expected_sha256=checksum, rows=[],summary={})
TLS.setUpClass()
try:
    with HTTPS(("127.0.0.1",0),Scripts) as server:
        server.lock=threading.Lock()
        server.context=TLS().server_context("X25519")
        thread=threading.Thread(target=server.serve_forever,daemon=True)
        thread.start()
        try:
            for i in range(31):
                for case in (list(cases) if i%2 else list(reversed(cases))):
                    for position,workers in enumerate(list(trees) if i%2 else list(reversed(trees))):
                        with server.lock:
                            server.visits=[]
                            server.delays=cases[case]
                        child=subprocess.check_output([sys.executable,"-B",__file__,*sys.argv[1:3],str(workers),str(server.server_port),TLS.cert])
                        row=json.loads(child)
                        with server.lock:
                            visits=server.visits.copy()
                        assert sorted(num for _,num in visits)==list(range(8)),visits
                        if i:
                            row.update(case=case,pair=i,position=position+1,variant=workers,connections=len(set(addr for addr,_ in visits)),retrieved=len(visits))
                            data["rows"].append(row)
        finally:
            server.shutdown()
            thread.join(3)
finally:
    TLS.doClassCleanups()
for case in cases:
    entry=data["summary"][case]={}
    for workers in trees:
        rows=[r for r in data["rows"] if r["case"]==case and r["variant"]==workers]
        assert len(rows)==30
        entry[str(workers)]={k:metrics([r[k] for r in rows]) for k in ("wall_ms","cpu_ms","peak_rss_kib","connections")}
    entry["median_delta_percent"]={k:round((entry["adaptive"][k]["median"]/entry["baseline"][k]["median"]-1)*100,2) for k in entry["baseline"]}
print(json.dumps(data["summary"],indent=2))
Path(sys.argv[2]).write_text(json.dumps(data,indent=2)+"\n")
