"""Only fixed runtime error categories may cross the page boundary."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_nonce_policy import ENGINE, SITE, TOKEN, reply
from browser import Session


class ScriptErrors(unittest.TestCase):
    def test_module_rejections_use_only_fixed_categories_and_do_not_run_getters(self):
        from document import Document
        from script import Realm, ScriptPlan
        tree=Document(SITE)
        tree.feed("<p>Test</p>")
        tree.close()
        for external in (False,True):
            sources=ScriptPlan()
            for code in ("await 0; privateMissing()",
                         "null.addEventListener('private',()=>{})",
                         """const e=new RangeError("private");
                            Object.defineProperty(e,"message",{get(){globalThis.leaked=true}});
                            throw e""",
                         "throw new Proxy(new TypeError(), {getPrototypeOf(){globalThis.leaked=true}})",
                         "await new Promise(()=>{})"):
                sources.append(("m",code))
                if external:
                    sources.module_paths[len(sources)]=f"/private{len(sources)}.js"
            sources.append(("s","if(globalThis.leaked) throw Error()"))
            with self.subTest(external=external), closing(Realm(ENGINE,SITE,tree,sources)) as realm:
                errors=realm.failed_source_details
                self.assertEqual(realm.failed_sources,[1,2,3,4,5])
                self.assertEqual([x.get("category") for x in errors],["reference","type","range",None,None])
                self.assertEqual(errors[1]["cause"],"null-receiver")
                self.assertNotIn("private",repr(errors).lower())

    def test_limit_flags_are_private_and_do_not_count_as_exceptions(self):
        from transport import ResponseRejected
        inline = f'<script nonce="{TOKEN}">1;</script>'
        external = f'<script nonce="{TOKEN}" src="/private.js"></script>'
        for html,phase,expected in [
                (inline,None,None),
                (inline+external,"status",None),
                (inline+external,"file-limit","file"),
                (inline+external,"shared-limit","total"),
                (inline*3,None,"total"),
                (inline*3+external,"file-limit","both"),
                (inline.replace("1;","12345;"),None,"file")]:
            with self.subTest(phase=phase,expected=expected), patch("script.MAX_SCRIPT_BYTES",4), \
                    patch("browser.fetch",return_value=reply(html)), \
                    patch("assets.fetch",side_effect=ResponseRejected(phase,"private")), \
                    closing(Session(SITE,"compatible",ENGINE)) as session:
                page=session.render()
                self.assertEqual(page.get("scriptSizeLimit"),expected)
                self.assertEqual(page["scriptErrors"],0)
                self.assertNotIn("private",repr(page))

    def test_native_cause_is_private_and_never_guessed_for_locked_dom(self):
        from test_locked_classics import POLICY
        from real_sites import media_entry
        html = f"""<script nonce="{TOKEN}">
            try {{ null.privateField }} catch (e) {{
                if ("cause" in e || "qh_type_cause" in e) throw Error();
                throw e;
            }}</script>
            <script nonce="{TOKEN}">document.createElement("div").innerHTML="private";</script>"""
        with patch("browser.fetch",return_value=reply(html,POLICY)):
            row=media_entry(SITE)
        self.assertTrue(row["locked_sinks"])
        self.assertEqual([(r["category"],r.get("cause")) for r in row["failures"]],
                         [("type","null-receiver"),("type",None)])
        self.assertNotIn("private",repr(row).lower())

    def test_receiver_operations_are_native_bounded_and_content_free(self):
        from real_sites import media_entry
        scripts = [
            "let target; target.addEventListener('private',()=>{})",
            "null['play']()",
            "target[2]",
            "target.src='private'",
            r"target['play\u0000private']",
            "target[Symbol('private')]",
            "target['private'.repeat(500)]",
            "throw Object.assign(new TypeError(), {operation:'media', qh_member:1})",
            """let first;
               try { target.classList } catch(e) { first=e; }
               try { target.length } catch(e) {}
               Object.defineProperty(first,'operation',{get(){throw Error('private')}});
               throw first;""",
            "target[{toString(){throw Error('private')}}]",
        ]
        markup=''.join(f'<script nonce="{TOKEN}">{s}</script>' for s in scripts)
        with patch("browser.fetch",return_value=reply(markup)):
            row=media_entry(SITE)
        self.assertEqual([(r.get("access"),r.get("operation")) for r in row["failures"]],[
            ("read","events"),("read","media"),("read","index"),("write","media"),
            ("read","other"),("read","other"),("read","other"),(None,None),
            ("read","presentation"),("read","other")])
        self.assertNotIn("private",repr(row).lower())

    def test_native_causes_belong_to_the_thrown_error(self):
        scripts = [
            "document.missingPrivateMethod()",
            "new document.missingPrivateMethod()",
            "new (()=>{})()",
            "null.privateField",
            "let key='privateField'; (void 0)[key]",
            "let empty=null; empty.privateField=1",
            "'use strict'; Object.freeze({privateField:0}).privateField=1",
            "try { null.privateField } catch(e) {} throw new TypeError('not a function')",
            "throw Object.assign(new TypeError(), {cause:'read-only', qh_type_cause:1})",
            """let first;
               try { (void 0).privateField } catch(e) { first=e; }
               try { document.missingPrivateMethod() } catch(e) {}
               Object.defineProperty(first,'message',{get(){document.title='leak';}});
               Object.defineProperty(first,'cause',{get(){document.title='leak';}});
               Object.defineProperty(first,'stack',{get(){document.title='leak';}});
               throw first;""",
            "throw new Proxy(first,{getPrototypeOf(){document.title='leak';}})",
            "throw new TypeError('private')",
            "if(document.title!=='OK') throw Error(); document.title='Continued'",
        ]
        markup='<title>OK</title>'+''.join(f'<script nonce="{TOKEN}">{s}</script>' for s in scripts)
        with patch("browser.fetch",return_value=reply(markup)), closing(Session(SITE,"compatible",ENGINE)) as session:
            page=session.render()
            failures=session.realm.failed_source_details
            self.assertEqual((page["title"],page["scriptErrors"]),("Continued",12))
            self.assertEqual([f.get("cause") for f in failures],[
                "not-callable","not-constructor","not-constructor","null-receiver",
                "undefined-receiver","null-receiver","read-only",None,None,"undefined-receiver",None,None])
            self.assertNotIn("private",repr(failures).lower())

    def test_classic_error_classes_do_not_read_page_properties(self):
        scripts = [
            """const problem=new TypeError('private');
               Object.defineProperty(problem,'name',{get(){document.title='leak';}});
               Object.defineProperty(problem,'message',{get(){document.title='leak';}});
               globalThis.TypeError=Error;
               throw problem;""",
            "nonexistentPrivateGlobal()",
            "let a = ;",
            "throw new RangeError('private')",
            "throw new Proxy(new Error(),{getPrototypeOf(){document.title='leak';return null;}})",
            "throw undefined",
            "if(document.title!=='OK')throw Error('getter'); document.title='Continued'",
        ]
        markup='<title>OK</title>'+''.join(f'<script nonce="{TOKEN}">{s}</script>' for s in scripts)
        with patch("browser.fetch",return_value=reply(markup)), closing(Session(SITE,"compatible",ENGINE)) as session:
            page=session.render()
            failures=session.realm.failed_source_details
            self.assertEqual((page["title"],page["scriptErrors"]),("Continued",6))
            self.assertEqual([f.get("category") for f in failures],
                             ["type","reference","syntax","range",None,None])
            self.assertNotIn("private",repr(failures).lower())
            self.assertEqual(session.realm.failed_sources,[1,2,3,4,5,6])
