"""Offline Speedometer 3.1 startup check. No workloads or benchmark score.

    python3.15 tests/benchmark_startup.py .cache/speedometer
    python3.15 tests/benchmark_startup.py .cache/speedometer --tree ../baseline
    python3 tests/benchmark_startup.py .cache/speedometer --browser firefox

Use a trusted local capture of https://browserbench.org/Speedometer3.1/ as
index.html and its resources/ files (see FILES) in the same flat directory.
Save each decoded HTTP body with its curl -D headers beside it, e.g. main.mjs.h.
Keep the capture private. Each engine must report the same capture_sha256.
Playwright references run separately. Exit 1 means startup failed, 2 an
incomplete capture. An iframe only establishes that the runner started.
"""
import argparse
from contextlib import closing
import gzip
from hashlib import sha256
from http.client import HTTPSConnection
import json
from pathlib import Path
import sys
import time
from unittest.mock import patch
from urllib.parse import urlsplit

ROOT = Path(__file__).resolve().parents[1]
SITE = "https://browserbench.org/Speedometer3.1/"
FILES = ("index.html", "main.css", "main.mjs", "benchmark-runner.mjs", "developer-mode.mjs",
         "metric-ui.mjs", "metric.mjs", "params.mjs", "statistics.mjs", "tests.mjs",
         "translations.mjs", "logo.png", "logo@2x.png", "favicon.png")
HEADERS = {"content-type", "content-security-policy", "x-content-type-options", "x-frame-options",
           "cross-origin-opener-policy", "cross-origin-embedder-policy", "cross-origin-resource-policy",
           "referrer-policy", "permissions-policy"}
WAIT_MS = 300


def capture(directory):
    assets = {}
    digest = sha256()
    for name in FILES:
        path = urlsplit(SITE).path + ("" if name == "index.html" else "resources/" + name)
        body = (directory / name).read_bytes()
        lines = (directory / (name + ".h")).read_text(encoding="latin-1").strip().split("\n\n")[-1].splitlines()
        if not lines or not lines[0].startswith("HTTP/") or lines[0].split()[1:2] != ["200"] or not body:
            raise ValueError(f"Missing direct 200 response for {name}")
        headers = {}
        for line in lines[1:]:
            key, sep, value = line.partition(":")
            if not sep or key.strip() != key:
                raise ValueError(f"Malformed header for {name}")
            key = key.lower()
            if key in HEADERS:
                if key in headers:
                    raise ValueError(f"Repeated {key} in {name}")
                headers[key] = value.strip()
        if not headers.get("content-type"):
            raise ValueError(f"Missing content-type in {name}")
        assets[path] = (headers, body)
        digest.update(json.dumps([path, headers, sha256(body).hexdigest()], sort_keys=True).encode())
    return assets, digest.hexdigest()


def state(session, page):
    dom = session.tree.dom
    return dict(section=next(a.get("data-visible-section") for _, tag, a, _ in dom if tag == "html"),
                frames=sum(tag == "iframe" for _, tag, _, _ in dom), javascript=page["javascript"],
                script_errors=page["scriptErrors"], listener_errors=session.listener_errors,
                failed_sources=session.realm.failed_sources if session.realm else [])


def crownboard(assets, tree):
    sys.path.insert(0, str(tree / "host"))
    from browser import Session
    from bench_saved_search import Handler, replay_server

    class Replay(Handler):
        def end_headers(self):
            if self.path in assets:
                for key, value in assets[self.path][0].items():
                    if key != "content-type":
                        self.send_header(key, value)
            super().end_headers()

    def connect(host, *, port=None, **options):
        if host != urlsplit(SITE).hostname or port not in (None, 443):
            raise ValueError("Outside replay origin")
        return HTTPSConnection("localhost", port=server.server_port, **options)

    build = tree / ".build"
    hashes = {name: sha256((build / name).read_bytes()).hexdigest() for name in ("hive-page", "crownboard-js")}
    with replay_server([]) as (server, cert), patch("transport.HTTPSConnection", connect):
        server.RequestHandlerClass = Replay
        server.assets = {p: (h["content-type"], gzip.compress(data, mtime=0)) for p, (h, data) in assets.items()}
        with closing(Session(SITE, "compatible", build / "hive-page", cafile=cert)) as session:
            page = session.render()
            before = state(session, page)
            button, = (i for i, tag, attrs, _ in session.tree.dom
                       if tag == "button" and "start-tests-button" in attrs.get("class", "").split())
            visible = any(r["kind"] == "text" and r["node"] == button and r["data"].strip() == "Start Test"
                          for r in page["runs"])
            clicked = visible and button in session.links
            paths = [p for _, p in server.visits]
            if clicked:
                page = session.click(button)
                time.sleep(WAIT_MS / 1000)
                if session.realm:
                    session.update()
                    page = session.render()
            return dict(binaries=hashes, before=before, visible=visible, clicked=clicked,
                        after=state(session, page), script_200=sum(s.get("status") == 200 for s in session.script_loads),
                        requests_before=len(paths), blocked_before=sum(p not in assets for p in paths),
                        blocked_after=sum(p not in assets for _, p in server.visits[len(paths):]))


def reference(assets, name, executable):
    from playwright.sync_api import sync_playwright

    requests = []
    urls = {urlsplit(SITE)._replace(path=path).geturl(): pair for path, pair in assets.items()}

    def route_request(route):
        url = route.request.url
        accepted = route.request.method == "GET" and url in urls
        requests.append(accepted)
        if accepted:
            headers, body = urls[url]
            route.fulfill(status=200, headers=headers, body=body)
        else:
            route.abort()

    probe = """() => ({section:document.documentElement.getAttribute("data-visible-section"),
                       frames:document.querySelectorAll("iframe").length})"""
    with sync_playwright() as pw:
        # Firefox rejects even fulfilled navigations in offline mode. Block
        # fallthrough at a closed loopback port as well as in the route.
        browser = getattr(pw, name).launch(executable_path=executable, proxy={"server": "http://127.0.0.1:1"})
        try:
            context = browser.new_context(viewport={"width": 1280, "height": 800},
                                          service_workers="block")
            context.route("**/*", route_request)
            page = context.new_page()
            page.goto(SITE)
            before = page.evaluate(probe)
            button = page.locator("button.start-tests-button")
            visible = button.is_visible() and button.inner_text().strip() == "Start Test"
            count = len(requests)
            clicked = visible and button.is_enabled()
            if clicked:
                button.click(timeout=3000)
                page.wait_for_timeout(WAIT_MS)
            return dict(version=browser.version, before=before, visible=visible, clicked=clicked,
                        after=page.evaluate(probe), requests_before=count,
                        blocked_before=requests[:count].count(False), blocked_after=requests[count:].count(False))
        finally:
            browser.close()


def main():
    parser = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    parser.add_argument("capture", type=Path)
    parser.add_argument("--tree", type=Path, help="Crownboard tree with host/ and both .build binaries")
    parser.add_argument("--browser", choices=("crownboard", "chromium", "firefox", "webkit"), default="crownboard")
    parser.add_argument("--executable", help="Playwright reference executable")
    args = parser.parse_args()
    if (args.browser == "crownboard" and args.executable) or (args.browser != "crownboard" and args.tree):
        parser.error("--tree is for Crownboard and --executable for references")
    try:
        assets, digest = capture(args.capture)
    except (OSError, ValueError) as exc:
        parser.error(str(exc))
    result = (crownboard(assets, (args.tree or ROOT).resolve()) if args.browser == "crownboard"
              else reference(assets, args.browser, args.executable))
    started = result["clicked"] and result["after"]["section"] == "running" and result["after"]["frames"] > 0
    print(json.dumps(dict(browser=args.browser, url=SITE, capture_sha256=digest,
                          home_sha256=sha256(assets[urlsplit(SITE).path][1]).hexdigest(),
                          wait_ms=WAIT_MS, startup_only=True, started=started, **result), indent=2))
    return 2 if result["blocked_before"] else int(not started)


if __name__ == "__main__":
    raise SystemExit(main())
