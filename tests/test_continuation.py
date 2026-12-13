"""A blank redirect document may offer one explicit, verified navigation action."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from transport import Reply

ENGINE=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
START="https://search.test/link/out"
TARGET="https://library.test/books/?first=1&last=2"
META='<meta http-equiv="Refresh" content="0; URL=https://library.test/books/?first=1&amp;last=2">'


class Continuation(unittest.TestCase):
    def page(self,source,*,block=True,policies=()):
        with patch("browser.fetch",return_value=Reply(source,START,"text/html","","","",bool(policies),policies)) as network:
            s=Session(START,"compatible",ENGINE,block_js=block)
            self.addCleanup(s.close)
            page=s.render()
            self.assertEqual(network.call_count,1)
            self.assertEqual(page["address"],START)
            self.assertNotIn("follow",page)
            return page

    def test_noscript_alternative_when_disabled(self):
        p=self.page("<script>throw 1</script><noscript>"+META+"</noscript>")
        self.assertEqual(p.get("continuation"),TARGET)
        links=[row for row in p["runs"] if row["href"]]
        self.assertEqual([(r["href"],r["target"]) for r in links],[(TARGET,-1)])
        self.assertIn("library.test",links[0]["data"])

    def test_script_policy_not_bypassed_by_link(self):
        p=self.page("<script>throw 1</script><noscript>"+META+"</noscript>",
                    policies=("default-src 'none'; script-src 'none'; base-uri 'none'",),block=False)
        self.assertEqual(p["javascript"],"blocked-csp")
        self.assertEqual(p.get("continuation"),TARGET)
        for policy in ("sandbox","navigate-to 'none'","unrecognized 'none'"):
            self.assertIsNone(self.page(META,policies=("default-src 'self'",policy)).get("continuation"))

    def test_live_top_level_location_replace(self):
        p=self.page(f'<script>window.parent.location.replace("{TARGET}")</script><noscript>'+META+"</noscript>",block=False)
        self.assertEqual(p["scriptErrors"],0)
        self.assertEqual(p.get("continuation"),TARGET)
        self.assertIsNone(self.page("<noscript>"+META+"</noscript>",block=False).get("continuation"))

    def test_resolve_relative_and_reject_invalid(self):
        def meta(ref):
            return f'<meta http-equiv="refresh" content="0;url={ref}">'
        self.assertEqual(self.page(meta("../article")).get("continuation"),"https://search.test/article")
        for ref in (START,"#part","javascript:alert(1)","data:,hello","file:///tmp/x","http://test.invalid/",
                    "https://a:b@library.test/","https://library.test:0","https://[","https://bad host/"):
            self.assertIsNone(self.page(meta(ref)).get("continuation"),ref)

    def test_decline_content_conflicts_delays_and_restrictions(self):
        for markup in (META+"<p>Verify</p>",META+"<input type='search'>","<template>"+META+"</template>",
                       META.replace("0;","20;"),META+META,'<meta http-equiv="refresh" content="0">',
                       '<meta http-equiv="Content-Security-Policy" content="sandbox">'+META):
            self.assertIsNone(self.page(markup).get("continuation"),markup)
        self.assertIsNone(self.page(META,policies=("sandbox",)).get("continuation"))
