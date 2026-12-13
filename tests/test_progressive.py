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
    def run_job(self, *, live=False, progressive=False, delay=False, events=(), html=HTML):
        job = dict(address=BASE, mode="compatible", live=live, progressive=progressive)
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
                         Counter(BASE+x for x in ("logo.png","cover.png","last.png")))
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
