"""Optional macOS captures of public pages, using the bundled host and AppKit.
Run with the app's python/bin/python3.15 -EBs after building .build/snapshot.
A landing page or a runner's first frame gives no benchmark score.
"""
from collections import Counter
from contextlib import closing
from hashlib import sha256
import json
from pathlib import Path
import subprocess
import sys
from tempfile import TemporaryDirectory
import time
from unittest.mock import patch

BUILD = Path(__file__).resolve().parents[2] / ".build"
BUNDLE = BUILD / "QueensHive.app/Contents/Resources"
OUT = BUILD / "screens"
MDN_MEDIA = "https://mdn.github.io/learning-area/html/multimedia-and-embedding/video-and-audio-content/"
POSTER_HASH = "5ee74f86b93f62e34640360ad93fc84bc4d8105ba6d3e48b8232e4a7c4e634c9"
SITES = {
    "speedometer": "https://browserbench.org/Speedometer3.1/",
    "jetstream": "https://browserbench.org/JetStream3.0/",
    "motionmark": "https://browserbench.org/MotionMark1.3.2/",
    "hacker-news": "https://news.ycombinator.com/",
    "wikipedia": "https://www.wikipedia.org/",
    "mdn-video": MDN_MEDIA + "extra-video-features.html",
    "youtube": "https://www.youtube.com/",
    "vimeo": "https://vimeo.com/",
    "hacker-news-stories": "https://news.ycombinator.com/news",
    "municipal-results": "https://www.trelleborg.se/?s=bibliotek",
}


def snapshot(row, session, page, width=1280):
    row.update(javascript=page["javascript"], script_errors=page["scriptErrors"],
               listener_errors=session.listener_errors)
    if row["name"] in ("mdn-video", "video-thumbnails", "youtube", "vimeo"):
        videos = {i: attrs for i, (_, tag, attrs, _) in enumerate(session.tree.dom) if tag == "video"}
        images = [r for r in page["runs"] if r["kind"] == "image" and r["image"] in page["images"]]
        row.update(video_elements=len(videos), poster_attributes=sum("poster" in a for a in videos.values()),
                   video_controls=sum(bool(r.get("videoURL")) for r in page["runs"]),
                   loaded_image_runs=len(images), linked_images=sum(bool(r.get("href")) for r in images),
                   # Player posters use DOM refs, fallback images still use layout indices.
                   video_image_runs=sum(r.get("visual") == "poster" or r["node"] in videos for r in images))
    if row["name"].startswith("speedometer"):
        section = next((a.get("data-visible-section") for _, tag, a, _ in session.tree.dom if tag == "html"), None)
        row["section"] = section if section in ("home", "running", "summary", "details") else None
        row["iframes"] = sum(tag == "iframe" for _, tag, _, _ in session.tree.dom)
    if not any(r["kind"] == "image" and r["image"] or r["kind"] == "text" and r["data"].strip()
               for r in page["runs"]):
        # Retain the actual canvas, even when a public site produced no
        # visible runs. It is still a failure and never a benchmark pass.
        row["failure"] = "empty"
    if row["name"] in ("youtube", "pornhub"):
        # A landing page is never an approved playing clip. AppSmoke owns player evidence.
        row["capture_policy"] = "technical-only"
        return
    # Snapshot.swift reads .build/visual relative to its working directory.
    # Keep all raw page state outside the uploaded folder.
    with TemporaryDirectory(dir=BUILD) as tmp:
        work = Path(tmp) / ".build/visual"
        work.mkdir(parents=True)
        (work / "page.json").write_text(json.dumps(page), encoding="utf-8")
        subprocess.run([BUILD / "snapshot", str(width), "page"], cwd=tmp, timeout=15,
                       capture_output=True, check=True)
        (work / "page.png").replace(OUT / (row["name"] + ".png"))
        row["captured"] = True


def media_frame(session, row):
    # Match media_entry's progressive load. Count only the returned frame.
    requests = []
    page = session.render(preview=lambda _: None, image_observations=requests)
    if page.get("provisional"):
        raise ValueError("Missing final media frame")
    failures = Counter("timeout" if r["error"] == "TimeoutError" else r["network_phase"]
                       for r in requests if "error" in r)
    denied = Counter(str(r["status"]) for r in requests
                     if r.get("network_phase") == "status" and "status" in r)
    limit = session.script_source_limit
    row.update(frame="final", playback_verified=False, site_search=session.search_stage,
               site_action=bool(page.get("siteSearchTemplate")), redirected=session.document_url != row["url"],
               script_size_limit=page["scriptSizeLimit"], script_requests=len(session.script_loads),
               script_ok=sum(r.get("status") == 200 for r in session.script_loads),
               script_misses=[{k: r[k] for k in ("id", "status", "network_phase") if k in r}
                              for r in session.script_loads if r.get("status") != 200],
               script_commands=session.realm.source_count if session.realm else 0,
               failed_commands=session.realm.failed_sources if session.realm else [],
               first_script_limit={k: limit[k] for k in ("candidate", "kind", "external", "phase",
                                   "used_bytes", "needed_bytes", "max_bytes")} if limit else None,
               search_inputs=sum(c["kind"] == "search" for c in page["controls"].values()),
               image_nodes=sum(t == "img" for _, t, _, _ in session.tree.dom),
               image_runs=sum(r["kind"] == "image" for r in page["runs"]),
               image_fetch=dict(progressive=True, requests=len(requests),
                                http_200=sum(r.get("status") == 200 for r in requests),
                                failures=dict(failures), denied_statuses=dict(denied)))
    return page


def capture(Session, name, url, rows):
    row = dict(name=name, url=url, http=None, captured=False)
    rows.append(row)
    try:
        with closing(Session(url, "compatible", BUNDLE / "hive-page", width=1280, height=800)) as session:
            row["http"] = session.http_status
            if session.http_status != 200:
                row["failure"] = "http"
                return
            page = media_frame(session, row) if name == "youtube" else session.render()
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


def capture_thumbnails(Session, rows):
    """Fetch only the pinned public still, then render the fixture offline without clicking."""
    from transport import Reply, fetch, origin

    url = "https://media.test/preview/"
    row = dict(name="video-thumbnails", kind="offline-fixture", captured=False,
               image_source=MDN_MEDIA + "poster.png")
    rows.append(row)
    try:
        still = fetch(row["image_source"], "compatible", within=origin(MDN_MEDIA),
                      media_types=("image/png",), max_bytes=65536, allow_redirects=False,
                      deadline=time.monotonic() + 8)
        row["image_sha256"] = sha256(still.body).hexdigest()
        if still.status != 200 or row["image_sha256"] != POSTER_HASH:
            row["failure"] = "unexpected poster"
            return
        markup = """<!doctype html><html lang="sv"><head><title>Miniatyrbilder</title>
            <style>main {display: grid; grid-template-columns: repeat(3, 1fr); gap: 16px}</style>
            </head><body><h1>Videominiatyrer · lokalt test</h1>
            <p>Samma MP4 i tre exempel. Bilden kommer från MDN.</p>
            <main>
            <section><h2>Bildlänk till MP4</h2>
            <a href="rabbit320.mp4"><img src="thumb.png" alt="MDN:s förhandsbild"></a></section>
            <section><h2>Video med förhandsbild</h2>
            <video controls poster="poster.png" src="rabbit320.mp4"></video></section>
            <section><h2>Video utan förhandsbild</h2>
            <video controls src="rabbit320.mp4"></video></section>
            </main></body></html>"""
        replies = {url: Reply(markup, url, "text/html", "", "", "")}
        for name in ("thumb.png", "poster.png"):
            replies[url + name] = Reply(still.body, url + name, "image/png", "", "", "")

        def replay(address, *args, **kwargs):
            return replies[address]

        with patch("browser.fetch", replay), patch("assets.fetch", replay), patch("media.fetch") as film:
            with closing(Session(url, "compatible", BUNDLE / "hive-page", width=1280, height=800)) as session:
                page = session.render()
                film.assert_not_called()
                snapshot(row, session, page)

        # Test a width candidate with a tiny fallback and a poster on the
        # same canvas. This is a controlled fixture, not a live site score.
        from base64 import b64decode
        tiny = b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mNk+A8AAQUBAScY42YAAAAASUVORK5CYII=")
        replies[url+"tiny.png"] = Reply(tiny,url+"tiny.png","image/png","","","")
        for width in (390,1024,1440):
            row = dict(name=f"responsive-{width}",kind="offline-fixture",width=width,captured=False)
            rows.append(row)
            fixture = """<h2>Bildlänk</h2><a href="rabbit320.mp4"><img width="160"
                src="tiny.png" srcset="thumb.png 400w" sizes="160px" alt="Film"></a>
                <h2>Video</h2><video controls width="160" poster="poster.png" src="rabbit320.mp4"></video>"""
            replies[url] = Reply(fixture,url,"text/html","","","")
            with patch("browser.fetch",replay), patch("assets.fetch",replay), patch("media.fetch") as film, closing(
                    Session(url,"compatible",BUNDLE/"hive-page",width=width,height=800)) as session:
                page = session.render()
                film.assert_not_called()
                row["pictures"] = [[r["image"],r.get("mediaWidth")] for r in page["runs"] if r["kind"]=="image"]
                if row["pictures"] != [["thumb.png","160px"],["poster.png","160px"]]:
                    row["failure"] = "unexpected responsive media"
                snapshot(row,session,page,width)

        for width in (390,1024,1440):
            reference = (OUT / f"responsive-{width}.png").read_bytes()
            row = dict(name=f"scripted-{width}",kind="offline-fixture",width=width,captured=False)
            rows.append(row)
            scripted = fixture.replace('srcset="thumb.png 400w"', 'data-srcset="thumb.png 400w"') + """
                <script>
                const pic=document.images[0];
                pic.srcset=pic.dataset.srcset;
                pic.addEventListener("click",()=>{document.title="Clicked";});
                </script>"""
            replies[url] = Reply(scripted,url,"text/html","","","")
            with patch("browser.fetch",replay), patch("assets.fetch",replay), patch("media.fetch") as film, closing(
                    Session(url,"compatible",BUNDLE/"hive-page",width=width,height=800)) as session:
                page = session.render()
                snapshot(row,session,page,width)
                row["same_png"] = reference == (OUT / (row["name"] + ".png")).read_bytes()
                card = next((r for r in page["runs"] if r["kind"]=="image" and r["image"]=="thumb.png"),None)
                opened = session.click(card["target"]) if card and card["target"]>=0 else {}
                row["click"] = opened.get("title")=="Clicked" and opened.get("follow")==url+"rabbit320.mp4"
                if not row["same_png"] or not row["click"] or page["scriptErrors"] or "thumb.png" not in page["images"]:
                    row["failure"] = "scripted thumbnail mismatch"
                film.assert_not_called()
    except Exception as exc:
        row["failure"] = type(exc).__name__
        return
    capture_pictures(Session,rows,url,still.body)


def capture_pictures(Session, rows, url, png):
    """Compare art direction with a direct img and the view restored by Back."""
    from transport import Reply

    picture = """<picture>
        <source type="image/unknown" srcset="unknown.xyz">
        <source media="(max-width: 600px)" srcset="portrait.png" width="120">
        <source media="(min-width: 900px)" type="image/png" width="300"
                sizes="50vw" srcset="medium.png 640w, large.png 960w">
        <img src="fallback.png" width="160" alt="Play"></picture>"""
    markup = """<a href="watch">%s</a>
        <video hidden controls src="movie.mp4" poster="poster.png"></video>
        <script>
        const card=document.querySelector("a"), film=document.querySelector("video");
        card.addEventListener("click", e=>{
            e.preventDefault(); history.pushState({watch:1},"",card.href);
            card.setAttribute("hidden",""); film.removeAttribute("hidden");
        });
        window.addEventListener("popstate",()=>{
            film.setAttribute("hidden",""); card.removeAttribute("hidden");
        });
        </script>"""

    for width,name,size in ((390,"portrait.png",120),(760,"fallback.png",160),
                            (1024,"medium.png",300),(1440,"large.png",300)):
        row = dict(name=f"picture-{width}",kind="offline-fixture",width=width,captured=False)
        rows.append(row)
        def capture_stage(stage,session,page):
            output = dict(name=f"picture-{width}{stage}")
            snapshot(output,session,page,width)
            if output.get("failure") or page["scriptErrors"] or session.listener_errors:
                raise ValueError("Invalid picture frame")
            return (OUT / (output["name"]+".png")).read_bytes()
        def render(content):
            fetch.return_value = Reply(markup % content,url,"text/html","","","")
            return Session(url,"compatible",BUNDLE/"hive-page",width=width,height=800)
        def image(address,*args,**kwargs):
            return Reply(png,address,"image/png","","","")
        try:
            with patch("browser.fetch") as fetch, patch("assets.fetch",side_effect=image) as load, patch("media.fetch") as film:
                with closing(render(f'<img src="{name}" width="{size}" alt="Play">')) as direct:
                    reference = capture_stage("-direct",direct,direct.render())
                load.reset_mock()
                with closing(render(picture)) as session:
                    page = session.render()
                    row["same_png"] = reference == capture_stage("",session,page)
                    row["captured"] = True
                    card, = [r for r in page["runs"] if r["kind"]=="image"]
                    row["image"] = card["image"]
                    row["width_px"] = card.get("mediaWidth")
                    row["selected"] = (row["image"]==name and row["width_px"]==f"{size}px"
                                       and name in page["images"] and card["href"]==url+"watch")
                    watch = session.click(card["target"])
                    capture_stage("-watch",session,watch)
                    row["click"] = (watch["address"]==url+"watch" and "poster.png" in watch["images"] and
                                    [r["videoURL"] for r in watch["runs"] if r.get("videoURL")]==[url+"movie.mp4"])
                    back = session.traverse(-1)
                    returned = capture_stage("-back",session,back)
                    row["back"] = back["address"]==url and back["runs"]==page["runs"] and returned==reference
                    row["requests_match"] = (fetch.call_count==2 and
                        [c.args[0] for c in load.call_args_list]==[url+name,url+"poster.png"])
                    film.assert_not_called()
                    if not all(row[k] for k in ("same_png","selected","click","back","requests_match")):
                        row["failure"] = "picture mismatch"
                # The same pixels and target must survive 20 later images
                # even when the first link has no src and only a density set.
                tail = "".join(f'<img width="16" src="{n}.png" alt="">' for n in range(20))
                direct_card = f'<img src="{name}" width="{size}" alt="Play">'
                responsive = f'<img srcset="{name} 1x, retina.png 2x" width="{size}" alt="Play">'
                for suffix,card_html in (("-queue-direct",direct_card),("-queue",responsive)):
                    load.reset_mock()
                    fetch.return_value = Reply(markup % card_html + tail,url,"text/html","","","")
                    with closing(Session(url,"compatible",BUNDLE/"hive-page",width=width,height=800)) as queued:
                        page = queued.render(preview=lambda _:None)
                        target = next(r for r in page["runs"] if r["kind"]=="image")
                        frame = capture_stage(suffix,queued,page)
                        if (load.call_count!=20 or target["image"]!=name or target["href"]!=url+"watch"
                                or "19.png" in page["images"] or "retina.png" in page["images"]):
                            raise ValueError("Thumbnail not admitted in paint order")
                        if suffix=="-queue-direct":
                            control = frame
                        else:
                            row["queue_same_png"] = frame == control
                            watch = queued.click(target["target"])
                            row["queue_click"] = watch["address"]==url+"watch" and any(
                                r.get("videoURL")==url+"movie.mp4" for r in watch["runs"])
                            if not row["queue_same_png"] or not row["queue_click"]:
                                row["failure"] = "thumbnail queue mismatch"
                film.assert_not_called()
        except Exception as exc:
            row["failure"] = type(exc).__name__


def capture_cards(Session, rows):
    """Compare blockification and CSS gaps against the same explicit px reference."""
    from transport import Reply

    url = "https://cards.test/"
    for width, layout in [(390, "display:flex;flex-direction:column"),
                          (1280, "display:grid;grid-template-columns:repeat(3,1fr)")]:
        row = dict(name=f"local-cards-{width}",kind="offline-fixture",width=width,captured=False)
        rows.append(row)
        try:
            variants = [("block","gap:24px"), ("direct","gap:24px"), ("rem",""),
                        ("calc","gap:calc(.25rem * 6)"), ("division","gap:calc(3rem / 2)")]
            if width == 1280:
                variants.extend([("mixed","gap:24px"),("fractional","gap:24px")])
            for variant, gap in variants:
                tracks = layout.replace("repeat(3,1fr)", "1fr repeat(2,1fr)") if variant=="mixed" else layout
                if variant == "fractional":
                    tracks = layout.replace("repeat(3,1fr)", ".5fr repeat(2,minmax(0,.5fr))")
                inline = ' style="gap:1.5rem"' if variant == "rem" else ""
                markup = (f"<style>main{{{tracks};{gap}}}a{{padding:16px 24px;background:#def;"
                          + ("display:block" if variant != "direct" else "") + "}</style>"
                          f'<main{inline}><a href="/1">Bibliotek</a><a href="/2">Öppettider</a>'
                          '<a href="/3">Kontakta oss</a></main>')
                with patch("browser.fetch",return_value=Reply(markup,url,"text/html","","","")), \
                        closing(Session(url,"compatible",BUNDLE/"hive-page",width=width,height=800)) as session:
                    page = session.render()
                    output = row if variant == "direct" else dict(name=row["name"]+"-"+variant)
                    snapshot(output,session,page,width)
                    png = (OUT / (output["name"]+".png")).read_bytes()
                    if variant == "block":
                        reference = png
                    else:
                        row["same_png" if variant == "direct" else variant + "_same_png"] = reference == png
                        if reference != png or sum(r.get("linkBox")=="end" for r in page["runs"])!=3:
                            row["failure"] = variant + " card box mismatch"
        except Exception as exc:
            row["failure"] = type(exc).__name__


def main():
    sys.path.insert(0, str(BUNDLE / "host"))
    from browser import Session

    OUT.mkdir(exist_ok=True)
    rows = []
    capture_cards(Session, rows)
    capture_thumbnails(Session, rows)
    for name, url in SITES.items():
        capture(Session, name, url, rows)
        report = dict(viewport=[1280, 800], cases=rows, failures=sum("failure" in row for row in rows))
        (OUT / "status.json").write_text(json.dumps(report, indent=2) + "\n", encoding="utf-8")


if __name__ == "__main__":
    main()
