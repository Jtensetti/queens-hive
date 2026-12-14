"""CSP-authorized data declarations never grant ambient script execution."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import Document, ENGINE
from browser import Session
from csp import NoncePolicy
from script import scripts
from transport import Reply

URL="https://example.test/"
ALLOW="script-src 'unsafe-inline' 'self'"
DATA='var settings = {"count":42,"terms":["å",true,null]};'


class InlineData(unittest.TestCase):
    def plan(self,source=DATA,policy=ALLOW,*,attrs="",second=None):
        tree=Document(URL)
        tree.feed(f"<script {attrs}>{source}</script>")
        tree.close()
        headers=[policy]+([second] if second else [])
        policy=NoncePolicy.from_headers(headers,tree)
        self.assertIsNotNone(policy)
        with patch("script.assets",side_effect=AssertionError("unexpected external request")):
            plan,handlers=scripts(tree,URL,"strict",None,policy=policy)
        self.assertFalse(handlers)
        return plan

    def test_explicit_inline_permission_only_for_literal_data(self):
        for policy in [ALLOW,"script-src-elem 'unsafe-inline'; script-src 'none'",
                       "default-src 'unsafe-inline'; style-src 'unsafe-inline'"]:
            with self.subTest(policy=policy):
                plan=self.plan(policy=policy,second="img-src 'self'")
                self.assertEqual(len(plan),1)
                self.assertEqual(plan[0][0],"j")
        for guard in ("script-src 'self'", "script-src-elem 'none'", "script-src 'unsafe-inline' 'none'",
                      "script-src 'unsafe-inline' 'NONCE-Y29kZQ=='",
                      "script-src 'sha256-AAAA' 'unsafe-inline'", "script-src 'unsafe-inline' 'strict-dynamic'"):
            with self.subTest(guard=guard):
                self.assertEqual(self.plan(second=guard),[])

    def test_skip_nonliteral_or_ambiguous_elements_as_a_unit(self):
        for attrs in ('nonce=""','src=""','src="https://other.test/x.js"','type="module"',
                      'type="application/json"','integrity="x"','onload="run()"',
                      'id="a" id="b"','nomodule','async'):
            with self.subTest(attrs=attrs):
                self.assertEqual(self.plan(attrs=attrs),[])
        for source in (DATA+'fetch("/other")', DATA+DATA, DATA+"var b=load();",
                       DATA.rstrip(";")+"var b={};", "window.data = {};", "var bad = load();",
                       "".join(f"var a{i}={{}};" for i in range(9)),
                       'var cfg={"list":['+"0,"*2048+"1]}",
                       "var bad = {a:1};", "var this = {};", "var settings = [];",
                       'var cfg={"first":true,"first":false}', r'var cfg={"x":1,"\u0078":2}',
                       'var cfg={"entries":[{"__proto__":{}}]}', 'var cfg={"x":Infinity}',
                       'var cfg={"x":NaN}', 'var cfg={"x":1e999}', 'var cfg={"x":1}; // comment',
                       'var cfg={"x":'+('['*70)+(']'*70)+'}', 'var cfg={"x":"'+'x'*65536+'"}'):
            with self.subTest(prefix=source[:60]):
                self.assertEqual(self.plan(source),[])

    def test_document_order_and_readable_data_without_page_eval(self):
        before="""window.log=[typeof settings];
            Object.defineProperty(globalThis,"collision",{set(){log.push("setter")}});
            Object.defineProperty=()=>log.push("define");
            JSON.parse=()=>log.push("parse");"""
        after="""log.push(settings.count,settings.terms[0],settings.terms[1],settings.terms[2]===null,
                         locale.label,typeof untouched);
            document.title=log.join("/");"""
        markup=(f'<script src="/before.js"></script><script id="config">{DATA}\n'
                'var locale = {"label":"sv"}</script>'
                '<script>var untouched = {}; var collision = {"v":"bad"};</script>'
                '<script>document.title="wrong";fetch("/unwanted");</script>'
                '<script src="/after.js"></script><p>Results</p>')
        reply=Reply(markup,URL,"text/html","","","",True,(ALLOW,))
        with patch("browser.fetch",return_value=reply) as navigation, \
                patch("script.assets",side_effect=lambda refs,*a,**kw:{
                    k:before if src=="/before.js" else after for k,src in refs
                }), closing(Session(URL,"strict",ENGINE)) as session:
            self.assertEqual(session.status,"active")
            self.assertEqual(session.render()["title"],"undefined/42/å/true/true/sv/undefined")
            self.assertEqual(session.fetch_count,0)
            self.assertEqual(session.realm.errors,0)
            with self.assertRaises(ValueError):
                session.evaluate("1")
            navigation.assert_called_once()
