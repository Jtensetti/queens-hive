"""Public session boundary with deterministic network responses."""
import base64
from contextlib import closing
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
BASE = "https://example.test/"
CARD = ('<a href="/watch"><img width="160" src="placeholder.png" '
        'srcset="big.png 1280w,small.png 320w,medium.png 640w" '
        'sizes="(max-width: 600px) 100vw, 50vw"></a>')


class ResponsiveMedia(unittest.TestCase):
    def test_visibility_resets_on_linked_thumbnails_and_video(self):
        markup = """<style>
            .waiting{visibility:hidden}.ready{visibility:visible}
            .reset{visibility:initial}.same{visibility:inherit}
            .gone{display:none}
            </style>
            <section class="waiting">
              <a href="/watch"><img class="reset" src="shown.png"></a>
              <img class="ready same" src="inherited.png">
              <img class="ready" style="visibility:UnSeT" src="unset.png">
              <video style="visibility:initial" controls src="film.mp4"></video>
            </section>
            <div class="gone"><img class="reset" src="absent.png"></div>
            <img class="waiting" style="visibility:inherit" src="normal.png">"""
        for width in (390,1024,1440):
            with self.subTest(width=width):
                page, = self.render(markup,[width])
                self.assertCountEqual(self.requests,[BASE+"shown.png",BASE+"normal.png"])
                self.assertEqual([(r["image"],r["href"]) for r in page["runs"] if r["kind"]=="image"],
                                 [("shown.png",BASE+"watch"),("normal.png","")])
                self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],
                                 [BASE+"film.mp4"])

    def test_visibility_keeps_the_grid_slot_and_can_be_overridden_by_a_child(self):
        markup = """<style>main{display:grid;grid-template-columns:1fr 1fr 1fr}
            .waiting{visibility:hidden}.ready{visibility:visible}</style>
            <main><img class="waiting" src="waiting.png">
            <a class="waiting" href="/watch">loading<img class="ready" src="ready.png"></a>
            <img src="next.png"></main>"""
        for width in (390,1024,1440):
            page, = self.render(markup,[width])
            self.assertCountEqual(self.requests,[BASE+"ready.png",BASE+"next.png"])
            self.assertNotIn("loading",[r["data"] for r in page["runs"]])
            self.assertEqual([(r["image"],r["href"],r["tracks"][-1]["column"])
                              for r in page["runs"] if r["kind"]=="image"],
                             [("ready.png",BASE+"watch",1),("next.png","",2)])

    def test_visible_child_does_not_override_an_absent_box(self):
        for wrapper in ('<div hidden>{}</div>', '<div style="display:none">{}</div>',
                        '<template>{}</template>', '<div style="visibility:hidden">{}</div>'):
            child = ('<img src="never.png">' if 'visibility' in wrapper else
                     '<img src="never.png" style="visibility:visible">')
            page, = self.render(wrapper.format(child))
            self.assertEqual(self.requests,[])
            self.assertFalse(any(r["kind"]=="image" for r in page["runs"]))

    def render(self, html, widths=(1024,), policies=()):
        doc = Reply(html,BASE,"text/html","","","",bool(policies),policies)
        def image(url,*args,**kwargs):
            return Reply(url.encode(),url,"image/png","","","")
        pages = []
        with patch("browser.fetch",return_value=doc), patch("assets.fetch",side_effect=image) as load, \
                closing(Session(BASE,"compatible",ENGINE,block_js=True,width=widths[0])) as session:
            for width in widths:
                pages.append(session.resize(width) if pages else session.render())
            self.attrs = [a.copy() for _,tag,a,_ in session.tree.dom if tag=="img"]
            self.requests = [c.args[0] for c in load.call_args_list]
        return pages

    def test_sizes_and_resize_preserve_target_source_and_pixels(self):
        for w,expected in [(390,"medium.png"),(1024,"medium.png"),(1440,"big.png")]:
            with self.subTest(width=w):
                page, = self.render(CARD,[w])
                self.assertEqual(self.requests,[BASE+expected])
                self.assertTrue(page["responsive"])
                run, = [r for r in page["runs"] if r["kind"]=="image"]
                self.assertEqual((run["image"],run["href"],run["mediaWidth"]),(expected,BASE+"watch","160px"))
                self.assertEqual(base64.b64decode(page["images"][expected]),(BASE+expected).encode())
                self.assertEqual(self.attrs[0]["src"],"placeholder.png")
        self.render(CARD,[390,1440,390])
        self.assertEqual(self.requests,[BASE+"medium.png",BASE+"big.png"])

    def test_srcset_only_and_unusable_candidates(self):
        self.render('<img srcset="a.png 240w, b.png 720w" sizes="210px">')
        self.assertEqual(self.requests,[BASE+"a.png"])
        for value, expected in [("a 1x, b 2x","a"),("b 2x","fallback"),("a, b 2x","a")]:
            self.render(f'<img src="fallback" srcset="{value}">')
            self.assertEqual(self.requests,[BASE+expected])
        self.render('<img srcset="big 3x, medium 2x">')
        self.assertEqual(self.requests,[BASE+"medium"])
        for bad in ("a 1x, b 1x","a 1x, b 2w","a 640w,b 640w","data:image/png;base64,aa 800w","a 200w, b"):
            self.render(f'<img src="fallback" srcset="{bad}">')
            self.assertEqual(self.requests,[BASE+"fallback"])
        self.render(CARD.replace("<img","<img hidden"))
        self.assertEqual(self.requests,[])
        self.render(CARD,policies=("img-src 'none'",))
        self.assertEqual(self.requests,[])
        external = "https://elsewhere.test/medium.png"
        self.render(CARD.replace("medium.png",external))
        self.assertEqual(self.requests,[external])

    def test_display_width_cascade_for_poster_and_img(self):
        markup = ('<style>.card {width:50%} video {width:20px}</style>'
                  '<img src="a.png" width="72"><img src="b.png" class="card" width="64">'
                  '<video controls class="card" width="32" style="width:160px" '
                  'src="movie.mp4" poster="c.png"></video>'
                  '<img src="d.png" width="88" style="width:auto">')
        page, = self.render(markup)
        images = [r for r in page["runs"] if r["kind"]=="image"]
        self.assertEqual([r.get("mediaWidth") for r in images],["72px","50%","160px",None])
        self.assertEqual(images[2]["visual"],"poster")
        self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],[BASE+"movie.mp4"])
        self.assertNotIn(BASE+"movie.mp4",self.requests)

    def test_thumbnail_click_watch_and_history_return(self):
        # A same-document transition, including the script's own Back handler.
        markup = '<div id="view">'+CARD+'</div>'+"""
            <video id="film" hidden controls src="movie.mp4" width="160" poster="small.png"></video>
            <script>
            let view=document.getElementById("view"), film=document.getElementById("film");
            document.querySelector("a").addEventListener("click", function(e) {
                e.preventDefault();
                history.pushState({watch:1}, "", "/watch");
                view.setAttribute("hidden",""); film.removeAttribute("hidden");
            });
            window.addEventListener("popstate",function(){
                film.setAttribute("hidden",""); view.removeAttribute("hidden");
            });
            </script>"""
        reply = Reply(markup,BASE,"text/html","","","")
        def image(url,*args,**kwargs):
            return Reply(url.encode(),url,"image/png","","","")
        for width,name in [(390,"medium.png"),(1024,"medium.png"),(1440,"big.png")]:
            with self.subTest(width=width), patch("browser.fetch",return_value=reply) as fetch, \
                    patch("assets.fetch",side_effect=image), patch("media.fetch") as film, \
                    closing(Session(BASE,"compatible",ENGINE,width=width,height=800)) as session:
                start = session.render()
                card, = [r for r in start["runs"] if r["kind"]=="image"]
                self.assertEqual(card["image"],name)
                self.assertFalse(any(r.get("videoURL") for r in start["runs"]))
                watch = session.click(card["target"])
                self.assertEqual(watch["address"],BASE+"watch")
                self.assertEqual([r["videoURL"] for r in watch["runs"] if r.get("videoURL")],
                                 [BASE+"movie.mp4"])
                self.assertEqual([r["image"] for r in watch["runs"] if r.get("visual")=="poster"],
                                 ["small.png"])
                back = session.traverse(-1)
                self.assertEqual(back["address"],BASE)
                self.assertEqual(back["runs"],start["runs"])
                for page in [start,watch,back]:
                    self.assertEqual((page["javascript"],page["scriptErrors"]),("active",0))
                fetch.assert_called_once()
                film.assert_not_called()
