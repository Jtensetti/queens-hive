"""Frame callbacks run inside the page process at a bounded render checkpoint."""
import json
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
SITE = "https://library.test/"


class FrameCallbacks(unittest.TestCase):
    def page(self, script, markup="", restricted=False):
        policy = ("script-src 'nonce-c2FmZQ=='",) if restricted else ()
        source = f'<title>Before</title>{markup}<script nonce="c2FmZQ==">{script}</script>'
        reply = Reply(source,SITE,"text/html","","","",restricted,policy)
        with patch("browser.fetch",return_value=reply) as network:
            session = Session(SITE,"compatible",ENGINE)
        self.addCleanup(session.close)
        self.assertEqual(network.call_count,1)
        self.assertEqual(session.status,"active")
        return session

    def test_order_nested_callback_and_cancellation(self):
        session = self.page("""
            const log=[];
            let time;
            const cancelled=requestAnimationFrame(()=>log.push("wrong"));
            cancelAnimationFrame(String(cancelled));
            const id=window.requestAnimationFrame(function(t) {
                if(this===window && Number.isFinite(t) && t>=0) log.push("first");
                time=t;
                requestAnimationFrame(n=>{
                    if (n>time) log.push("next");
                    document.title=log.join(",");
                });
                Promise.resolve().then(()=>{ log.push("microtask"); cancelAnimationFrame(skip); });
            });
            const skip=requestAnimationFrame(()=>log.push("wrong"));
            requestAnimationFrame(t=>{ if(t===time) log.push("second") });
            if (Number.isInteger(id) && id!==cancelled) log.push("queued");
            window.addEventListener("load",()=>log.push("load"));
        """)
        page = session.render()
        self.assertEqual(page["title"],"queued,load,first,microtask,second,next")
        self.assertEqual(page["scriptErrors"],0)

    def test_click_opens_panel_and_focuses_after_two_frames(self):
        session = self.page("""
            const trigger=document.querySelector("button");
            const panel=document.querySelector("section");
            const input=panel.querySelector("input");
            trigger.addEventListener("click",()=>{
                panel.inert=false;
                requestAnimationFrame(()=>requestAnimationFrame(()=>{
                    input.focus();
                    if(document.activeElement===input) document.title="Focused";
                }));
            });
        """,'<button>Open</button><section inert><input name="q" type="search"></section>',True)
        page = session.render()
        self.assertFalse(page["controls"])
        button, = [r for r in page["runs"] if r["data"]=="Open"]
        page = session.click(button["target"])
        self.assertEqual(page["title"],"Focused")
        self.assertEqual([c["name"] for c in page["controls"].values()],["q"])
        self.assertEqual(page["scriptErrors"],0)

    def test_exceptions_are_private_and_restricted_code_stays_locked(self):
        session = self.page("""
            requestAnimationFrame(()=>{throw Error("private diagnostic")});
            requestAnimationFrame(()=>{
                try { Function("return 1")(); }
                catch(e) { if(e instanceof EvalError) document.title="Locked"; }
            });
        """,restricted=True)
        page = session.render()
        self.assertEqual(page["title"],"Locked")
        self.assertEqual(page["scriptErrors"],1)
        self.assertNotIn("private diagnostic",json.dumps(page))

    def test_frame_posted_fetch_still_uses_host_checks(self):
        session = self.page("""
            requestAnimationFrame(()=>{
                Promise.resolve().then(()=>fetch("https://elsewhere.test/",{mode:"same-origin"})).catch(()=>{
                    requestAnimationFrame(()=>{ document.title="Denied"; });
                });
            });
        """)
        self.assertEqual(session.fetch_count,1)
        self.assertEqual(session.render()["title"],"Denied")

    def test_repeating_callback_pauses_and_is_cancellable_between_updates(self):
        session = self.page("""
            let count=0,id;
            function draw(){
                document.title="Frame "+(++count);
                id=requestAnimationFrame(draw);
            }
            id=requestAnimationFrame(draw);
            document.querySelector("button").addEventListener("click",()=>cancelAnimationFrame(id));
        ""","<button>Stop</button>")
        page = session.render()
        self.assertEqual(page["title"],"Frame 2")
        self.assertEqual(session.render()["title"],"Frame 2")
        self.assertEqual(session.resize(520)["title"],"Frame 4")
        button, = [r for r in page["runs"] if r["data"]=="Stop"]
        self.assertEqual(session.click(button["target"])["title"],"Frame 4")
        self.assertEqual(session.resize(680)["title"],"Frame 4")

    def test_bounded_queue_rejects_bad_callbacks_and_reuses_space(self):
        session = self.page("""
            let caught=0, ids=[];
            for(const fn of [null,1,"document.title='unsafe'",{}]) {
                try { requestAnimationFrame(fn); } catch(e) { if(e instanceof TypeError) caught++; }
            }
            for(let i=0;i<128;i++) ids.push(requestAnimationFrame(()=>{}));
            try { requestAnimationFrame(()=>{}); }
            catch(e) { if(e.name==="QuotaExceededError") caught++; }
            cancelAnimationFrame(ids[0]); cancelAnimationFrame(ids[0]);
            requestAnimationFrame(()=>{document.title=String(caught);});
        """)
        self.assertEqual(session.render()["title"],"5")
        self.assertEqual(session.render()["scriptErrors"],0)
