from pathlib import Path
import os
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from media import download, MAX_VIDEO
from transport import Reply

BASE = "https://example.test/films/"
URL = BASE+"movie.mp4"
ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))


class Video(unittest.TestCase):
    def controls(self, markup, policies=()):
        reply = Reply(markup,BASE,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as fetching:
            session = Session(BASE,"compatible",ENGINE,block_js=True)
            page = session.render()
            session.close()
            fetching.assert_not_called()
        return [r["videoURL"] for r in page["runs"] if "videoURL" in r]

    def test_video_is_opt_in(self):
        markup = '<video autoplay src="movie.mp4"></video><video><source src="x.webm" type="video/webm"><source type="video/mp4" src="/file?id=2"></video>'
        self.assertEqual(self.controls(markup),[URL,"https://example.test/file?id=2"])

    def test_denied_script_play_can_reveal_manual_video_controls(self):
        for src,expected in [("movie.mp4",[URL]),("https://other.test/x.mp4",[])]:
            markup = f'<video hidden src="{src}"></video>'+"""<button>Open</button>
                <script>
                const film=document.querySelector("video");
                document.querySelector("button").onclick=()=>{
                    film.play().catch(error=>{
                        film.pause();
                        film.controls=true;
                        film.removeAttribute("hidden");
                        document.title=error.name+"/"+film.paused;
                    });
                };
                </script>"""
            reply=Reply(markup,BASE,"text/html","","","")
            with self.subTest(src=src), patch("browser.fetch",return_value=reply) as network, \
                    patch("media.fetch") as fetching:
                session=Session(BASE,"compatible",ENGINE)
                self.addCleanup(session.close)
                initial=session.render()
                self.assertFalse(any(r.get("videoURL") for r in initial["runs"]))
                button=next(r["target"] for r in initial["runs"] if r["data"]=="Open")
                page=session.click(button,pointer=True)
                self.assertEqual(page["title"],"NotAllowedError/true")
                self.assertNotIn("mediaAction",page)
                self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],expected)
                self.assertEqual(network.call_count,1)
                fetching.assert_not_called()

    def test_restrictions(self):
        markup = '<video src="movie.mp4"></video>'
        self.assertEqual(self.controls(markup,("default-src 'none'",)),[])
        self.assertEqual(self.controls(markup,("script-src 'none'",)),[URL])
        self.assertEqual(self.controls('<meta http-equiv=" Content-Security-Policy " content="media-src https:">'+markup),[])
        for src in ("javascript:void(0)","file:///tmp/x.mp4","http://example.test/x.mp4","https://www.example.test/x.mp4","//example.test:444/x.mp4","blob:video"):
            self.assertEqual(self.controls(f'<video src="{src}"></video>'),[])
        self.assertEqual(self.controls("<div hidden>"+markup+"</div>"),[])
        self.assertEqual(self.controls('<style>video {display:none}</style>'+markup),[])

    def test_download(self):
        body = b"\x00\x00\x00\x10ftypmp42\x00\x00\x00\x00"
        reply = Reply(body,URL,"video/mp4","","","")
        with patch("media.fetch",return_value=reply) as fetch:
            with self.assertRaises(ValueError):
                download("https://elsewhere.test",URL,"strict")
            fetch.assert_not_called()
            self.assertEqual(download(BASE,URL,"strict"),body)
            self.assertEqual(fetch.call_args.args,(URL,"strict",None))
            opts = fetch.call_args.kwargs
            self.assertNotIn("jar",opts)
            self.assertEqual((opts["within"],opts["max_bytes"],opts["media_types"]),(("example.test",443),MAX_VIDEO,("video/mp4",)))
            reply.status = 206
            with self.assertRaises(ValueError):
                download(BASE,URL,"strict")
            reply.status,reply.body = 200,b"#EXTM3U"
            with self.assertRaises(ValueError):
                download(BASE,URL,"strict")
