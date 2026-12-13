"""List markers and inherited styles as used by linked search cards."""
import unittest
from test_page import render


class ListTypography(unittest.TestCase):
    def test_explicit_inherited_color_and_unstyled_link_are_distinct(self):
        runs = render("""<style>.card {color:inherit} a .date {color:currentColor}</style>
            <a href="/news">News</a><a href="/one" class="card">Headline</a>
            <div style="color:#334455"><a class="card" href="/two">
            <time class="date">Today</time><b style="color:unset">Caption</b>
            <span style="color:#006600">Label</span></a></div>""")
        self.assertEqual([(r["data"],r["color"]) for r in runs if r["data"].strip() and r["kind"]=="text"],
                         [("News",""),("Headline","inherit"),("Today","#334455"),
                          ("Caption","#334455"),("Label","#006600")])

    def test_inherit_overrides_heading_defaults(self):
        runs = render("""<style>h3 {font-weight:inherit;font-size:inherit}</style>
            <article style="font-size:20px;font-weight:500"><h3>Card</h3></article>
            <h3>Outside</h3>""")
        self.assertEqual([(r["data"],r["size"],r["medium"],r["bold"])
                          for r in runs if r["kind"]=="text" and r["data"].strip()],
                         [("Card","20px",True,False),("Outside","16px",False,False)])

    def test_none_removes_only_the_marker(self):
        runs = render("""<style>.results {list-style-type:none}</style>
            <ol class="results"><li><a href="/a">A</a></li><li><a href="/b">B</a></li></ol>
            <ol><li style="list-style:none">C</li><li>D</li></ol>""")
        self.assertEqual([r["data"] for r in runs if r["kind"]=="item"],["2."])
        self.assertEqual([(r["data"],r["href"]) for r in runs if r["kind"]=="text" and r["data"].strip()],
                         [("A","/a"),("B","/b"),("C",""),("D","")])
        first, second = [i for i,r in enumerate(runs) if r["data"] in ("A","B")]
        self.assertIn("block",[r["kind"] for r in runs[first+1:second]])

    def test_decimal_on_unordered_list(self):
        runs = render('<ul style="list-style:decimal"><li>A</li><li value="8">B</li></ul>')
        self.assertEqual([r["data"] for r in runs if r["kind"]=="item"],["1.","2."])

    def test_nested_lists_and_reenabled_items(self):
        runs = render("""<style>ol {list-style:none} .visible {list-style-type:decimal}</style>
            <ol><li>A<ul><li>B</li></ul></li><li class="visible">C</li></ol>
            <ul style="list-style:square"><li>D</li><li style="list-style-type:circle">E</li></ul>""")
        self.assertEqual([r["data"] for r in runs if r["kind"]=="item"],["•","2.","▪","◦"])
