"""Run twelve offline Web API smoke checks. They yield no benchmark score.

    python3.15 tests/benchmark_api_compare.py --browser crownboard
    python3 tests/benchmark_api_compare.py --browser chromium

Run each reference separately with Playwright. A missing API exits 1, an
incomplete response is an error. Presence alone says nothing about workload
correctness, playback or speed.
"""
import argparse
from contextlib import closing
from hashlib import sha256
import json
import os
from pathlib import Path
import sys


ROOT = Path(__file__).resolve().parents[1]
HTML = "<!doctype html><html><head><title>Results</title></head><body></body></html>"
SITE = "https://library.test/"
PROBE = r'''JSON.stringify((()=>{
const frame=document.createElement("iframe"), video=document.createElement("video"),canvas=document.createElement("canvas");
document.body.appendChild(frame);
const r={};
function check(key, fn){try {r[key]=!!fn()}catch(e){r[key]=false}}
check("frame.document",()=>frame.contentDocument?.body && frame.contentWindow?.document===frame.contentDocument);
check("canvas.fillRect",()=>{const c=canvas.getContext("2d");c.fillStyle="#ff0000";c.fillRect(0,0,1,1);return c.getImageData(0,0,1,1).data[0]===255});
check("webassembly.empty",()=>new WebAssembly.Instance(new WebAssembly.Module(new Uint8Array([0,97,115,109,1,0,0,0]))));
check("MediaSource",()=>typeof MediaSource==="function"&&typeof MediaSource.isTypeSupported==="function");
check("HTMLVideoElement",()=>typeof video.play==="function"&&typeof video.canPlayType==="function"&&typeof video.pause==="function");
check("Worker",()=>typeof Worker==="function");
check("requestAnimationFrame",()=>typeof requestAnimationFrame==="function");
check("performance.now",()=>Number.isFinite(performance.now()));
check("DOMParser",()=>new DOMParser().parseFromString("<p>hi</p>","text/html").querySelector("p").textContent==="hi");
check("CSS.escape",()=>CSS.escape("a:b")==="a\\:b");
check("querySelector",()=>document.querySelector("body > iframe")===frame);
check("fetch",()=>typeof fetch==="function");
frame.remove(); return r;})())
'''
FEATURES = (
    "frame.document", "canvas.fillRect", "webassembly.empty", "MediaSource",
    "HTMLVideoElement", "Worker", "requestAnimationFrame", "performance.now",
    "DOMParser", "CSS.escape", "querySelector", "fetch",
)


def decode(raw):
    results = json.loads(raw)
    if (not isinstance(results, dict) or tuple(results) != FEATURES or
            any(type(value) is not bool for value in results.values())):
        raise ValueError("Incomplete or malformed API probe output")
    return results


def crownboard(engine, restricted):
    sys.path.insert(0, str(ROOT / "host"))
    from document import Document
    from script import Realm

    tree = Document(SITE)
    tree.feed(HTML)
    tree.close()
    with closing(Realm(engine, SITE, tree, [("s", "document.title=" + PROBE)],
                       restricted=restricted)) as realm:
        if realm.errors:
            raise ValueError("Crownboard could not execute the probe")
        snapshot = realm.command({"op": "snapshot"})
        return decode("".join(Document.from_snapshot(SITE, snapshot).titles))


def reference(name, executable):
    from playwright.sync_api import sync_playwright

    with sync_playwright() as pw:
        browser = getattr(pw, name).launch(executable_path=executable)
        try:
            page = browser.new_page(offline=True, service_workers="block")
            page.route("**/*", lambda route: route.abort())
            page.set_content(HTML)
            return browser.version, decode(page.evaluate(PROBE))
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--browser", choices=("crownboard", "chromium", "firefox", "webkit"),
                        default="crownboard")
    parser.add_argument("--executable", help="Reference executable or Crownboard build's crownboard-js")
    args = parser.parse_args()
    report = dict(browser=args.browser, diagnostic="Offline API checks only. No benchmark score.",
                  probe_sha256=sha256(PROBE.encode()).hexdigest())
    if args.browser == "crownboard":
        default = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
        engine = Path(args.executable or default).absolute()
        if engine.name not in ("hive-page", "crownboard-js"):
            parser.error("Expected hive-page or crownboard-js")
        report["sha256"] = sha256(engine.with_name("crownboard-js").read_bytes()).hexdigest()
        report["results"] = {"normal": crownboard(engine, False),
                             "restricted": crownboard(engine, True)}
    else:
        report["version"], results = reference(args.browser, args.executable)
        report["results"] = {"normal": results}
    print(json.dumps(report, indent=2))
    return int(any(not all(row.values()) for row in report["results"].values()))


if __name__ == "__main__":
    raise SystemExit(main())
