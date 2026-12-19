"""Content-free stage counts for the opt-in CSS projection probe."""
import unittest

from test_page import ENGINE
from browser import Session
from real_sites import record_fetches
from styles import prepare


class StyleProjection(unittest.TestCase):
    def test_counts_active_rules_and_final_declarations_without_source_values(self):
        nodes = [
            dict(tag="document",classes=[],ident="",parent=-1,style=""),
            dict(tag="main",classes=[],ident="",parent=0,style=""),
            dict(tag="p",classes=["item"],ident="",parent=1,style=""),
            dict(tag="p",classes=[],ident="",parent=1,style=""),
            dict(tag="div",classes=["scope"],ident="",parent=0,style=""),
        ]
        css = ("main{display:grid;grid-template-columns:repeat(2,1fr);gap:8px}"
               ".item{color:#123456}.scope > .item{font-weight:bold}"
               "aside{display:none}.missing{color:red}")
        projection = {}
        prepare(css,nodes,1280,projection=projection)
        self.assertEqual(projection,{
            "source_rules":5,
            "emitted_rules":3,
            "emitted_declarations":5,
        })
        self.assertEqual(set(projection),{
            "source_rules","emitted_rules","emitted_declarations",
        })
        self.assertNotIn("item",repr(projection))
        self.assertNotIn("123456",repr(projection))

    def test_page_field_is_absent_without_explicit_probe(self):
        ordinary = Session("hive:home","strict",ENGINE)
        probed = Session("hive:home","strict",ENGINE,style_probe=True)
        self.addCleanup(ordinary.close)
        self.addCleanup(probed.close)
        ordinary_page = ordinary.render()
        probed_page = probed.render()
        self.assertNotIn("styleProjection",ordinary_page)
        self.assertEqual(probed_page["runs"],ordinary_page["runs"])
        projection = probed_page["styleProjection"]
        self.assertEqual(set(projection),{
            "source_rules","emitted_rules","emitted_declarations",
        })
        self.assertTrue(all(type(value) is int and value>=0 for value in projection.values()))
        report = {}
        record_fetches(report,probed)
        self.assertEqual(report["style_projection"],projection)
        self.assertNotIn("Queen",repr(report["style_projection"]))


if __name__ == "__main__":
    unittest.main()
