"""Probe declarations before relying on them in a search component."""
from contextlib import closing
import unittest
from unittest.mock import patch
from test_page import ENGINE
from transport import Reply
from browser import Session

SITE="https://library.test/"


class Supports(unittest.TestCase):
    def render(self,code,policy=False):
        markup='''<!doctype html><meta charset="utf-8"><title>Missing</title>
            <style>:root{--accent:#176312}.result{color:var(--accent)}</style>
            <main><p class="result">Library</p></main>
            <script nonce="Y29kZQ==">'''+code+'</script>'
        headers=("script-src 'nonce-Y29kZQ==';connect-src 'none'",) if policy else ()
        response=Reply(markup,SITE,'text/html','','','',policy,headers)
        with patch("browser.fetch",return_value=response) as nav,closing(Session(SITE,"compatible",ENGINE)) as s:
            page=s.render()
            nav.assert_called_once()
            self.assertEqual(page["scriptErrors"],0)
            self.assertEqual(s.fetch_count,0)
            return page

    def test_feature_detection_and_painted_result(self):
        for restricted in (False,True):
            page=self.render("""
                if (window.CSS && CSS.supports("(--a: 0)") && CSS.supports("--accent","#176312") &&
                    CSS.supports(" (color: var(--accent)) ") && CSS.supports("display","flex"))
                    document.title="Ready";
                else fetch("/fallback");
            """,restricted)
            self.assertEqual(page["title"],"Ready")
            self.assertEqual([r["color"] for r in page["runs"] if r["data"]=="Library"],["#176312"])

    def test_unknown_or_malformed_declarations_do_not_enable_code(self):
        page=self.render("""
            const checks=[["display","masonry"],["color","var()"],["(unknown: flex)"],["(--a: 0"],
                ["--a","0; color:red"],["(--: 1)"],["(--a: 0 !important)"],
                ["--foo","x".repeat(129)],["(color: var(--a)) or (display: grid)"]];
            let rejected=false;
            try { CSS.supports() } catch(e) { rejected=e instanceof TypeError }
            if (rejected && checks.every(args=>CSS.supports(...args)===false)) document.title="OK"
        """)
        self.assertEqual(page["title"],"OK")
