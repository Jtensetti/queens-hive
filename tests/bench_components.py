"""Measure fresh script process and layout costs on a page without custom elements."""
import argparse
import hashlib
import json
from math import ceil
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import time
from unittest.mock import patch


def once(root):
    sys.path.insert(0,str(root/"host"))
    from browser import Session
    from transport import Reply

    rows = "".join(f'<p id="a{i}">Row {i}</p>' for i in range(600))
    script = """<script>document.getElementById("a599").textContent="complete";</script>"""
    doc = Reply(f"<html><head></head><body>{rows}{script}</body></html>",
                "https://example.test/","text/html","","","")
    with patch("browser.fetch",return_value=doc):
        start = time.perf_counter_ns()
        session = Session(doc.address,"compatible",root/".build/hive-page")
        try:
            page = session.render()
            elapsed = (time.perf_counter_ns()-start)/1e6
        finally:
            session.close()
    if page["javascript"]!="active" or page["scriptErrors"] or not any(r["data"]=="complete" for r in page["runs"]):
        raise RuntimeError("Script or layout failed")
    digest = hashlib.sha256(json.dumps(page["runs"],sort_keys=True).encode()).hexdigest()
    rss = resource.getrusage(resource.RUSAGE_CHILDREN).ru_maxrss
    return dict(ms=round(elapsed,3),max_child_kib=rss//1024 if sys.platform=="darwin" else rss,sha256=digest)


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--once",type=Path,help=argparse.SUPPRESS)
    parser.add_argument("roots",nargs="*",type=Path)
    args = parser.parse_args()
    if args.once:
        print(json.dumps(once(args.once.resolve())))
        return
    if len(args.roots)!=2:
        parser.error("Pass the previous and current built worktrees")
    results = [{"samples":[]} for _ in args.roots]
    expected = None
    for i in range(31):
        for j in ((0,1) if i%2==0 else (1,0)):
            output = subprocess.check_output([sys.executable,__file__,"--once",str(args.roots[j])],timeout=30)
            row = json.loads(output)
            digest = row.pop("sha256")
            if expected and expected!=digest:
                raise RuntimeError("Output mismatch")
            expected = digest
            if i:
                results[j]["samples"].append(row)
    for result in results:
        for key in ("ms","max_child_kib"):
            values = sorted(row[key] for row in result["samples"])
            result[key] = dict(median=round(statistics.median(values),3),p95=values[ceil(.95*len(values))-1])
    print(json.dumps(dict(system=platform.system(),machine=platform.machine(),python=platform.python_version(),
                          runs_sha256=expected,previous=results[0],current=results[1]),indent=2))


if __name__=="__main__":
    main()
