"""Compiler input may omit an external classic's complete comment header."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from test_script_integrity import SITE, sri, tag
from browser import Session
from document import Document
from script import MAX_SCRIPT_BYTES, scripts
from transport import Reply


class ScriptPreamble(unittest.TestCase):
    def test_video_initialization_within_original_compiler_budget(self):
        header = "/*" + "x"*1400 + "*/\n"
        library = (header + "window.ready=true;").ljust(192752)
        player = 'if(window.ready)document.querySelector("source").src="/clip.mp4";'
        for size, plays in [(857139, True), (MAX_SCRIPT_BYTES-192752+1404, True),
                            (MAX_SCRIPT_BYTES-192752+1405, False)]:
            with self.subTest(size=size):
                html = ('<video><source></video><script src="/library.js"></script>'
                        '<script>' + player.ljust(size) + '</script>')
                with patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                        patch("assets.fetch",return_value=Reply(library,SITE+"library.js","text/javascript","","","")), \
                        patch("media.fetch") as film, closing(Session(SITE,"compatible",ENGINE)) as session:
                    frame = session.render()
                    self.assertEqual(frame["scriptErrors"],0)
                    self.assertEqual([r["videoURL"] for r in frame["runs"] if r.get("videoURL")],
                                     [SITE+"clip.mp4"] if plays else [])
                    self.assertEqual(session.script_source_limit is None, plays)
                    film.assert_not_called()

    def plan(self, markup, value):
        tree = Document(SITE)
        tree.feed(markup)
        tree.close()
        def loaded(refs,*args,**kwargs):
            return {key:value for key,_ in refs}
        with patch("script.assets",side_effect=loaded):
            return scripts(tree,SITE,"compatible",None)[0]

    def test_integrity_checks_full_response_and_line_positions_survive(self):
        body = 'function f(){/*inside*/return "/*literal*/";}'
        raw = ("/*å\r\nheader\n*/\n"+body).encode()
        plan = self.plan(tag(sri(raw))+tag(sri(body.encode())),raw)
        self.assertEqual(plan,[("s","\n\n\n"+body)])
        self.assertEqual([ok for group in plan.resource_events.values() for _,ok in group],[True,False])

    def test_no_trimming_of_inline_modules_invalid_headers_or_oversize_responses(self):
        external = '<script src="/asset.js"></script>'
        source = '/*header*/\nlet a=1;'
        self.assertEqual(self.plan('<script>'+source+'</script>',""),[("s",source)])
        self.assertEqual(self.plan('<script type="module" src="/asset.js"></script>',source),[("m",source)])
        for code in ('/*unterminated\nthrow 1;', '/*header*/throw 1;', '/*/\nthrow 1;',
                     '/*oops*/throw 1;/*again*/\nwindow.x=1;', '/*# sourceURL=x */\n1;',
                     '/*title*/\n\x85', '/*title*/\n  '):
            self.assertEqual(self.plan(external,code),[("s",code)])
        oversized = source.ljust(MAX_SCRIPT_BYTES+1)
        plan = self.plan(external,oversized)
        self.assertEqual(plan,[])
        self.assertEqual(plan.source_limit["needed_bytes"],MAX_SCRIPT_BYTES+1)
