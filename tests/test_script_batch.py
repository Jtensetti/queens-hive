"""External script scheduling, response order and privacy of the network probe."""
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch
from urllib.parse import urljoin

sys.path.insert(0,str(Path(__file__).parent))
from real_sites import record_fetches, search_probe
from browser import Session
from test_page import ENGINE
from test_script_integrity import sri, tag
from test_module_budget import stream
from document import Document
from script import scripts
from transport import Reply

SITE = "https://library.test/"


def search_assets():
    html = ('<!doctype html><button id="find">Sök</button><main></main>'
            '<script src="/init.js"></script><script defer src="/chunk.js"></script>'
            '<script defer src="/results.js"></script>')
    scripts = {
        "/init.js":b'window.label="Bibliotek";'.ljust(96*1024),
        "/chunk.js":b'void 0;'.ljust(992*1024),
        "/results.js":b'''document.getElementById("find").addEventListener("click",()=>{
            const hit=document.createElement("a");
            hit.href="/article"; hit.textContent=window.label;
            document.querySelector("main").appendChild(hit);
        });''',
    }
    return html,scripts


class ScriptBatch(unittest.TestCase):
    def test_dynamic_search_after_a_large_response_with_unmodified_limits(self):
        html,bodies = search_assets()
        reply = Reply(html,SITE,"text/html","","","",True,("script-src 'self'",))
        def deliver(key,pool,target,method,*args):
            return stream(bodies[target],known=True)
        with patch("browser.fetch",return_value=reply), patch("assets.context",return_value=object()), \
                patch("transport._exchange",side_effect=deliver):
            session = Session(SITE,"strict",ENGINE)
        self.addCleanup(session.close)
        before = session.render()
        self.assertEqual([r.get("status") for r in session.script_loads],[200,200,200])
        self.assertFalse(any(r["href"] for r in before["runs"]))
        button = next(ref for ref,name,_,_ in session.tree.dom if name=="button")
        after = session.click(button)
        self.assertEqual(after["scriptErrors"],0)
        self.assertEqual([(r["data"],r["href"]) for r in after["runs"] if r["href"]],
                         [("Bibliotek",SITE+"article")])

    def test_lund_sized_immediate_and_deferred_sources_have_independent_budgets(self):
        bodies = {
            "/site.js":'window.site="ready";'.ljust(772819),
            "/search.js":'window.search="ready";'.ljust(342171),
            "/results.js":'window.results="ready";'.ljust(757896),
        }
        tree = Document(SITE)
        tree.feed('''<script src="/site.js"></script>
                     <script defer src="/search.js"></script>
                     <script defer src="/results.js"></script>''')
        tree.close()
        def loaded(refs,*args,**kwargs):
            return {key:bodies[href] for key,href in refs}
        with patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual([len(source.encode()) for _,source in plan],
                         [772819,342171,757896])
        self.assertIsNone(plan.source_limit)
        self.assertEqual(plan.execution,{
            1:{"candidate":1,"external":True,"phase":"transient","kind":"s"},
            2:{"candidate":2,"external":True,"phase":"retained","kind":"s"},
            3:{"candidate":3,"external":True,"phase":"retained","kind":"s"},
        })

    def test_retained_phase_borrows_only_unused_transient_capacity(self):
        tree = Document(SITE)
        tree.feed('''<script src="/immediate"></script>
                     <script defer src="/first"></script>
                     <script defer src="/second"></script>
                     <script defer src="/over"></script>''')
        tree.close()
        bodies = {"/immediate":"i"*6,"/first":"a"*5,"/second":"b"*5,"/over":"c"}
        def loaded(refs,*args,**kwargs):
            return {key:bodies[href] for key,href in refs}
        with patch("script.MAX_SCRIPT_BYTES",8),patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None)
        # 16 bytes remain the hard aggregate: 6 transient + 10 retained.
        self.assertEqual(plan,[("s","i"*6),("s","a"*5),("s","b"*5)])
        self.assertEqual(plan.source_limit,{"candidate":4,"kind":"s","external":True,
                                           "phase":"retained","used_bytes":10,
                                           "needed_bytes":1,"max_bytes":10})

    def test_one_retained_source_cannot_borrow_past_the_file_ceiling(self):
        tree = Document(SITE)
        tree.feed('<script defer src="/too"></script><script defer src="/fits"></script>')
        tree.close()
        def loaded(refs,*args,**kwargs):
            bodies={"/too":"x"*5,"/fits":"y"*4}
            return {key:bodies[href] for key,href in refs}
        with patch("script.MAX_SCRIPT_BYTES",4),patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(plan,[("s","y"*4)])
        self.assertEqual(plan.source_limit,{"candidate":1,"kind":"s","external":True,
                                           "phase":"retained","used_bytes":0,
                                           "needed_bytes":5,"max_bytes":4})

    def test_retained_only_document_keeps_the_original_phase_ceiling(self):
        tree = Document(SITE)
        tree.feed('<script defer src="/first"></script><script defer src="/second"></script>')
        tree.close()
        def loaded(refs,*args,**kwargs):
            bodies={"/first":"x"*3,"/second":"y"*2}
            return {key:bodies[href] for key,href in refs}
        with patch("script.MAX_SCRIPT_BYTES",4),patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(plan,[("s","x"*3)])
        self.assertEqual(plan.source_limit,{"candidate":2,"kind":"s","external":True,
                                           "phase":"retained","used_bytes":3,
                                           "needed_bytes":2,"max_bytes":4})

    def test_one_transient_byte_cannot_expand_the_module_registry(self):
        tree = Document(SITE)
        tree.feed('''<script>x</script>
                     <script type="module" src="/first"></script>
                     <script type="module" src="/second"></script>''')
        tree.close()
        def loaded(refs,*args,**kwargs):
            bodies={"/first":"a"*4,"/second":"b"}
            return {key:bodies[href] for key,href in refs}
        with patch("script.MAX_SCRIPT_BYTES",4),patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None,engine="/unused")
        self.assertEqual(plan,[("s","x"),("m","a"*4)])
        self.assertEqual(plan.source_limit,{"candidate":3,"kind":"m","external":True,
                                           "phase":"retained","used_bytes":4,
                                           "needed_bytes":1,"max_bytes":4})

    def test_one_transient_byte_unlocks_at_most_one_deferred_byte(self):
        tree = Document(SITE)
        tree.feed('''<script>x</script>
                     <script defer src="/first"></script>
                     <script defer src="/borrowed"></script>
                     <script defer src="/over"></script>''')
        tree.close()
        def loaded(refs,*args,**kwargs):
            bodies={"/first":"a"*4,"/borrowed":"b","/over":"c"}
            return {key:bodies[href] for key,href in refs}
        with patch("script.MAX_SCRIPT_BYTES",4),patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(plan,[("s","x"),("s","a"*4),("s","b")])
        self.assertEqual(plan.source_limit,{"candidate":4,"kind":"s","external":True,
                                           "phase":"retained","used_bytes":5,
                                           "needed_bytes":1,"max_bytes":5})

    def test_script_phase_boundaries_and_recovery_are_independent(self):
        def plan(bodies):
            tree = Document(SITE)
            tree.feed('''<script src="/immediate"></script>
                         <script src="/immediate-late"></script>
                         <script defer src="/deferred"></script>
                         <script defer src="/deferred-late"></script>''')
            tree.close()
            def loaded(refs,*args,**kwargs):
                return {key:bodies[href] for key,href in refs}
            with patch("script.assets",side_effect=loaded):
                return scripts(tree,SITE,"compatible",None)[0]

        with patch("script.MAX_SCRIPT_BYTES",4):
            exact=plan({"/immediate":"i"*4,"/immediate-late":"",
                        "/deferred":"d"*4,"/deferred-late":""})
        self.assertEqual(exact,[("s","i"*4),("s","d"*4)])
        self.assertIsNone(exact.source_limit)
        with patch("script.MAX_SCRIPT_BYTES",4):
            recovered=plan({"/immediate":"i"*5,"/immediate-late":"i",
                            "/deferred":"d"*5,"/deferred-late":"d"})
        self.assertEqual(recovered,[("s","i"),("s","d")])
        self.assertEqual(recovered.source_limit,{"candidate":1,"kind":"s","external":True,
                                                "phase":"transient","used_bytes":0,
                                                "needed_bytes":5,"max_bytes":4})

    def test_immediate_overflow_keeps_the_module_phase_and_async_module_order(self):
        bodies = {"/too":"xxx", "/small":"i", "/deferred":"d", "/async":"a"}
        tree = Document(SITE)
        tree.feed('''<script src="/too"></script>
                     <script type="module" src="/deferred"></script>
                     <script type="module" async src="/async"></script>
                     <script src="/small"></script>''')
        tree.close()
        def loaded(refs,*args,**kwargs):
            return {key:bodies[href] for key,href in refs}
        with patch("script.MAX_SCRIPT_BYTES",2), patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None)
        # Async modules keep their existing immediate scheduling, while both
        # module sources spend the independent registry/deferred byte pool.
        self.assertEqual(plan,[("m","a"),("s","i"),("m","d")])
        self.assertEqual(plan.source_limit,{"candidate":1,"kind":"s","external":True,
                                           "phase":"transient","used_bytes":0,
                                           "needed_bytes":3,"max_bytes":2})

    def test_immediate_overflow_freezes_only_a_conflicting_module_alias(self):
        alias="https://library.test:443/same.js"
        bodies = {"/same.js":"a", "/too":"xxxx", alias:"b", "/other.js":"c"}
        tree = Document(SITE)
        tree.feed(f'''<script type="module" src="/same.js"></script>
                      <script src="/too"></script>
                      <script type="module" src="{alias}"></script>
                      <script type="module" src="/other.js"></script>''')
        tree.close()
        def loaded(refs,*args,**kwargs):
            kwargs["module_addresses"].update((key,urljoin(SITE,href)) for key,href in refs)
            return {key:bodies[href] for key,href in refs}
        with patch("script.MAX_SCRIPT_BYTES",3), patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None,engine="/unused")
        self.assertEqual(plan,[("m","a"),("m","c")])
        self.assertEqual(list(plan.module_paths.values()),["/same.js","/other.js"])
        self.assertEqual(plan.source_limit,{"candidate":2,"kind":"s","external":True,
                                           "phase":"transient","used_bytes":0,
                                           "needed_bytes":4,"max_bytes":3})

    def test_boundary_rejected_alias_cannot_be_retried_with_a_third_spelling(self):
        aliases=("https://library.test:443/same.js","https://LIBRARY.test/same.js")
        bodies={"/same.js":"a",aliases[0]:"cc",aliases[1]:"b"}
        tree=Document(SITE)
        tree.feed(f'''<script type="module" src="/same.js"></script>
                      <script>12345678</script>
                      <script type="module" src="{aliases[0]}"></script>
                      <script type="module" src="{aliases[1]}"></script>''')
        tree.close()
        def loaded(refs,*args,**kwargs):
            kwargs["module_addresses"].update((key,urljoin(SITE,href)) for key,href in refs)
            return {key:bodies[href] for key,href in refs}
        with patch("script.MAX_SCRIPT_BYTES",10), patch("script.assets",side_effect=loaded):
            plan,_=scripts(tree,SITE,"compatible",None,engine="/unused")
        self.assertEqual(plan,[("s","12345678"),("m","a")])
        self.assertEqual(list(plan.module_paths.values()),["/same.js"])
        self.assertEqual(plan.module_sources,[("/same.js","a")])

    def test_retained_overflow_cannot_displace_an_admitted_command_from_another_pool(self):
        tree = Document(SITE)
        tree.feed('''<script defer src="/first"></script>
                     <script defer src="/too"></script>
                     <script>later</script>''')
        tree.close()
        def loaded(refs,*args,**kwargs):
            bodies={"/first":"a","/too":"12345"}
            return {key:bodies[href] for key,href in refs}
        with patch("script.MAX_SCRIPT_COMMANDS",1), patch("script.MAX_SCRIPT_BYTES",4), \
                patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(plan,[("s","a")])
        self.assertEqual(plan.source_limit,{"candidate":2,"kind":"s","external":True,
                                           "phase":"retained","used_bytes":1,
                                           "needed_bytes":5,"max_bytes":4})

    def test_large_script_does_not_starve_a_later_search_and_keeps_csp_and_sri(self):
        prefix = 'window.hits=["Bibliotek"];'
        render = 'document.querySelector("p").textContent=hits.join(", ");'
        update = 'hits.push("Malmö");'
        limit = len((prefix+update+render).encode())
        payloads = {"/init":prefix, "/chunk?private":'hits.push("private");'.ljust(limit+1),
                    "/view":render, "/update":update, "/extra":'hits.push("extra");',
                    "/tampered":b'hits.push("tampered");'}
        payloads["/extra"] = payloads["/extra"].ljust(limit)
        html = """<p>Loading</p>
        <script src="/init"></script>
        <script defer src="/chunk?private"></script>
        <script>hits.push("inline");</script>
        <script src="/tampered" integrity="sha256-AAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAAA="></script>
        <script defer src="/view"></script>
        <script src="/update"></script>
        <script src="/extra"></script>"""
        reply = Reply(html,SITE,"text/html","","","",True,("script-src 'self'",))

        def loaded(refs,*args,**kwargs):
            return {key:payloads[href] for key,href in refs}

        with patch("browser.fetch",return_value=reply), patch("script.assets",side_effect=loaded), \
                patch("script.MAX_SCRIPT_BYTES",limit):
            page = Session(SITE,"strict",ENGINE)
        self.addCleanup(page.close)
        result = page.render()
        self.assertEqual(result["scriptErrors"],0)
        self.assertEqual([r["data"] for r in result["runs"] if r["kind"]=="text" and r["data"].strip()],
                         ["Bibliotek, Malmö"])
        report = {}
        page.script_source_limit["url"] = "/private"
        record_fetches(report,page)
        self.assertEqual(report["script_source_limit"],{
            "candidate":2, "kind":"s", "external":True, "phase":"retained", "used_bytes":0,
            "needed_bytes":limit+1, "max_bytes":limit,
        })
        self.assertNotIn("private",repr(report))
        followup = {}
        record_fetches(followup,page,new_document=False)
        self.assertNotIn("script_source_limit",followup)

    def test_source_limit_counts_utf8_and_does_not_grant_an_extra_byte(self):
        tree = Document(SITE)
        tree.feed("<script>å</script><script>😀</script><script>å</script><script>z</script>")
        tree.close()
        with patch("script.MAX_SCRIPT_BYTES",4):
            plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(plan,[("s","å"),("s","å")])
        self.assertEqual(plan.source_limit,{"candidate":2,"kind":"s","external":False,
                                          "phase":"transient","used_bytes":2,
                                          "needed_bytes":4,"max_bytes":4})

    def test_raw_integrity_recovery_keeps_bom_and_does_not_rehash_oversize_duplicates(self):
        import hashlib
        large = b"oversized"
        small = b"\xef\xbb\xbfok"
        tree = Document(SITE)
        tree.feed(tag(sri(large),"/a")*8+tag(sri(small),"/b"))
        tree.close()
        def loaded(refs,*args,**kwargs):
            return {key:large if href=="/a" else small for key,href in refs}
        with patch("script.MAX_SCRIPT_BYTES",2), patch("script.assets",side_effect=loaded), \
                patch("script.hashlib.new",wraps=hashlib.new) as digest:
            plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(plan,[("s","ok")])
        self.assertEqual([call.args[1] for call in digest.call_args_list],[large,small])

    def test_recovery_cannot_displace_an_earlier_deferred_command(self):
        tree = Document(SITE)
        tree.feed('<script defer src="/first"></script><script>12345</script><script>b</script>')
        tree.close()
        def loaded(refs,*args,**kwargs):
            return {refs[0][0]:"a"}
        with patch("script.MAX_SCRIPT_COMMANDS",1), patch("script.MAX_SCRIPT_BYTES",4), \
                patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(plan,[("s","a")])

    def test_slow_initial_scripts_do_not_starve_other_blocking_scripts(self):
        tree = Document(SITE)
        tree.feed("".join(f'<script>I{i}</script>' for i in range(30))+
                  "".join(f'<script src="/{i}"></script>' for i in range(25)))
        tree.close()
        ready = threading.Event()
        lock = threading.Lock()
        starts, deadlines = [], set()
        # The first six responses are available only after all six requests.
        # Fail boundedly on a smaller pool. Keep the 25th URL outside the cap.
        def deliver(url, *args, **options):
            with lock:
                starts.append(url)
                deadlines.add(options["deadline"])
                if len(starts) == 6:
                    ready.set()
            if not ready.wait(1):
                raise TimeoutError("queue blocked")
            return Reply(url.rsplit("/",1)[1],url,"text/javascript","","","")
        with patch("assets.context",return_value=object()), patch("assets.fetch",side_effect=deliver):
            sources,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(sources,[("s",f"I{i}") for i in range(30)]+
                         [("s",str(i)) for i in range(24)])
        self.assertCountEqual(starts,[SITE+str(i) for i in range(24)])
        self.assertEqual(len(deadlines),1)

    def test_candidate_command_and_source_byte_limits_are_independent(self):
        def plan(markup, fetched=None):
            tree = Document(SITE)
            tree.feed(markup)
            tree.close()
            with patch("script.assets",return_value=fetched or {}):
                return scripts(tree,SITE,"compatible",None)[0]

        empty = "<script></script>"
        self.assertEqual(plan(empty*127+"<script>LAST</script>"),[("s","LAST")])
        self.assertEqual(plan(empty*128+"<script>TOO_LATE</script>"),[])
        self.assertEqual(plan("".join(f"<script>S{i}</script>" for i in range(65))),
                         [("s",f"S{i}") for i in range(64)])
        large = "x"*(360*1024)
        self.assertEqual(plan(f"<script>{large}</script>"*3),[("s",large)]*2)

    def test_module_identity_limit_cannot_displace_later_classic_scripts(self):
        tree = Document(SITE)
        tree.feed("".join(f'<script type="module" src="/{i}.js"></script>' for i in range(25))+
                  "".join(f"<script>C{i}</script>" for i in range(40)))
        tree.close()

        def loaded(refs, *args, module_addresses, **options):
            result = {}
            for ref,href in refs:
                module_addresses[ref] = SITE+href.lstrip("/")
                result[ref] = "M"+href
            return result

        with patch("script.assets",side_effect=loaded):
            plan,_ = scripts(tree,SITE,"compatible",None)
        self.assertEqual(plan[:40],[("s",f"C{i}") for i in range(40)])
        self.assertEqual(len(plan),64)
        self.assertEqual(len(plan.module_paths),24)

    def test_observe_only_eligible_unique_loads_in_source_order(self):
        markup = """<script src="/slow?private"></script>
                    <script src="https://blocked.test/private"></script>
                    <script src="/slow?private"></script>
                    <script src="/fast"></script>"""
        reply = Reply(markup,SITE,"text/html","","","")
        ready = threading.Event()
        def deliver(url,*args,**kwargs):
            if url.endswith("/fast"):
                ready.set()
                return Reply("window.done=true",url,"text/javascript","","","")
            ready.wait(1)
            raise TimeoutError("private query")
        with patch("browser.fetch",return_value=reply), patch("assets.context",return_value=object()), \
                patch("assets.fetch",side_effect=deliver) as load:
            result = search_probe()
        self.assertEqual(load.call_count,2)
        failed,ok = result["script_loads"]
        self.assertEqual((failed["id"],failed["error"],failed["network_phase"]),(1,"TimeoutError","unknown"))
        self.assertEqual((ok["id"],ok["status"]),(2,200))
        for row in (failed,ok):
            self.assertGreaterEqual(row["queued_ms"],0)
            self.assertGreaterEqual(row["ms"],0)
        self.assertEqual(result["requests"],0)
        self.assertEqual(result["script"],"active")
        self.assertNotIn("private",repr(result))
        self.assertNotIn("blocked.test",repr(result))

    def test_public_result_paint_drops_selector_and_document_data(self):
        markup = """<style>:root{--surface:var(--ink);--ink:#123;--private:#fff}
                  .private{background:var(--surface);background-image:url(/private)}</style>
                  <div part="results" class="private">
                  <a href="/bibliotek">Bibliotek</a></div>"""
        reply = Reply(markup,SITE,"text/html","","","")
        with patch("browser.fetch",return_value=reply):
            result = search_probe()
        colors = result["first_hit_colors"]
        self.assertEqual(colors["fills"],["#112233"])
        self.assertEqual([entry[1] for entry in colors["palette_candidates"]],
                         ["--surface","--ink","background"])
        self.assertNotIn("private",repr(colors))
