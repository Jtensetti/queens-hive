"""Mouse activation and legacy UI event construction in the restricted realm."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import Document, ENGINE
from browser import Session
from script import Realm
from transport import Reply


class MouseEvents(unittest.TestCase):
    def test_window_is_the_active_documents_event_target(self):
        source="""
        function check(ok) { if (!ok) throw Error(); }
        check(window===document.defaultView && window===self && window instanceof Window);
        check(window instanceof EventTarget && Window.prototype instanceof EventTarget);
        check(document.implementation.createHTMLDocument().defaultView===null);
        let calls=0;
        const handle=e=>{ if(e.currentTarget===window && e.target===window) calls++; };
        Window.prototype.addEventListener.call(window,"probe",handle);
        dispatchEvent(new Event("probe"));
        removeEventListener("probe",handle);
        Window.prototype.dispatchEvent.call(window,new Event("probe"));
        check(calls===1);
        let rejected=0;
        try { new Window(); } catch (e) { if(e instanceof TypeError) rejected++; }
        try { window.constructor.constructor("return 1")(); } catch (e) { if(e instanceof EvalError) rejected++; }
        check(rejected===2);
        """
        with closing(self.realm(source)) as realm:
            self.assertEqual(realm.errors,0)
            self.assertEqual(realm.command({"op":"snapshot"})["listenerErrors"],0)

    def test_native_and_script_clicks_can_be_cancelled(self):
        source="""
        const result=[],button=document.querySelector("button");
        button.addEventListener("click",e=>{
            if (e instanceof MouseEvent && e instanceof UIEvent && e instanceof Event &&
                e.view===window && !e.isTrusted && e.button===0 && e.buttons===0 &&
                e.composed && e.bubbles && e.cancelable) {
                result.push(e.detail);
                e.preventDefault();
            }
        });
        button.click();
        """
        with closing(self.realm(source)) as realm:
            ref=next(n[0] for n in self.doc.dom if n[1]=="button")
            self.assertFalse(realm.command({"op":"click","node":ref}))
            self.assertIs(realm.command('if (String(result)!=="0,1") throw Error()',"s"),True)
            self.assertEqual(realm.errors,0)

    def realm(self,source):
        site="https://library.test/"
        self.doc=Document(site)
        self.doc.feed("<button>Next</button>")
        self.doc.close()
        return Realm(ENGINE,site,self.doc,[("s",source)],restricted=True)

    def test_construction_and_legacy_initialization(self):
        source="""
        function check(ok) { if (!ok) throw Error(); }
        const button=document.querySelector("button");
        const e=new MouseEvent("down",{button:1,buttons:4,clientX:21,clientY:-7,
            ctrlKey:true,relatedTarget:button});
        check(e.x===21 && e.y===-7 && e.clientX===21 && e.clientY===-7);
        check(e.getModifierState("Control") && !e.getModifierState("Alt"));
        check(e.button===1 && e.buttons===4 && !Reflect.set(e,"button",2) && e.relatedTarget===button);
        const ui=document.createEvent("UIEvents");
        ui.initUIEvent("select",false,true,window,4);
        check(ui instanceof UIEvent && ui.detail===4 && ui.view===window && button.dispatchEvent(ui));
        for (const name of ["MouseEvent","MouseEvents"]) {
            const m=document.createEvent(name);
            let rejected=false;
            try { button.dispatchEvent(m); } catch (e) { rejected=e.name==="InvalidStateError"; }
            check(rejected);
            m.initMouseEvent("over",true,true,window,3,7,8,9,10,true,false,true,false,2,button);
            button.addEventListener("over",ev=>ev.initMouseEvent("ignored"),{once:true});
            check(button.dispatchEvent(m) && m.type==="over" && m.detail===3);
            check(m.screenX===7 && m.screenY===8 && m.clientX===9 && m.clientY===10);
            check(m.ctrlKey && !m.altKey && m.shiftKey && !m.metaKey && m.button===2);
            check(m.view===window && m.relatedTarget===button && !m.isTrusted);
        }
        let errors=0;
        for (const args of [[],["click",{relatedTarget:{}}],["click",{view:{}}]]) {
            try { new MouseEvent(...args); } catch(e) { if (e instanceof TypeError) errors++; }
        }
        check(errors===3);
        """
        with closing(self.realm(source)) as realm:
            self.assertEqual(realm.errors,0)
            self.assertEqual(realm.command({"op":"snapshot"})["listenerErrors"],0)

    def test_hover_only_applies_to_the_current_pointer_hit_and_ancestors(self):
        source="""
        const result=[],button=document.querySelector("button");
        button.innerHTML="<span>Open</span>";
        const icon=button.firstElementChild;
        button.addEventListener("click",e=>{
            e.preventDefault();
            button.focus();
            icon.blur();
            result.push(button.matches(":hover"), icon.matches(":hover"),
                        document.activeElement===button);
            if (button.matches(":hover")) button.blur();
            result.push(document.activeElement===button);
        });
        button.click();
        """
        with closing(self.realm(source)) as realm:
            ref=next(n[0] for n in self.doc.dom if n[1]=="button")
            for value in (True,False,"true"):
                self.assertFalse(realm.command({"op":"click","node":ref,"pointer":value}))
                self.assertIs(realm.command('if (document.querySelector(":hover")) throw Error()',"s"),True)
            self.assertIs(realm.command("""
                const plain=[false,false,true,true];
                if (String(result)!==String([...plain,true,false,true,false,...plain,...plain])) throw Error();
            ""","s"),True)
            self.assertEqual(realm.command({"op":"snapshot"})["listenerErrors"],0)

    def test_caption_hit_matches_card_but_keyboard_activation_keeps_focus(self):
        site="https://library.test/"
        html="""<main><a href="#clip"><span>Play</span></a><p>Other</p></main>
        <script>
        const card=document.querySelector("a");
        card.addEventListener("click",event=>{
            event.preventDefault();
            card.focus();
            if (card.matches(":hover")) card.blur();
            document.title=[document.activeElement===card,
                document.querySelectorAll("main:hover, a:hover, p:hover").length].join("-");
        });
        </script>"""
        with patch("browser.fetch",return_value=Reply(html,site,"text/html","","","")), \
                closing(Session(site,"compatible",ENGINE)) as session:
            target=next(r["target"] for r in session.render()["runs"] if r["data"]=="Play")
            self.assertEqual(session.click(target,pointer=True)["title"],"false-2")
            self.assertEqual(session.click(target)["title"],"true-0")
            self.assertEqual(session.listener_errors,0)
