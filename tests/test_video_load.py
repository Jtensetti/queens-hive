"""Script-selected sources never start a native transfer."""
from contextlib import closing, contextmanager
import unittest
from unittest.mock import patch

from test_media import BASE, ENGINE
from browser import Session
from transport import Reply


class VideoLoad(unittest.TestCase):
    @contextmanager
    def open(self, body, policies=(), width=390):
        page = Reply(body,BASE,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=page) as document, patch("media.fetch") as film, \
                patch("assets.fetch") as asset, closing(Session(BASE,"compatible",ENGINE,width=width)) as session:
            yield session
            document.assert_called_once()
            film.assert_not_called()
            asset.assert_not_called()

    def test_click_selects_last_source_without_pretending_to_play(self):
        html = """<video aria-label="Select" controls><source src="" type="video/mp4"><source></video>
        <script>
            const v=document.querySelector("video"), [a,b]=v.querySelectorAll("source");
            for (const name of ["play","playing","loadeddata","loadedmetadata","canplay","load"])
                v.addEventListener(name,()=>{document.title="unexpected";});
            v.addEventListener("loadstart",()=>{
                document.title+=v.currentSrc;
                v.muted=true;
            });
            v.addEventListener("click",()=>{
                a.media="(max-width: 600px)";
                a.src="stale.mp4";
                v.load();
                a.src="small.mp4";
                b.src="wide.mp4";
                if (v.load()!==undefined || v.currentSrc!=="") throw 1;
                document.title="selected|";
            });
        </script>"""
        for width in (390,760,1024,1440):
            with self.subTest(width=width), self.open(html,width=width) as session:
                page=session.render()
                target,=[r["target"] for r in page["runs"] if r["data"]=="Select"]
                selected=session.click(target)
                self.assertEqual((selected["scriptErrors"],session.listener_errors),(0,0))
                clip,=[r for r in selected["runs"] if r.get("videoURL")]
                expected=BASE+("small.mp4" if width<=600 else "wide.mp4")
                self.assertEqual((selected["title"],clip["videoURL"],clip["videoMuted"]),
                                 ("selected|"+expected,expected,True))

    def test_direct_src_selects_once_after_click_without_explicit_load(self):
        body = """<video aria-label="Select" controls><source></video><script>
            const v=document.querySelector("video");
            v.addEventListener("loadstart",()=>{document.title+=v.currentSrc;v.muted=true;});
            v.addEventListener("click",()=>{
                v.src="stale.mp4";
                v.setAttribute("src","chosen.mp4");
                if(v.currentSrc!=="") throw 1;
                document.title="selected|";
            });
        </script>"""
        with self.open(body) as session:
            target,=[r["target"] for r in session.render()["runs"] if r["data"]=="Select"]
            selected=session.click(target)
            self.assertEqual((selected["scriptErrors"],session.listener_errors),(0,0))
            self.assertEqual(selected["title"],"selected|"+BASE+"chosen.mp4")
            clip,=[r for r in selected["runs"] if r.get("videoURL")]
            self.assertEqual((clip["videoURL"],clip["videoMuted"]),(BASE+"chosen.mp4",True))

    def test_child_src_selects_once_after_click_without_explicit_load(self):
        body = """<video aria-label="Select" controls><source></video><script>
            const v=document.querySelector("video"), s=v.firstElementChild;
            let starts=0;
            v.addEventListener("loadstart",()=>{
                starts++;
                document.title+=v.currentSrc;
                v.muted=true;
            });
            v.addEventListener("click",()=>{
                s.src="stale.mp4";
                s.setAttribute("src","chosen.mp4");
                if(v.currentSrc!=="") throw 1;
                document.title="selected|";
                setTimeout(()=>{if(starts!==1) document.title="unexpected";});
            });
        </script>"""
        with self.open(body) as session:
            target,=[r["target"] for r in session.render()["runs"] if r["data"]=="Select"]
            selected=session.click(target)
            self.assertEqual((selected["scriptErrors"],session.listener_errors),(0,0))
            self.assertEqual(selected["title"],"selected|"+BASE+"chosen.mp4")
            clip,=[r for r in selected["runs"] if r.get("videoURL")]
            self.assertEqual((clip["videoURL"],clip["videoMuted"]),(BASE+"chosen.mp4",True))

    def test_direct_src_respects_policy_and_origin(self):
        for src,policies in (("other.mp4",("media-src 'none'",)),("https://else.test/v.mp4",())):
            body = """<video controls></video><script>
                const v=document.querySelector("video");
                v.addEventListener("loadstart",()=>{document.title="unexpected";});
                v.src="%s";
                setTimeout(()=>{if(v.currentSrc) document.title="unexpected";});
            </script>""" % src
            with self.subTest(src=src), self.open(body,policies) as session:
                page=session.render()
                self.assertEqual((page["scriptErrors"],session.listener_errors),(0,0))
                self.assertNotEqual(page["title"],"unexpected")
                self.assertFalse(any(r.get("videoURL") for r in page["runs"]))

    def test_reselection_is_asynchronous_and_keeps_mute(self):
        html = """<video controls><source src="one.mp4"></video><script>
            const v=document.querySelector("video"), s=v.firstElementChild;
            document.title="";
            v.muted=true;
            v.addEventListener("emptied",()=>{document.title+="|";});
            v.addEventListener("loadstart",()=>{
                document.title+=v.currentSrc;
                if(v.currentSrc.endsWith("/one.mp4")) {
                    s.src="two.mp4";
                    v.load();
                    if (!v.currentSrc.endsWith("/one.mp4")) throw 1;
                }
            });
            v.load();
        </script>"""
        with self.open(html) as session:
            page=session.render()
            self.assertEqual((page["scriptErrors"],session.listener_errors),(0,0))
            self.assertEqual(page["title"],BASE+"one.mp4|"+BASE+"two.mp4")
            clip,=[r for r in page["runs"] if r.get("videoURL")]
            self.assertEqual((clip["videoURL"],clip["videoMuted"]),(BASE+"two.mp4",True))

    def test_removing_last_source_keeps_last_url_but_retires_playback(self):
        html = """<video><source src="one.mp4"></video><script>
            const v=document.querySelector("video");
            let starts=0,stops=0;
            v.addEventListener("loadstart",()=>{
                starts++;
                v.firstElementChild.remove();
                v.load();
            });
            v.addEventListener("emptied",()=>{stops++;});
            v.load();
            setTimeout(()=>{v.load();setTimeout(()=>{document.title=starts+"|"+stops+"|"+v.currentSrc;});});
        </script>"""
        with self.open(html) as session:
            page=session.render()
            self.assertEqual((page["scriptErrors"],session.listener_errors,page["title"]),
                             (0,0,"1|1|"+BASE+"one.mp4"))
            self.assertFalse(any(r.get("videoURL") for r in page["runs"]))

    def test_blocked_replacement_clears_the_previous_selection(self):
        html = """<video controls><source src="one.mp4"></video><script>
            const v=document.querySelector("video"), s=v.firstElementChild;
            v.addEventListener("loadstart",()=>{
                if (v.currentSrc!==s.src) throw 1;
                s.src="https://else.test/replacement.mp4";
                v.load();
            });
            v.addEventListener("emptied",()=>{document.title="empty";});
            v.dispatchEvent=()=>{throw 1;};
            v.load();
            setTimeout(()=>{if (v.currentSrc!=="") document.title="stale";});
        </script>"""
        with self.open(html) as session:
            page=session.render()
            self.assertEqual((page["scriptErrors"],session.listener_errors,page["title"]),(0,0,"empty"))
            self.assertFalse(any(r.get("videoURL") for r in page["runs"]))

    def test_direct_src_wins_and_receiver_is_checked(self):
        html = """<video src="direct.mp4"><source src="ignored.mp4"></video><script>
            const v=document.querySelector("video");
            try { v.load.call(document.body); throw 1; }
            catch (e) { if (!(e instanceof TypeError)) throw e; }
            v.addEventListener("loadstart",()=>{document.title=v.currentSrc;});
            v.load();
        </script>"""
        with self.open(html) as session:
            page=session.render()
            self.assertEqual((page["scriptErrors"],session.listener_errors,page["title"]),
                             (0,0,BASE+"direct.mp4"))
            self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],
                             [BASE+"direct.mp4"])

    def test_empty_unsupported_or_blocked_media_cannot_be_selected(self):
        code = """<script>
            const v=document.querySelector('video');
            document.title="waiting";
            v.addEventListener("loadstart",()=>{document.title="selected "+v.currentSrc;});
            v.load();
            setTimeout(()=>{if (v.currentSrc!=="") document.title="unexpected";});
        </script>"""
        for attrs,source,policies in [
            ("",'src=""',()), ("",'src="other.webm" type="video/webm"',()),
            ("",'src="https://else.test/movie.mp4"',()), ("",'src="http://example.test/movie.mp4"',()),
            ("",'src="//example.test:444/movie.mp4"',()), ("",'src="https://a@example.test/m.mp4"',()),
            ("",r'src="bad\movie.mp4"',()), ("",'src="data:video/mp4,123" type="video/mp4"',()),
            ('src=""','src="child.mp4"',()), ("",'src="movie.mp4"',("media-src 'none'",)),
            ("",'src="movie.mp4" media="(min-width: 600px)"',()),
        ]:
            with self.subTest(source=source,policies=policies), \
                    self.open(f'<video {attrs}><source {source}></video>'+code,policies) as session:
                page=session.render()
                self.assertEqual((page["scriptErrors"],session.listener_errors,page["title"]),(0,0,"waiting"))
                self.assertFalse(any(r.get("videoURL") for r in page["runs"]))
