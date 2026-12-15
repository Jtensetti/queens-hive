#!/usr/bin/env python3
"""Paired, offline cost diagnostic for Crownboard's two script phases.

This compares host planners while both use the same built Crownboard binaries.
The baseline intentionally paints an incomplete result, so the timings measure
the cost of added compatibility and are not a browser-speed comparison.
"""
import hashlib
import json
import math
import os
from pathlib import Path
import platform
import resource
import statistics
import subprocess
import sys
import threading
import time
from unittest.mock import patch

REPOSITORY = Path(__file__).resolve().parents[1]
SITE = "https://phase-budget.test/"
SIZES = {"immediate": 772_819, "deferred_helper": 342_171, "deferred_result": 757_896}


def sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def percentile(values, ratio):
    ordered = sorted(values)
    return ordered[max(0, math.ceil(len(ordered) * ratio) - 1)]


def distribution(values):
    return {"median": statistics.median(values), "p95": percentile(values, .95),
            "min": min(values), "max": max(values)}


def exact_source(source, size):
    encoded = source.encode("utf-8")
    if len(encoded) > size:
        raise ValueError("Fixture source exceeds its fixed size")
    return source + " " * (size - len(encoded))


def fixture():
    html = ("<!doctype html><p>waiting</p>"
            '<script src="/immediate.js"></script>'
            '<script defer src="/helper.js"></script>'
            '<script defer src="/result.js"></script>')
    sources = {
        "/immediate.js": exact_source('globalThis.steps=["immediate"];', SIZES["immediate"]),
        "/helper.js": exact_source(
            'steps.push("deferred-helper");document.querySelector("p").textContent="partial";',
            SIZES["deferred_helper"]),
        "/result.js": exact_source(
            'steps.push("deferred-result");document.querySelector("p").textContent="complete";',
            SIZES["deferred_result"]),
    }
    digest = hashlib.sha256(html.encode() + b"\0" +
                            b"\0".join(sources[key].encode() for key in sorted(sources))).hexdigest()
    return html, sources, digest


def child(label, root, sample_memory):
    root = Path(root).resolve()
    tests = REPOSITORY / "tests"
    sys.path[:0] = [str(root / "host"), str(tests)]
    from bench_frame_context import PeakProcessMemory, aggregate_memory_kib
    from browser import Session
    from transport import Reply

    html, sources, fixture_sha256 = fixture()
    document = Reply(html, SITE, "text/html", "", "", "", True, ("script-src 'self'",))

    def loaded(refs, *args, **kwargs):
        result = {}
        for key, address in refs:
            path = address if address.startswith("/") else "/" + address.rsplit("/", 1)[-1]
            result[key] = sources[path]
        return result

    tracked = {os.getpid()}
    tracked_lock = threading.Lock()
    original_popen = subprocess.Popen

    def tracked_popen(*args, **kwargs):
        process = original_popen(*args, **kwargs)
        with tracked_lock:
            tracked.add(process.pid)
        return process

    before_self = resource.getrusage(resource.RUSAGE_SELF)
    before_children = resource.getrusage(resource.RUSAGE_CHILDREN)
    host_cpu_start = time.process_time_ns()
    started = time.perf_counter_ns()
    sampler = PeakProcessMemory(tracked, tracked_lock)
    session = None
    steady = {"rss": None, "pss": None, "uss": None}
    peak = {"rss": None, "pss": None, "uss": None}
    samples = max_processes = 0
    observed = set()
    try:
        memory_context = sampler if sample_memory else _NullContext()
        with memory_context, patch.object(subprocess, "Popen", new=tracked_popen), \
                patch("browser.fetch", return_value=document), patch("script.assets", side_effect=loaded):
            session = Session(SITE, "strict", REPOSITORY / ".build/hive-page")
            initialized = time.perf_counter_ns()
            page = session.render()
            rendered = time.perf_counter_ns()
            stable = {os.getpid(), session.realm.process.pid}
            steady = aggregate_memory_kib(stable)
        if sample_memory:
            peak = dict(sampler.peaks)
            samples = sampler.samples
            max_processes = sampler.max_processes
            observed = set(sampler.observed_pids)
        texts = [run["data"] for run in page["runs"]
                 if run["kind"] == "text" and run["data"].strip()]
        expected = "waiting" if label == "baseline" else "complete"
        if expected not in texts or page["scriptErrors"] != 0:
            raise RuntimeError(f"{label} produced {texts!r} with {page['scriptErrors']} errors")
        limit = session.script_source_limit
        if label == "baseline":
            if not limit or limit.get("needed_bytes") != SIZES["deferred_helper"]:
                raise RuntimeError(f"baseline did not retain the expected limit: {limit!r}")
        elif limit is not None:
            raise RuntimeError(f"candidate retained a source limit: {limit!r}")
        realm_pid = session.realm.process.pid
    finally:
        if session is not None:
            session.close()
    ended = time.perf_counter_ns()
    host_cpu_ns = time.process_time_ns() - host_cpu_start
    after_self = resource.getrusage(resource.RUSAGE_SELF)
    after_children = resource.getrusage(resource.RUSAGE_CHILDREN)
    with tracked_lock:
        all_pids = set(tracked)
    surviving = [pid for pid in all_pids - {os.getpid()} if Path(f"/proc/{pid}").exists()]
    if surviving:
        raise RuntimeError(f"child processes survived close: {surviving}")
    result = {
        "label": label,
        "sample_memory": sample_memory,
        "init_ms": (initialized - started) / 1_000_000,
        "render_ms": (rendered - initialized) / 1_000_000,
        "load_render_ms": (rendered - started) / 1_000_000,
        "close_ms": (ended - rendered) / 1_000_000,
        "host_cpu_ms": host_cpu_ns / 1_000_000,
        "children_cpu_ms": 1000 * ((after_children.ru_utime + after_children.ru_stime) -
                                    (before_children.ru_utime + before_children.ru_stime)),
        "host_peak_rss_kib": after_self.ru_maxrss,
        "children_peak_rss_kib": after_children.ru_maxrss,
        "steady_rss_kib": steady["rss"], "steady_pss_kib": steady["pss"],
        "steady_uss_kib": steady["uss"],
        "cold_peak_rss_kib": peak["rss"], "cold_peak_pss_kib": peak["pss"],
        "cold_peak_uss_kib": peak["uss"], "peak_samples": samples,
        "peak_processes": max_processes, "tracked_processes": len(all_pids),
        "observed_processes": len(observed),
        "peak_complete": (sample_memory and peak["rss"] is not None and samples > 0 and
                          all_pids <= observed and max_processes >= 2),
        "visible": expected, "source_limit": limit,
        "fixture_sha256": fixture_sha256,
        "realm_pid_observed": not sample_memory or realm_pid in observed,
        "host_ru_maxrss_before_kib": before_self.ru_maxrss,
    }
    print(json.dumps(result, separators=(",", ":")))


class _NullContext:
    def __enter__(self):
        return self

    def __exit__(self, *_):
        return False


def run_child(label, root, sample_memory):
    command = [sys.executable, "-B", str(Path(__file__).resolve()), "child", label,
               str(root), "1" if sample_memory else "0"]
    return json.loads(subprocess.check_output(command, text=True, timeout=30))


def collect_pairs(roots, count, sample_memory):
    rows = []
    for pair in range(count + 1):
        order = ("candidate", "baseline") if pair % 2 == 0 else ("baseline", "candidate")
        current = {}
        for position, label in enumerate(order, 1):
            row = run_child(label, roots[label], sample_memory)
            row.update(pair=pair, position=position)
            current[label] = row
        if pair:
            rows.extend(current.values())
    return rows


def summarize(rows, sample_memory):
    timing = ("init_ms", "render_ms", "load_render_ms", "close_ms", "host_cpu_ms",
              "children_cpu_ms")
    memory = ("steady_rss_kib", "steady_pss_kib", "steady_uss_kib",
              "cold_peak_rss_kib", "cold_peak_pss_kib", "cold_peak_uss_kib",
              "peak_processes", "peak_samples")
    keys = memory if sample_memory else timing
    result = {label: {} for label in ("baseline", "candidate")}
    for label in result:
        subset = [row for row in rows if row["label"] == label]
        for key in keys:
            values = [row[key] for row in subset]
            if all(value is not None for value in values):
                result[label][key] = distribution(values)
        result[label]["outcomes"] = sorted(set(row["visible"] for row in subset))
        result[label]["source_limits"] = sum(row["source_limit"] is not None for row in subset)
        if sample_memory:
            result[label]["peak_complete"] = all(row["peak_complete"] for row in subset)
            result[label]["realm_pid_observed"] = all(row["realm_pid_observed"] for row in subset)
    paired = {}
    by_pair = {pair: {row["label"]: row for row in rows if row["pair"] == pair}
               for pair in sorted(set(row["pair"] for row in rows))}
    for key in keys:
        deltas = [pair["candidate"][key] - pair["baseline"][key] for pair in by_pair.values()
                  if pair["candidate"][key] is not None and pair["baseline"][key] is not None]
        if deltas:
            paired[key + "_candidate_minus_baseline"] = distribution(deltas)
    result["paired_delta"] = paired
    return result


def git_head(root):
    result = subprocess.run(["git", "-C", str(root), "rev-parse", "HEAD"],
                            text=True, stdout=subprocess.PIPE, stderr=subprocess.DEVNULL)
    return result.stdout.strip() if result.returncode == 0 else None


def parent(baseline, candidate, output):
    roots = {"baseline": Path(baseline).resolve(), "candidate": Path(candidate).resolve()}
    for root in roots.values():
        for relative in ("host/script.py", "host/browser.py", "runtime/realm.c"):
            if not (root / relative).is_file():
                raise SystemExit(f"Missing {relative} in {root}")
    runtime = roots["candidate"] / "runtime/realm.c"
    if runtime.read_bytes() != (roots["baseline"] / "runtime/realm.c").read_bytes():
        raise SystemExit("The runtime changed; this must remain a host-planner comparison")
    engine_hashes = {name: sha(roots["candidate"] / ".build" / name)
                     for name in ("hive-page", "crownboard-js")}
    source_hashes = {label: {name: sha(root / name) for name in
                             ("host/script.py", "host/browser.py", "runtime/realm.c")}
                     for label, root in roots.items()}
    html, sources, fixture_sha256 = fixture()
    latency_rows = collect_pairs(roots, 30, False)
    memory_rows = collect_pairs(roots, 20, True)
    if engine_hashes != {name: sha(roots["candidate"] / ".build" / name)
                         for name in engine_hashes}:
        raise SystemExit("A Crownboard binary changed during measurement")
    after_sources = {label: {name: sha(root / name) for name in source_hashes[label]}
                     for label, root in roots.items()}
    if source_hashes != after_sources:
        raise SystemExit("A measured host source changed during measurement")
    report = {
        "kind": "offline paired cost diagnostic for independent immediate and deferred script budgets; not a browser score",
        "platform": {"system": platform.system(), "release": platform.release(),
                     "machine": platform.machine(), "python": platform.python_version()},
        "method": ("Fresh Python process and Crownboard realm per arm. Thirty alternating latency pairs and "
                   "twenty separately sampled memory pairs, after one excluded warm-up pair in each mode. "
                   "No network. Same binaries. The baseline intentionally paints an incomplete result; "
                   "timing is the cost of added compatibility, not an equal-work performance comparison."),
        "fixture": {"sizes_utf8": SIZES, "total_utf8": sum(SIZES.values()),
                    "html_bytes": len(html.encode()), "sha256": fixture_sha256,
                    "expected": {"baseline": "waiting", "candidate": "complete"}},
        "limits_unchanged": {"quickjs_heap_mib": 48, "quickjs_stack_kib": 512,
                             "cpu_seconds_per_command": .75, "page_script_cpu_seconds": 4,
                             "wire_mib": 4},
        "roots": {label: {"path": str(root), "head": git_head(root)}
                  for label, root in roots.items()},
        "source_sha256": source_hashes, "binary_sha256": engine_hashes,
        "benchmark_sha256": sha(Path(__file__)),
        "latency": {"pairs": 30, "summary": summarize(latency_rows, False),
                    "rows": latency_rows},
        "memory": {"pairs": 20, "sampler": "Linux smaps_rollup; complete host plus observed children",
                   "sampling_perturbs_timing": True,
                   "summary": summarize(memory_rows, True), "rows": memory_rows},
    }
    Path(output).write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")
    print(json.dumps({"latency": report["latency"]["summary"],
                      "memory": report["memory"]["summary"]}, indent=2))


if __name__ == "__main__":
    if len(sys.argv) == 5 and sys.argv[1] == "child":
        child(sys.argv[2], sys.argv[3], sys.argv[4] == "1")
    elif len(sys.argv) == 4:
        parent(*sys.argv[1:])
    else:
        raise SystemExit("phase-bench.py BASELINE CANDIDATE OUTPUT")

