"""When a selector recurs, each property retains its own source order."""
import unittest
from test_page import render
from test_solid_colors import sheet


class RepeatedSelectors(unittest.TestCase):
    def test_repeated_gap_keeps_its_last_position(self):
        for css in ("nav{gap:4px;column-gap:2px;gap:12px}",
                    "nav{gap:4px}nav{column-gap:2px;gap:12px}nav{color:blue}",
                    "nav{grid-column-gap:4px;gap:12px 8px;grid-column-gap:12px}",
                    "nav{row-gap:12px;column-gap:12px;gap:invalid}"):
            with self.subTest(css=css):
                page = f'<style>{css}</style><nav style="display:flex"><b>A</b><b>B</b></nav>'
                track = next(r["tracks"][0] for r in render(page) if r["data"] == "B")
                self.assertEqual((track["rowgap"], track["gap"]), ("12px", "12px"))

    def test_grid_and_flex_gaps_cascade_per_axis(self):
        markup = """<style>
            .cards {display:grid;grid-template-columns:repeat(3,1fr);column-gap:0px;row-gap:0px}
            @media (min-width:800px){main.cards{gap:16px 32px}}
            nav {display:flex;column-gap:0px;row-gap:6px}
            #tools {grid-row-gap:4px}
            </style><main class="cards"><a href="/1">A</a><a href="/2">B</a></main>
            <nav id="tools" style="grid-gap:12px;column-gap:8px"><a href="/3">C</a><a href="/4">D</a></nav>"""
        for width, card in ((390, ("0px", "0px")), (1280, ("16px", "32px"))):
            with self.subTest(width=width):
                links = [r for r in render(markup, width) if r["kind"] == "text" and r["href"]]
                self.assertEqual([r["href"] for r in links], ["/1", "/2", "/3", "/4"])
                self.assertEqual([(t["rowgap"], t["gap"]) for r in links for t in r["tracks"]],
                                 [card, card, ("12px", "8px"), ("12px", "8px")])

    def test_equal_specificity_preserves_each_property(self):
        rows = render("""<style>.a{color:red;font-size:17px}
            .b{color:blue;font-size:19px;font-style:italic}
            .a{font-weight:bold;font-size:21px}
            .b{font-family:monospace}</style><p class="b a">Hit</p>""")
        item, = [r for r in rows if r["data"]=="Hit"]
        self.assertEqual((item["color"],item["size"]),("blue","21px"))
        self.assertTrue(item["bold"] and item["italic"] and item["mono"])

    def test_hidden_link_does_not_reappear_on_color_change(self):
        markup = """<style>.row {display:flex;padding:16px;background-color:red}
            .off {display:none} @media(min-width:700px){.row{color:blue}}
            </style><a class="off row" href="/inactive">Inactive</a>
            <a class="row" href="/active">Active</a>"""
        for width in (390,1024,1440):
            rows = render(markup,width)
            self.assertEqual([r["data"] for r in rows if r["kind"]=="text" and r["data"].strip()],["Active"])
            self.assertEqual([r["linkBox"] for r in rows if r.get("linkBox")],["start:16px","end"])
            self.assertEqual([r["background"] for r in rows if r.get("background")],["#ff0000"])

    def test_grouped_and_specific_selectors_with_inline_override(self):
        rows = render("""<style>#x{font-size:24px}.a,.c{color:red}.b{color:blue}
             .a{font-size:18px}.c{font-weight:bold}</style>
             <p id="x" class="b a">One</p><p class="c b">Two</p>
             <p class="b a" style="color:green">Three</p>""")
        one,two,three = [r for r in rows if r["kind"]=="text" and r["data"].strip()]
        self.assertEqual([one["color"],two["color"],three["color"]],["blue","blue","green"])
        self.assertEqual(one["size"],"24px")
        self.assertTrue(two["bold"])

    def test_preserve_admission_limits_and_latest_overrides(self):
        css = ".a{color:red;padding:1px}.b{color:blue}.a{font-weight:bold;background:navy}.a{color:green}"
        self.assertEqual(sheet(css),".a{padding:1px}.b{color:blue}.a{font-weight:bold;background-color:#000080}.a{color:green}")
        # A saturated rule budget still admits the same layout selectors.
        classes = ["row"+str(i) for i in range(24)]
        rules = "".join("."+c+"{display:block}" for c in classes)
        out = sheet(rules+".row0{color:blue}",classes=classes,count=6000)
        self.assertEqual(out.count("{"),24)
        self.assertEqual(out.count("display:block"),24)
        self.assertLessEqual(len(out),65536)

    def test_partial_admission_after_byte_limit(self):
        # A long declaration can exceed the remaining bytes while the
        # background in the same rule still fits. Do not revive the style.
        classes = ["r"+str(i) for i in range(125)]
        css = "".join("."+c+"{font-family:"+"a"*510+"}" for c in classes)
        rows = sheet(css+".a{font-style:italic}.a{font-family:"+"x"*500+";background:red}",
                     classes=classes+["a"])
        self.assertIn(".a{background-color:#ff0000}",rows)
        self.assertNotIn("italic",rows)
        self.assertLessEqual(len(rows),65536)
