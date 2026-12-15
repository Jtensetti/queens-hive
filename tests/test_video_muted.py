"""Initial audio state travels with each playable element, never with the URL."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from transport import Reply


class VideoMuted(unittest.TestCase):
    def controls(self, markup, policies=()):
        url = "https://library.test/"
        doc = Reply(markup,url,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=doc), patch("media.fetch") as download, \
                patch("assets.fetch",return_value=Reply(b"image",url+"cover.png","image/png","","","")), \
                closing(Session(url,"compatible",ENGINE,block_js=True)) as session:
            page = session.render()
            download.assert_not_called()
            self.assertFalse(any("videoMuted" in r and not r.get("videoURL") for r in page["runs"]))
            return [r for r in page["runs"] if r.get("videoURL")]

    def test_boolean_attribute_is_per_element_and_does_not_autoplay(self):
        rows = self.controls("""
            <video muted autoplay aria-label="A" poster="cover.png" src="clip.mp4"></video>
            <video data-muted title="muted" src="clip.mp4"></video>
            <video MUTED="false" title="C"><source src="clip.mp4"></video>
            <video muted="" src="clip.mp4"></video>""")
        self.assertEqual([r.get("videoMuted",False) for r in rows],[True,False,True,True])
        self.assertEqual([r["data"] for r in rows],
                         ["Spela video 1, A","Spela video 2, muted","Spela video 3, C","Spela video 4"])
        self.assertEqual(len({r["node"] for r in rows}),4)
        self.assertEqual(len({r["videoURL"] for r in rows}),1)

    def test_muted_does_not_grant_playback(self):
        clip = '<video muted src="clip.mp4"></video>'
        self.assertEqual(self.controls(clip,("media-src 'none'",)),[])
        self.assertEqual(self.controls('<div inert>'+clip+'</div>'),[])
        self.assertEqual(self.controls('<video muted src="https://other.test/clip.mp4"></video>'),[])
