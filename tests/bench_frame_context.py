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
import os
from pathlib import Path
import platform
import statistics
import subprocess
import sys
import threading
from time import perf_counter_ns
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]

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


def proc_rss_kib(pid):
    status = Path(f"/proc/{pid}/status")
    if status.is_file():
        try:
            for line in status.read_text().splitlines():
                if line.startswith("VmRSS:"):
                    return int(line.split()[1])
        except OSError:
            pass
    return None


def parse_smaps_rollup(source):
    wanted = {"Rss","Pss","Private_Clean","Private_Dirty","Private_Hugetlb"}
    values = {}
    for line in source.splitlines():
        key = line.split(":",1)[0]
        if key not in wanted:
            continue
        parts = line.split()
        if len(parts)>=2:
            try:
                values[key] = int(parts[1])
            except ValueError:
                pass
    private_keys = ("Private_Clean","Private_Dirty","Private_Hugetlb")
    private = (sum(values.get(key,0) for key in private_keys)
               if any(key in values for key in private_keys) else None)
    return {"rss":values.get("Rss"),"pss":values.get("Pss"),"uss":private}


def proc_memory_kib(pid):
    """Return Linux RSS, PSS and private pages without counting shared code twice."""
    rollup = Path(f"/proc/{pid}/smaps_rollup")
    values = {}
    if rollup.is_file():
        try:
            values = parse_smaps_rollup(rollup.read_text())
        except OSError:
            values = {}
    rss = values.get("rss")
    if rss is None:
        rss = proc_rss_kib(pid)
    return {"rss":rss,"pss":values.get("pss"),"uss":values.get("uss")}


def rss_kib(pid):
    if (value := proc_rss_kib(pid)) is not None:
        return value
    try:
        return int(subprocess.check_output(["ps","-o","rss=","-p",str(pid)],text=True).strip())
    except (OSError,ValueError,subprocess.CalledProcessError):
        return None


def aggregate_memory_kib(pids):
    rows = [proc_memory_kib(pid) for pid in pids]
    return {key:(sum(row[key] for row in rows) if rows and
                 all(row[key] is not None for row in rows) else None)
            for key in ("rss","pss","uss")}


class PeakProcessMemory:
    """Sample RSS plus proportional and private memory for the complete process set."""
    interval_seconds = .0001

    def __init__(self,pids,lock):
        self.pids = pids
        self.lock = lock
        self.enabled = Path("/proc/self/smaps_rollup").is_file()
        self.peaks = {"rss":None,"pss":None,"uss":None}
        self.max_processes = 0
        self.observed_pids = set()
        self.samples = 0
        self._stop = threading.Event()
        self._thread = None

    def _sample(self):
        if not self.enabled:
            return
        with self.lock:
            pids = tuple(self.pids)
        measured = [(pid,proc_memory_kib(pid)) for pid in pids]
        live = [(pid,row) for pid,row in measured if row["rss"] is not None]
        self.observed_pids.update(pid for pid,_ in live)
        if live:
            self.max_processes = max(self.max_processes,len(live))
            self.samples += 1
            for key in self.peaks:
                values = [row[key] for _,row in live]
                if all(value is not None for value in values):
                    total = sum(values)
                    current = self.peaks[key]
                    self.peaks[key] = total if current is None else max(current,total)

    def _run(self):
        while not self._stop.wait(self.interval_seconds):
            self._sample()

    def __enter__(self):
        self._sample()
        self._thread = threading.Thread(target=self._run,daemon=True)
        self._thread.start()
        return self

    def __exit__(self,*_):
        self._sample()
        self._stop.set()
        self._thread.join()


def percentile(values,ratio):
    ordered = sorted(values)
    return ordered[max(0,math.ceil(len(ordered)*ratio)-1)]


def js_holds(realm,expression):
    return realm.command(
        "if (!("+expression+")) throw new Error('benchmark assertion failed')","s") is True


def load_host(root):
    expected = (root/"host"/"browser.py").resolve()
    if not expected.is_file():
        raise RuntimeError(f"Missing host source: {expected}")
    if "browser" in sys.modules:
        actual = Path(sys.modules["browser"].__file__).resolve()
        if actual != expected:
            raise RuntimeError(f"browser is already loaded from {actual}, expected {expected}")
    sys.path.insert(0,str(expected.parent))
    from browser import Session
    from transport import Reply
    actual = Path(sys.modules["browser"].__file__).resolve()
    if actual != expected:
        raise RuntimeError(f"Loaded browser from {actual}, expected {expected}")
    return Session,Reply


def one(Session,Reply,engine,framed,sample_memory):
    parent = Reply(FRAMED if framed else PLAIN,SITE,"text/html","","","")
    child = Reply(CHILD,FRAME,"text/html","","","")
    replies = iter((parent,child) if framed else (parent,))
    gc.collect()
    with patch("browser.fetch",side_effect=lambda *args,**kwargs: next(replies)):
        started = perf_counter_ns()
        session = Session(SITE,"strict",engine)
        ready_ns = perf_counter_ns()-started
    processes = [session.realm.process]
    result = None
    try:
        if framed:
            if (session.child_frame is None or session.child_frame.realm is None or
                    not js_holds(session.realm,"loads===1") or
                    not js_holds(session.child_frame.realm,"ready==='child'")):
                raise RuntimeError("Child context did not reach its verified ready state")
            processes.append(session.child_frame.realm.process)
        stable_pids = {os.getpid(),*(process.pid for process in processes)}
        tracked_pids = set(stable_pids)
        tracked_lock = threading.Lock()
        peak = PeakProcessMemory(tracked_pids,tracked_lock)
        original_popen = subprocess.Popen

        def tracked_popen(*args,**kwargs):
            process = original_popen(*args,**kwargs)
            with tracked_lock:
                tracked_pids.add(process.pid)
            return process

        if sample_memory:
            with peak,patch.object(subprocess,"Popen",new=tracked_popen):
                painted = perf_counter_ns()
                page = session.render()
                paint_ns = perf_counter_ns()-painted
        else:
            painted = perf_counter_ns()
            page = session.render()
            paint_ns = perf_counter_ns()-painted
        warmed = perf_counter_ns()
        warm_page = session.render()
        warm_ns = perf_counter_ns()-warmed
        if (page["runs"]!=warm_page["runs"] or page["frames"]!=warm_page["frames"] or
                bool(page["frames"])!=framed):
            raise RuntimeError("Child paint was missing or changed across a warm render")
        paint_sha256 = sha256(json.dumps(
            {"runs":page["runs"],"frames":page["frames"]},sort_keys=True).encode()).hexdigest()
        realm_rss = [rss_kib(process.pid) for process in processes]
        host_rss = rss_kib(os.getpid())
        steady_memory = aggregate_memory_kib(stable_pids)
        expected_renderers = 2 if framed else 1
        tracked_renderers = len(tracked_pids-stable_pids) if sample_memory else None
        observed_renderers = (len((tracked_pids-stable_pids)&peak.observed_pids)
                              if sample_memory else None)
        result = {"ready_ms":ready_ns/1_000_000,"paint_ms":paint_ns/1_000_000,
                  "warm_paint_ms":warm_ns/1_000_000,
                  "processes":len(processes),
                  "realm_rss_kib":sum(value for value in realm_rss if value is not None),
                  "host_rss_kib":host_rss,"steady_rss_kib":steady_memory["rss"],
                  "steady_pss_kib":steady_memory["pss"],"steady_uss_kib":steady_memory["uss"],
                  "cold_peak_rss_kib":peak.peaks["rss"],
                  "cold_peak_pss_kib":peak.peaks["pss"],
                  "cold_peak_uss_kib":peak.peaks["uss"],"peak_samples":peak.samples,
                  "peak_processes":peak.max_processes,
                  "tracked_renderers":tracked_renderers,
                  "observed_renderers":observed_renderers,
                  "renderer_overlap_observed":sample_memory and
                                               peak.max_processes>=len(stable_pids)+expected_renderers,
                  "rss_complete":all(value is not None for value in realm_rss) and host_rss is not None,
                  "peak_complete":sample_memory and peak.enabled and peak.peaks["rss"] is not None and
                                  peak.samples>0 and tracked_renderers==expected_renderers and
                                  observed_renderers==expected_renderers,
                  "peak_pss_complete":sample_memory and peak.enabled and peak.peaks["pss"] is not None and
                                      tracked_renderers==expected_renderers and
                                      observed_renderers==expected_renderers,
                  "peak_uss_complete":sample_memory and peak.enabled and peak.peaks["uss"] is not None and
                                      tracked_renderers==expected_renderers and
                                      observed_renderers==expected_renderers,
                  "paint_sha256":paint_sha256}
    finally:
        closing = perf_counter_ns()
        session.close()
        close_ns = perf_counter_ns()-closing
    if any(process.poll() is None for process in processes):
        raise RuntimeError("A document process survived Session.close()")
    result["close_ms"] = close_ns/1_000_000
    return result


def summarize(rows):
    result = {}
    for key in ("ready_ms","paint_ms","warm_paint_ms","close_ms","realm_rss_kib",
                "host_rss_kib","steady_rss_kib","steady_pss_kib","steady_uss_kib",
                "cold_peak_rss_kib","cold_peak_pss_kib","cold_peak_uss_kib","peak_samples",
                "peak_processes","tracked_renderers","observed_renderers"):
        values = [row[key] for row in rows]
        if all(value is not None for value in values):
            result[key] = {"median":statistics.median(values),"p95":percentile(values,.95),
                           "min":min(values),"max":max(values)}
    result["processes"] = sorted(set(row["processes"] for row in rows))
    result["rss_complete"] = all(row["rss_complete"] for row in rows)
    result["peak_complete"] = all(row["peak_complete"] for row in rows)
    result["peak_pss_complete"] = all(row["peak_pss_complete"] for row in rows)
    result["peak_uss_complete"] = all(row["peak_uss_complete"] for row in rows)
    result["renderer_overlap_observed"] = all(row["renderer_overlap_observed"] for row in rows)
    result["paint_sha256"] = sorted(set(row["paint_sha256"] for row in rows))
    return result


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--engine",type=Path,default=ROOT/".build/hive-page")
    parser.add_argument("--host-root",type=Path,default=ROOT,
                        help="Host source tree to measure with the selected engine")
    parser.add_argument("--report",type=Path,help="Write the JSON report to this path")
    parser.add_argument("--sample-memory",action="store_true",
                        help="Sample Linux RSS, PSS and USS for all renderer PIDs; perturbs timing")
    parser.add_argument("--pairs",type=int,default=31)
    args = parser.parse_args()
    if not 3<=args.pairs<=101:
        parser.error("--pairs must be between 3 and 101")
    Session,Reply = load_host(args.host_root.resolve())
    plain,framed = [],[]
    for index in range(args.pairs):
        order = (True,False) if index%2 else (False,True)
        for has_frame in order:
            (framed if has_frame else plain).append(
                one(Session,Reply,args.engine,has_frame,args.sample_memory))
    ready_delta = [child["ready_ms"]-parent["ready_ms"] for parent,child in zip(plain,framed)]
    paint_delta = [child["paint_ms"]-parent["paint_ms"] for parent,child in zip(plain,framed)]
    warm_delta = [child["warm_paint_ms"]-parent["warm_paint_ms"] for parent,child in zip(plain,framed)]
    realm_rss_delta = [child["realm_rss_kib"]-parent["realm_rss_kib"] for parent,child in zip(plain,framed)]
    steady_rss_delta = [child["steady_rss_kib"]-parent["steady_rss_kib"]
                        for parent,child in zip(plain,framed)]
    def paired_values(key):
        values = [(parent[key],child[key]) for parent,child in zip(plain,framed)]
        return None if (not args.sample_memory or
                        any(parent is None or child is None for parent,child in values)) else [
            child-parent for parent,child in values]
    steady_pss_delta = paired_values("steady_pss_kib")
    steady_uss_delta = paired_values("steady_uss_kib")
    peak_rss_delta = paired_values("cold_peak_rss_kib")
    peak_pss_delta = paired_values("cold_peak_pss_kib")
    peak_uss_delta = paired_values("cold_peak_uss_kib")
    def distribution(values,kind):
        return {
            f"{kind}_median":None if values is None else statistics.median(values),
            f"{kind}_p95":None if values is None else percentile(values,.95),
            f"{kind}_range":None if values is None else [min(values),max(values)]}
    report = {
        "kind":"synthetic incremental child-context diagnostic; not a browser score",
        "pairs":args.pairs,
        "platform":{"system":platform.system(),"release":platform.release(),
                    "machine":platform.machine(),"python":platform.python_version()},
        "host":{"root":str(args.host_root.resolve()),
                "browser_sha256":sha256((args.host_root/"host"/"browser.py").read_bytes()).hexdigest()},
        "measurement_mode":"memory-sampled" if args.sample_memory else "latency",
        "peak_sampler":{"enabled":args.sample_memory and Path("/proc/self/smaps_rollup").is_file(),
                        "platform":"linux-procfs-smaps-rollup",
                        "interval_ms":PeakProcessMemory.interval_seconds*1000,
                        "metrics":{"rss":"resident pages; shared pages count in every process",
                                   "pss":"shared pages divided among mapped processes",
                                   "uss":"Private_Clean + Private_Dirty + Private_Hugetlb"},
                        "note":"PID instrumentation and smaps sampling perturb paint latency"},
        "fixture_sha256":sha256((PLAIN+FRAMED+CHILD).encode()).hexdigest(),
        "binaries":{name:sha256(args.engine.with_name(name).read_bytes()).hexdigest()
                    for name in ("hive-page","crownboard-js")},
        "plain":summarize(plain),"one_child":summarize(framed),
        "paired_delta":{
            "ready_ms_median":statistics.median(ready_delta),
            "ready_ms_p95":percentile(ready_delta,.95),
            "ready_ms_range":[min(ready_delta),max(ready_delta)],
            "paint_ms_median":statistics.median(paint_delta),
            "paint_ms_p95":percentile(paint_delta,.95),
            "paint_ms_range":[min(paint_delta),max(paint_delta)],
            "warm_paint_ms_median":statistics.median(warm_delta),
            "warm_paint_ms_p95":percentile(warm_delta,.95),
            "warm_paint_ms_range":[min(warm_delta),max(warm_delta)],
            "realm_rss_kib_median":statistics.median(realm_rss_delta),
            "realm_rss_kib_p95":percentile(realm_rss_delta,.95),
            "realm_rss_kib_range":[min(realm_rss_delta),max(realm_rss_delta)],
            "steady_rss_kib_median":statistics.median(steady_rss_delta),
            "steady_rss_kib_p95":percentile(steady_rss_delta,.95),
            "steady_rss_kib_range":[min(steady_rss_delta),max(steady_rss_delta)],
            **distribution(steady_pss_delta,"steady_pss_kib"),
            **distribution(steady_uss_delta,"steady_uss_kib"),
            **distribution(peak_rss_delta,"cold_peak_rss_kib"),
            **distribution(peak_pss_delta,"cold_peak_pss_kib"),
            **distribution(peak_uss_delta,"cold_peak_uss_kib")
        }
    }
    output = json.dumps(report,indent=2)+"\n"
    if args.report:
        args.report.write_text(output,encoding="utf-8")
    else:
        print(output,end="")


if __name__=="__main__":
    main()
