"""Custom events stay in the document realm, including references to previous events."""
import os
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from document import Document
from script import Realm

ENGINE=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
URL="https://library.test/"
HTML='<main><result-pages><button>Next</button></result-pages></main><p id="out"></p>'


class CustomEvents(unittest.TestCase):
    def check_script(self, script):
        tree=Document(URL)
        tree.feed(HTML)
        tree.close()
        source="""
            function check(ok) { if (!ok) throw new Error("failed check"); }
            const pager=document.querySelector("result-pages"), parentNode=pager.parentNode;
        """+script+"""
            document.getElementById("out").textContent="passed";
        """
        realm=Realm(ENGINE,URL,tree,[("s",source)])
        self.addCleanup(realm.close)
        self.assertEqual(realm.errors,0)
        self.assertEqual(realm.command({"op":"requests"}),[])
        snap=realm.command({"op":"snapshot"})
        self.assertEqual(snap["listenerErrors"],0)
        doc=Document.from_snapshot(URL,snap)
        self.assertTrue(any(attrs.get("id")=="out" and kids==["passed"] for _,_,attrs,kids in doc.dom))

    def test_create_event_requires_initialization_and_resets_cancellation(self):
        self.check_script("""
            for (const name of ["Event","EVENTS","HTMLEvents"]) {
                const e=document.createEvent(name);
                check(e instanceof Event && e.type==="" && !e.bubbles && !e.cancelable);
                check(e.target===null && !e.composed && !Reflect.set(e,"isTrusted",true));
                let rejected=false;
                try { pager.dispatchEvent(e); } catch (err) { rejected=err.name==="InvalidStateError"; }
                check(rejected);
                e.initEvent("open",true,true);
                let received=0;
                parentNode.addEventListener("open",ev=>{
                    ev.initEvent("ignored");
                    check(ev.type==="open" && ev.target===pager);
                    ev.preventDefault();
                    received++;
                },{once:true});
                check(!pager.dispatchEvent(e) && e.defaultPrevented && received===1);
                e.initEvent("close");
                check(!e.defaultPrevented && !e.bubbles && !e.cancelable && e.target===null);
                check(pager.dispatchEvent(e));
            }
            const event=document.createEvent("customEvent"), data={page:2};
            check(event instanceof CustomEvent && event.detail===null);
            event.initCustomEvent("change",false,true,data);
            check(pager.dispatchEvent(event) && event.detail===data);
            event.initEvent("");
            check(event.detail===data && pager.dispatchEvent(event));
            let errors=0;
            try { document.createEvent("unknown"); } catch (e) { if(e.name==="NotSupportedError") errors++; }
            try { document.createEvent(); } catch (e) { if(e instanceof TypeError) errors++; }
            try { event.initEvent(); } catch (e) { if(e instanceof TypeError) errors++; }
            check(errors===3);
        """)

    def test_pagination_event_carries_original_click(self):
        self.check_script("""
            let page=1, click, received, bubbled=0;
            customElements.define("result-pages",class extends HTMLElement {
                connectedCallback() {
                    this.querySelector("button").addEventListener("click",ev=>{
                        ev.preventDefault();
                        click=ev;
                        const detail={value:page+1,originalEvent:ev};
                        detail.self=detail;
                        this.dispatchEvent(new CustomEvent("change",{detail}));
                    });
                }
            });
            pager.addEventListener("change",e=>{
                check(e instanceof Event && e instanceof CustomEvent && e.target===pager && e.currentTarget===pager);
                page=e.detail.value;
                received=e.detail;
            });
            parentNode.addEventListener("change",()=>bubbled++);
            pager.querySelector("button").click();
            check(page===2 && received.originalEvent===click && click.defaultPrevented);
            check(received.self===received && !bubbled);
        """)

    def test_detail_and_options(self):
        self.check_script("""
            check(new CustomEvent("change",null).detail===null);
            check(new CustomEvent("change",{detail:undefined}).detail===null);
            for (const detail of [false,0,"",{},Symbol("local")]) {
                const e=new CustomEvent("change",{detail});
                check(e.detail===detail && !e.bubbles && !e.cancelable && !e.composed && !e.isTrusted);
                check(!Reflect.set(e,"detail",12) && !Reflect.set(e,"isTrusted",true));
                check(e.target===null && e.currentTarget===null);
            }
            let failures=0;
            for (const args of [[],["change",2],[Symbol("type")]]) {
                try { new CustomEvent(...args); } catch (e) { if (e instanceof TypeError) failures++; }
            }
            check(failures===3);
        """)

    def test_bubbling_cancel_and_redispatch(self):
        self.check_script("""
            const e=new CustomEvent("request",{detail:"first",bubbles:true,cancelable:true,composed:true});
            let count=0;
            parentNode.addEventListener("request",ev=>{
                check(ev===e && ev.composed && ev.currentTarget===parentNode);
                ev.initCustomEvent("ignored");
                check(ev.type==="request" && ev.detail==="first");
                try { pager.dispatchEvent(ev); } catch(err) { if (err.name==="InvalidStateError") count++; }
                ev.preventDefault();
            },{once:true});
            check(!pager.dispatchEvent(e) && e.defaultPrevented && count===1);
            check(e.currentTarget===null && e.target===pager);
            e.initCustomEvent("refresh",false,false,"second");
            check(e.target===null && !e.defaultPrevented && e.detail==="second" && e.type==="refresh");
            check(pager.dispatchEvent(e));
        """)
