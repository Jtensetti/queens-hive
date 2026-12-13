"""Block fills travel with layout boundaries, independently of text or clicks."""
import unittest
from test_page import render


def markers(runs):
    return [(r["node"], "end" if r.get("backgroundEnd") else r["background"])
            for r in runs if r.get("background") or r.get("backgroundEnd")]


class BlockBackground(unittest.TestCase):
    def test_solid_colors_differ_without_changing_text_or_navigation(self):
        template = """<style>aside.notice {color:#222222;background-color:COLOR}</style>
            <aside class="notice"><strong>Alert</strong> <a href="/news">More</a></aside>"""
        for color in ("#ffeb23", "#00aaff"):
            with self.subTest(color=color):
                runs = render(template.replace("COLOR", color))
                self.assertEqual(markers(runs), [(2, color), (2, "end")])
                self.assertEqual([(r["data"],r["color"],r["href"]) for r in runs
                                  if r["kind"]=="text" and r["data"].strip()],
                                 [("Alert","#222222",""),("More","#222222","/news")])

    def test_nesting_and_explicit_inheritance_through_transparent_parent(self):
        runs = render('<main style="background:#ffee11">Top'
                      '<aside style="background-color:inherit">Inherited</aside>'
                      '<section><p style="background-color:inherit">Transparent</p></section>'
                      '<section style="background-color:#00aaff">Child</section>Bottom</main>'
                      '<p>After</p>')
        self.assertEqual(markers(runs),[(1,"#ffee11"),(2,"#ffee11"),(2,"end"),
                                        (5,"#00aaff"),(5,"end"),(1,"end")])

    def test_cascade_hidden_content_and_list_marker(self):
        runs = render('<style>li{background-color:#222} .notice{background:#ff0}'
                      '#featured{background-color:rgb(0,170,255)}</style>'
                      '<ol><li class="notice" id="featured">Title</li>'
                      '<li style="background:transparent">Clear</li>'
                      '<li hidden><p style="background:red">Hidden</p></li>'
                      '<li style="background-color:#fee">Visible</li></ol>')
        self.assertEqual(markers(runs),[(3,"#00aaff"),(3,"end"),(7,"#ffeeee"),(7,"end")])
        self.assertEqual([r["data"] for r in runs if r["kind"]=="item"],["1.","2.","4."])
        self.assertFalse(any("Hidden" in r["data"] for r in runs))

    def test_track_paths_and_responsive_width(self):
        markup = ('<style>main{display:grid;grid-template-columns:1fr 1fr}'
                  '@media(min-width:720px){section{background-color:#00aaff}}</style>'
                  '<main><section><strong>Long text </strong>over several lines</section>'
                  '<section>Next</section></main>')
        self.assertEqual(markers(render(markup,390)),[])
        wide = render(markup,1024)
        self.assertEqual(markers(wide),[(3,"#00aaff"),(3,"end"),(5,"#00aaff"),(5,"end")])
        self.assertEqual([r["tracks"][-1]["column"] for r in wide
                          if r.get("background") or r.get("backgroundEnd")],[0,0,1,1])

    def test_no_paint_for_nonblocks_empty_styles_or_invisible_subtrees(self):
        self.assertEqual(markers(render('<p>Before <em style="background:#fff">inline</em></p>'
                         '<article hidden><div style="background:#000">Invisible</div></article>'
                         '<div style="display:none;background:red">Unpainted</div>')),[])
