"""A hash in markup must never substitute for the document policy."""
from contextlib import closing
import unittest
from unittest.mock import Mock, patch
from test_page import ENGINE
from test_script_integrity import SITE, CODE, tag, sri, response
from browser import Session
from transport import Reply

SELF = "script-src 'self'"
PIN = tag(sri(CODE))
HTML = "<p>Stängt</p>"


class PinnedScripts(unittest.TestCase):
    def run_page(self, markup, *policies, address=SITE, data=CODE, disabled=False,
                 headerless=False, **kwargs):
        response_policies = () if headerless else policies or (SELF,)
        reply = Reply(HTML+markup,address,"text/html","","","",
                      bool(response_policies),response_policies)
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
                          "default-src 'self'; style-src 'unsafe-inline'",
                          "script-src 'self' 'nonce-YQ=='", "script-src 'sha256-YQ==' 'self'"):
            with self.subTest(directive=directive):
                self.assertEqual(self.run_page(PIN,SELF,directive),("active",1,["Öppet"]))
        self.assertEqual(self.run_page(PIN,"script-src https://library.test:8080",
                                      address="https://library.test:8080/"),("active",1,["Öppet"]))

    def test_origin_and_nonce_are_applied_per_element(self):
        source = b'document.querySelector("p").textContent+=" Source";'
        markup = ('<script nonce="Y29kZQ==">document.querySelector("p").textContent+=" Nonce"</script>'
                  '<script>document.querySelector("p").textContent="Wrong"</script>'
                  '<script src="/plain.js"></script>')
        mixed = "script-src 'nonce-Y29kZQ==' 'self'; connect-src 'none'"
        self.assertEqual(self.run_page(markup,mixed,data=source),
                         ("active",1,["Stängt Nonce Source"]))
        wrong_nonce='<script src="/plain.js" nonce="wrong"></script>'
        self.assertEqual(self.run_page(wrong_nonce,mixed,data=source),
                         ("active",1,["Stängt Source"]))
        self.assertEqual(self.run_page(wrong_nonce,
                                      "script-src 'nonce-Y29kZQ==' 'self' 'strict-dynamic'",data=source),
                         ("blocked-csp",0,["Stängt"]))
        for policies in ((mixed,"script-src 'nonce-Y29kZQ=='"),
                         ("script-src 'nonce-Y29kZQ==' 'self' 'strict-dynamic'",)):
            with self.subTest(policies=policies):
                self.assertEqual(self.run_page(markup,*policies,data=source),
                                 ("active",0,["Stängt Nonce"]))

    def test_supported_meta_policy_keeps_the_explicit_header_grant(self):
        plain='<script src="/app.js"></script>'
        upgrade='<meta http-equiv="Content-Security-Policy" content="upgrade-insecure-requests">'
        self.assertEqual(self.run_page(upgrade+plain,"script-src library.test"),
                         ("active",1,["Öppet"]))
        self.assertEqual(self.run_page(upgrade+plain,headerless=True),
                         ("active",1,["Öppet"]))
        cross='<script src="https://cdn.test/app.js"></script>'
        self.assertEqual(self.run_page(upgrade+cross,headerless=True),
                         ("blocked-csp",0,["Stängt"]))
        inline=f'<script>{CODE.decode()}</script>'
        self.assertEqual(self.run_page(upgrade+inline,headerless=True),
                         ("active",0,["Öppet"]))
        unknown=('<meta http-equiv="Content-Security-Policy" '
                 'content="upgrade-insecure-requests; unknown-directive x">')
        self.assertEqual(self.run_page(unknown+plain,headerless=True),
                         ("blocked-csp",0,["Stängt"]))
        inert='<template><meta http-equiv="Content-Security-Policy" content="script-src none"></template>'
        self.assertEqual(self.run_page(inert+plain,SELF),("active",1,["Öppet"]))
        blocked='<meta http-equiv="Content-Security-Policy" content="script-src none">'
        self.assertEqual(self.run_page(blocked+plain,SELF),("blocked-csp",0,["Stängt"]))

    def test_block_before_loading_any_bytes(self):
        for rule in ("script-src 'none'", "script-src 'self'; script-src-elem 'none'",
                     "script-src 'self' 'strict-dynamic'", "script-src 'STRICT-DYNAMIC' library.test",
                     "script-src 'self'; sandbox", "script-src 'self'; script-src 'none'",
                     "script-src 'unsafe-inline'", "script-src https:", "script-src *",
                     "script-src http://library.test", "script-src library.test:8443",
                     "script-src library.test/path/", "script-src other.test"):
            with self.subTest(rule=rule):
                self.assertEqual(self.run_page(PIN,SELF,rule),("blocked-csp",0,["Stängt"]))
        self.assertEqual(self.run_page(PIN,SELF,"img-src 'self'"),("active",1,["Öppet"]))
        self.assertEqual(self.run_page(PIN,"script-src library.test",address="https://library.test:8080/"),
                         ("blocked-csp",0,["Stängt"]))
        self.assertEqual(self.run_page(PIN,disabled=True)[1],0)

    def test_reject_ambiguous_or_unpinned_tags_and_opaque_contexts(self):
        for markup in (tag(sri(CODE),extra='src="/duplicate"'),tag(sri(CODE),extra='integrity="bad"'),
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

    def test_source_only_element_keeps_url_and_response_guards(self):
        plain='<script src="/app.js"></script>'
        self.assertEqual(self.run_page(plain),("active",1,["Öppet"]))
        for markup in ('<script src="https://other.test/app.js"></script>',
                       '<script src="http://library.test/app.js"></script>',
                       '<script src="https://library.test:8443/app.js"></script>',
                       '<script src="https://u@library.test/app.js"></script>',
                       '<base href="https://other.test/">'+plain):
            with self.subTest(markup=markup):
                self.assertEqual(self.run_page(markup),("blocked-csp",0,["Stängt"]))
        for options in ({"status":206},{"media":"text/plain"},
                        {"status":302,"location":"https://other.test/app.js"}):
            with self.subTest(options=options):
                self.assertEqual(self.run_page(plain,**options),("blocked-csp",1,["Stängt"]))

    def test_explicit_cross_origin_classic_is_credentialless_and_path_bound(self):
        classic='<script src="https://cdn.test/scripts/app.js"></script>'
        policy="script-src https://cdn.test/scripts/"
        self.assertEqual(self.run_page(classic,policy),("active",1,["Öppet"]))
        for markup,rule in (
                ('<script src="https://cdn.test/scripts-evil/app.js"></script>',policy),
                (classic,"script-src https://cdn.test/other/"),
                (classic,(policy,"script-src https://other.test/scripts/"))):
            policies=(rule,) if isinstance(rule,str) else rule
            with self.subTest(markup=markup,policies=policies):
                self.assertEqual(self.run_page(markup,*policies),("blocked-csp",0,["Stängt"]))

        for extra in ('type="module"','crossorigin','integrity="'+sri(CODE)+'"'):
            markup=f'<script src="https://cdn.test/scripts/app.js" {extra}></script>'
            with self.subTest(extra=extra):
                self.assertEqual(self.run_page(markup,policy),("blocked-csp",0,["Stängt"]))

        # A redirect is rechecked before a second request. Crownboard is
        # intentionally stricter than CSP3 here and keeps the source path.
        self.assertEqual(self.run_page(classic,policy,status=302,
                                      location="https://cdn.test/private/app.js"),
                         ("blocked-csp",1,["Stängt"]))
        local='<script src="/scripts/app.js"></script>'
        self.assertEqual(self.run_page(local,"script-src https://library.test/scripts/",status=302,
                                      location="https://library.test/private.js"),
                         ("blocked-csp",1,["Stängt"]))
        self.assertEqual(self.run_page(classic,policy,corp="same-origin"),
                         ("blocked-csp",1,["Stängt"]))
        self.assertEqual(self.run_page(classic,policy,corp="cross-origin"),
                         ("active",1,["Öppet"]))

        seen=[]
        def exchange(key,*args):
            seen.append(key)
            return response(CODE)
        jar=Mock()
        jar.drain.return_value=[]
        page=Reply(HTML+classic,SITE,"text/html","","","",True,(policy,))
        with patch("browser.fetch",return_value=page), patch("assets.context",return_value=object()), \
                patch("transport._exchange",side_effect=exchange), \
                closing(Session(SITE,"compatible",ENGINE,jar=jar)) as session:
            self.assertEqual(session.render()["javascript"],"active")
        self.assertEqual(len(seen),1)
        self.assertIsNone(seen[0][4])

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

    def test_source_only_batch_keeps_the_ordinary_resource_budgets(self):
        bundle="".join(f'<script src="/{n}.js"></script>' for n in range(25))
        self.assertEqual(self.run_page(bundle),("active",24,["Öppet"]))
        large=CODE+b" "*(384*1024)
        self.assertEqual(self.run_page('<script src="/large.js"></script>',data=large),
                         ("active",1,["Öppet"]))
        oversized=CODE+b" "*(1024*1024)
        self.assertEqual(self.run_page('<script src="/large.js"></script>',data=oversized),
                         ("blocked-csp",1,["Stängt"]))
