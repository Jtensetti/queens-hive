"""Delegated controls must see the path captured at dispatch, even after removal."""
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from test_media import BASE, ENGINE
from browser import Session
from transport import Reply


class EventPath(TestCase):
    def test_video_selection_from_an_actual_target_click(self):
        html = """<html><body><video controls aria-label="Select"><source></video>
        <script>
        const v=document.querySelector("video");
        v.addEventListener("click", e=>{
            if (e.eventPhase===Event.AT_TARGET && e.composedPath()[0]===v)
                v.firstElementChild.src="clip.mp4";
        });
        </script></body></html>"""
        for width in (390,1280):
            with self.subTest(width=width), patch("browser.fetch",return_value=Reply(html,BASE,"text/html","","","")), \
                    patch("media.fetch") as film, closing(Session(BASE,"compatible",ENGINE,width=width)) as s:
                target,=[r["target"] for r in s.render()["runs"] if r["data"]=="Select"]
                page=s.click(target)
                self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],[BASE+"clip.mp4"])
                self.assertEqual(page["scriptErrors"],0)
                film.assert_not_called()

    def test_mutation_nested_dispatch_and_cleanup(self):
        html = """<html><body><button></button><script>
        const b=document.querySelector("button"), log=[], outer=new Event("outer",{bubbles:true});
        function record(e) {
            const path=e.composedPath();
            if (path[0]!==b || path.at(-1)!==window) throw Error();
            path.length=0;
            log.push(e.eventPhase);
        }
        window.addEventListener("outer",record,true);
        b.addEventListener("outer",record,true);
        b.addEventListener("outer",e=>{
            b.remove();
            b.dispatchEvent(new Event("inner"));
            record(e);
        });
        b.addEventListener("inner",e=>{
            if (e.composedPath().length!==1 || e.eventPhase!==2 || outer.eventPhase!==2) throw Error();
        });
        document.addEventListener("outer",record);
        b.dispatchEvent(outer);
        if (outer.composedPath().length || outer.currentTarget || outer.eventPhase!==0 ||
            Event.NONE!==0 || Event.CAPTURING_PHASE!==1 || outer.AT_TARGET!==2 || outer.BUBBLING_PHASE!==3)
            throw Error();
        document.title=log.join(",");
        </script></body></html>"""
        with patch("browser.fetch",return_value=Reply(html,BASE,"text/html","","","")), \
                closing(Session(BASE,"compatible",ENGINE)) as s:
            page=s.render()
            self.assertEqual((page["title"],page["scriptErrors"]),("1,2,2,3",0))
