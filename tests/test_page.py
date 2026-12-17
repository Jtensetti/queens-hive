import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from browser import navigate
from document import Document, PageTooLarge
import json
import subprocess

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))


def render(markup, width=1280):
    doc = Document("https://example.test/a")
    doc.feed(markup)
    raw = json.dumps(doc.finish(width=width))
    result = subprocess.run([ENGINE], input=raw, text=True, capture_output=True, timeout=15)
    assert result.returncode == 0, result.stderr
    return json.loads(result.stdout)


class EngineTests(unittest.TestCase):
    def test_html_attribute_order_and_duplicates(self):
        doc = Document("https://example.test/")
        doc.feed('<b data-item-id="42" data-note--text="ok" DATA-ITEM-ID="lost" hidden>')
        self.assertEqual(list(doc.dom[1][2].items()),
                         [("data-item-id","42"),("data-note--text","ok"),("hidden","")])

    def test_first_actions(self):
        page = navigate("hive:home", "strict", ENGINE)
        links = [r["href"] for r in page["runs"] if r["href"]]
        self.assertEqual(list(dict.fromkeys(links)), ["hive:open", "hive:tabs", "hive:new", "hive:profiles", "hive:style"])
        heading = next(r for r in page["runs"] if r["data"] == "Queen’s Hive")
        self.assertTrue(heading["medium"])
        self.assertFalse(heading["bold"])

    def test_real_navigation(self):
        for addr in ("hive:home", "hive:keys", "hive:engine"):
            page = navigate(addr, "strict", ENGINE)
            self.assertTrue(page["title"])
            self.assertTrue(any(r["href"].startswith("hive:") for r in page["runs"]))

    def test_cascade_inheritance_and_links(self):
        runs = render('<style>#x{color:#120000}.a{color:blue}p{color:red}</style>'
                      '<p class="a" id="x"><a href="../next"><strong>A &amp; B</strong></a>'
                      '<span style="color:green">C</span></p>')
        a, c = [r for r in runs if r["kind"] == "text"]
        self.assertEqual((a["data"], a["color"], a["bold"], a["href"]), ("A & B", "#120000", True, "../next"))
        self.assertEqual(c["color"], "green")

    def test_indexed_selectors_preserve_cascade_and_document_order(self):
        # More nodes than rules enables the bounded single-selector index.
        css = ("*{color:black}p{color:grey}.alpha{color:red}.beta{color:blue}"
               ".outer > section .beta{font-size:21px}.alpha.beta{font-weight:bold}"
               "#chosen{color:purple}.hidden{display:none}")
        markup = ('<main class="outer"><section>'
                  '<p class="beta alpha beta">First</p>'
                  '<p id="chosen" class="beta alpha">Second</p>'
                  '<p class="alpha beta" style="color:green">Third</p>'
                  '<p class="hidden">Omit</p></section></main>' + '<div></div>'*8)
        text = [r for r in render(f"<style>{css}</style>"+markup) if r["kind"]=="text"]
        self.assertEqual([(r["data"],r["color"]) for r in text],
                         [("First","blue"),("Second","purple"),("Third","green")])
        self.assertTrue(all(r["bold"] and r["size"]=="21px" for r in text))

    def test_inert_and_malformed(self):
        runs = render('<style>.off {display:none}</style><p>First<p><i>Second'
                      '<script>bad()</script><span class="off"><b>secret</b></span><br>Third')
        self.assertEqual([r["data"] for r in runs if r["kind"] == "text"], ["First", "Second", "Third"])
        self.assertIn("line", [r["kind"] for r in runs])

    def test_noscript_fallback(self):
        runs = render('<script>run()</script><noscript><a href="/news">Nyheter</a></noscript>')
        self.assertEqual([(r["data"], r["href"]) for r in runs if r["kind"] == "text"], [("Nyheter", "/news")])

    def test_large_article_reuses_element_paths(self):
        doc = Document("https://example.test/article")
        doc.feed("<div>" * 25 + "<p><a>word</a></p>" * 1000 + "</div>" * 25)
        model = doc.finish()
        self.assertEqual(len([a for a in model["atoms"] if a["kind"]=="text"]),1000)
        ref = next(a["node"] for a in model["atoms"] if a["kind"]=="text")
        self.assertEqual(model["nodes"][ref]["path"][-1],ref)
        self.assertTrue(all("path" not in a for a in model["atoms"]))

    def test_scoped_is_utility_and_selector_lists(self):
        html = """<style>
          .list .item{display:flex}
          .scope :is(.hidden){display:none}
          .scope :is(.x,.unrelated,.z){display:none}
          .scope > :is( #active ){color:blue}
          @media (max-width: 600px){.scope :is(.hidden){display:block}}
          </style>
          <div class="scope list"><div class="item hidden">Duplicate</div><b id="active">Shown</b></div>
          <b class="hidden">Other scope</b><i class="unrelated">Unrelated</i>"""
        for width,duplicate in [(520, True), (1280, False)]:
            text = {r["data"]:r for r in render(html,width) if r["kind"]=="text" and r["data"].strip()}
            self.assertEqual("Duplicate" in text, duplicate)
            self.assertIn("Unrelated", text)
            self.assertIn("Other scope", text)
            self.assertEqual(text["Shown"]["color"],"blue")

    def test_responsive_utilities(self):
        html = r"""<style>@layer utilities {
          :root { --spacing: 1rem } .grid {display:grid;gap:var(--spacing)}
          .grid-cols-1{grid-template-columns:1fr}
          @media (width >= 48rem) {.md\:grid-cols-3{grid-template-columns:repeat(3,minmax(0,1fr))}}
          @media print { .grid {display:none} }
        }</style><main class="grid grid-cols-1 md:grid-cols-3"><p>A</p><p>B</p><p>C</p></main>"""
        for width,cols in [(375,1),(768,3),(1400,3)]:
            run = next(r for r in render(html,width) if r["data"]=="B")
            self.assertEqual((run["tracks"][0]["cols"],run["tracks"][0]["gap"]),(cols,"16px"))

    def test_bounded_top_margin_reaches_only_the_opening_block(self):
        html = """<style>
          .cards {display:grid; margin-top:-3rem}
          section.later {margin:12px 0 0}
          #reset {margin-top:-20px!important}
          .reset {margin-top:0!important}
          .unsupported {margin-top:calc(10px - 2px)}
          </style><main><section id="cards" class="cards">Cards</section>
          <section id="later" class="later">Later</section>
          <section id="reset" class="reset">Reset</section>
          <section id="plain" class="unsupported" style="margin-top:7px">Plain</section></main>"""
        doc = Document("https://example.test/a")
        doc.feed(html)
        model = doc.finish()
        ids = {attrs.get("id"):i for i,(_,_,attrs,_) in enumerate(doc.dom) if "id" in attrs}
        self.assertEqual({name:doc.top_margins.get(ids[name]) for name in ids},
                         {"cards":-48,"later":12,"reset":-20,"plain":7})
        result = subprocess.run([ENGINE], input=json.dumps(model), text=True, capture_output=True, check=True)
        self.assertFalse(any("marginTop" in run for run in json.loads(result.stdout)))

    def test_menu_fallback_respects_hidden_and_resizes(self):
        html = '<style>.closed{display:none}</style><nav><ul class="closed"><li>X<li>Y</ul><ul><li>A<li>B</ul></nav>'
        for width,count in [(320,1),(900,2)]:
            runs = render(html,width)
            self.assertEqual([r["data"] for r in runs if r["kind"]=="text"],["A","B"])
            self.assertEqual(next(r for r in runs if r["data"]=="A")["tracks"][0]["cols"],count)

    def test_implicit_end_tags_preserve_sibling_order(self):
        for wrapper,markup,tags in [
            ("table","<tr><th>A<th>B<tr><td>C<td>D",["tr","tr"]),
            ("dl","<dt>A<dd>B",["dt","dd"]),
            ("select","<option>A<option>B",["option","option"])]:
            doc = Document("https://example.test/")
            doc.feed(f"<{wrapper}>" + markup*100 + f"</{wrapper}>")
            nodes = doc.finish()["nodes"]
            self.assertEqual([nodes[j]["tag"] for j in nodes[1]["children"]],tags*100)
            if wrapper == "table":
                self.assertEqual(len(nodes[2]["children"]),2)

    def test_long_flat_document_and_upper_bound(self):
        doc = Document("https://example.test/")
        doc.feed("<p>Text</p>" * 8200)
        self.assertEqual(len(doc.finish()["nodes"]),8201)
        with self.assertRaises(PageTooLarge):
            doc.feed("<hr>" * 2000)

    def test_grid_breakpoints_without_stylesheet_and_explicit_override(self):
        html = '<main class="grid lg:grid-cols-4 grid-cols-1 md:grid-cols-2"><p>A</p><p>B</p></main>'
        for width,cols in [(375,1),(767,1),(768,2),(1024,4)]:
            row = next(r for r in render(html,width) if r["data"]=="B")
            self.assertEqual(row["tracks"][0]["cols"],cols)
        css = "<style>main{grid-template-columns:repeat(3,1fr)}</style>"
        row = next(r for r in render(css+html) if r["data"]=="B")
        self.assertEqual(row["tracks"][0]["cols"],3)

    def test_wrapping_flex_can_use_grid_utility_widths(self):
        html = ('<style>.grid,.row{display:flex;flex-wrap:wrap}</style>'
                '<ul class="grid grid-cols-2"><li>A<li>B<li>C</ul>')
        cells = [r["tracks"][0] for r in render(html) if r["kind"]=="text"]
        self.assertEqual([(t["row"],t["column"]) for t in cells],[(0,0),(0,1),(1,0)])
        single = html.replace("flex-wrap:wrap","flex-wrap:nowrap")
        self.assertEqual([r["tracks"][0]["cols"] for r in render(single) if r["kind"]=="text"],[3]*3)
        closed = html.replace("display:flex","display:none")
        self.assertFalse(any(r["kind"]=="text" for r in render(closed)))

    def test_depth_budget(self):
        with self.assertRaises(PageTooLarge):
            render("<div>" * 80)

    def test_list_flow_and_pre_override(self):
        runs = render('<ol start="4"><li>four<li value="9">nine<ul><li>X</ul></ol>'
                      '<pre>A<span style="white-space:normal;text-align:right">B</span></pre>')
        self.assertEqual([(r["data"], r["indent"]) for r in runs if r["kind"] == "item"],
                         [("4.", 1), ("9.", 1), ("•", 2)])
        b = next(r for r in runs if r["data"] == "B")
        self.assertEqual((b["mono"], b["pre"], b["align"]), (True, False, "right"))


class PaletteTests(unittest.TestCase):
    def lookup(self, query):
        tabs = [{"title": "Artikel", "address": "https://example.test/"},
                {"title": "Start", "address": "hive:home"}]
        raw = json.dumps({"query": query, "tabs": tabs})
        output = subprocess.run([ENGINE.with_name("hive-commands")], input=raw, text=True,
                                capture_output=True, timeout=5, check=True)
        return json.loads(output.stdout)

    def test_all_local_commands_remain_reachable(self):
        actions = [c["action"] for c in self.lookup("  : ")]
        self.assertEqual(actions, ["new", "restore", "find", "copy", "keys", "studio",
                                   "profiles", "vault", "saveLogin", "pin", "theme", "lock",
                                   "strict", "hybrid", "compatible"])
        self.assertEqual([c["action"] for c in self.lookup(":profil")],
                         ["profiles", "theme", "lock"])
        self.assertEqual(self.lookup(":saknas"), [])

    def test_tab_commands_and_address(self):
        self.assertEqual(self.lookup("@arti")[0]["index"], 0)
        self.assertEqual(self.lookup("@saknas"), [])
        self.assertEqual(self.lookup(":strikt")[0]["action"], "strict")
        self.assertEqual(self.lookup("example.test")[0]["target"], "https://example.test")
        self.assertEqual([x["action"] for x in self.lookup("")], ["tabs", "commands"])
