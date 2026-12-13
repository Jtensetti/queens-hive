"""A hash in markup must never substitute for the document policy."""
from contextlib import closing
import unittest
from unittest.mock import patch
from test_page import ENGINE
from test_script_integrity import SITE, CODE, tag, sri, response
from browser import Session
from transport import Reply

SELF = "script-src 'self'"
PIN = tag(sri(CODE))
HTML = "<p>Stängt</p>"


class PinnedScripts(unittest.TestCase):
    def run_page(self, markup, *policies, address=SITE, data=CODE, disabled=False, **kwargs):
        reply = Reply(HTML+markup,address,"text/html","","","",True,policies or (SELF,))
        with patch("browser.fetch",return_value=reply) as navigation, \
                patch("assets.context",return_value=object()), \
                patch("transport._exchange",side_effect=lambda *a: response(data,**kwargs)) as requests, \
                closing(Session(address,"compatible",ENGINE,block_js=disabled)) as session:
            page = session.render()
            navigation.assert_called_once()
            if session.realm:
                with self.assertRaises(ValueError):
                    session.evaluate("1")
            return page["javascript"], requests.call_count, [r["data"] for r in page["runs"] if r["kind"]=="text"]

    def test_explicit_self_and_exact_https_host_intersection(self):
        for directive in ("script-src library.test","script-src-elem https://LIBRARY.test",
                          "script-src 'none'; script-src-elem library.test:443",
                          "default-src 'self'; style-src 'unsafe-inline'"):
            with self.subTest(directive=directive):
                self.assertEqual(self.run_page(PIN,SELF,directive),("active",1,["Öppet"]))
        self.assertEqual(self.run_page(PIN,"script-src https://library.test:8080",
                                      address="https://library.test:8080/"),("active",1,["Öppet"]))

    def test_block_before_loading_any_bytes(self):
        for rule in ("script-src 'none'", "script-src 'self'; script-src-elem 'none'",
                     "script-src 'self' 'strict-dynamic'", "script-src 'STRICT-DYNAMIC' library.test",
                     "script-src 'self' 'nonce-YQ=='", "script-src 'sha256-YQ==' 'self'",
                     "script-src 'self'; sandbox", "script-src 'self'; script-src 'none'",
                     "script-src 'unsafe-inline'", "script-src https:", "script-src *",
                     "script-src http://library.test", "script-src library.test:8443",
                     "script-src library.test/path/", "script-src other.test", "img-src 'self'"):
            with self.subTest(rule=rule):
                self.assertEqual(self.run_page(PIN,SELF,rule),("blocked-csp",0,["Stängt"]))
        self.assertEqual(self.run_page(PIN,"script-src library.test",address="https://library.test:8080/"),
                         ("blocked-csp",0,["Stängt"]))
        self.assertEqual(self.run_page(PIN,disabled=True)[1],0)

    def test_reject_ambiguous_or_unpinned_tags_and_opaque_contexts(self):
        for markup in ('<script src="/app.js"></script>',tag(sri(CODE),extra='nonce="wrong"'),
                       tag(sri(CODE),extra='src="/duplicate"'),tag(sri(CODE),extra='integrity="bad"'),
                       tag('bogus'),tag(sri(CODE),'https://other.test/x.js'),
                       tag(sri(CODE),'https://u@library.test/x.js'),tag(sri(CODE),'http://library.test/x.js'),
                       '<template>'+PIN+'</template>','<meta http-equiv="Content-Security-Policy" content="script-src *">'+PIN,
                       '<base href="https://other.test/">'+PIN):
            with self.subTest(markup=markup):
                self.assertEqual(self.run_page(markup),("blocked-csp",0,["Stängt"]))

    def test_byte_checks_redirects_and_no_fallback_to_inline(self):
        markup = PIN+'<script>document.querySelector("p").textContent="Wrong";</script>'
        for options in ({"data":CODE+b"!"},{"status":206},{"media":"text/plain"},
                        {"status":302,"location":"https://other.test/app.js"}):
            self.assertEqual(self.run_page(markup,**options),("blocked-csp",1,["Stängt"]))
        self.assertEqual(self.run_page(markup,"script-src 'self' 'unsafe-inline'"),("active",1,["Öppet"]))

    def test_second_origin_module_opens_the_real_form_in_a_restricted_realm(self):
        source = b"""const b=document.querySelector('button'), f=document.querySelector('form');
            b.addEventListener('click',()=>{f.inert=false; b.setAttribute('aria-expanded','true')});
            try { Function("return 1")(); document.title="Wrong" } catch { document.title="Safe" }"""
        markup = ('<button type="button" aria-controls="panel">Search</button>'
                  '<form inert id="panel" action="/find"><input name="q" type="search"><button>Go</button></form>'
                  +tag(sri(source),extra='type="module"'))
        addr = "https://museum.test/"
        policy = "script-src museum.test; connect-src 'none'; form-action 'self'"
        reply = Reply(markup,addr,"text/html","","","",True,(policy,))
        with patch("browser.fetch",return_value=reply) as navigate,patch("assets.context",return_value=object()), \
                patch("transport._exchange",return_value=response(source)), \
                closing(Session(addr,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual(page["title"],"Safe")
            self.assertEqual(page["controls"],{})
            trigger, = [r for r in page["runs"] if r["data"]=="Search"]
            self.assertGreaterEqual(trigger["target"],0)
            opened = session.click(trigger["target"])
            self.assertEqual([x["name"] for x in opened["controls"].values()],["q"])
            self.assertEqual(len(opened["submitTargets"]),1)
            navigate.assert_called_once()

    def test_verified_only_batch_keeps_the_same_total_download_and_execution_budgets(self):
        bundle = "".join(tag(sri(CODE),f"/{n}.js") for n in range(25))
        self.assertEqual(self.run_page(bundle),("active",24,["Öppet"]))
        large = CODE+b" "*(128*1024)
        self.assertEqual(self.run_page(tag(sri(large)),data=large),("blocked-csp",1,["Stängt"]))
