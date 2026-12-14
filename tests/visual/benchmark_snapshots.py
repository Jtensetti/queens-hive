"""Optional macOS captures of public pages, using the bundled host and AppKit.
Run with the app's python/bin/python3.15 -EBs after building .build/snapshot.
A landing page or a runner's first frame gives no benchmark score.
"""
from contextlib import closing
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time

BUILD = Path(__file__).resolve().parents[2] / ".build"
BUNDLE = BUILD / "QueensHive.app/Contents/Resources"
OUT = BUILD / "screens"
SITES = {
    "speedometer": "https://browserbench.org/Speedometer3.1/",
    "jetstream": "https://browserbench.org/JetStream3.0/",
    "motionmark": "https://browserbench.org/MotionMark1.3.2/",
    "hacker-news": "https://news.ycombinator.com/",
    "wikipedia": "https://www.wikipedia.org/",
}


def snapshot(row, session, page):
    row.update(javascript=page["javascript"], script_errors=page["scriptErrors"],
               listener_errors=session.listener_errors)
    if row["name"].startswith("speedometer"):
        section = next((a.get("data-visible-section") for _, tag, a, _ in session.tree.dom if tag == "html"), None)
        row["section"] = section if section in ("home", "running", "summary", "details") else None
        row["iframes"] = sum(tag == "iframe" for _, tag, _, _ in session.tree.dom)
    if not any(r["kind"] == "image" and r["image"] or r["kind"] == "text" and r["data"].strip()
               for r in page["runs"]):
        row["failure"] = "empty"
        return
    # Snapshot.swift reads .build/visual relative to its working directory.
    # Keep all raw page state outside the uploaded folder.
    with TemporaryDirectory(dir=BUILD) as tmp:
        work = Path(tmp) / ".build/visual"
        work.mkdir(parents=True)
        (work / "page.json").write_text(json.dumps(page), encoding="utf-8")
        subprocess.run([BUILD / "snapshot", "1280", "page"], cwd=tmp, timeout=15,
                       capture_output=True, check=True)
        (work / "page.png").replace(OUT / (row["name"] + ".png"))
        row["captured"] = True


def capture(Session, name, url, rows):
    row = dict(name=name, url=url, http=None, captured=False)
    rows.append(row)
    try:
        with closing(Session(url, "compatible", BUNDLE / "hive-page", width=1280, height=800)) as session:
            row["http"] = session.http_status
            if session.http_status != 200:
                row["failure"] = "http"
                return
            page = session.render()
            snapshot(row, session, page)
            if name != "speedometer":
                return
            row = dict(name="speedometer-after", url=url, http=session.http_status, captured=False)
            rows.append(row)
            buttons = {i for i, tag, a, _ in session.tree.dom if tag == "button"
                       and "start-tests-button" in a.get("class", "").split()}
            target = next((r["node"] for r in page["runs"] if r["kind"] == "text"
                           and r["data"].strip() == "Start Test" and r["node"] in buttons
                           and r["node"] in session.links), None)
            if session.address != url or target is None:
                row["failure"] = "no verified start target"
                return
            page = session.click(target)
            time.sleep(0.3)
            if session.realm:
                session.update()
                page = session.render()
            row["http"] = session.http_status
            snapshot(row, session, page)
            if row.get("section") != "running" or not row.get("iframes"):
                row.setdefault("failure", "runner did not start")
    except Exception as exc:
        row["failure"] = type(exc).__name__


def main():
    sys.path.insert(0, str(BUNDLE / "host"))
    from browser import Session

    OUT.mkdir(exist_ok=True)
    rows = []
    for name, url in SITES.items():
        capture(Session, name, url, rows)
        report = dict(viewport=[1280, 800], cases=rows, failures=sum("failure" in row for row in rows))
        (OUT / "status.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
