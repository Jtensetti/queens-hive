"""Cancellation stays in the page realm, including reasons and stale responses."""
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from document import Document
from script import Realm
from transport import Reply

SITE = "https://library.test/"


class AbortTests(unittest.TestCase):
    def page(self, restricted=False):
        tree = Document(SITE)
        tree.feed("<p>Search</p>")
        tree.close()
        self.page_js = Realm(ENGINE,SITE,tree,[],restricted=restricted)
        self.addCleanup(self.page_js.close)
        self.js("function check(value) { if (!value) throw Error('failed check') }")

    def js(self, source):
        self.assertIs(self.page_js.command(source,"s"),True)

    def requests(self):
        return self.page_js.command({"op":"requests"})

    def response(self, request, body):
        return self.page_js.command({"op":"response","id":request["id"],"body":body,
                                     "status":200,"url":request["url"],"redirected":False})

    def failure(self, request):
        return self.page_js.command({"op":"response","id":request["id"],"error":True})

    def test_abort_event_reason_and_brand(self):
        self.page()
        self.js("""
            const c=new AbortController(), s=c.signal;
            check(s===c.signal && s instanceof AbortSignal && s instanceof EventTarget);
            check(!s.aborted && s.reason===undefined && s.throwIfAborted()===undefined);
            const why={}; why.self=why;
            let seen=0, caught;
            s.onabort=function(e) {
                if(this===s && e.target===s && !e.bubbles && !e.cancelable) seen++;
            };
            s.addEventListener("abort",e=>{
                if(s.aborted && s.reason===why && e.currentTarget===s) seen++;
                c.abort("ignored");
            });
            c.abort(why);
            c.abort();
            try { s.throwIfAborted() } catch(e) { caught=e }
            check(caught===why && seen===2 && !Reflect.set(s,"aborted",false));
            const err=AbortSignal.abort().reason;
            check(err instanceof DOMException && err.name==="AbortError" && err.code===20);
            for (const reason of [false,null,0,"",Symbol()]) {
                const signal=AbortSignal.abort(reason);
                check(signal.aborted && signal.reason===reason);
            }
            for(const test of [
                ()=>new AbortSignal(), ()=>AbortController.prototype.abort.call({}),
                ()=>AbortSignal.prototype.throwIfAborted.call({}),
                ()=>new Request("/",{signal:{aborted:true}}),
                ()=>s.addEventListener("abort",()=>{},{signal:{}})
            ]) {
                let bad=false;
                try { test() } catch(e) { bad=e instanceof TypeError }
                check(bad);
            }
        """)

    def test_listener_abort_during_dispatch_and_manual_removal(self):
        self.page()
        self.js("""
            const c=new AbortController(), o={signal:c.signal}, t=new EventTarget();
            const log=[], add=()=>log.push("keep");
            t.addEventListener("go",()=>c.abort(),{once:true});
            t.addEventListener("go",()=>log.push("bad"),o);
            t.addEventListener("go",add,o);
            t.removeEventListener("go",add);
            t.addEventListener("go",add);
            t.dispatchEvent(new Event("go"));
            t.addEventListener("go",()=>log.push("bad"),o);
            t.dispatchEvent(new Event("go"));
            check(log.join()==="keep,keep");
        """)

    def test_composite_signal_uses_first_abort_and_survives_stopped_events(self):
        self.page()
        self.js("""
            const first=new AbortController(), second=new AbortController();
            const combined=AbortSignal.any([first.signal,second.signal,first.signal]);
            const nested=AbortSignal.any([combined]);
            const trace=[];
            second.signal.addEventListener("abort",e=>{
                if(combined.aborted && nested.aborted) trace.push("ready");
                e.stopImmediatePropagation();
            });
            combined.onabort=()=>trace.push("combined");
            nested.onabort=()=>trace.push("nested");
            fetch("/stale",{signal:nested}).catch(e=>trace.push(e));
            second.abort("second");
            first.abort("first");
            check(nested.reason==="second" && !AbortSignal.any([]).aborted);
            check(AbortSignal.any([first.signal,second.signal]).reason==="first");
            let invalid=false;
            try { AbortSignal.any([first.signal,{}]) } catch(e) { invalid=e instanceof TypeError }
            check(invalid);
        """)
        self.js('check(trace.join()==="ready,combined,nested,second")')
        self.assertEqual(self.requests(),[])

    def test_cancel_before_handoff_and_reject_preaborted(self):
        self.page(True)
        self.js("""
            const c=new AbortController(), why={};
            why.self=why;
            const r=new Request("/stale",{signal:c.signal}), copy=new Request(r);
            check(copy.signal!==r.signal && r.signal!==c.signal && copy.signal===copy.signal);
            let failures=0;
            const fail=e=>{ if(e===why) failures++ };
            fetch(copy).catch(fail);
            fetch("/post",{method:"POST",body:new URLSearchParams("q=old"),signal:c.signal}).catch(fail);
            c.abort(why);
            check(r.signal.aborted && copy.signal.reason===why);
            fetch(r).catch(fail);
            fetch("/other",{signal:c.signal}).catch(fail);
            fetch("/fake",{signal:Object.create(AbortSignal.prototype)}).catch(e=>{
                if(e instanceof TypeError) failures++;
            });
        """)
        self.assertEqual(self.requests(),[])
        self.js("check(failures===5); fetch(r,{signal:null});")
        self.assertEqual([q["url"] for q in self.requests()],[SITE+"stale"])

    def test_late_response_ignored_and_unrelated_request_completes(self):
        self.page()
        self.js("""
            const c=new AbortController(), next=new AbortController();
            const log=[];
            fetch("/stale",{signal:c.signal}).then(()=>log.push("bad"),e=>log.push(e.name));
            fetch("/fresh",{signal:next.signal}).then(r=>r.text()).then(text=>log.push(text));
        """)
        stale, fresh = self.requests()
        self.assertEqual(set(stale),{"id","url","credentials","mode","headers","method","body"})
        self.js("c.abort()")
        self.assertIs(self.response(stale,"stale"),False)
        self.assertIs(self.response(fresh,"fresh"),True)
        self.js('next.abort(); check(log.join()==="AbortError,fresh")')
        self.assertEqual(self.requests(),[])

    def test_xhr_reentrancy_cannot_apply_an_old_response_to_a_new_request(self):
        self.page()
        self.js("""
            const credentialState=new XMLHttpRequest();
            credentialState.withCredentials=true; credentialState.open("GET","/credentials");
            check(credentialState.withCredentials);
            globalThis.xhrLog=[];
            globalThis.reopened=new XMLHttpRequest();
            reopened.onreadystatechange=()=>{
                xhrLog.push(reopened.readyState);
                if(reopened.readyState===2) reopened.open("GET","/new");
            };
            reopened.onload=()=>xhrLog.push("old-load");
            reopened.open("GET","/old"); reopened.send();
        """)
        old=self.requests()[0]
        self.assertIs(self.response(old,"old"),True)
        self.js('check(xhrLog.join()==="1,2,1" && reopened.readyState===1)')

        self.js("""
            globalThis.abortLog=[];
            globalThis.abortedXHR=new XMLHttpRequest();
            abortedXHR.onreadystatechange=()=>{
                abortLog.push(abortedXHR.readyState);
                if(abortedXHR.readyState===2) abortedXHR.abort();
            };
            abortedXHR.onabort=()=>abortLog.push("abort@"+abortedXHR.readyState);
            abortedXHR.onloadend=()=>abortLog.push("end@"+abortedXHR.readyState);
            abortedXHR.onload=()=>abortLog.push("bad-load");
            abortedXHR.open("GET","/abort"); abortedXHR.send();
        """)
        aborting=self.requests()[0]
        self.assertIs(self.response(aborting,"ignored"),True)
        self.js('check(abortLog.join()==="1,2,4,abort@4,end@4" && abortedXHR.status===0)')

        self.js("""
            globalThis.doneLog=[];
            globalThis.doneXHR=new XMLHttpRequest();
            doneXHR.onreadystatechange=()=>{
                doneLog.push(doneXHR.readyState);
                if(doneXHR.readyState===4) doneXHR.open("GET","/after-done");
            };
            doneXHR.onload=()=>doneLog.push("old-load");
            doneXHR.open("GET","/done"); doneXHR.send();
        """)
        done=self.requests()[0]
        self.assertIs(self.response(done,"done"),True)
        self.js('check(doneLog.join()==="1,2,3,4,1" && doneXHR.readyState===1)')

        self.js("""
            globalThis.errorLog=[];
            globalThis.errorXHR=new XMLHttpRequest();
            errorXHR.onreadystatechange=()=>{
                errorLog.push(errorXHR.readyState);
                if(errorXHR.readyState===4) errorXHR.open("GET","/after-error");
            };
            errorXHR.onerror=()=>errorLog.push("old-error");
            errorXHR.open("GET","/error"); errorXHR.send();
        """)
        failed=self.requests()[0]
        self.assertIs(self.failure(failed),True)
        self.js('check(errorLog.join()==="1,4,1" && errorXHR.readyState===1)')

    def test_manually_fired_event_cannot_cancel_and_budget_is_preserved(self):
        self.page()
        self.js("""
            const c=new AbortController();
            fetch("/keep",{signal:c.signal});
            c.signal.dispatchEvent(new Event("abort"));
            check(!c.signal.aborted);
            const d=new AbortController();
            for(let i=0;i<15;i++) fetch("/old",{signal:d.signal}).catch(()=>{});
            d.abort();
            let limited=false;
            fetch("/extra").catch(e=>{limited=e instanceof TypeError});
        """)
        self.js("check(limited)")
        self.assertEqual([q["url"] for q in self.requests()],[SITE+"keep"])

    def test_cancelled_search_never_reaches_host_transport(self):
        html = """<title>Start</title><script nonce="c2FmZQ==">
            const c=new AbortController();
            fetch("/old",{signal:c.signal}).catch(()=>{});
            c.abort();
            fetch("/current",{signal:new AbortController().signal}).then(r=>r.text())
                .then(text=>document.title=text,e=>document.title=e.name);
        </script>"""
        for connect in ("'self'","'none'"):
            policy=("script-src 'nonce-c2FmZQ=='; connect-src "+connect,)
            replies=[Reply(html,SITE,"text/html","","","",True,policy),
                     Reply("Current",SITE+"current","text/plain","","","")]
            with patch("browser.fetch",side_effect=replies) as send:
                session=Session(SITE,"compatible",ENGINE)
                self.addCleanup(session.close)
                frame=session.render()
            allowed=connect=="'self'"
            self.assertEqual([c.args[0] for c in send.call_args_list],[SITE,SITE+"current"] if allowed else [SITE])
            self.assertEqual(frame["title"],"Current" if allowed else "TypeError")
            self.assertEqual(frame["scriptErrors"],0)
