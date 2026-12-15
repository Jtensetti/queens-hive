"""Alternate Bee executables on a frozen document; exclude fetching, decoding HTML and painting."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import tempfile
import time

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"host"))
from assets import assets
from document import Document
from transport import fetch


def feed():
    tree = Document("https://example.test/")
    rules = "".join(f".feed > .item{i} {{color: #{i:06x}}}" for i in range(24))
    rows = "".join(f'<p class="item{i%24}"><b>Artikel {i}</b> och en länk <a href="/{i}">Läs</a></p>' for i in range(150))
    tree.feed(f'<style>{rules}</style><main class="feed">{rows}</main>')
    return tree.finish()


def capture(url):
    response = fetch(url,"compatible")
    doc = Document(response.address)
    doc.feed(response.body)
    doc.close()
    refs = [(v,v) for kind,v in doc.styles if kind=="url"]
    sheets = assets(refs,doc.base,response.address,"compatible",None,media=("text/css",),count=4,size=48*1024)
    return doc.finish(sheets)


def run(binary, source, output):
    source.seek(0)
    output.seek(0)
    output.truncate()
    start = time.perf_counter()
    # A small time(1) process launches the engine. A direct fork from this Python
    # process can charge our large parsed fixture to the child's peak RSS on Linux.
    # Darwin reports bytes via wait4 directly. Its time -l wrapper may be
    # unable to query kern.clockrate inside a sandbox even after a clean exit.
    time_args=[] if sys.platform=="darwin" else ["/usr/bin/time","-f","%M"]
    with tempfile.TemporaryFile() as metrics, subprocess.Popen([*time_args,binary],stdin=source,stdout=output,stderr=metrics) as child:
        _,status,usage = os.wait4(child.pid,0)
        child.returncode = os.waitstatus_to_exitcode(status)
        elapsed = (time.perf_counter()-start)*1000
        metrics.seek(0)
        usage_text=metrics.read().decode()
        if child.returncode:
            raise RuntimeError(f"{binary} exited {child.returncode}: {usage_text}")
        if sys.platform=="darwin":
            peak=usage.ru_maxrss/(1024*1024)
        else:
            peak=int(usage_text.strip().splitlines()[-1])/1024
    output.seek(0)
    full = hashlib.sha256(output.read()).hexdigest()
    output.seek(0)
    commands = json.load(output)
    # Older tracks omit fixed widths and percentage contributions when absent.
    for command in commands:
        # Legacy Bee emitted paint commands without their source DOM index.
        # Compare all common paint properties and separately verify the complete wire output.
        command.pop("node",None)
        # Legacy native paint underlined links. Compare that default with the
        # new explicit line flags, retaining every changed decoration in the diff.
        command.setdefault("textLines",int(bool(command["href"])))
        command.setdefault("medium",False)
        # Older records have no block fill. Keep every real color and end
        # marker in the comparison and compare the raw bytes separately.
        command.setdefault("background","")
        command.setdefault("backgroundEnd",False)
        # Preserve the old digest for unboxed content, including inline
        # links. Every actual opening and closing boundary stays significant.
        # Empty mediaWidth leaves the intrinsic dimensions unchanged.
        if command.get("mediaWidth") == "":
            del command["mediaWidth"]
        if command.get("linkBox") == "":
            del command["linkBox"]
        for track in command["tracks"]:
            for key in ("beforePixels","pixels","totalPixels","beforePercent","percent","totalPercent"):
                track.setdefault(key,0)
    digest = hashlib.sha256(json.dumps(commands,sort_keys=True).encode()).hexdigest()
    return elapsed,(usage.ru_utime+usage.ru_stime)*1000,peak,digest,full


def measure(name, model, binaries, repeats):
    data = json.dumps(model).encode()
    samples = [[] for _ in binaries]
    with tempfile.TemporaryFile() as source, tempfile.TemporaryFile() as output:
        source.write(data)
        for turn in range(repeats+1):
            for j in range(len(binaries)):
                i=(turn+j)%len(binaries)
                sample = run(binaries[i],source,output)
                if turn: samples[i].append(sample)
    results = []
    for path,rows in zip(binaries,samples):
        wall,cpu,peak,digests,raw=zip(*rows)
        if len(set(raw)) != 1 or len(set(digests)) != 1: raise RuntimeError("Nondeterministic render commands")
        results.append(dict(binary=path,wall_ms=round(statistics.median(wall),3),
                            cpu_ms=round(statistics.median(cpu),3),peak_MiB=round(max(peak),3),
                            render_sha256=digests[0],wire_sha256=raw[0]))
    same=len({r["render_sha256"] for r in results})==1
    same_wire=len({r["wire_sha256"] for r in results})==1
    report=dict(name=name,nodes=len(model["nodes"]),samples=repeats,input_sha256=hashlib.sha256(data).hexdigest(),
                same_render=same,same_wire=same_wire,results=results)
    print(json.dumps(report),flush=True)
    return report


if __name__=="__main__":
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("engines",nargs="+")
    p.add_argument("--repeats",type=int,default=9)
    p.add_argument("--url",action="append",default=[])
    p.add_argument("--report",type=Path)
    p.add_argument("--same-wire",action="store_true",help="Require identical output bytes across all engines and cases.")
    p.add_argument("--gate",action="store_true",help="Require the 0.4 layout target on the fixed feed.")
    opts=p.parse_args()
    if opts.repeats<1 or (opts.gate and len(opts.engines)!=2): p.error("Invalid repeats or baseline/candidate pair")
    cases=[measure("feed",feed(),opts.engines,opts.repeats)]
    for url in opts.url:
        cases.append(measure(url,capture(url),opts.engines,opts.repeats))
    if opts.report: opts.report.write_text(json.dumps(cases,indent=2)+"\n")
    if not cases[0]["same_render"]: sys.exit("Feed render commands changed")
    if opts.same_wire:
        changed=[case["name"] for case in cases if not case["same_wire"]]
        if changed: sys.exit("Wire output changed for " + ", ".join(changed))
    if opts.gate:
        old,new=cases[0]["results"]
        if new["wall_ms"]>old["wall_ms"]*0.75 or new["peak_MiB"]>old["peak_MiB"]*1.05:
            sys.exit("The 0.4 layout target was missed")
