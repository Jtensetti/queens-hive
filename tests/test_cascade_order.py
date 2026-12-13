"""When a selector recurs, each property retains its own source order."""
import unittest
from test_page import render
from test_solid_colors import sheet


class RepeatedSelectors(unittest.TestCase):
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
