"""The slow first image cannot block the initial live frame or change final results."""
from collections import Counter
from email.message import Message
from io import BytesIO
import json
import os
from pathlib import Path
import sys
from threading import Event
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
import browser
from session_cookies import Cookies
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
BASE = "https://example.test/"
HTML = """<header><a href="/"><img src="/logo.png"></a><a href="/help">Help</a></header>
<main style="background-image:url(/cover.png)">
<form action="/search"><input type="search" name="q"><button>Go</button></form>
<p>Page content</p><img src="/last.png"><img src="/last.png"></main>"""


class Progressive(unittest.TestCase):
    def run_job(self, *, live=False, progressive=False, delay=False, events=(), html=HTML,
                width=1280, expected=("logo.png","cover.png","last.png")):
        job = dict(address=BASE, mode="compatible", live=live, progressive=progressive,width=width)
        stdin = SimpleNamespace(buffer=BytesIO(b"".join((json.dumps(x)+"\n").encode() for x in [job,*events])))
        document = Reply(html,BASE,"text/html","TLS","group","cipher")
        unblock = Event()
        frames = []
        jar = Cookies()
        headers = Message()
        headers.add_header("Set-Cookie","name=value; Secure; Path=/")
        jar.accept(BASE,headers)

        def fetch_image(url, *args, **kwargs):
            if delay and url.endswith("logo.png"):
                # The only thing that can release this request is a flushed frame.
                if not unblock.wait(3):
                    raise AssertionError("Blocked behind the pending image")
            return Reply(url.encode(), url,"image/png","TLS","group","cipher")

        def emit(line, *, flush):
            self.assertTrue(flush)
            frames.append(line)
            if json.loads(line).get("provisional"):
                unblock.set()

        with patch.object(sys,"argv",["browser.py",str(ENGINE)]), patch.object(sys,"stdin",stdin), \
                patch.object(browser,"print",emit,create=True), patch("browser.fetch",return_value=document), \
                patch("browser.Cookies",return_value=jar), patch.object(jar,"drain",wraps=jar.drain) as drain, \
                patch("assets.context",return_value=object()), patch("assets.fetch",side_effect=fetch_image) as fetch:
            browser.main()
        self.assertEqual(drain.call_count,1+len(events))
        self.assertEqual(Counter(call.args[0] for call in fetch.call_args_list),
                         Counter(BASE+x for x in expected))
        return frames

    def test_slow_logo_with_ready_cover_and_later_images(self):
        normal, = self.run_job()
        early, final = self.run_job(live=True,progressive=True,delay=True)
        self.assertEqual(normal,final)
        preview = json.loads(early)
        page = json.loads(final)
        self.assertTrue(preview["provisional"])
        self.assertNotIn("provisional",page)
        self.assertEqual(preview["cookies"],[])
        self.assertTrue(preview["pendingSearchTargets"])
        self.assertEqual(preview["pendingSearchTargets"],list(page["submitTargets"].values()))
        self.assertEqual(page["cookies"][0]["name"],"name")
        self.assertEqual(list(preview["images"]),["/cover.png","/last.png"])
        self.assertEqual(list(page["images"]),["/logo.png","/cover.png","/last.png"])
        self.assertEqual([r["visual"] for r in preview["runs"] if "visual" in r],["cover","search"])
        self.assertEqual([r["image"] for r in preview["runs"] if r["kind"]=="image"],
                         ["","/cover.png","/last.png","/last.png"])

    def test_nested_submit_label_preserves_cover_search_and_inner_click_target(self):
        html = HTML.replace("<button>Go</button>",
            '<button id="submit">  <span> <span> Go </span> </span> </button>'
            '<button formaction="/other"> <span> Other </span> </button>')
        for scripted in (False,True):
            source=html
            if scripted:
                source+='<script>document.addEventListener("click",()=>{});</script>'
            with self.subTest(scripted=scripted):
                frames=self.run_job(live=True,progressive=True,delay=True,html=source)
                self.assertEqual(len(frames),2)
                for frame in frames:
                    page=json.loads(frame)
                    control=next(iter(page["controls"].values()))
                    submit=page["submitTargets"][str(control["form"])]
                    go,other=[next(r for r in page["runs"] if r["data"].strip()==name) for name in ("Go","Other")]
                    self.assertNotEqual(go["target"],submit)
                    self.assertEqual(go.get("submitTarget",go["target"]),submit)
                    self.assertNotEqual(other.get("submitTarget",other["target"]),submit)
                    if page.get("provisional"):
                        if scripted:
                            self.assertEqual(page["pendingSearchTargets"],[])
                        else:
                            self.assertIn(go["target"],page["pendingSearchTargets"])

    def test_responsive_image_replaces_placeholder_without_duplicate_paint(self):
        html = """<header><a href=\"/\"><img src=\"/logo.png\"></a></header>
<main><div style=\"background-image:url(/placeholder.png)\">
  <img src=\"/large.png\" width=\"1920\" alt=\"Harbour\"
       srcset=\"/small.png 640w, /medium.png 1024w, /large.png 1920w\">
</div><form action=\"/search\"><input type=\"search\" name=\"q\"><button>Go</button></form></main>"""
        frame, = self.run_job(html=html,width=1024,expected=("logo.png","medium.png"))
        page = json.loads(frame)
        cover, = [r for r in page["runs"] if r.get("visual")=="cover"]
        self.assertEqual((cover["image"],cover["data"]),("/medium.png","Harbour"))
        self.assertEqual([r["data"] for r in page["runs"] if r["kind"]=="skip" and r["data"]=="Harbour"],
                         ["Harbour"])
        self.assertNotIn("/placeholder.png",page["images"])
        self.assertNotIn("/small.png",page["images"])
        self.assertNotIn("/large.png",page["images"])
        self.assertEqual([r.get("visual") for r in page["runs"] if r["kind"] in ("image","input")],
                         [None,"cover","search"])

    def test_explicit_responsive_variants_replace_placeholder_once(self):
        html = """<div style="background-image:url(/placeholder.png)">
  <img src="/small.png" width="425" height="283" alt="Library">
  <img src="/medium.png" width="768" height="512" alt="Library">
  <img src="/large.png" width="1024" height="683" alt="Library">
  <img src="/wide.png" width="1440" height="960" alt="Library">
</div>"""
        frame, = self.run_job(html=html,width=1024,expected=("large.png",))
        page = json.loads(frame)
        cover, = [r for r in page["runs"] if r.get("visual")=="cover"]
        self.assertEqual((cover["image"],cover["data"]),("/large.png","Library"))
        self.assertEqual([r["data"] for r in page["runs"] if r["kind"]=="skip" and r["data"]=="Library"],
                         ["Library"]*4)
        self.assertEqual(list(page["images"]),["/large.png"])

    def test_density_cover_is_not_compacted(self):
        html = """<div style=\"background-image:url(/placeholder.png)\">
  <img src=\"/fallback.png\" width=\"1280\" alt=\"Harbour\" srcset=\"/one.png 1x, /two.png 2x\">
</div>"""
        frame, = self.run_job(html=html,expected=("placeholder.png","one.png"))
        page = json.loads(frame)
        self.assertEqual([r["image"] for r in page["runs"] if r["kind"]=="image"],
                         ["/placeholder.png","/one.png"])
        html = html.replace("2x","1x")
        frame, = self.run_job(html=html,expected=("placeholder.png","fallback.png"))
        page = json.loads(frame)
        self.assertEqual([r["image"] for r in page["runs"] if r["kind"]=="image"],
                         ["/placeholder.png","/fallback.png"])

    def test_multiple_background_image_children_are_not_treated_as_variants(self):
        html = """<div style="background-image:url(/placeholder.png)">
  <img src="/one.png" width="640" alt="Layer">
  <img src="/two.png" width="1280" alt="Layer">
</div>"""
        frame, = self.run_job(html=html,expected=("placeholder.png","one.png","two.png"))
        page = json.loads(frame)
        self.assertEqual([r["image"] for r in page["runs"] if r["kind"]=="image"],
                         ["/placeholder.png","/one.png","/two.png"])
        html = """<div style="background-image:url(/placeholder.png)">
  <img src="/one.png" width="640" height="360" alt="Layer" aria-hidden="true">
  <img src="/two.png" width="1280" height="720" alt="Layer">
</div>"""
        frame, = self.run_job(html=html,expected=("placeholder.png","one.png","two.png"))
        page = json.loads(frame)
        self.assertEqual([r["image"] for r in page["runs"] if r["kind"]=="image"],
                         ["/placeholder.png","/one.png","/two.png"])

    def test_hidden_explicit_cover_variant_does_not_compete(self):
        html = """<div style="background-image:url(/placeholder.png)">
  <img src="/small.png" width="640" height="360" alt="Cover">
  <img src="/large.png" width="1280" height="720" alt="Cover" hidden>
</div>"""
        frame, = self.run_job(html=html,width=1280,expected=("small.png",))
        page = json.loads(frame)
        cover, = [r for r in page["runs"] if r.get("visual")=="cover"]
        self.assertEqual((cover["image"],cover["data"]),("/small.png","Cover"))
        self.assertEqual([r["data"] for r in page["runs"] if r["kind"]=="skip"],
                         ["Cover"])

    def test_preview_never_queues_credentials_or_post(self):
        for html in (HTML.replace("<button>", "<button formmethod=post>"),
                     HTML.replace("</form>", "<input type=password></form>")):
            early, _ = self.run_job(live=True,progressive=True,delay=True,html=html)
            self.assertEqual(json.loads(early)["pendingSearchTargets"],[])

    def test_opt_in_and_followup(self):
        normal, = self.run_job()
        for opts in (dict(progressive=True),dict(live=True),dict(live=True,progressive=True)):
            self.assertEqual(self.run_job(**opts),[normal])
        early, final, resized = self.run_job(live=True,progressive=True,delay=True,
                                             events=[dict(op="resize",width=720)])
        self.assertEqual(normal,final)
        self.assertNotIn("provisional",json.loads(resized))
        self.assertEqual(json.loads(resized)["cookies"],[])
