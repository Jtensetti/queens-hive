"""Inert script elements spend neither source bytes nor network slots."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_locked_classics import POLICY
from test_nonce_policy import ENGINE, SITE, TOKEN, reply
from browser import Session
from document import Document
from script import MAX_SCRIPT_BYTES, scripts


class ScriptEligibility(unittest.TestCase):
    def test_inert_elements_leave_room_for_search_at_exact_limit(self):
        body = """const field = document.createElement('input');
            field.type='search'; field.name='q'; document.body.appendChild(field);""".ljust(MAX_SCRIPT_BYTES)
        html = (f'<script nonce="{TOKEN}" language="VBScript">not JS</script>'
                f'<script nonce="{TOKEN}" language="xml" src="/ignored"></script>'
                f'<script nonce="{TOKEN}" for="window" event="onclick" src="/handler"></script>'
                f'<script nonce="{TOKEN}" type="\u00a0text/javascript" src="/space"></script>'
                f'<script nonce="wrong" language="JavaScript" src="/blocked"></script>'
                f'<script nonce="{TOKEN}" language="JavaScript">{body}</script>'
                f'<script nonce="{TOKEN}">x</script>')
        with patch("browser.fetch",return_value=reply(html,POLICY)), \
                patch("script.assets",return_value={}) as fetch, \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            page = session.render()
            fetch.assert_not_called()
            self.assertTrue(session.nonce_policy.locked_sinks)
            self.assertEqual(page["scriptErrors"],0)
            self.assertEqual([c["kind"] for c in page["controls"].values()],["search"])
            self.assertEqual(session.script_source_limit["used_bytes"],MAX_SCRIPT_BYTES)
            self.assertEqual(session.script_source_limit["needed_bytes"],1)

    def test_type_precedes_language_and_event_filter_requires_both_attributes(self):
        cases = [
            ('language="vbscript"',False), ('language="JavaScript1.2"',True),
            ('language="module"',False), ('language=""',True),
            ('language="xml" type=""',True), ('language="javascript" type="text/plain"',False),
            ('language="xml" type=" Text/JavaScript "',True),
            ('type="\u00a0text/javascript"',False), ('type="text/javascript\v"',False),
            ('for="window" event="onclick"',False), ('for="other" event="onload"',False),
            ('for=" WINDOW " event=" OnLoad() "',True), ('for="window" event="onload"',True),
            ('for="other"',True), ('event="onclick"',True),
        ]
        tree = Document(SITE)
        tree.feed("".join(f"<script {attrs}>{i}</script>" for i,(attrs,_) in enumerate(cases)))
        tree.close()
        plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(plan,[("s",str(i)) for i,(_,runs) in enumerate(cases) if runs])
