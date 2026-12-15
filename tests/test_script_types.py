"""HTML script classification is separate from network response type checks."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_locked_classics import POLICY
from test_script_integrity import response, sri, tag
from test_nonce_policy import ENGINE, SITE, TOKEN, reply
from browser import Session
from document import Document
from script import scripts
from transport import Reply


class ScriptTypes(unittest.TestCase):
    def test_classic_and_module_execution_order(self):
        # The nomodule flag suppresses classic fallbacks, not modules.
        attributes = [
            "", "nomodule", 'nomodule type="module"', 'type="module"',
            'type="module" for="x" event="x"', 'type="module" for="x" event="x" nomodule',
            'type="text/javascript1.0"', 'type="text/javascript1.5"', 'type="text/javascript1.6"',
            'type="text/jscript"', 'type="text/livescript"', 'type="application/x-ecmascript"',
            'type="text/x-ecmascript"', 'type="text/x-javascript"', 'type="text/javascript; charset=utf-8"',
            'type="text/JavascRIPT" nomodule', 'type="text/javascript" async nomodule',
            'type="application/xml"', 'type="text/JavaScript1.1"', 'type="text/javascript1.2"',
            'type="text/javascript1.3"', 'type="text/javascript1.4"', 'type="application/jscript"',
        ]
        markup = "".join(f'<script {a}>document.title+="{i},"</script>' for i,a in enumerate(attributes))
        with patch("browser.fetch",return_value=Reply(markup,SITE,"text/html","","","")), \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual(page["scriptErrors"],0)
            self.assertEqual(page["title"],"0,6,7,9,10,11,12,13,18,19,20,21,2,3,4,5,")

    def test_classic_and_module_phase_limits(self):
        tree = Document(SITE)
        tree.feed('<script nomodule src="/fallback"></script>'
                  '<script type="module" nomodule>mnop</script>'
                  '<script type="text/jscript">abcd</script>'
                  '<script type="text/x-javascript">x</script>'
                  '<script type="module">y</script>')
        tree.close()
        with patch("script.assets") as request, patch("script.MAX_SCRIPT_BYTES",4):
            plan,_ = scripts(tree,SITE,"compatible",None)
        request.assert_not_called()
        self.assertEqual(plan,[("s","abcd"),("m","mnop")])
        self.assertEqual(plan.source_limit,dict(candidate=3,kind="s",external=False,
                         phase="transient",used_bytes=4,needed_bytes=1,max_bytes=4))

    def test_locked_page_keeps_nonce_and_module_restrictions(self):
        markup = (f'<script nonce="{TOKEN}" type="module" nomodule src="/blocked"></script>'
                  '<script nonce="wrong" type="text/jscript" src="/wrong"></script>'
                  f'<script nonce="{TOKEN}" type="application/x-ecmascript">'
                  'const field=document.createElement("input"); field.type="search";'
                  'document.body.appendChild(field);</script>')
        with patch("browser.fetch",return_value=reply(markup,POLICY)), \
                patch("script.assets") as request, closing(Session(SITE,"compatible",ENGINE)) as session:
            page = session.render()
            request.assert_not_called()
            self.assertEqual([c["kind"] for c in page["controls"].values()],["search"])
            self.assertTrue(session.nonce_policy.locked_sinks)

    def test_legacy_html_type_cannot_expand_response_types_or_bypass_integrity(self):
        code = b"document.title='ready'"
        for mime,data,expected in [("text/javascript",code,[("s",code.decode())]),
                                   ("text/jscript",code,[]), ("text/javascript",code+b" ",[])]:
            with self.subTest(mime=mime,data=data):
                tree = Document(SITE)
                tree.feed(tag(sri(code),extra='type="text/jscript"'))
                tree.close()
                with patch("assets.context",return_value=object()), \
                        patch("transport._exchange",return_value=response(data,media=mime)) as request:
                    plan,_ = scripts(tree,SITE,"compatible",None)
                request.assert_called_once()
                self.assertEqual(plan,expected)
