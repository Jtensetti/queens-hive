"""Check CSS viewport coordinates across the live host and document process."""
from contextlib import redirect_stdout
from io import BytesIO, StringIO
import json
import os
from pathlib import Path
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
import browser
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
SITE = "https://library.test/"


def document(script):
    source = f"""<!doctype html><html><head><title>Start</title>
        <style>body{{margin:0;min-height:2500px}}</style></head>
        <body><section>Results</section><script>{script}</script></body></html>"""
    return Reply(source,SITE,"text/html","","","")


class Scroll(unittest.TestCase):
    def session(self, script):
        with patch("browser.fetch",return_value=document(script)):
            session = browser.Session(SITE,"strict",ENGINE,height=480)
        self.addCleanup(session.close)
        self.assertEqual(session.status,"active")
        return session

    def test_viewport_preserves_native_offset_without_echo(self):
        script = """
            document.title = String(innerHeight);
            addEventListener("resize",()=>{document.title += ":"+innerHeight+":"+scrollY});
        """
        commands = [dict(address=SITE,mode="strict",live=True,height=480),
                    dict(op="resize",width=1280,height=560,scrollY=41),
                    dict(op="script",source="scrollBy(0,10)",scrollY=72),
                    dict(op="script",source="scrollTo(0,0)",scrollY=13),
                    dict(op="script",source="scrollTo(0,0)",scrollY=13)]
        stdin = SimpleNamespace(buffer=BytesIO(b"".join((json.dumps(c)+"\n").encode() for c in commands)))
        output = StringIO()
        with patch.object(sys,"argv",["test",str(ENGINE)]),patch.object(sys,"stdin",stdin), \
                patch("browser.fetch",return_value=document(script)),redirect_stdout(output):
            browser.main()
        pages = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual([p["scriptErrors"] for p in pages],[0]*5)
        self.assertEqual(pages[0]["title"],"480")
        self.assertEqual(pages[1]["title"],"480:560:41")
        self.assertEqual([p.get("scrollY") for p in pages],[None,None,82,0,0])

    def test_relative_scroll_does_not_jump_above_observed_native_position(self):
        session = self.session("document.body.style.minHeight='0px'")
        session.render()
        for delta,expected in [(0,300),(-15,285),(10,310)]:
            self.assertTrue(session.evaluate(f"scrollBy(0,{delta}); document.title=String(scrollY)",300))
            session.update()
            page=session.render()
            self.assertEqual(page.get("scrollY"),expected)
            self.assertEqual(page["title"],str(expected))

    def test_only_final_frame_can_scroll_and_last_request_wins(self):
        session = self.session('document.querySelector("section").scrollIntoView(); scrollTo(0,36)')
        previews = []
        def resources(*args,preview=None,**options):
            if preview:
                preview({})
            return {}
        with patch.object(session,"resources",side_effect=resources):
            page = session.render(preview=previews.append)
        self.assertEqual(len(previews),1)
        self.assertNotIn("scrollY",previews[0])
        self.assertEqual(page["scrollY"],36)
        self.assertIsNone(page["scrollIndex"])
        self.assertNotIn("scrollY",session.render())
        self.assertTrue(session.evaluate('scrollTo(0,22); document.querySelector("section").scrollIntoView()'))
        session.update()
        page = session.render()
        self.assertNotIn("scrollY",page)
        self.assertIsInstance(page["scrollIndex"],int)

    def test_invalid_coordinates_do_not_reach_native_view(self):
        session = self.session("document.title='Library'")
        snapshot = session.realm.command({"op":"snapshot"})
        for value in (True,-1,None,"48",float("nan"),float("inf"),2**60):
            with self.subTest(value=value), patch.object(session.realm,"snapshot_if_changed",
                                                        return_value=dict(snapshot,scrollY=value)):
                session.update()
                self.assertNotIn("scrollY",session.render())
