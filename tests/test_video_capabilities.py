"""Media selection through the real page script and media policy."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_media import BASE, ENGINE
from browser import Session
from transport import Reply


class VideoCapabilities(unittest.TestCase):
    def render(self, html, policies=(), width=390, click=False):
        reply = Reply(html, BASE, "text/html", "", "", "", bool(policies), policies)
        with patch("browser.fetch", return_value=reply), patch("media.fetch") as film, \
                closing(Session(BASE, "compatible", ENGINE, width=width)) as session:
            page = session.render()
            if click:
                self.assertFalse(any(r.get("videoURL") for r in page["runs"]))
                link, = [r for r in page["runs"] if r.get("href")]
                page = session.click(link["target"])
            self.assertEqual((page["javascript"],page["scriptErrors"]), ("active",0))
            film.assert_not_called()
            return [r for r in page["runs"] if r.get("videoURL")]

    def test_select_mp4_on_click_without_preloading_or_bypassing_policy(self):
        html = """<body><a href="/detail">Play</a><script>
            const a=document.querySelector("a");
            a.addEventListener("click", e=>{
                e.preventDefault();
                const v=document.createElement("video");
                if (!(v instanceof HTMLMediaElement) || !(v instanceof HTMLVideoElement)) throw 1;
                v.controls=true;
                for (const [mime,source] of [
                    ['video/webm; codecs="vp9"', 'other.webm'],
                    ['video/mp4; codecs="invalid"', 'wrong.mp4'],
                    ['video/mp4; codecs="avc1.42E01E, mp4a.40.2"', 'movie.mp4']
                ]) {
                    if (v.canPlayType(mime)) { v.src=source; break; }
                }
                a.parentNode.replaceChild(v,a);
            });
            </script>"""
        for width in (390,760,1024,1440):
            with self.subTest(width=width):
                video, = self.render(html,width=width,click=True)
                self.assertEqual(video["videoURL"],BASE+"movie.mp4")
        self.assertEqual(self.render(html.replace("'movie.mp4'","'https://elsewhere.test/clip.mp4'"),click=True), [])
        self.assertEqual(self.render(html, ("media-src 'none'",), click=True), [])

    def test_capability_is_bounded_and_does_not_claim_unavailable_decoders(self):
        self.render("""<video></video><script>
          const v=document.querySelector("video");
          for (const f of [()=>new HTMLMediaElement(),()=>v.canPlayType(),
                           ()=>v.canPlayType(Symbol()),()=>v.canPlayType.call(document.body,"video/mp4")]) {
              let ok=false;
              try { f(); } catch(e) { ok=e instanceof TypeError; }
              if (!ok) throw 1;
          }
          for (const t of ['video/mp4',' Video/MP4 ','video/mp4; codecs=""'])
              if (v.canPlayType(t)!=="maybe") throw 2;
          for (const c of ['avc1.42E01E','avc1.640028','avc1.4d401f, mp4a.40.2','mp4a.40.2, avc1.42001e'])
              if (v.canPlayType('video/mp4; CODECS="'+c+'"')!=="probably") throw 3;
          for (const t of ["",null,"video/mp4x","video/webm","application/x-mpegURL",
              'video/mp4; codecs="avc1.42E01E, bogus"','video/mp4; codecs="avc1.42E01E',
              "video/mp4; codecs=AVC1.42e01e","video/mp4; codecs=avc1.64ffff",
              "video/mp4; codecs=avc1.42E01E; codecs=bad","video/mp4; codecs="+"x".repeat(8192)])
              if (v.canPlayType(t)!=="") throw 4;
        </script>""")

    def test_explicit_mute_is_independent_of_the_default_attribute(self):
        self.render("""<video muted></video><script>
          const v=document.querySelector("video"), w=document.createElement("video");
          if (!v.muted || !v.defaultMuted || w.muted || w.defaultMuted) throw 1;
          w.muted=true;
          v.muted=false;
          if (!w.muted || w.hasAttribute("muted") || v.muted || !v.hasAttribute("muted")) throw 2;
          v.defaultMuted=false;
          if (v.hasAttribute("muted")) throw 3;
          v.defaultMuted=true;
          if (v.muted || !v.defaultMuted || !v.hasAttribute("muted")) throw 4;
        </script>""")

    def test_live_mute_reaches_only_its_player_without_rewriting_markup(self):
        rows = self.render("""<video src="one.mp4"></video><video muted src="one.mp4"></video>
            <script>
                const [a,b]=document.querySelectorAll("video");
                a.muted=true;
                b.muted=false;
                if (a.defaultMuted || !b.defaultMuted || !a.muted || b.muted) throw 1;
            </script>""")
        self.assertEqual([r.get("videoMuted",False) for r in rows],[True,False])
        self.assertEqual([r["videoURL"] for r in rows],[BASE+"one.mp4"]*2)
