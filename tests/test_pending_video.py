"""Empty source slots can be populated by a page's own click handler."""
import base64
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from test_video_posters import BASE, ENGINE, PNG, STILL
from browser import Session
from transport import Reply

PICKER = """<video controls aria-label="Välj   klipp">
    <source src="" type="video/mp4"><source>
</video><script>
    const v=document.querySelector("video");
    v.addEventListener("click",()=>{
        const [narrow,wide]=v.querySelectorAll("source");
        narrow.media="(max-width: 600px)";
        narrow.src="small.mp4";
        wide.src="wide.mp4";
        v.muted=true;
    });
</script>"""


class PendingVideo(TestCase):
    def activate(self, html, width, policies=(), poster=False):
        reply=Reply(html,BASE,"text/html","","","",bool(policies),policies)
        cover=Reply(base64.b64decode(PNG),STILL,"image/png","","","")
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as film, \
                patch("assets.fetch",return_value=cover) as image, \
                closing(Session(BASE,"compatible",ENGINE,width=width)) as session:
            before=session.render()
            self.assertFalse(any("videoURL" in r for r in before["runs"]))
            self.assertEqual(image.call_count,int(poster))
            if poster:
                self.assertEqual(image.call_args.args[0],STILL)
                self.assertEqual(len(before["images"]),1)
            action,=[r for r in before["runs"] if r["kind"]=="text" and r["data"].strip()]
            self.assertEqual((action["data"],action["href"]),("Välj klipp",""))
            self.assertGreaterEqual(action["target"],0)
            after=session.click(action["target"])
            self.assertEqual(after["scriptErrors"],0)
            film.assert_not_called()
            self.assertEqual(image.call_count,int(poster))
            return [r for r in after["runs"] if "videoURL" in r]

    def test_empty_source_becomes_a_muted_player_only_after_page_action(self):
        for width in (390,760,1024,1440):
            with self.subTest(width=width):
                video,=self.activate(PICKER,width)
                self.assertEqual(video["videoURL"],BASE+("small.mp4" if width<=600 else "wide.mp4"))
                self.assertTrue(video["videoMuted"])
                self.assertEqual(video["target"],-1)

    def test_empty_child_does_not_hide_the_poster_or_preload_the_movie(self):
        video,=self.activate(PICKER.replace("<video ",'<video poster="cover.png" '),390,poster=True)
        self.assertEqual(video["videoURL"],BASE+"small.mp4")

    def test_selection_cannot_grant_network_access(self):
        self.assertEqual(self.activate(PICKER,390,("media-src 'none'",)),[])
        self.assertEqual(self.activate(PICKER.replace('src="small','src="https://elsewhere.test/small')
                                       .replace('src="wide','src="https://elsewhere.test/wide'),390),[])

    def test_dynamic_picture_selects_the_right_thumbnail(self):
        html="""<a href="/detail"><picture><source><img src="wide.png"></picture></a>
            <script>
                const s=document.querySelector("source");
                s.media="(max-width: 600px)";
                s.sizes="90vw";
                s.srcset="small.png 400w, other.png 1200w";
                if (s.getAttribute("sizes")!==s.sizes || s.getAttribute("media")!==s.media ||
                    s.getAttribute("srcset")!==s.srcset) throw 1;
            </script>"""
        for width,name in ((390,"small.png"),(1024,"wide.png")):
            cover=Reply(base64.b64decode(PNG),BASE+name,"image/png","","","")
            with self.subTest(width=width),patch("browser.fetch",return_value=Reply(html,BASE,"text/html","","","")), \
                    patch("assets.fetch",return_value=cover) as image, \
                    closing(Session(BASE,"compatible",ENGINE,width=width)) as session:
                page=session.render()
                self.assertEqual(page["scriptErrors"],0)
                image.assert_called_once()
                self.assertEqual(image.call_args.args[0],BASE+name)
                thumb,=[r for r in page["runs"] if r["kind"]=="image"]
                self.assertIn(thumb["image"],page["images"])
                self.assertEqual(thumb["href"],"https://example.test/detail")

    def test_no_invented_action_on_hidden_or_passive_media(self):
        for html in (PICKER.replace("click","pause"),PICKER.replace("controls","hidden"),
                     PICKER.replace("controls","inert"),PICKER.replace("controls",'style="display:none"'),
                     PICKER.replace("v.addEventListener","document.body.addEventListener"),
                     PICKER.replace('src="" type="video/mp4"','src="clip.webm" type="video/webm"'),
                     PICKER.replace('src=""','src="https://cdn.test/other.mp4"'),
                     PICKER.replace("</video>","Fallback</video>")):
            with self.subTest(html=html),patch("browser.fetch",return_value=Reply(html,BASE,"text/html","","","")), \
                    closing(Session(BASE,"compatible",ENGINE)) as session:
                page=session.render()
                self.assertFalse(any(r["data"]=="Välj klipp" or "videoURL" in r for r in page["runs"]))
