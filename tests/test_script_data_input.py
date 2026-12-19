"""Only the compiler copy of a complete JSON initializer may be shortened."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from document import Document
from script import MAX_SCRIPT_BYTES, _iife_json_argument_probe, _initializer_prefix_form, scripts
from transport import Reply

SITE = "https://library.test/"


class ScriptDataInput(unittest.TestCase):
    def test_only_the_largest_reconsidered_input_is_described_without_content(self):
        for source,reason in [
                ('privateCall("private");',"not-var"),
                ('var privateValue=build();',"expression"),
                ('var privateValue={"private":1};',"no-u00"),
                (r'var privateValue={"private":"\u0026"};privateCall();',"trailing-code"),
                (r'var privateValue={private:"\u0026"};',"non-json"),
                (r'var privateValue={"private":"\u003e"};',"no-safe-escape"),
                (r'var privateValue={"private":"\u0026"};',"shortened")]:
            with self.subTest(reason=reason):
                plan = self.plan(source,len(source)-1)
                expected = dict(candidate=2,bytes=len(source),outcome=reason,
                                u00=source.count(r"\u00"),commas=0)
                if reason=="not-var":
                    expected["prefix_form"] = "other"
                self.assertEqual(plan.largest_initializer_attempt,expected)
                self.assertNotIn("private",repr(plan.largest_initializer_attempt))
                self.assertIsNone(self.plan(source,len(source)).largest_initializer_attempt)

    def test_unsupported_initializer_prefix_is_reported_without_content(self):
        cases = {
            "leading-comment": '/* private */bootstrap.load({"q":1});',
            "let-const": 'const privateState={"q":1};',
            "global-dot": 'window.privateState={"q":1};',
            "bare-assignment": 'privateState={"q":1};',
            "computed-call": 'bootstrap["private"]({"q":1});',
            "parenthesized-function": '(function(){return "private"});',
            "parenthesized-other": '(privateCall("private"));',
            "direct-array": '["private"];',
            "direct-object": '{"private":1};',
            "other": 'privateCall("private");',
        }
        for expected,source in cases.items():
            with self.subTest(expected=expected):
                attempt = self.plan(source,len(source)-1).largest_initializer_attempt
                self.assertEqual((attempt["outcome"],attempt["prefix_form"]),("not-var",expected))
                self.assertNotIn("private",repr(attempt))

    def test_parenthesized_prefix_classification_does_not_retain_content(self):
        cases = {
            "parenthesized-json": '  ( {"private":1} );',
            "parenthesized-function": '  ( async function privateName(){} );',
            "parenthesized-other": '  (()=>"private")();',
        }
        for expected,source in cases.items():
            with self.subTest(expected=expected):
                result = _initializer_prefix_form(source)
                self.assertEqual(result,expected)
                self.assertNotIn("private",result)

    def test_iife_probe_reports_only_fixed_argument_shapes(self):
        cases = (
            (r'(function(v){return v})({"q":"\u0026"});',
             ("eligible",1,1,0,"none",1)),
            (r'(function(v,a){return v})({"q":"\u0026"},1);',
             ("eligible",1,1,1,"literal",1)),
            (r'(function(v,a,b){return v})({"q":"\u0026"},window,scope.value);',
             ("eligible",1,1,2,"identifier",1)),
            (r'(function(a,v,b,c){return v})(window,{"q":"\u0026"},1,scope.value);',
             ("eligible",1,2,2,"mixed",1)),
            (r'(function(a,b,v,c){return v})(window,1,{"q":"\u0026"},"ok");',
             ("eligible",1,3,1,"literal",1)),
        )
        with patch("script._scan_imports",return_value=[]):
            for source,expected in cases:
                with self.subTest(expected=expected):
                    result = _iife_json_argument_probe(source)
                    self.assertEqual(result[:6],expected)
                    self.assertNotIn("scope",repr(result))

    def test_iife_probe_ignores_body_and_json_delimiters(self):
        tick = chr(96)
        source = ('''(function(value){
            const quoted=\")({ private\";
            const template=''' + tick + ''')({ private''' + tick + ''';
            const pattern=/)({ private/.source;
            /* )({ private */
            return value;
        })({\"text\":\")({,]}\",\"q\":\"\\u0026\"},window);''')
        with patch("script._scan_imports",return_value=[]):
            self.assertEqual(_iife_json_argument_probe(source)[:6],
                             ("eligible",1,1,1,"identifier",1))

    def test_iife_probe_requires_the_immediate_parenthesized_function_call(self):
        accepted = "function __qhIIFEProbe(v){return v}"
        def parse_only(source,*_):
            return [] if source==accepted else None
        direct = r'(function(v){return v})({"q":"\u0026"});'
        false = (
            r'(function(){}) // )({"q":"\u0026"})',
            r'(function(){});(other)({"q":"\u0026"});',
            r'(function(){return ")({\"q\":\"\\u0026\"})"})()',
            '(function(){return '+chr(96)+')({"q":"\\u0026"})'+chr(96)+'})()',
            r'(function(){return /)({"q":"\u0026"})/.source})()',
        )
        with patch("script._scan_imports",side_effect=parse_only) as scan:
            self.assertEqual(_iife_json_argument_probe(direct)[:6],
                             ("eligible",1,1,0,"none",1))
            for source in false:
                with self.subTest(source=source):
                    result = _iife_json_argument_probe(source)
                    self.assertNotEqual(result[0],"eligible")
                    self.assertEqual(result[5],0)
        self.assertEqual(scan.call_count,3)

    def test_packaged_parser_proves_only_direct_function_declarations(self):
        data = r'({"q":"\u0026"});'
        accepted = (
            "(function(){})"+data,
            "(function named(){})"+data,
            "(async function(){})"+data,
            "(function*(){})"+data,
        )
        rejected = (
            "(function(){},other)"+data,
            "(function(){}||other)"+data,
            "(function(){}?other:other)"+data,
            "(function(){}.bind(other))"+data,
            "(function(){},function(){})"+data,
        )
        for source in accepted:
            with self.subTest(source=source):
                self.assertEqual(_iife_json_argument_probe(source,ENGINE)[0],"eligible")
        for source in rejected:
            with self.subTest(source=source):
                result = _iife_json_argument_probe(source,ENGINE)
                self.assertNotEqual(result[0],"eligible")
                self.assertEqual(result[5],0)

    def test_iife_probe_fails_closed_for_json_and_scan_limits(self):
        deep = "["*34 + r'"\u0026"' + "]"*34
        cases = (
            r'(function(v,a){})(window,{"nested":{"x":1,"x":"\u0026"}},1);',
            r'(function(v,a){})(window,{"nested":{"__prot\u006f__":"\u0026"}},1);',
            r'(function(v,a){})(window,{"x":NaN,"q":"\u0026"},1);',
            r'(function(v,a){})(window,{"x":1e999,"q":"\u0026"},1);',
            f'(function(v,a){{}})(window,{deep},1);',
            r'(function(v,a){})(window,{"q":"\u0026"},window||{});',
        )
        with patch("script._scan_imports",return_value=[]) as scan:
            for source in cases:
                with self.subTest(source=source):
                    result = _iife_json_argument_probe(source)
                    self.assertEqual(result[5],0)
                    self.assertNotEqual(result[0],"eligible")
            self.assertEqual(scan.call_count,0)
        capped = "(function(){/*" + ")( {"*65 + r'''*/})({"q":"\u0026"},1);'''
        self.assertEqual(_iife_json_argument_probe(capped)[:6],
                         ("scan-limit",64,0,0,"none",0))

    def test_iife_probe_requires_one_isolated_parse_only_success(self):
        source = r'(function(v,a){return v})({"q":"\u0026"},window);'
        with patch("script._scan_imports",return_value=None) as scan:
            self.assertEqual(_iife_json_argument_probe(source)[:6],
                             ("parse-failed",1,1,1,"other",0))
            self.assertEqual(scan.call_count,1)
        with patch("script._scan_imports",return_value=["./private.js"]) as scan:
            self.assertEqual(_iife_json_argument_probe(source)[:6],
                             ("parse-failed",1,1,1,"other",0))
            self.assertEqual(scan.call_count,1)

    def test_iife_probe_reports_each_content_free_proof_gate(self):
        cases = (
            (r'(function(v){})()', ("none",0,0,0,0)),
            (r'(function(v){})({q:"\u0026"});', ("none",1,0,0,0)),
            (r'(function(v){})({"q":"\u0026"},window||{});',
             ("none",1,1,0,0)),
            (r'(function(){}||other)({"q":"\u0026"});',
             ("parse-failed",1,1,1,0)),
            (r'(function(v){return v})({"q":"\u0026"});',
             ("eligible",1,1,1,1)),
        )
        for source,expected in cases:
            with self.subTest(expected=expected):
                result = _iife_json_argument_probe(source,ENGINE)
                self.assertEqual((result[0],)+result[6:],expected)
                self.assertNotIn("other",repr(result[6:]))

    def test_iife_probe_rejects_multiple_matching_candidates_before_parsing(self):
        source = r'(function(v,a){return v})({"q":"\u0026"},window);'
        prefix = _iife_json_argument_probe.__globals__["_IIFE_PREFIXES"][0]
        with patch("script._IIFE_PREFIXES",(prefix,prefix)), \
                patch("script._scan_imports",return_value=[]) as scan:
            self.assertEqual(_iife_json_argument_probe(source)[:6],
                             ("ambiguous",2,0,0,"none",0))
            self.assertEqual(scan.call_count,0)

    def test_largest_iife_probe_has_an_exact_content_free_schema(self):
        source = r'(function(privateValue,a){return privateValue})({"private":"\u0026"},window);'
        with patch("script._scan_imports",return_value=[]):
            plan = self.plan(source,len(source)-1)
        self.assertEqual(plan,[("s","0;")])
        self.assertEqual(plan.largest_initializer_attempt,dict(
            candidate=2,bytes=len(source),outcome="not-var",u00=1,commas=2,
            prefix_form="parenthesized-function",iife_json_outcome="eligible",
            iife_json_candidates=1,iife_json_position=1,iife_json_suffixes=1,
            iife_json_suffix_kind="identifier",iife_json_safe_escapes=1,
            iife_json_prefix_hits=1,iife_json_decodes=1,
            iife_json_suffix_matches=1,iife_json_parser_verified=1))
        self.assertNotIn("private",repr(plan.largest_initializer_attempt))
        self.assertIsNone(self.plan(source,len(source)).largest_initializer_attempt)

    def test_only_final_largest_iife_candidate_runs_parse_probe(self):
        configs = [
            r'(function(v,a){})({"q":"\u0026\u0026\u0026"},window);',
            r'(function(v,a){})({"q":"\u0026\u0026"},window);',
            r'(function(v,a){})({"q":"\u0026"},window);',
        ]
        external = "privateCall();"*8
        tree = Document(SITE)
        tree.feed("".join("<script>"+source+"</script>" for source in configs) +
                  '<script src="/private.js"></script>')
        tree.close()
        limit = sum(map(len,configs))+len(external)-1
        with patch("script.MAX_SCRIPT_BYTES",limit), \
                patch("script.assets",side_effect=lambda refs,*a,**kw:{
                    key:external for key,_ in refs}), \
                patch("script._scan_imports",return_value=[]) as scan:
            plan = scripts(tree,SITE,"compatible",None)[0]
        self.assertEqual(scan.call_count,1)
        self.assertEqual(plan.largest_initializer_attempt["bytes"],len(configs[0]))
        self.assertEqual(plan.largest_initializer_attempt["iife_json_safe_escapes"],3)

    def test_external_script_can_use_earlier_initializer_savings_once(self):
        prefix = 'var ready=true;'.ljust(191343)
        config = ('var opts={"q":"' + r'\u0026'*347 + '"};').ljust(1011829-len(prefix))
        external = 'if(ready && opts.q==="&".repeat(347))document.querySelector("source").src="/clip.mp4";'.ljust(38482)
        self.assertEqual(len(prefix+config+external),MAX_SCRIPT_BYTES+1735)
        html = ('<video><source></video><script>'+prefix+'</script><script>'+config+'</script>'
                '<script src="/mount.js"></script><script>1;</script>')
        with patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                patch("assets.fetch",return_value=Reply(external,SITE+"mount.js","application/javascript","","","")), \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],[SITE+"clip.mp4"])
            self.assertEqual(page["scriptErrors"],0)
            self.assertEqual(session.initializer_bytes_saved,1735)
            self.assertEqual(session.script_source_limit["candidate"],4)
            self.assertEqual(session.script_source_limit["used_bytes"],MAX_SCRIPT_BYTES)
            self.assertTrue(any(config in kids for _,tag,_,kids in session.tree.dom if tag=="script"))

    def test_first_blocked_external_classic_is_classified_without_content(self):
        prefix = "0;".ljust(16)
        external = r'bootstrap.load({"private":"\u0026"});'
        tree = Document(SITE)
        tree.feed('<script>'+prefix+'</script><script src="/private.js"></script>'
                  '<script src="/later.js"></script>')
        tree.close()
        with patch("script.MAX_SCRIPT_BYTES",len(prefix)+len(external)-1), \
                patch("script.assets",side_effect=lambda refs,*a,**kw:{key:external for key,_ in refs}):
            plan = scripts(tree,SITE,"compatible",None)[0]
        self.assertEqual(plan.source_limit,dict(
            candidate=2,kind="s",external=True,phase="transient",
            used_bytes=len(prefix),needed_bytes=len(external),
            max_bytes=len(prefix)+len(external)-1))
        self.assertEqual(plan.blocked_external_initializer_attempt,dict(
            candidate=2,bytes=len(external),outcome="shortened",u00=1,commas=0))
        self.assertNotIn("private",repr(plan.blocked_external_initializer_attempt))
        self.assertEqual(plan,[("s",prefix)])

    def test_blocked_external_diagnostic_never_inspects_modules_or_oversized_files(self):
        external = r'bootstrap.load({"private":"\u0026"});'
        prefix = "0;".ljust(16)
        cases = (
            ('<script>'+prefix+'</script><script src="/private.js" type="module"></script>',
             len(prefix)+len(external)-1),
            ('<script src="/private.js"></script>',len(external)-2),
        )
        for markup,limit in cases:
            with self.subTest(limit=limit):
                tree = Document(SITE)
                tree.feed(markup)
                tree.close()
                with patch("script.MAX_SCRIPT_BYTES",limit), \
                        patch("script.assets",side_effect=lambda refs,*a,**kw:{key:external for key,_ in refs}):
                    plan = scripts(tree,SITE,"compatible",None)[0]
                self.assertIsNone(plan.blocked_external_initializer_attempt)
                self.assertNotIn("private",repr(plan.source_limit))

    def test_do_not_touch_an_earlier_declaration_without_eligible_demand(self):
        config = r'var config={"value":"\u0026"};'
        for extra in ("", "x"*80):
            tree = Document(SITE)
            tree.feed(f'<script>{config}</script><script>{extra}</script>')
            tree.close()
            with patch("script.MAX_SCRIPT_BYTES",len(config)):
                plan = scripts(tree,SITE,"compatible",None)[0]
            self.assertEqual(plan,[("s",config)])
            self.assertEqual(plan.initializer_bytes_saved,0)

    def test_exact_capacity_after_a_file_miss_never_moves_or_recharges_a_slot(self):
        declarations = [r'var a=["\u0020"];', r'var b=["\u003d"];']
        budget = sum(map(len,declarations))
        tree = Document(SITE)
        parts = ["x"*(budget+1),*declarations,"1234567890","1"]
        tree.feed("".join(f"<script>{s}</script>" for s in parts))
        tree.close()
        with patch("script.MAX_SCRIPT_BYTES",budget):
            plan = scripts(tree,SITE,"compatible",None)[0]
        self.assertEqual(plan,[("s",'var a=[" "];'),("s",'var b=["="];'),("s","1234567890")])
        self.assertEqual(plan.initializer_bytes_saved,10)
        self.assertEqual(plan.source_limit["candidate"],1)
        self.assertEqual([e["candidate"] for e in plan.execution.values()],[2,3,4])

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

    def test_complete_global_json_assignment_uses_the_same_safe_escapes(self):
        source = r'window["pageState"] = {"query":"a\u0026b","literal":"\\u0026"};'
        compact = source.replace(r"\u0026","&",1)
        self.assertEqual(self.plan(source,len(source)-2),[("s","0;"),("s",compact)])
        other = source.replace("window","globalThis",1)
        self.assertEqual(self.plan(other,len(other)-2),
                         [("s","0;"),("s",other.replace(r"\u0026","&",1))])

    def test_complete_json_call_uses_safe_escapes_without_changing_the_call(self):
        source = r'bootstrap.load({"query":"a\u0026b","literal":"\\u0026"});'
        compact = source.replace(r"\u0026","&",1)
        # A fitting script keeps its exact compiler input; recovery is only
        # attempted after the unchanged document budget rejects the source.
        self.assertEqual(self.plan(source,len(source.encode())),[("s","0;"),("s",source)])
        self.assertEqual(self.plan(source,len(source)-2),[("s","0;"),("s",compact)])
        spaced = source.replace("bootstrap.load(","bootstrap . load ( ")
        self.assertEqual(self.plan(spaced,len(spaced)-2),
                         [("s","0;"),("s",spaced.replace(r"\u0026","&",1))])

    def test_parenthesized_json_uses_safe_escapes_only_after_a_budget_miss(self):
        source = r'  ( {"query":"a\u0026b","literal":"\\u0026"} ) ;  '
        compact = source.replace(r"\u0026","&",1)
        self.assertEqual(self.plan(source,len(source.encode())),[("s","0;"),("s",source)])
        recovered = self.plan(source,len(source)-2)
        self.assertEqual(recovered,[("s","0;"),("s",compact)])
        self.assertEqual(recovered.largest_initializer_attempt,
                         dict(candidate=2,bytes=len(source),outcome="shortened",u00=2,commas=1))
        array = r'(["a\u003db",{"value":"c\u0026d"}]);'
        self.assertEqual(self.plan(array,len(array)-2),
                         [("s","0;"),("s",array.replace(r"\u003d","=").replace(r"\u0026","&"))])

    def test_parenthesized_json_recovers_the_largest_measured_shortfall(self):
        prefix = "var ready=true;".ljust(217519)
        safe = r"\u0026"*2868
        unchanged = r"\u0022"*(28665-2868)
        wrapped = ('({"query":"' + safe + unchanged + '"});').ljust(806913)
        external = "if(ready)window.loaded=true;".ljust(38482)
        self.assertEqual((len(prefix+wrapped),wrapped.count(r"\u00")),(1024432,28665))
        self.assertEqual(len(prefix+wrapped+external)-MAX_SCRIPT_BYTES,14338)
        tree = Document(SITE)
        tree.feed('<script>'+prefix+'</script><script>'+wrapped+'</script><script src="/next.js"></script>')
        tree.close()
        with patch("script.assets",side_effect=lambda refs,*a,**kw:{key:external for key,_ in refs}):
            plan = scripts(tree,SITE,"compatible",None)[0]
        self.assertEqual(plan.initializer_bytes_saved,14340)
        self.assertEqual([len(source) for _,source in plan],[len(prefix),len(wrapped)-14340,len(external)])
        self.assertEqual([row["candidate"] for row in plan.execution.values()],[1,2,3])
        self.assertIsNone(plan.source_limit)

        one_short = wrapped.replace(r"\u0026",r"\u0022",1)
        tree = Document(SITE)
        tree.feed('<script>'+prefix+'</script><script>'+one_short+'</script><script src="/next.js"></script>')
        tree.close()
        with patch("script.assets",side_effect=lambda refs,*a,**kw:{key:external for key,_ in refs}):
            plan = scripts(tree,SITE,"compatible",None)[0]
        self.assertEqual(plan.initializer_bytes_saved,14335)
        self.assertEqual([len(source) for _,source in plan],[len(prefix),len(wrapped)-14335])
        self.assertEqual(plan.source_limit["needed_bytes"],len(external))

    def test_parenthesized_json_rejects_executable_or_ambiguous_forms(self):
        value = r'{"query":"a\u0026b"}'
        deep = "["*34 + r'"\u0026"' + "]"*34
        for source in (f'({value}).query;', f'({value})();', f'({value}),1;',
                       f'({value},1);', f'({value});run();', f'(/* private */{value});',
                       f'(()=>{value});', f'(function(){{return {value}}});',
                       r'({"query":"\u0026","query":1});',
                       r'({"__proto__":"\u0026"});',
                       r'({"__prot\u006f__":"\u0026"});',
                       r'({get query(){return "\u0026"}});',
                       r'({query(){return "\u0026"}});', f'({deep});'):
            with self.subTest(source=source):
                self.assertEqual(self.plan(source,len(source)-2),[("s","0;")])

    def test_parenthesized_json_preserves_function_and_dom_source(self):
        function = 'function probe(){return "original"}'
        config = r'({"q":"\u0026\u0026\u0026\u0026"});'
        external = ('if(probe.toString()===' + repr(function) + ')'
                    'document.querySelector("source").src="/clip.mp4";')
        budget = len(function+config+external)-10
        html = ('<video><source></video><script>'+function+'</script><script>'+config+'</script>'
                '<script src="/mount.js"></script>')
        with patch("script.MAX_SCRIPT_BYTES",budget), \
                patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                patch("assets.fetch",return_value=Reply(external,SITE+"mount.js","application/javascript","","","")), \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual(page["scriptErrors"],0)
            self.assertEqual(session.initializer_bytes_saved,20)
            self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],[SITE+"clip.mp4"])
            self.assertTrue(any(config in kids for _,tag,_,kids in session.tree.dom if tag=="script"))

    def test_json_call_recovers_the_measured_external_script_shortfall(self):
        prefix = "var ready=true;".ljust(206757)
        safe = r"\u0026"*716
        unchanged = r"\u0022"*(28665-716)
        call = ('bootstrap.load({"query":"' + safe + unchanged + '"});').ljust(806913)
        external = "if(ready)window.loaded=true;".ljust(38482)
        self.assertEqual((len(prefix+call),call.count(r"\u00")),(1013670,28665))
        tree = Document(SITE)
        tree.feed('<script>'+prefix+'</script><script>'+call+'</script><script src="/next.js"></script>')
        tree.close()
        with patch("script.assets",side_effect=lambda refs,*a,**kw:{key:external for key,_ in refs}):
            plan = scripts(tree,SITE,"compatible",None)[0]
        self.assertEqual(plan.initializer_bytes_saved,3580)
        self.assertEqual([len(source) for _,source in plan],[len(prefix),len(call)-3580,len(external)])
        self.assertIsNone(plan.source_limit)

        one_short = call.replace(r"\u0026",r"\u0022",1)
        tree = Document(SITE)
        tree.feed('<script>'+prefix+'</script><script>'+one_short+'</script><script src="/next.js"></script>')
        tree.close()
        with patch("script.assets",side_effect=lambda refs,*a,**kw:{key:external for key,_ in refs}):
            plan = scripts(tree,SITE,"compatible",None)[0]
        self.assertEqual(plan.initializer_bytes_saved,3575)
        self.assertEqual([len(source) for _,source in plan],[len(prefix),len(call)-3575])
        self.assertEqual(plan.source_limit["needed_bytes"],len(external))

    def test_json_call_rewrite_rejects_dynamic_callees_and_trailing_code(self):
        value = r'{"query":"a\u0026b"}'
        for source in (f'bootstrap["load"]({value});', f'bootstrap.load?.({value});',
                       f'bootstrap().load({value});', f'bootstrap.load({value}, 1);',
                       f'bootstrap.load({value});run();', f'bootstrap.load({value}.query);',
                       r'bootstrap.load({"__proto__":"\u0026"});'):
            with self.subTest(source=source):
                self.assertEqual(self.plan(source,len(source)-2),[("s","0;")])

    def test_json_call_preserves_runtime_value_function_source_and_dom_source(self):
        function = 'function apply(value){window.opts=value}'
        config = r'apply({"q":"\u0026\u0026\u0026\u0026"});'
        external = ('if(window.opts.q==="&&&&" && apply.toString()==='
                    + repr(function) + ')document.querySelector("source").src="/clip.mp4";')
        budget = len(function+config+external)-10
        html = ('<video><source></video><script>'+function+'</script><script>'+config+'</script>'
                '<script src="/mount.js"></script>')
        with patch("script.MAX_SCRIPT_BYTES",budget), \
                patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                patch("assets.fetch",return_value=Reply(external,SITE+"mount.js","application/javascript","","","")), \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual(page["scriptErrors"],0)
            self.assertEqual(session.initializer_bytes_saved,20)
            self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],[SITE+"clip.mp4"])
            self.assertTrue(any(config in kids for _,tag,_,kids in session.tree.dom if tag=="script"))

    def test_global_json_rewrite_rejects_ambiguous_targets_and_trailing_code(self):
        value = r'{"query":"a\u0026b"}'
        for source in (f'window["__proto__"]={value};',
                       f'window["pageState"]={value};run();',
                       f"window['pageState']={value};",
                       f'window[pageState]={value};',
                       r'window["pageState"]={"__proto__":"\u0026"};'):
            with self.subTest(source=source):
                self.assertEqual(self.plan(source,len(source)-2),[("s","0;")])

    def test_global_json_rewrite_preserves_runtime_value_and_dom_source(self):
        prefix = "var ready=true;"
        config = r'window["opts"]={"q":"\u0026\u0026\u0026\u0026"};'
        external = ('if(ready && window.opts.q==="&&&&")'
                    'document.querySelector("source").src="/clip.mp4";')
        budget = len(prefix+config+external)-10
        html = ('<video><source></video><script>'+prefix+'</script><script>'+config+'</script>'
                '<script src="/mount.js"></script>')
        with patch("script.MAX_SCRIPT_BYTES",budget), \
                patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                patch("assets.fetch",return_value=Reply(external,SITE+"mount.js","application/javascript","","","")), \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            page = session.render()
            self.assertEqual(page["scriptErrors"],0)
            self.assertEqual(session.initializer_bytes_saved,20)
            self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],[SITE+"clip.mp4"])
            self.assertTrue(any(config in kids for _,tag,_,kids in session.tree.dom if tag=="script"))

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
