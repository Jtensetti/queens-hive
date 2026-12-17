"""Only the compiler copy of a complete JSON initializer may be shortened."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from document import Document
from script import MAX_SCRIPT_BYTES, scripts
from transport import Reply

SITE = "https://library.test/"


class ScriptDataInput(unittest.TestCase):
    def plan(self, source, remaining):
        tree = Document(SITE)
        tree.feed('<script>0;</script><script>'+source+'</script>')
        tree.close()
        with patch("script.MAX_SCRIPT_BYTES", remaining+2):
            return scripts(tree,SITE,"compatible",None)[0]

    def test_exact_utf8_budget_and_input_limit(self):
        source = r'var data = {"å":["a\u0026b","\u003D", -0, 1.20]};'
        compact = 'var data = {"å":["a&b","=", -0, 1.20]};'
        size = len(compact.encode())
        self.assertEqual(self.plan(source,len(source.encode())),[("s","0;"),("s",source)])
        for adjustment in (0,-1):
            # A single escape can save more than the first script consumed.
            tree = Document(SITE)
            tree.feed('<script>0;'+(' '*12)+'</script><script>'+source+'</script>')
            tree.close()
            with patch("script.MAX_SCRIPT_BYTES", size+14+adjustment):
                plan = scripts(tree,SITE,"compatible",None)[0]
            self.assertEqual(plan[1:], [("s",compact)] if not adjustment else [])
        self.assertEqual(self.plan(source,size),[("s","0;")])

    def test_code_and_ambiguous_values_stay_intact(self):
        payload = r'"v":"\u0026",'
        for tail in ('"v":1', r'"\u0076":1', '"__proto__":{}', r'"__prot\u006f__":{}',
                     '"k":NaN', '"x":Infinity', '"x":function(){return 1}', '"x":()=>true',
                     '"x":'+'['*35+'0'+']'*35, '"broken"'):
            source = 'var data={'+payload+tail+'};'
            with self.subTest(tail=tail):
                self.assertEqual(self.plan(source,len(source)-1),[("s","0;")])
        literal = r'var data={"v":"\u0026"};'
        for source in (literal + 'throw 1;', literal + '\nfunction f(){}',
                       'function f(){'+literal+'}', r'var data={"v":"\\u0026"};'):
            self.assertEqual(self.plan(source,len(source)-1),[("s","0;")])

    def test_only_complete_inline_classics_are_rewritten(self):
        source = 'var values = [\n'+r'"\u0022\u005c\u003c\u003e\u0026"'+'\n];'
        compact = source.replace(r"\u0026","&")
        self.assertEqual(self.plan(source,len(source)-1),[("s","0;"),("s",compact)])
        for attr in (' type="module"', ' src="/values.js"'):
            tree = Document(SITE)
            tree.feed('<script>0;</script><script'+attr+'>'+source+'</script>')
            tree.close()
            def loaded(refs,*args,**kwargs):
                return {key:source for key,_ in refs}
            with patch("script.MAX_SCRIPT_BYTES",len(source)+1), patch("script.assets",side_effect=loaded):
                plan = scripts(tree,SITE,"compatible",None)[0]
            self.assertEqual(plan[-1],("m",source) if "module" in attr else ("s","0;"))

    def test_results_and_function_source_survive_a_shared_budget_miss(self):
        prefix = 'var ready=true;'.ljust(191343)
        escaped = r'\u0026\u003d'*80
        config = ('var state={"q":"'+escaped+'","slash":"'+r'\\u0026'+'"};').ljust(857414)
        function = r'function get(){return "\u0026";}'
        body = function + r'''
            if(ready && state.q==="&=".repeat(80) && state.slash==="\\u0026" &&
               get.toString() === 'function get(){return "\\u0026";}')
                document.querySelector("source").src="/clip.mp4";
        '''
        self.assertEqual(len(prefix+config), MAX_SCRIPT_BYTES+181)
        html = '<video><source></video>'+''.join('<script>'+s+'</script>' for s in [prefix,config,body])
        with patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual(page["scriptErrors"],0)
            self.assertEqual(session.initializer_bytes_saved,800)
            self.assertIsNone(session.script_source_limit)
            self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],[SITE+"clip.mp4"])
            self.assertTrue(any(config in kids for _,tag,_,kids in session.tree.dom if tag=="script"))
