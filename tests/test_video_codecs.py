"""Static controls and the page's media API must choose the same source."""
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from test_media import BASE, ENGINE
from browser import Session
from transport import Reply


class VideoCodecs(TestCase):
    def choices(self, html, js=False, policies=()):
        reply = Reply(html,BASE,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=reply), patch("media.fetch") as film, \
                closing(Session(BASE,"compatible",ENGINE,block_js=not js)) as session:
            frame = session.render()
            film.assert_not_called()
            self.assertEqual(frame["scriptErrors"],0)
            return frame["title"],[r["videoURL"] for r in frame["runs"] if r.get("videoURL")]

    def test_skip_rejected_codec_before_rendering_control(self):
        html = """<video><source type='video/mp4; codecs="unsupported"' src="bad.mp4">
          <source type='Video/MP4; CODECS="avc1.42E01E, mp4a.40.2"' src="fine.mp4"></video>
          <script>const v=document.querySelector("video");
          v.addEventListener("loadstart",()=>document.title=v.currentSrc); v.load();</script>"""
        self.assertEqual(self.choices(html,True),(BASE+"fine.mp4",[BASE+"fine.mp4"]))
        self.assertEqual(self.choices(html)[1],[BASE+"fine.mp4"])
        self.assertEqual(self.choices(html,policies=("media-src 'none'",))[1],[])
        self.assertEqual(self.choices(html.replace("fine.mp4","https://else.test/f.mp4"))[1],[])

    def test_codec_validation_and_order(self):
        rejected = ["avc1.64zz1e","avc1.64FF53","avc1.42001e, avc1.640014","mp4a.40.2,mp4a.40.2",
                    "avc1.64ff34,bogus","av01.0.04M.08","avc1.42e01e,","AVC1.42e01e"]
        html = "".join(f"""<video><source type='video/mp4;codecs="{c}"' src="bad.mp4"></video>"""
                       for c in rejected)
        html += """<video><source type="video/mp4; codecs=avc1.4D0034" src="first.mp4">
                    <source src="next.mp4"></video>"""
        self.assertEqual(self.choices(html)[1],[BASE+"first.mp4"])

    def test_unknown_capabilities_do_not_promote_codec(self):
        with patch("media._supported",return_value=set()):
            self.assertEqual(self.choices("""<video><source type="video/mp4; codecs=avc1.4d001e"
                src="a.mp4"><source src="b.mp4"></video>""")[1],[BASE+"b.mp4"])

    def test_limit_counts_candidates_not_rejected_sources(self):
        html = '<video src="https://else.test/f.mp4"></video>'*16
        html += "".join(f'<video src="{i}.mp4"></video>' for i in range(17))
        self.assertEqual(self.choices(html)[1],[BASE+f"{i}.mp4" for i in range(16)])
