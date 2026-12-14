"""Measure the bounded incremental cost of one isolated child context.

This synthetic diagnostic is not a browser benchmark. It alternates a small
scripted parent with the same parent plus one scripted same-origin child. The
reported delta includes the extra parse, process, scripts and load lifecycle.
"""
import argparse
import gc
from hashlib import sha256
import json
import math
from pathlib import Path
import statistics
import subprocess
import sys
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from transport import Reply

SITE = "https://frame-benchmark.test/index.html"
FRAME = "https://frame-benchmark.test/child.html"
PLAIN = """<body><p id="status">parent</p><script>
  globalThis.ready='parent'; document.getElementById('status').textContent='ready';
</script></body>"""
FRAMED = """<body><p id="status">parent</p><iframe id="child" src="/child.html"></iframe><script>
  globalThis.ready='parent'; globalThis.loads=0;
  document.getElementById('status').textContent='ready';
  document.getElementById('child').addEventListener('load',()=>loads++);
</script></body>"""
CHILD = """<body><p id="status">child</p><script>
  globalThis.ready='child'; document.getElementById('status').textContent='ready';
</script></body>"""


def rss_kib(pid):
    status = Path(f"/proc/{pid}/status")
    if status.is_file():
        for line in status.read_text().splitlines():
            if line.startswith("VmRSS:"):
                return int(line.split()[1])
    try:
        return int(subprocess.check_output(["ps","-o","rss=","-p",str(pid)],text=True).strip())
    except (OSError,ValueError,subprocess.CalledProcessError):
        return None


def percentile(values,ratio):
    ordered = sorted(values)
    return ordered[max(0,math.ceil(len(ordered)*ratio)-1)]


def js_holds(realm,expression):
    return realm.command(
        "if (!("+expression+")) throw new Error('benchmark assertion failed')","s") is True


def one(engine,framed):
    parent = Reply(FRAMED if framed else PLAIN,SITE,"text/html","","","")
    child = Reply(CHILD,FRAME,"text/html","","","")
    replies = iter((parent,child) if framed else (parent,))
    gc.collect()
    with patch("browser.fetch",side_effect=lambda *args,**kwargs: next(replies)):
        started = perf_counter_ns()
        session = Session(SITE,"strict",engine)
        ready_ns = perf_counter_ns()-started
    processes = [session.realm.process]
    if framed:
        if (session.child_frame is None or session.child_frame.realm is None or
                not js_holds(session.realm,"loads===1") or
                not js_holds(session.child_frame.realm,"ready==='child'")):
            session.close()
            raise RuntimeError("Child context did not reach its verified ready state")
        processes.append(session.child_frame.realm.process)
    rss = [rss_kib(process.pid) for process in processes]
    closing = perf_counter_ns()
    session.close()
    close_ns = perf_counter_ns()-closing
    if any(process.poll() is None for process in processes):
        raise RuntimeError("A document process survived Session.close()")
    return {"ready_ms":ready_ns/1_000_000,"close_ms":close_ns/1_000_000,
            "processes":len(processes),"rss_kib":sum(value for value in rss if value is not None),
            "rss_complete":all(value is not None for value in rss)}


def summarize(rows):
    result = {}
    for key in ("ready_ms","close_ms","rss_kib"):
        values = [row[key] for row in rows]
        result[key] = {"median":statistics.median(values),"p95":percentile(values,.95),
                       "min":min(values),"max":max(values)}
    result["processes"] = sorted(set(row["processes"] for row in rows))
    result["rss_complete"] = all(row["rss_complete"] for row in rows)
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine",type=Path,default=ROOT/".build/hive-page")
    parser.add_argument("--pairs",type=int,default=31)
    args = parser.parse_args()
    if not 3<=args.pairs<=101:
        parser.error("--pairs must be between 3 and 101")
    plain,framed = [],[]
    for index in range(args.pairs):
        order = (True,False) if index%2 else (False,True)
        for has_frame in order:
            (framed if has_frame else plain).append(one(args.engine,has_frame))
    ready_delta = [child["ready_ms"]-parent["ready_ms"] for parent,child in zip(plain,framed)]
    rss_delta = [child["rss_kib"]-parent["rss_kib"] for parent,child in zip(plain,framed)]
    report = {
        "kind":"synthetic incremental child-context diagnostic; not a browser score",
        "pairs":args.pairs,
        "fixture_sha256":sha256((PLAIN+FRAMED+CHILD).encode()).hexdigest(),
        "binaries":{name:sha256(args.engine.with_name(name).read_bytes()).hexdigest()
                    for name in ("hive-page","crownboard-js")},
        "plain":summarize(plain),"one_child":summarize(framed),
        "paired_delta":{
            "ready_ms_median":statistics.median(ready_delta),
            "ready_ms_p95":percentile(ready_delta,.95),
            "ready_ms_range":[min(ready_delta),max(ready_delta)],
            "rss_kib_median":statistics.median(rss_delta),
            "rss_kib_p95":percentile(rss_delta,.95),
            "rss_kib_range":[min(rss_delta),max(rss_delta)]
        }
    }
    print(json.dumps(report,indent=2))


if __name__=="__main__":
    main()
