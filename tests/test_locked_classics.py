"""Direct parser classics in documents requiring Trusted Types."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_nonce_policy import ENGINE, SITE, TOKEN, reply
from browser import Session
from transport import Reply

POLICY = f"require-trusted-types-for 'script'; script-src 'nonce-{TOKEN}' 'strict-dynamic'"
APP = f'<script id="app" src="/app.js" nonce="{TOKEN}"></script>'


class LockedClassics(unittest.TestCase):
    def load(self, html, *policies, code="document.title='ran'", status=200, **options):
        asset = Reply(code, SITE+"app.js", "text/javascript", "", "", "", status=status)
        with patch("browser.fetch", return_value=reply(html, POLICY, *policies)), \
                patch("assets.fetch", return_value=asset) as request, \
                closing(Session(SITE,"compatible",ENGINE,**options)) as session:
            return session.render(),request

    def test_parser_script_can_build_search_with_no_credentials_or_string_sinks(self):
        html = APP + f'<script nonce="{TOKEN}">document.title=document.querySelector("input").name</script>'
        code = """
            if (document.currentScript.id!=="app" || document.currentScript.getAttribute("nonce"))
                throw Error();
            let denied=false;
            try { document.body.innerHTML="<input>"; } catch (e) { denied=e instanceof TypeError; }
            if (!denied) throw Error();
            const field=document.createElement("input");
            field.type="search";
            field.name="catalog";
            document.body.appendChild(field);
        """
        for src in ("/app.js", SITE+"app.js"):
            with self.subTest(src=src):
                page,request=self.load(html.replace("/app.js",src),code=code)
                request.assert_called_once()
                self.assertEqual(request.call_args.args[0],SITE+"app.js")
                self.assertNotIn("jar",request.call_args.kwargs)
                self.assertIs(request.call_args.kwargs["allow_redirects"],False)
                self.assertEqual((page["title"],page["scriptErrors"]),("catalog",0))
                self.assertTrue(any(c["kind"]=="search" for c in page["controls"].values()))

    def test_locked_script_can_prepend_search_but_not_inject_script_text(self):
        code = """
            const input=document.createElement("input"), form=document.querySelector("form");
            input.type="search";
            form.prepend(input);
            if (form.firstChild!==input) throw Error();
            try { document.currentScript.prepend("untrusted"); }
            catch(e) { if (e instanceof TypeError) document.title="ready"; }
        """
        page,_=self.load('<form><button>Search</button></form>'+APP,code=code)
        self.assertEqual((page["title"],page["scriptErrors"]),("ready",0))
        self.assertTrue(any(c["kind"]=="search" for c in page["controls"].values()))

    def test_nonce_and_origin_required_even_for_explicit_sources(self):
        for html in (APP.replace(TOKEN,"wrong"), APP.replace("nonce=","data-nonce="),
                     APP.replace("id=", 'type="module" id='), APP.replace("id=", 'nonce="duplicate" id='),
                     APP.replace("id=", 'integrity="broken" id='), APP.replace("id=", 'crossorigin="use-credentials" id='),
                     '<base href="https://else.test/">'+APP, "<template>"+APP+"</template>",
                     *(APP.replace("/app.js",src) for src in (
                         "", "a.js", "//evil.test/a", "https://evil.test/a", "https://library.test:8080/a",
                         "http://library.test/a", "https://user@library.test/a", "/a&#10;b.js"))):
            with self.subTest(html=html):
                self.load(html)[1].assert_not_called()
        self.load(APP,"script-src 'self'")[1].assert_not_called()
        self.load(APP,block_js=True)[1].assert_not_called()

    def test_denied_redirect_partial_and_failed_integrity_never_execute(self):
        for status in (206,302,403):
            page,_=self.load(APP,status=status)
            self.assertNotEqual(page["title"],"ran")
        page,_=self.load(APP.replace("id=", 'integrity="sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA=" id='))
        self.assertNotEqual(page["title"],"ran")
