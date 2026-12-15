"""Scripted thumbnails through the DOM, layout and protected image loader."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_responsive_media import BASE, ENGINE
from browser import Session
from transport import Reply


class ImageSource(unittest.TestCase):
    def render(self, html, width=390, policies=(), follow=None):
        reply = Reply(html, BASE, "text/html", "", "", "", bool(policies), policies)
        def image(url, *args, **kwargs):
            return Reply(url.encode(), url, "image/png", "", "", "")
        with patch("browser.fetch", return_value=reply), patch("assets.fetch", side_effect=image) as load, \
                closing(Session(BASE, "compatible", ENGINE, width=width)) as session:
            page = session.render()
            self.assertEqual((page["javascript"], page["scriptErrors"]), ("active", 0))
            if follow:
                card, = [r for r in page["runs"] if r["kind"]=="image"]
                opened = session.click(card["target"])
                self.assertEqual((opened.get("follow"), opened["title"]), (follow, "Clicked"))
            return page, [c.args[0] for c in load.call_args_list]

    def test_promote_lazy_thumbnail_and_keep_link(self):
        html = """<a href="/watch"><img id="pic" data-src="thumb.png"
            data-srcset="small.png 400w, wide.png 900w"></a><script>
            const pic=document.images.namedItem("pic");
            document.querySelector("a").addEventListener("click",()=>{document.title="Clicked";});
            pic.src=pic.dataset.src;
            pic.srcset=pic.dataset.srcset;
            pic.sizes="(max-width: 500px) 100vw, 50vw";
            pic.alt="Play";
            if (!(pic instanceof HTMLImageElement) || pic.src!=="https://example.test/thumb.png"
              || pic.srcset!==pic.dataset.srcset || pic.getAttribute("alt")!=="Play")
                throw new Error("reflection");
            </script>"""
        for width, chosen in [(390, "small.png"), (1024, "wide.png"), (1440, "wide.png")]:
            with self.subTest(width=width):
                page, requests = self.render(html, width, follow=BASE+"watch")
                self.assertEqual(requests, [BASE+chosen])
                run, = [r for r in page["runs"] if r["kind"]=="image"]
                self.assertEqual((run["image"], run["href"]), (chosen, BASE+"watch"))
                self.assertIn(chosen, page["images"])

    def test_construct_append_clone_and_remove(self):
        html = """<base href="/gallery/"><body><script>
            const list=document.images, pic=new Image(120,68);
            if (list.length || pic.src!=="" || pic.width!==120 || pic.height!==68
                || !(pic instanceof Image) || !(pic instanceof HTMLImageElement)) throw 1;
            pic.src="preview.png";
            const copy=pic.cloneNode();
            pic.removeAttribute("src");
            if (pic.src!=="" || copy.getAttribute("src")!=="preview.png"
                || copy.src!=="https://example.test/gallery/preview.png") throw 2;
            document.body.append(copy,pic);
            if (list.length!==2 || list[0]!==copy) throw 3;
            pic.remove();
            if (list.length!==1) throw 4;
            </script></body>"""
        page, requests = self.render(html)
        self.assertEqual(requests, [BASE+"gallery/preview.png"])
        run, = [r for r in page["runs"] if r["kind"]=="image"]
        self.assertEqual(run["mediaWidth"], "120px")

    def test_attached_sources_fetch_and_policy_denial_still_blocks(self):
        html = """<body><script nonce="c2FmZQ==">
            for (const src of ["https://other.test/x.png","here.png"]) {
                const pic=document.createElement("img");
                pic.src=src;
                document.body.appendChild(pic);
            }
            const detached=new Image();
            detached.src="detached.png";
            </script></body>"""
        _, requests = self.render(html)
        self.assertEqual(requests, ["https://other.test/x.png",BASE+"here.png"])
        _, requests = self.render(html, policies=("script-src 'nonce-c2FmZQ=='; img-src 'none'",))
        self.assertEqual(requests, [])

    def test_attach_video_source_after_thumbnail_click(self):
        for assign in ('v.src="play.mp4";',
                       'const s=document.createElement("source");s.type="video/mp4";s.src="play.mp4";v.append(s);'):
            html = """<body><a href="/watch"><img src="cover.png"></a><script>
                const a=document.querySelector("a");
                a.addEventListener("click", e=>{
                    e.preventDefault();
                    const v=document.createElement("video");
                    v.poster="cover.png";
                    v.controls=true;
                    %s
                    if (!v.hasAttribute("controls") || v.poster!==a.firstChild.src ||
                        (v.src || v.firstChild.src)!=="https://example.test/play.mp4") throw 1;
                    a.parentNode.replaceChild(v,a);
                });
                </script>""" % assign
            with self.subTest(assign=assign), patch("browser.fetch",return_value=Reply(html,BASE,"text/html","","","")), \
                    patch("assets.fetch",return_value=Reply(b"image",BASE+"cover.png","image/png","","","")) as still, \
                    patch("media.fetch") as film, closing(Session(BASE,"compatible",ENGINE)) as session:
                page=session.render()
                card, = [r for r in page["runs"] if r["kind"]=="image"]
                watch=session.click(card["target"])
                self.assertEqual(watch["scriptErrors"],0)
                self.assertEqual([r["videoURL"] for r in watch["runs"] if r.get("videoURL")],[BASE+"play.mp4"])
                self.assertEqual([r["image"] for r in watch["runs"] if r.get("visual")=="poster"],["cover.png"])
                still.assert_called_once()
                film.assert_not_called()
