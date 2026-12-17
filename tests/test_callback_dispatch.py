"""Object listeners look up handleEvent at delivery, not registration."""
from contextlib import closing
from unittest import TestCase
from unittest.mock import patch

from test_nonce_policy import ENGINE, SITE
from browser import Session
from transport import Reply
from real_sites import media_entry


class CallbackDispatch(TestCase):
    def page(self, script):
        html = '<title>start</title><video controls><source id="slot"></video><script>'+script+'</script>'
        with patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            return session.render()

    def test_late_object_listener_and_function_with_shadowed_call(self):
        page = self.page("""
            const obj = {};
            document.addEventListener("DOMContentLoaded", obj);
            obj.handleEvent = function(e) {
                if(this===obj && e.currentTarget===document) document.getElementById("slot").src="/a.mp4";
            };
            function loaded() { if(this===document) document.title = "ready"; }
            loaded.call = null;
            document.addEventListener("DOMContentLoaded",loaded);
        """)
        self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],[SITE+"a.mp4"])
        self.assertEqual((page["title"],page["scriptErrors"]),("ready",0))

    def test_removal_never_reads_getter_and_once_is_removed_before_reentry(self):
        page = self.page("""
            let reads=0;
            const obj={get handleEvent(){reads++; document.dispatchEvent(new Event('once')); return ()=>{};}};
            document.addEventListener('once', obj, {once:true});
            document.dispatchEvent(new Event('once'));
            document.addEventListener('unused', obj);
            document.removeEventListener('unused', obj);
            document.title=String(reads);
        """)
        self.assertEqual((page["title"],page["scriptErrors"]),("1",0))

    def test_throwing_getter_does_not_skip_later_listeners_or_expose_content(self):
        html = """<script>
            const obj = {get handleEvent(){return (void 0).privateName}};
            document.addEventListener("DOMContentLoaded",obj);
            document.addEventListener("DOMContentLoaded",()=>
                document.body.appendChild(document.createElement("video")));
            </script>"""
        with patch("browser.fetch",return_value=Reply('<html><body>'+html+'</body></html>',SITE,"text/html","","","")):
            result = media_entry(SITE)
        self.assertEqual((result["errors"],result["failures"],result["videos"]),(1,[],1))
        self.assertEqual(result["first_callback_error"],dict(phase="dom-ready",cause="undefined-receiver",
                                                           access="read",operation="other"))
        self.assertNotIn("privateName",repr(result))

    def test_ready_failure_identifies_only_standard_member_group(self):
        for expression,access,group in [("null.addEventListener","read","events"),
                                        ("null.src='privateName'","write","media")]:
            with self.subTest(expression=expression):
                html='<script>document.addEventListener("DOMContentLoaded",()=>{'+expression+'});</script>'
                with patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")):
                    result=media_entry(SITE)
                self.assertEqual(result["first_callback_error"],
                                 dict(phase="dom-ready",cause="null-receiver",access=access,operation=group))
                self.assertNotIn("privateName",repr(result))

    def test_lookup_context_is_local_to_one_listener(self):
        for expression,expected in [
                ('document.getElementById("privateName")',"id-miss"),
                ('document.querySelector(".privateName")',"selector-miss"),
                ('(document.querySelector("body"),null)',"selector-hit"),
                ('null',None)]:
            html = """<html><body><script>
                document.addEventListener("DOMContentLoaded",()=>document.getElementById("privateName"));
                document.addEventListener("nested",()=>document.querySelector("body"));
                document.addEventListener("DOMContentLoaded",()=>{
                    const node=EXPR;
                    document.dispatchEvent(new Event("nested"));
                    node.addEventListener("privateName",()=>{});
                });
                </script></body></html>""".replace("EXPR",expression)
            with self.subTest(expression=expression), patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")):
                result=media_entry(SITE)
                error=result["first_callback_error"]
                self.assertEqual(error["operation"],"events")
                self.assertEqual(error.get("last_lookup"),expected)
                self.assertNotIn("privateName",repr(result))

    def test_missing_id_reports_only_bounded_lifecycle_category(self):
        cases = [
            ('<div id="privateParser"></div>',
             'document.getElementById("privateParser").remove()', "privateParser", "parser"),
            ('',
             'const n=document.createElement("div"); n.id="privateScript"; '
             'document.body.appendChild(n); n.remove()', "privateScript", "script"),
            ('', '', "privateUnseen", "unseen"),
        ]
        for markup,setup,identifier,history in cases:
            html = f'''<html><body>{markup}<script>
                {setup};
                document.addEventListener("DOMContentLoaded",()=>
                    document.getElementById("{identifier}").addEventListener("click",()=>{{}}));
                </script></body></html>'''
            with self.subTest(history=history), \
                    patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")):
                result=media_entry(SITE)
                self.assertEqual(result["first_callback_error"],
                    dict(phase="dom-ready",cause="null-receiver",access="read",operation="events",
                         last_lookup="id-miss",id_history=history))
                self.assertNotIn(identifier,repr(result))

    def test_custom_event_and_exception_properties_remain_private(self):
        html = """<script>
            if ("__qhErrorClass" in globalThis) throw Error();
            document.addEventListener("privateName",()=>{
                const e=new ReferenceError("privateName");
                Object.defineProperty(e,"message",{get(){document.title="leak";}});
                throw e;
            });
            document.dispatchEvent(new Event("privateName"));
            if(document.title==="leak")throw Error();
            </script>"""
        with patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")):
            result=media_entry(SITE)
        self.assertEqual(result["first_callback_error"],dict(phase="event",cause="ReferenceError"))
        self.assertEqual(result["failures"],[])
        self.assertNotIn("privateName",repr(result))
