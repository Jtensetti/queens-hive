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
    def test_action_names_follow_visible_players_and_not_resource_urls(self):
        html = """<video src="one.mp4" hidden aria-label="Hidden"></video>
            <video src="one.mp4" aria-label="  Del   ett " title="Ignored"></video>
            <video src="two.mp4" aria-label=" " title="Hav &amp; vind"></video>
            <video src="one.mp4"></video>
            <video src="https://elsewhere.test/three.mp4" title="Blocked"></video>"""
        with patch("browser.fetch",return_value=Reply(html,BASE,"text/html","","","")), \
                patch("media.fetch") as film, closing(Session(BASE,"compatible",ENGINE)) as session:
            players = [r for r in session.render()["runs"] if r.get("videoURL")]
            self.assertEqual([r["data"] for r in players],
                             ["Spela video 1, Del ett", "Spela video 2, Hav & vind", "Spela video 3"])
            self.assertEqual(players[0]["videoURL"],players[2]["videoURL"])
            self.assertNotEqual(players[0]["node"],players[2]["node"])
            film.assert_not_called()

    def test_single_player_name_is_bounded_and_not_a_link(self):
        html = '<video aria-label="' + "a"*400 + '" src="one.mp4"></video>'
        with patch("browser.fetch",return_value=Reply(html,BASE,"text/html","","","")), \
                closing(Session(BASE,"compatible",ENGINE)) as session:
            play, = [r for r in session.render()["runs"] if r.get("videoURL")]
            self.assertEqual(play["data"],"Spela video, " + "a"*160)
            self.assertEqual(play["href"],"")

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
