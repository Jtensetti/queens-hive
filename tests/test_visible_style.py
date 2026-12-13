"""Inheritance and visibility must survive skipping unused paint work."""
from test_page import render
import unittest


class VisibleStyle(unittest.TestCase):
    def test_hidden_branch_does_not_spill_into_siblings(self):
        rows = render("""<main><ol><li hidden><a href="/hidden">Secret</a></li>
            <li><a href="/show">Visible</a></li></ol></main>
            <section style="display:none"><input name=x><p>More</p><img src="/a.png"></section>""")
        self.assertEqual([(r["data"],r["href"]) for r in rows if r["kind"] in ("text","item","input","image")
                          and (r["kind"]!="text" or r["data"].strip())],[("2.",""),("Visible","/show")])

    def test_all_style_defaults_and_single_late_override(self):
        for style in ("", "font-style:italic; color:#005533; font-family:monospace; "
                          "font-size:21px; text-align:center; white-space:pre"):
            rows = render('<div><p><span>First</span></p><p style="'+style+'"><span>Last</span></p></div>')
            visible=[(r["italic"],r["color"],r["mono"],r["size"],r["align"],r["pre"])
                     for r in rows if r["kind"]=="text"]
            default=(False,"",False,"16px","start",False)
            self.assertEqual(visible,[default,(True,"#005533",True,"21px","center",True) if style else default])
