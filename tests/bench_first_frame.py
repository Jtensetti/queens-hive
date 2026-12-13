"""Measure live host replies in a packaged Mac app. No browser paint or JavaScript."""
import argparse
import hashlib
import json
from pathlib import Path
import subprocess
import threading
import time


def measure(app, url, iteration):
    root = app / "Contents" / "Resources"
    command = [root/"python/bin/python3.15", "-EBs", root/"host/browser.py", root/"hive-page"]
    message = dict(address=url, width=1280, mode="compatible", blockJS=True, live=True, progressive=True)
    job = (json.dumps(message) + "\n").encode()
    report = dict(url=url, round=iteration, frames=[])
    start = time.perf_counter()
    with subprocess.Popen(command, stdin=subprocess.PIPE, stdout=subprocess.PIPE) as process:
        limit = threading.Timer(30, process.kill)
        limit.start()
        try:
            process.stdin.write(job)
            process.stdin.close()
            # Record when each full frame is available, before JSON decoding or drawing.
            frames = [(round(1000*(time.perf_counter()-start),1), row) for row in process.stdout]
            if process.wait():
                report["error"] = "timeout or abnormal exit"
        finally:
            limit.cancel()
    for elapsed, data in frames:
        page = json.loads(data)
        if "error" in page:
            report["error"] = page["error"][:160]
            continue
        if page.get("httpStatus",200)>=400:
            report["error"] = f"HTTP {page['httpStatus']}"
            continue
        digest = hashlib.sha256(json.dumps([page["runs"],page["images"]],sort_keys=True).encode()).hexdigest()
        report["frames"].append(dict(ms=elapsed, provisional=page.get("provisional",False),
                                     images=len(page["images"]), runs=len(page["runs"]), digest=digest))
    if not report["frames"] or report["frames"][-1]["provisional"]:
        report.setdefault("error","missing final response")
    return report


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("app", type=Path)
    parser.add_argument("--rounds", default=3, type=int)
    args = parser.parse_args()
    rows = []
    for i in range(args.rounds):
        for url in ("https://trelleborg.se/", "https://www.iana.org/help/example-domains"):
            rows.append(measure(args.app, url, i))
            time.sleep(1)
    print(json.dumps(rows, indent=2))
    raise SystemExit(any("error" in row for row in rows))
