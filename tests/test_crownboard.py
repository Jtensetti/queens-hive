import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from browser import Session
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))


def run_with(page, text):
    return next(r for r in page["runs"] if r["kind"] == "text" and r["data"].strip() == text)


class Crownboard(unittest.TestCase):
    def open(self, html, csp=False):
        reply = Reply(html, "https://example.test/", "text/html", "TLS", "group", "cipher", csp)
        with patch("browser.fetch", return_value=reply):
            session = Session(reply.address, "strict", ENGINE)
        self.addCleanup(session.close)
        return session

    def test_dom_events_and_stable_nodes(self):
        session = self.open('''<main><a href="/elsewhere"><em>Change</em></a><p>waiting</p></main>
            <script>const main=document.querySelector("main"); let count=0;
            document.addEventListener("DOMContentLoaded",()=>{document.title="Ready"});
            main.addEventListener("click", e=>{
                e.preventDefault(); const p=document.querySelector("p"); p.textContent="Count "+(++count);
                p.style.color="red"; p.classList.add("seen");
            });</script><noscript>disabled</noscript>''')
        page = session.render()
        self.assertEqual((page["title"], page["javascript"],page["scriptErrors"]), ("Ready","active",0))
        self.assertNotIn("disabled", [r["data"] for r in page["runs"]])
        target = run_with(page, "Change")["target"]
        for n in (1, 2):
            page = session.click(target)
            self.assertNotIn("follow", page)
            self.assertEqual(run_with(page, f"Count {n}")["color"], "red")
            self.assertEqual(run_with(page, "Change")["target"], target)

    def test_link_default_and_detached_node(self):
        session = self.open('<a href="/next" onclick="this.className=\'read\'">Next</a>'
                            '<button onclick="this.remove()">Remove</button>')
        page = session.render()
        self.assertEqual(session.click(run_with(page, "Next")["target"])["follow"], "https://example.test/next")
        node = run_with(page, "Remove")["target"]
        after = session.click(node)
        self.assertNotIn("Remove", [r["data"] for r in after["runs"]])
        self.assertNotIn("follow",session.click(node))

    def test_body_load_and_link_retarget(self):
        session = self.open("""<body onload="document.title='Loaded'"><a href="/old"
            onclick="this.href='/current'"><em>Open</em></a></body>""")
        page = session.render()
        self.assertEqual(page["title"],"Loaded")
        self.assertEqual(session.click(run_with(page,"Open")["target"])["follow"],"https://example.test/current")

    def test_edit_create_and_remove(self):
        session = self.open('''<input value="seed"><button id="add">Add</button><ul></ul>
        <script>const field=document.querySelector("input");
        field.addEventListener("input",()=>document.title=field.value);
        document.getElementById("add").onclick=()=>{
            const li=document.createElement("li"); li.append(field.value);
            const btn=document.createElement("button"); btn.textContent="Delete"; li.appendChild(btn);
            btn.onclick=()=>li.remove(); document.querySelector("ul").append(li);
            field.value=""; field.focus();
        };</script>''')
        page = session.render()
        control = next(r for r in page["runs"] if r["kind"] == "input")
        self.assertEqual(control["data"],"seed")
        added = session.click(run_with(page, "Add")["target"], {str(control["target"]):"Bivax"})
        self.assertEqual(added["title"],"Bivax")
        run_with(added, "Bivax")
        self.assertEqual(next(r for r in added["runs"] if r["kind"]=="input")["data"],"")
        deleted = session.click(run_with(added,"Delete")["target"])
        self.assertNotIn("Bivax",[r["data"] for r in deleted["runs"]])
        self.assertEqual(deleted["scriptErrors"],0)

    def test_grid_nested_flex_and_cascade(self):
        session = self.open('''<style>.grid{display:grid;grid-template-columns:repeat(2, 1fr);gap:8px 12px}
        main.grid > .row {display:flex;gap:4px} .row strong{flex-grow:2;color:red} strong{color:blue}
        .hide{display:none}</style><main class="grid"><section class="hide">invisible</section>
        <section class="row"><i>A</i><strong>B</strong></section>
        <p>C</p><p>D</p></main>''')
        page = session.render()
        a,b,c,d = [run_with(page,k) for k in "ABCD"]
        tracks = b["tracks"]
        self.assertEqual(len(tracks),2)
        self.assertEqual((tracks[0]["column"],tracks[0]["cols"],tracks[0]["gap"],tracks[0]["rowgap"]), (0,2,"12px","8px"))
        self.assertEqual((a["tracks"][1]["weight"],tracks[1]["weight"],tracks[1]["units"]),(1,2,3))
        self.assertEqual((c["tracks"][0]["column"],d["tracks"][0]["row"],b["color"]),(1,1,"red"))
        self.assertNotIn("invisible",[r["data"] for r in page["runs"]])

    def test_deferred_external_script_and_origin_filter(self):
        def fetch_script(url, mode, cafile, **options):
            self.assertEqual((url, options["within"]),("https://example.test/after.js", ("example.test",443)))
            return Reply("window.order += 'D'",url,"text/javascript","TLS","group","cipher")
        html = """<script src="/after.js" defer></script><script src="https://other.invalid/site.js"></script>
        <script defer>window.order='I'</script><script type="module">window.order += 'M'</script>
        <p></p><script>window.order += 'C';document.addEventListener('DOMContentLoaded',()=>{
        document.querySelector('p').textContent=order});</script>"""
        with patch("assets.fetch", side_effect=fetch_script) as calls:
            page = self.open(html).render()
        self.assertEqual(calls.call_count,1)
        run_with(page,"ICDM")
        self.assertEqual(page["scriptErrors"],0)

    def test_permissions_and_unsupported_scripts(self):
        snippet = '<p>fallback</p><script>document.querySelector("p").textContent="ran"</script>'
        for html,header in [(snippet,True),('<meta http-equiv="Content-Security-Policy" content="default-src none">'+snippet,False)]:
            p = self.open(html,header).render()
            self.assertEqual(p["javascript"],"blocked-csp")
            run_with(p,"fallback")
        session = self.open('''<p id="out"></p><script type="application/json">throw 1</script>
            <script integrity="dummy">throw 2</script><script type="module">import "./unavailable.js"</script>
            <script>document.getElementById("out").textContent=[typeof fetch,typeof require,typeof std].join("/");</script>''')
        p = session.render()
        run_with(p,"undefined/undefined/undefined")
        self.assertEqual(p["scriptErrors"],1)

    def test_unresponsive_script_and_listener_errors(self):
        p = self.open('<p>Still readable</p><script>while(true){}</script>').render()
        self.assertEqual((p["javascript"],p["interactive"]),("stopped",False))
        run_with(p,"Still readable")
        s = self.open('<button onclick="throw new Error()">Click</button>')
        self.assertEqual(s.click(run_with(s.render(),"Click")["target"])["scriptErrors"],1)

    def test_realm_is_per_document(self):
        source='<p></p><script>window.count=(window.count || 0)+1;document.querySelector("p").textContent=String(count)</script>'
        for session in [self.open(source),self.open(source)]:
            run_with(session.render(),"1")
