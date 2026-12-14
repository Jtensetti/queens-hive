"""Diagnostic for every dom/nodes/ParentNode-querySelector*.html at the URL suite revision.

Run python3 tests/wpt_selectors.py after scripts/build-engine. For an isolated
reference run use --browser chromium, firefox or webkit with Playwright.
These synchronous cases exercise the parsed tree, not parser-blocking timing.
The frame-based test and its fixture are explicitly outside this runner.
"""
import argparse
from contextlib import closing
import hashlib
import json
from pathlib import Path
import subprocess
import sys

from wpt_params import CALLBACK, LOCK, OUT, ROOT, source

sys.path.insert(0, str(ROOT / "host"))
from document import Document

SUITE = json.loads(Path(__file__).with_suffix(".lock.json").read_text())
BASE = "https://wpt.invalid/"
FOLDER = "dom/nodes/"
EXCLUSIONS = {
    "ParentNode-querySelector-All.html": "requires helpers and a child frame",
    "ParentNode-querySelector-All-content.html": "frame fixture without tests",
}


def markup(name):
    path = OUT / FOLDER / name
    if path.exists():
        data = path.read_bytes()
    else:
        url = f"https://raw.githubusercontent.com/web-platform-tests/wpt/{LOCK['revision']}/{FOLDER}{name}"
        data = subprocess.check_output(["curl", "--fail", "--silent", "--show-error",
                                        "--max-time", "20", "--retry", "2", url])
    if hashlib.sha256(data).hexdigest() != SUITE["sources"][name]:
        raise ValueError(f"WPT hash mismatch: {name}")
    if not path.exists():
        path.write_bytes(data)
    return data.decode("utf-8")


def crownboard(name, html, harness):
    url = BASE + FOLDER + name
    doc = Document(url)
    doc.feed(html)
    doc.close()
    scripts = []
    for _, tag, attrs, kids in doc.dom:
        if tag != "script":
            continue
        if "src" in attrs:
            if attrs["src"] not in ("/resources/testharness.js", "/resources/testharnessreport.js"):
                raise ValueError("Unexpected external script")
        else:
            scripts.append("".join(k for k in kids if isinstance(k, str)))
    if len(scripts) != 1:
        raise ValueError("Expected one inline test script")
    body = scripts[0]
    # Use upstream shell mode as in wpt_params. Complete only after the actual
    # DOM has been installed. Single-test files supply their own setup/done.
    setup = "" if "setup({ single_test" in body else "setup({explicit_done:true,output:false});"
    location = dict(href=url, pathname="/" + FOLDER + name)
    messages = [
        ("s", harness + "\n" + setup + CALLBACK),
        ("d", dict(op="init", base=url, location=location, tree=doc.dom[0][3])),
        ("s", body),
        ("d", dict(op="ready")),
        ("s", "if (!globalThis.__wpt) done(); "
              "document.documentElement.setAttribute('data-wpt-results', JSON.stringify(__wpt))"),
        ("d", dict(op="snapshot")),
    ]
    wire = "".join(kind + json.dumps(payload) + "\n" for kind, payload in messages)
    job = subprocess.run([ROOT / ".build/crownboard-js"], input=wire, text=True,
                         capture_output=True, timeout=10)
    if job.returncode:
        return {"exit": job.returncode}
    frames = [json.loads(row) for row in job.stdout.splitlines()]
    for index, frame in enumerate(frames):
        if isinstance(frame, dict) and "error" in frame:
            return {"error": str(frame["error"])[:200], "frame": index}
    if len(frames) != len(messages):
        raise ValueError("Incomplete realm response")
    return json.loads(frames[-1]["tree"][0][2]["data-wpt-results"])


def reference(browser, name, html, harness):
    url = BASE + FOLDER + name

    def serve(route):
        target = route.request.url
        if target == url:
            route.fulfill(content_type="text/html; charset=utf-8", body=html)
        elif target == BASE + "resources/testharness.js":
            route.fulfill(content_type="application/javascript", body=harness)
        elif target == BASE + "resources/testharnessreport.js":
            route.fulfill(content_type="application/javascript", body=CALLBACK)
        else:
            route.abort()

    with closing(browser.new_page(service_workers="block")) as page:
        page.set_default_timeout(6000)
        page.route("**/*", serve)
        page.goto(url)
        page.wait_for_function("() => !!window.__wpt")
        return page.evaluate("window.__wpt")


def compare(args, files, harness, browser=None):
    rows = {}
    for name, html in files.items():
        if name in EXCLUSIONS:
            rows[name] = {"excluded": EXCLUSIONS[name]}
            continue
        try:
            rows[name] = (reference(browser, name, html, harness) if browser
                          else crownboard(name, html, harness))
        except Exception as exc:
            rows[name] = {"error": str(exc)[:180]}
    attempted = [r for r in rows.values() if "excluded" not in r]
    cases = [case for result in attempted for case in result.get("cases", [])]
    passed = sum(case["status"] == 0 for case in cases)
    incomplete = [name for name, r in rows.items() if "excluded" not in r
                  and (r.get("status") != 0 or not r.get("cases"))]
    report = dict(revision=LOCK["revision"], runner=args.browser, excluded=EXCLUSIONS,
                  passed=passed, failed=len(cases)-passed, registered=len(cases),
                  incomplete=incomplete, files=rows)
    if browser:
        report["version"] = browser.version
    else:
        report["sha256"] = hashlib.sha256((ROOT / ".build/crownboard-js").read_bytes()).hexdigest()
    dest = OUT / f"selectors-{args.browser}.json"
    dest.write_text(json.dumps(report, indent=2) + "\n")
    print(f"{args.browser}: {passed}/{len(cases)} registered cases passed, "
          f"{len(incomplete)} incomplete files, {len(EXCLUSIONS)} excluded. {dest}")
    return 1 if incomplete or passed != len(cases) or not cases else 0


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("crownboard", "chromium", "firefox", "webkit"),
                        default="crownboard")
    parser.add_argument("--executable", type=Path, help="Local Playwright reference executable")
    args = parser.parse_args()
    if args.executable and args.browser == "crownboard":
        parser.error("--executable only applies to reference browsers")
    if SUITE["revision"] != LOCK["revision"]:
        raise ValueError("DOM tests and harness must come from the same WPT revision")
    (OUT / FOLDER).mkdir(parents=True, exist_ok=True)
    harness = source("resources/testharness.js")
    files = {name: markup(name) for name in SUITE["sources"]}
    if args.browser == "crownboard":
        return compare(args, files, harness)
    from playwright.sync_api import sync_playwright
    with sync_playwright() as pw:
        engine = getattr(pw, args.browser)
        with closing(engine.launch(executable_path=args.executable.resolve() if args.executable else None)) as browser:
            return compare(args, files, harness, browser)


if __name__ == "__main__":
    raise SystemExit(main())
