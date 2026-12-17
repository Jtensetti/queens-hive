"""Compiler input may omit an external classic's complete comment header."""
from contextlib import closing
import json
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

    def test_map_lines_free_only_their_own_bytes_after_integrity_verification(self):
        body = 'function label(){/*keep*/return "Å";}\r\n'
        line = '//# sourceMappingURL=app-f190.js.map'
        raw = (body + line + '\r\n').encode()
        accepted = tag(sri(raw))
        plan = self.plan(accepted + tag(sri(body.encode())) + accepted, raw)
        self.assertEqual(plan, [("s", body+'\r\n')]*2)
        self.assertEqual(plan.map_comment_bytes_saved, 2*len(line))
        self.assertEqual([ok for group in plan.resource_events.values() for _,ok in group],
                         [True,False,True])

    def test_only_dedicated_final_external_classic_map_lines(self):
        external = '<script src="/asset.js"></script>'
        line = '//# sourceMappingURL=app.js.map'
        code = 'x();\n'+line
        self.assertEqual(self.plan(external,code),[("s","x();\n")])
        self.assertEqual(self.plan('<script>'+code+'</script>',""),[("s",code)])
        self.assertEqual(self.plan('<script type="module" src="/asset.js"></script>',code),[("m",code)])
        for src in (line, 'x();'+line, code+'\ny();', 'x();\n//# sourceURL=debug',
                    'let s=\x60\n'+line+'\x60;', '/*\n'+line+'*/x();',
                    'function f(){\n'+line+'\n}', code+'\u2028x()', code+'x'*2048):
            self.assertEqual(self.plan(external,src),[("s",src)])
        huge = 'x();'.ljust(MAX_SCRIPT_BYTES-len(line))+'\n'+line
        plan = self.plan(external,huge)
        self.assertEqual(plan,[])
        self.assertEqual(plan.source_limit['needed_bytes'],MAX_SCRIPT_BYTES+1)
        self.assertEqual(plan.map_comment_bytes_saved,0)

    def test_trailer_budget_and_observable_function_source(self):
        fn = r'function setup(){/*keep*/return "\u0026";}'
        check = 'window.ready=Function.prototype.toString.call(setup)==='+json.dumps(fn)+';'
        library = fn+check+'\n//# sourceMappingURL='
        action = 'if(window.ready)document.querySelector("source").src="/clip.mp4";'.ljust(38482)
        markup = '<video><source></video><script src="/lib.js"></script><script src="/next.js"></script>'
        for extra in (0,1):
            prefix = ' '*(MAX_SCRIPT_BYTES-len(action)-len(fn+check)-1+extra)
            lib = prefix+library+'a'*88
            def load(url,*args,**kwargs):
                return Reply(lib if url.endswith("/lib.js") else action,url,"text/javascript","","","")
            with patch("browser.fetch",return_value=Reply(markup,SITE,"text/html","","","")), \
                    patch("assets.fetch",side_effect=load), closing(Session(SITE,"compatible",ENGINE)) as session:
                page = session.render()
                self.assertEqual(page["scriptErrors"],0)
                self.assertEqual(session.map_comment_bytes_saved,109)
                self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],
                                 [] if extra else [SITE+"clip.mp4"])
                self.assertEqual(session.script_source_limit is None,not extra)
