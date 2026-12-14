"""Score MAL #6 for one physical device. This validates observations, not their provenance.

Use --template PLATFORM, fill in and freeze the plan before measuring. Each fixture
hash covers the replay including its resources. Define the expected actionable task
outcome independently of the browser (never just an HTTP status or screenshot).
Archive the plan, observations, instrument logs and evidence of the outcome together.

Each JSONL line requires plan_sha256 (exact plan bytes), browser, version, url,
cache (cold/warm), round (1-based), status ("ok" on success), fixture_sha256,
observed (task outcome), fcp_ms, lcp_ms, usable_ms, input_ms, cpu_ms, peak_mib
and energy_mj. Keep failed attempts with their status instead of retrying or
dropping them. Scores compare browser products, including shared engines.
Record the actual engine on iOS, where multiple products may use WebKit.

--eleven applies the stricter performance target to the same observations.
Each round must be an independent matched block across all browsers. The tool
cannot establish randomisation, thermal conditions or physical-device provenance.
"""
import argparse
import hashlib
import json
import math
from pathlib import Path
import re
from statistics import median

# A frozen subset of tests/visual/sites.txt, shared by every platform.
PAGES = tuple("https://" + site for site in (
    "trelleborg.se", "malmo.se", "lund.se", "helsingborg.se", "ystad.se",
    "www.1177.se", "www.svt.se", "www.skatteverket.se", "sv.wikipedia.org/wiki/Trelleborg",
    "www.w3.org/TR/css-grid-1/", "www.iana.org/help/example-domains", "developer.mozilla.org/en-US/",
    "mdn.github.io/learning-area/javascript/apis/document-manipulation/shopping-list-finished.html",
    "duckduckgo.com", "www.youtube.com", "news.ycombinator.com", "github.com",
    "tailwindcss.com", "f-droid.org", "www.openstreetmap.org",
))
EXTRA = {"macos": ("safari",), "windows": ("edge",), "linux": (), "ios": ("safari",),
         "android": (), "grapheneos": ("vanadium",)}
ENGINES = {"crownboard": "crownboard", "chrome": "blink", "firefox": "gecko",
           "safari": "webkit", "edge": "blink", "vanadium": "blink"}
TIMINGS = ("fcp_ms", "lcp_ms", "usable_ms", "input_ms")
METRICS = TIMINGS + ("cpu_ms", "peak_mib", "energy_mj")


def template(platform):
    browsers = {name: dict(version="", engine=ENGINES[name])
                for name in ("crownboard", "chrome", "firefox", *EXTRA[platform])}
    if platform == "ios":
        browsers["chrome"]["engine"] = browsers["firefox"]["engine"] = ""
    return dict(platform=platform, os="", hardware="", network="", viewport="", rounds=30,
                browsers=browsers,
                pages={url: dict(fixture_sha256="", task="", expect="") for url in PAGES})


def unique_fields(pairs):
    result = dict(pairs)
    if len(result) != len(pairs):
        raise ValueError("Duplicate JSON field")
    return result


def validate(plan):
    def filled(value):
        return isinstance(value, str) and value.strip()

    if not all(filled(plan[k]) for k in ("os", "hardware", "network", "viewport")):
        raise ValueError("Specify the device, OS, network and viewport")
    if type(plan["rounds"]) is not int or plan["rounds"] < 30:
        raise ValueError("Require at least 30 rounds")
    browsers = plan["browsers"]
    required = template(plan["platform"])["browsers"]
    if not required.keys() <= browsers.keys():
        raise ValueError("Missing Crownboard or required reference")
    for name, spec in browsers.items():
        if not (filled(name) and filled(spec["version"]) and filled(spec["engine"])):
            raise ValueError("Declare each browser version and engine")
        if name in required:
            allowed = {ENGINES[name]} if required[name]["engine"] else {ENGINES[name], "webkit"}
            if spec["engine"] not in allowed:
                raise ValueError(f"Unexpected engine for {name}")
    pages = plan["pages"]
    if set(pages) != set(PAGES):
        raise ValueError("Use the fixed 20 pages")
    for url, page in pages.items():
        if not (filled(page["task"]) and filled(page["expect"])
                and re.fullmatch("[0-9a-f]{64}", page["fixture_sha256"])):
            raise ValueError(f"Missing task, outcome or fixture hash for {url}")


def check_run(run, plan, digest):
    if run["plan_sha256"] != digest or run["version"] != plan["browsers"][run["browser"]]["version"]:
        return "plan or version mismatch"
    if run["status"] != "ok":
        return "task failed"
    page = plan["pages"][run["url"]]
    if run.get("fixture_sha256") != page["fixture_sha256"] or run.get("observed") != page["expect"]:
        return "fixture or outcome mismatch"
    for metric in METRICS:
        value = run.get(metric)
        if type(value) not in (int, float) or not (value > 0 and math.isfinite(value)):
            return f"invalid {metric}"
    if run["fcp_ms"] > min(run["lcp_ms"], run["usable_ms"]):
        return "inconsistent timing"


def required_wins(rounds):
    """Smallest k with P(Binomial(rounds, 1/2) >= k) <= 0.05, using integers."""
    outcomes = 1 << rounds
    tail = 0
    for k in range(rounds, -1, -1):
        tail += math.comb(rounds, k)
        if 20 * tail > outcomes:
            return k + 1


def compare(rows, *, eleven=False):
    results, best, missed = {}, {}, []
    for browser, samples in rows.items():
        results[browser] = {}
        for metric in METRICS:
            values = sorted(s[metric] for s in samples.values())
            results[browser][metric] = dict(median=median(values), p95=values[math.ceil(.95*len(values))-1])
    refs = results.keys() - {"crownboard"}
    for metric in METRICS:
        for stat in ("median", "p95"):
            key = f"{metric}.{stat}"
            baseline, best[key] = min((results[b][metric][stat], b) for b in refs)
            if not eleven and metric == "cpu_ms" and stat == "median":
                continue  # MAL records CPU but sets no median CPU limit.
            if eleven:
                limit = baseline * (.90 if stat == "median" else .95)
            else:
                limit = baseline * (.90 if metric in TIMINGS and stat == "median" else 1.05)
            measured = results["crownboard"][metric][stat]
            if measured > limit and not math.isclose(measured, limit, rel_tol=1e-12):
                missed.append(key)
    comparison = dict(results=results, best=best, missed=missed)
    if eleven:
        candidate = rows["crownboard"]
        minimum = required_wins(len(candidate))
        wins = {}
        for ref in sorted(refs):
            wins[ref] = {}
            for metric in METRICS:
                # Count ties as non-wins. Pair by round ID, never by file order.
                count = sum(run[metric] < rows[ref][i][metric] for i, run in candidate.items())
                wins[ref][metric] = count
                if count < minimum:
                    missed.append(f"{metric}.paired.{ref}")
        comparison.update(required_wins=minimum, paired_wins=wins)
    return comparison


def score(plan_bytes, lines, *, eleven=False):
    plan = json.loads(plan_bytes, object_pairs_hook=unique_fields)
    validate(plan)
    digest = hashlib.sha256(plan_bytes).hexdigest()
    groups = {(url, cache): {name: {} for name in plan["browsers"]}
              for url in PAGES for cache in ("cold", "warm")}
    errors = []
    for number, line in enumerate(lines, 1):
        run = json.loads(line, object_pairs_hook=unique_fields)
        key = run["url"], run["cache"]
        browser, index = run["browser"], run["round"]
        if (key not in groups or browser not in plan["browsers"]
                or type(index) is not int or not 1 <= index <= plan["rounds"]):
            raise ValueError(f"Unexpected sample at line {number}")
        samples = groups[key][browser]
        if index in samples:
            raise ValueError(f"Duplicate sample at line {number}")
        problem = check_run(run, plan, digest)
        if problem:
            errors.append(dict(line=number, reason=problem))
        samples[index] = None if problem else run

    report = []
    for (url, cache), rows in groups.items():
        missing = {name: plan["rounds"] - len(samples) for name, samples in rows.items()}
        failed = {name: sum(r is None for r in samples.values()) for name, samples in rows.items()}
        group = dict(url=url, cache=cache, missing=missing, failed=failed, passed=False)
        if not any(missing.values()) and not any(failed.values()):
            group.update(compare(rows, eleven=eleven))
            group["passed"] = not group["missed"]
        report.append(group)
    return dict(passed=all(g["passed"] for g in report), target="eleven" if eleven else "milestone-6",
                plan_sha256=digest, plan=plan,
                errors=errors, groups=report)


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("--template", choices=EXTRA)
    parser.add_argument("--eleven", action="store_true", help="score the stricter 11/10 performance target")
    parser.add_argument("files", nargs="*", type=Path, metavar="FILE")
    args = parser.parse_args()
    if args.template and not args.files and not args.eleven:
        print(json.dumps(template(args.template), indent=2))
    elif not args.template and len(args.files) == 2:
        try:
            with args.files[1].open(encoding="utf-8") as lines:
                report = score(args.files[0].read_bytes(), lines, eleven=args.eleven)
            print(json.dumps(report, indent=2, allow_nan=False))
            raise SystemExit(0 if report["passed"] else 1)
        except (ValueError, KeyError, TypeError, AttributeError, OSError, OverflowError) as exc:
            parser.error(str(exc))
    else:
        parser.error("Use --template PLATFORM or PLAN.json RUNS.jsonl")
