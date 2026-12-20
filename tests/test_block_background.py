"""Block fills travel with layout boundaries, independently of text or clicks."""
import unittest
from test_page import render


def markers(runs):
    return [(r["node"], "end" if r.get("backgroundEnd") else r["background"])
            for r in runs if r.get("background") or r.get("backgroundEnd")]


class BlockBackground(unittest.TestCase):
    def test_html_bgcolor_is_a_bounded_presentational_hint_below_css(self):
        markup = ('<style>table{background-color:#112233}</style>'
                  '<table bgcolor="#f6f6ef"><tr><td bgcolor="#ff6600">News</td></tr></table>'
                  '<section bgcolor="url(https://tracker.test/pixel)">No fetch</section>')
        self.assertEqual(markers(render(markup)),[(2,"#112233"),(3,"#ff6600"),(3,"end"),(2,"end")])

        inline = render('<table bgcolor="#f6f6ef" style="background:#abcdef">News</table>')
        self.assertEqual(markers(inline),[(1,"#abcdef"),(1,"end")])

        reserved = render('<table bgcolor="#f6f6ef" style="-qh-html-background:#00ff00">News</table>'
                          '<main bgcolor="#ff0000">Not an HTML hint</main>'
                          '<section style="-qh-html-background:#ff0000">Author only</section>')
        self.assertEqual(markers(reserved),[(1,"#f6f6ef"),(1,"end")])

    def test_only_one_cell_can_lift_its_surface_without_changing_flow(self):
        plain_html = '<table><tr><td><a href="/news">Y Hacker News</a></td></tr></table>'
        colored_html = ('<table><tr><td bgcolor="#ff6600">'
                        '<a href="/news">Y Hacker News</a></td></tr></table>')
        structural = lambda rows: [{k:v for k,v in row.items()
                                    if k not in ("background","backgroundEnd")} for row in rows]
        for width in (390,1280):
            with self.subTest(width=width):
                plain = render(plain_html,width)
                colored = render(colored_html,width)
                self.assertEqual(structural(colored),structural(plain))
                self.assertEqual(markers(colored),[(2,"#ff6600"),(2,"end")])

        ambiguous = render('<table><tr><td bgcolor="#ff6600">A</td>'
                           '<td bgcolor="#112233">B</td></tr></table>')
        self.assertEqual(markers(ambiguous),[])

        later_columns = render('<table><tr><td bgcolor="#ff6600">A</td></tr>'
                               '<tr><td>B</td><td>C</td></tr></table>')
        self.assertEqual(markers(later_columns),[])

        transparent = render('<table><tr bgcolor="#112233">'
                             '<td bgcolor="#ff6600" style="background:transparent">A</td></tr></table>')
        self.assertEqual(markers(transparent),[(2,"#112233"),(2,"end")])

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


class CanvasBackground(unittest.TestCase):
    def page(self,markup):
        from contextlib import closing
        from unittest.mock import patch
        from browser import Session
        from transport import Reply
        from test_page import ENGINE
        url="https://library.test/"
        with patch("browser.fetch",return_value=Reply(markup,url,"text/html","","","")), \
                patch("browser.assets",return_value={}), \
                closing(Session(url,"compatible",ENGINE)) as session:
            return session.render()["runs"]

    def test_root_overrides_body_without_removing_body_box(self):
        for js in ("","<script>document.title='Test'</script>"):
            with self.subTest(scripted=bool(js)):
                runs=self.page('<html style="background:#446"><body style="background:white">'
                               '<p>News</p>'+js+'</body></html>')
                self.assertEqual([r["canvasColor"] for r in runs if "canvasColor" in r],["#444466"])
                self.assertEqual([color for _,color in markers(runs)],["#ffffff","end"])

    def test_body_bgcolor_fills_canvas_without_becoming_inline_style(self):
        runs = self.page('<html><body bgcolor="#f6f6ef"><p>News</p></body></html>')
        self.assertEqual([r["canvasColor"] for r in runs if "canvasColor" in r],["#f6f6ef"])

    def test_transparent_or_implicit_root_uses_first_direct_body_only(self):
        for start,end in (('<html style="background:transparent">','</html>'),('','')):
            runs=self.page(start+'<body style="background-color:#ffe921">A'
                           '<p style="background:#00aaff">B</p></body>'+end)
            self.assertEqual([r["canvasColor"] for r in runs if "canvasColor" in r],["#ffe921"])
            self.assertEqual([color for _,color in markers(runs)],["#00aaff","end"])

    def test_ineligible_body_cannot_fill_viewport(self):
        for markup in ('<html><body hidden style="background:red">Hidden</body></html>',
                       '<div><body style="background:red">Nested</body></div>',
                       '<html><body>First</body><body style="background:red">Second</body></html>',
                       '<html style="background-image:url(/cover)"><body style="background:red">Text</body></html>',
                       '<main style="background:red">Not the root</main>'):
            with self.subTest(markup=markup):
                self.assertFalse(any("canvasColor" in r for r in self.page(markup)))
