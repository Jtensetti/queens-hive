"""Classic script load and error events can select a fallback media source."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from document import Document
from script import scripts, MAX_SCRIPT_COMMANDS, MAX_EXTERNAL_SCRIPTS
from transport import Reply, ResponseRejected

BASE = "https://library.test/"
LISTENER = """<video><source src=""></video><script>
    const trace=[];
    function record(x){trace.push(x);document.title=trace.join(",");}
    for(const kind of ["load","error"]){
        document.addEventListener(kind,e=>{
            if(e.target.tagName!=="SCRIPT")return;
            if(document.currentScript!==null || e.bubbles) record("wrong");
            record(e.type);
            if(e.type==="error") document.querySelector("source").src="/clip.mp4";
        },true);
    }
    document.addEventListener("DOMContentLoaded",()=>record("ready"));
    record("start");</script>"""
AFTER = '<script>record("after")</script>'


class ScriptResourceEvents(unittest.TestCase):
    def page(self, element, code, requests=1, before=LISTENER):
        doc = Reply(before+element+AFTER,BASE,"text/html","","","")
        def respond(url,*a,**kw):
            if isinstance(code,Exception):
                raise code
            return Reply(code,url,"text/javascript","","","")
        with patch("browser.fetch",return_value=doc),patch("assets.fetch",side_effect=respond) as fetch, \
                patch("media.fetch") as film,closing(Session(BASE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual(fetch.call_count,requests)
            self.assertEqual(page["javascript"],"active")
            film.assert_not_called()
            return page["title"],page["scriptErrors"],[r["videoURL"] for r in page["runs"] if r.get("videoURL")]

    def test_parser_and_defer_order(self):
        for attrs,code,trace,errors in [
            ("",'record("external")',"external,load,after",0),
            ("defer",'record("external")',"after,external,load",0),
            ("",'throw new TypeError("caught")',"load,after",1),
            ("","","load,after",0),
            ("",ResponseRejected("status","blocked",status=404),"error,after",0),
            ("defer",OSError(),"after,error",0)]:
            with self.subTest(trace=trace,errors=errors):
                result=self.page(f'<script {attrs} src="/asset.js"></script>',code)
                self.assertEqual(result,("start,"+trace+",ready",errors,[BASE+"clip.mp4"] if "error" in trace else []))

    def test_denial_and_limit_do_not_grant_script_execution(self):
        for element,code,count in [
                ('<script src="https://elsewhere.test/no.js"></script>',"record('bad')",0),
                ('<script src="/large"></script>',ResponseRejected("file-limit","private"),1),
                ('<script src="/bad" integrity="sha256-'+"A"*43+'="></script>',b"record('bad')",1)]:
            with self.subTest(element=element):
                self.assertEqual(self.page(element,code,count),("start,error,after,ready",0,[BASE+"clip.mp4"]))

    def test_empty_src_queues_error_without_fetch_or_inline_execution(self):
        empty='<script src="">record("bad")</script>'
        for sibling,count,trace in [("",0,""),('<script src="/good"></script>',1,"load,")]:
            with self.subTest(sibling=sibling):
                self.assertEqual(self.page(sibling+empty,"",count),
                                 ("start,"+trace+"after,error,ready",0,[BASE+"clip.mp4"]))
        doc=Document(BASE)
        doc.feed(empty)
        doc.close()
        plan,_=scripts(doc,BASE,"compatible",None,allow_external=False)
        self.assertFalse(plan.resource_events)

    def test_identity_per_element_even_with_a_shared_response(self):
        item='<script src="/same"></script>'
        self.assertEqual(self.page(item*2,"record('ran')"),("start,ran,load,ran,load,after,ready",0,[]))
        for skipped in ['<script type="application/json" src="/no"></script>',
                        '<template>'+item+'</template>','<script nomodule src="/no"></script>']:
            self.assertEqual(self.page(skipped,"",0),("start,after,ready",0,[]))

    def test_notifications_do_not_evict_sources_or_expand_budgets(self):
        for n in (1,MAX_SCRIPT_COMMANDS-1,MAX_SCRIPT_COMMANDS):
            doc=Document(BASE)
            doc.feed('<script src="https://other.test/x"></script>'*30+'<script>1</script>'*n)
            doc.close()
            with patch("assets.fetch") as load:
                plan,_=scripts(doc,BASE,"compatible",None)
                load.assert_not_called()
            self.assertEqual(len(plan),n)
            self.assertEqual(sum(map(len,plan.resource_events.values())),
                             min(MAX_EXTERNAL_SCRIPTS,MAX_SCRIPT_COMMANDS-n))

    def test_inert_inline_classic_leaves_one_slot_for_a_denied_script_fallback(self):
        busy=LISTENER+'<script>1</script>'*(MAX_SCRIPT_COMMANDS-3)
        denied='<script src="https://elsewhere.test/no.js"></script>'
        for padding in ("/* build */", "// note\u2028;", "\ufeff ; /* end */ ;"):
            with self.subTest(padding=padding):
                result=self.page(denied,"",0,busy+"<script>"+padding+"</script>")
                self.assertEqual(result,("start,error,after,ready",0,[BASE+"clip.mp4"]))
        self.assertEqual(self.page(denied,"",0,busy+"<script>1</script>"),
                         ("start,after,ready",0,[]))

    def test_only_complete_inert_classics_are_skipped(self):
        sources=["/*/", "/*test*/record(1)/*more*/", "//x\u2028record(2)", "//x\u2029record(3)",
                 "/**/\x85", "/* unterminated", "/* comment */\nfunction f(){/*keep*/}"]
        doc=Document(BASE)
        doc.feed('<script type="module">/* module */</script>'+
                 ''.join('<script>'+s+'</script>' for s in sources))
        doc.close()
        plan,_=scripts(doc,BASE,"compatible",None)
        self.assertEqual(plan,[("s",s) for s in sources]+[("m","/* module */")])
