"""Parser script identity and URL reflection stay bounded to admitted code."""
from contextlib import closing
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))

from browser import Session
from transport import Reply


SITE = "https://library.test/catalog/index.html"
ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))


class CurrentScript(unittest.TestCase):
    def open(self, markup, bodies=None):
        document = Reply(markup, SITE, "text/html", "", "", "", False, ())
        bodies = bodies or {}

        def loaded(refs, *args, **kwargs):
            return {key: bodies[href] for key, href in refs if href in bodies}

        with patch("browser.fetch", return_value=document) as navigation, \
                patch("script.assets", side_effect=loaded), \
                closing(Session(SITE, "compatible", ENGINE)) as session:
            frame = session.render()
            return frame, session.fetch_count, navigation.call_count

    def test_parser_classic_has_exact_element_and_absolute_src_then_clears_for_jobs(self):
        source = r'''
            const running=document.currentScript;
            const exact=running===document.getElementById("bundle");
            const reflected=running.src;
            running.remove();
            const retained=document.currentScript===running;
            Promise.resolve().then(()=>{
                document.title=[exact,reflected,retained,document.currentScript===null].join("|");
            });
        '''
        markup = '<title>Start</title><script id="bundle" src="../assets/app.js"></script>'
        frame, fetches, navigations = self.open(markup, {"../assets/app.js": source})
        self.assertEqual(frame["scriptErrors"], 0)
        self.assertEqual(frame["title"],
                         "true|https://library.test/assets/app.js|true|true")
        self.assertEqual((fetches, navigations), (0, 1))

    def test_throw_clears_identity_before_the_next_classic(self):
        first = '''
            globalThis.firstScript=document.currentScript?.id;
            throw new Error("private message");
        '''
        second = '''
            document.title=firstScript+"/"+document.currentScript?.id;
        '''
        markup = ('<title>Start</title><script id="first" src="/first.js"></script>'
                  '<script id="second">'+second+'</script>')
        frame, _, _ = self.open(markup, {"/first.js": first})
        self.assertEqual(frame["scriptErrors"], 1)
        self.assertEqual(frame["title"], "first/second")

    def test_module_and_other_document_never_inherit_classic_identity(self):
        markup = r'''
            <title>Start</title>
            <script type="module">
                const foreign=new DOMParser().parseFromString("<p>x</p>","text/html");
                document.title=[document.currentScript===null,
                                foreign.currentScript===null].join("|");
            </script>
        '''
        frame, _, _ = self.open(markup)
        self.assertEqual(frame["scriptErrors"], 0)
        self.assertEqual(frame["title"], "true|true")

    def test_created_script_reflects_url_but_cannot_grant_a_network_request(self):
        markup = r'''
            <title>Start</title><script>
                const created=document.createElement("script");
                const empty=created.src==="";
                created.src="./dynamic.js";
                document.body.appendChild(created);
                document.title=[empty,created.src,document.currentScript!==created].join("|");
            </script>
        '''
        frame, fetches, navigations = self.open(markup)
        self.assertEqual(frame["scriptErrors"], 0)
        self.assertEqual(frame["title"],
                         "true|https://library.test/catalog/dynamic.js|true")
        self.assertEqual((fetches, navigations), (0, 1))


if __name__ == "__main__":
    unittest.main()
