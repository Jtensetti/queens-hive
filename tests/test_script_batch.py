"""External script scheduling, response order and privacy of the network probe."""
from pathlib import Path
import sys
import threading
import unittest
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).parent))
from real_sites import search_probe
from document import Document
from script import scripts
from transport import Reply

SITE = "https://library.test/"


class ScriptBatch(unittest.TestCase):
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
