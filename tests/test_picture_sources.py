"""Art-directed thumbnails through the ordinary Bee layout and asset policy."""
import base64
from contextlib import closing
import unittest
from unittest.mock import patch

from test_responsive_media import BASE, ENGINE
from browser import Session
from transport import Reply

CARD = """<a href="/watch"><picture>
  <source type="image/unknown" srcset="unknown.xyz">
  <source media="(max-width: 600px)" srcset="portrait.png" width="120">
  <source media="(min-width: 900px)" type="image/png" width="300"
          sizes="50vw" srcset="medium.png 640w, large.png 960w">
  <img src="fallback.png" width="160" alt="Play">
</picture></a>"""


class PictureSources(unittest.TestCase):
    def render(self, html, widths=(390,), policies=(), click=False):
        doc = Reply(html,BASE,"text/html","","","",bool(policies),policies)
        def image(url,*args,**kwargs):
            return Reply(url.encode(),url,"image/png","","","")
        with patch("browser.fetch",return_value=doc), patch("assets.fetch",side_effect=image) as load, \
                closing(Session(BASE,"compatible",ENGINE,width=widths[0],block_js=not click)) as session:
            pages = [session.render()] + [session.resize(w) for w in widths[1:]]
            if click:
                card, = [r for r in pages[-1]["runs"] if r["kind"]=="image"]
                clicked = session.click(card["target"])
                self.assertEqual((clicked.get("follow"),clicked["title"]),(BASE+"watch","Clicked"))
            self.requests = [c.args[0] for c in load.call_args_list]
        return pages

    def test_art_direction_resize_and_cached_return(self):
        pages = self.render(CARD,(390,760,1024,1440,390))
        expected = ["portrait.png","fallback.png","medium.png","large.png","portrait.png"]
        self.assertEqual(self.requests,[BASE+s for s in expected[:-1]])
        for page,name,width in zip(pages,expected,(120,160,300,300,120)):
            self.assertTrue(page["responsive"])
            run, = [r for r in page["runs"] if r["kind"]=="image"]
            self.assertEqual((run["image"],run["href"],run["mediaWidth"]),(name,BASE+"watch",f"{width}px"))
            self.assertEqual(base64.b64decode(page["images"][name]),(BASE+name).encode())

    def test_first_matching_preceding_source_and_css(self):
        markup = """<style>img{width:50%}</style><picture>
          <source srcset="a 100w,b 100w"><source srcset="one.png 1x, two.png 2x" width="90">
          <source srcset="later.png"><img srcset="never.png 800w"></picture>
          <picture><img src="still.png"><source srcset="late.png"></picture>"""
        page, = self.render(markup)
        self.assertCountEqual(self.requests,[BASE+"one.png",BASE+"still.png"])
        self.assertEqual([(r["image"],r["mediaWidth"]) for r in page["runs"] if r["kind"]=="image"],
                         [("one.png","50%"),("still.png","50%")])

    def test_fallback_is_not_requested_after_a_policy_denial(self):
        self.render(CARD,policies=("img-src 'none'",))
        self.assertEqual(self.requests,[])
        self.render(CARD.replace("<img","<img hidden"))
        self.assertEqual(self.requests,[])

        external = "https://other.test/card.png"
        self.render(CARD.replace("portrait.png",external))
        self.assertEqual(self.requests,[external])

    def test_script_replaces_source_not_img(self):
        page, = self.render(CARD+"""<script>
            document.querySelector("a").addEventListener("click",()=>{document.title="Clicked";});
            document.querySelector("source[media]").setAttribute("srcset","chosen.png");
            if (document.querySelector("img").getAttribute("src")!=="fallback.png") throw Error();
        </script>""",click=True)
        self.assertEqual(page["scriptErrors"],0)
        self.assertEqual(self.requests,[BASE+"chosen.png"])
        self.assertEqual(list(page["images"]),["chosen.png"])
