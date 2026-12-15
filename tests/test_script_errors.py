"""Only fixed runtime error categories may cross the page boundary."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_nonce_policy import ENGINE, SITE, TOKEN, reply
from browser import Session


class ScriptErrors(unittest.TestCase):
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
