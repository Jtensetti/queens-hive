from contextlib import closing
import unittest
from unittest.mock import patch

from test_media import BASE, ENGINE
from browser import Session
from transport import Reply

SOURCES = """<video controls preload="none">
    <source media="print" src="print.mp4">
    <source media="(max-width: 600px)" src="small.mp4">
    <source media="screen and (min-width: 900px)" src="wide.mp4">
    <source src="fallback.mp4">
</video>"""


class VideoSources(unittest.TestCase):
    def test_viewport_controls_choose_first_matching_clip_without_preload(self):
        with patch("browser.fetch",return_value=Reply(SOURCES,BASE,"text/html","","","")), \
                patch("media.fetch") as film,patch("assets.fetch") as load, \
                closing(Session(BASE,"compatible",ENGINE,width=390)) as session:
            for w,name in [(390,"small"),(760,"fallback"),(1024,"wide"),(1440,"wide"),(600,"small")]:
                with self.subTest(width=w):
                    page=session.resize(w)
                    self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],
                                     [BASE+name+".mp4"])
                    self.assertTrue(page["responsive"])
            film.assert_not_called()
            load.assert_not_called()

    def test_parent_src_outranks_child_media_and_csp_still_blocks(self):
        html=SOURCES.replace("<video ", '<video src="parent.mp4" ')
        for policies in [(),("media-src 'none'",)]:
            reply=Reply(html,BASE,"text/html","","","",bool(policies),policies)
            with patch("browser.fetch",return_value=reply),closing(Session(BASE,"compatible",ENGINE)) as session:
                urls=[r["videoURL"] for r in session.render()["runs"] if r.get("videoURL")]
                self.assertEqual(urls,[] if policies else [BASE+"parent.mp4"])
