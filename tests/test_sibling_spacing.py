"""Spacing comes from the actual rule, not the name of a utility class."""
import unittest

from test_page import Document
from styles import blocks
from sibling_spacing import SiblingSpacing


SCOPED = """.library :is(.stack > :not([hidden]) ~ :not([hidden])) {
    --flip: 0;
    margin-top: calc(1rem * calc(1 - var(--flip)));
    margin-bottom: calc(1rem * var(--flip));
}"""


def margins(css, html, width=1024, variables=None):
    doc = Document("https://library.test/")
    doc.feed(html)
    doc.close()
    spacing = SiblingSpacing()
    for header, body in blocks(css,width):
        spacing.add(header,body,variables)
    return {doc.nodes[i]["ident"]: value for i,value in spacing.resolve(doc.nodes).items()}


class SiblingMargins(unittest.TestCase):
    def test_scoped_nonhidden_siblings(self):
        html = """<section class="library"><ol class="stack">
            <li hidden>Hidden</li><li id="first">First</li><li hidden>Hidden</li>
            <li id="next"><p id="nested">Nested</p></li></ol></section>
            <ol class="stack"><li>A</li><li id="outside">B</li></ol>"""
        self.assertEqual(margins(SCOPED,html), {"next":16})
        self.assertEqual(margins(SCOPED.replace("--flip","--dir").replace("1rem",".375rem"),html),
                         {"next":6})

    def test_template_is_an_element_but_text_is_not(self):
        html = """<div class="library stack">leading text<p id="one">A</p>
            <p id="two">B</p><div class="stack" id="nested"><template></template>
            <article id="hit">Article</article></div></div>"""
        self.assertEqual(margins(SCOPED,html), {"two":16,"nested":16,"hit":16})
        # The descendant combinator here is outside :is().
        self.assertEqual(margins(".library .stack > * + * {margin-top:5px}",html), {"hit":5})

    def test_adjacent_universal_includes_hidden_previous_element(self):
        html = '<div class="row"><i hidden></i><div id="a"></div><div id="b"></div></div>'
        css = '.row>*+*{margin-top:2.5px}@media (min-width:800px){.row > * + *{margin-top:1rem}}'
        self.assertEqual(margins(css,html,390), {"a":2.5,"b":2.5})
        self.assertEqual(margins(css,html,1024), {"a":16,"b":16})

    def test_inline_margin_and_local_variable_override(self):
        html = """<section class="library"><div class="stack"><p>A</p>
            <p id="b" style="color:blue; MARGIN:0">B</p><p id="c" style="margin-block-start:5px">C</p>
            <p id="d" style="--flip:1">D</p><p id="e" style="color:blue">E</p></div></section>"""
        self.assertEqual(margins(SCOPED,html), {"e":16})

    def test_adjacent_sibling_logical_negative_margin(self):
        html = """<body><main><div class="lift lift-10"></div><section id="cards">Cards</section>
            <div><div class="lift-10"></div><section id="nested">Nested</section></div></main></body>"""
        css = """body:not(.editor) .lift-10+* {
            margin-block-start:calc(-1 * var(--base, 6px) * 10)!important;
            position:relative;z-index:1
        }"""
        self.assertEqual(margins(css,html,variables={"--base":"8px"}), {"cards":-80,"nested":-80})
        self.assertEqual(margins(css.replace("<unused>",""),html.replace("<body>",'<body class="editor">'),
                                 variables={"--base":"8px"}), {})
        self.assertEqual(margins(css,html), {"cards":-60,"nested":-60})

    def test_adjacent_sibling_requires_same_parent_and_supported_calc(self):
        html = '<body><div class="lift"></div><main><p id="outside">Outside</p></main></body>'
        for css in (".lift+*{margin-block-start:calc(-1 + 8px)}",
                    ".lift+*{margin-block-start:calc(8px * 8px)}",
                    ".lift+*{margin-block-start:calc(1px * 5000)}"):
            self.assertEqual(margins(css,html), {})

    def test_adjacent_and_child_sibling_rules_share_one_cascade(self):
        html = '<body><div class="stack"><i class="lift"></i><p id="hit">Hit</p></div></body>'
        adjacent = 'body:not(.editor) .lift+*{margin-block-start:-16px!important}'
        child = '.stack>*+*{margin-top:5px}'
        self.assertEqual(margins(adjacent+child,html), {"hit":-16})
        self.assertEqual(margins(child+adjacent,html), {"hit":-16})

    def test_adjacent_logical_declaration_boundaries_and_reset(self):
        html = '<main><i class="lead"></i><div id="card"></div></main>'
        rule = '.lead+*{margin-block-start:-80px}'
        for invalid in ("margin-block-start:-2 * 24px", "content:';margin-block-start:-32px;'",
                        "background:url(data:,x;margin-block-start:-32px;)"):
            self.assertEqual(margins(rule+'.lead+*{'+invalid+'}',html), {"card":-80})
        self.assertEqual(margins(rule+'.lead+*{margin-block-start:0}',html), {})
        self.assertEqual(margins('.lead+*{margin-block-start:4px;margin-block-start:8px}',html), {"card":8})
        self.assertEqual(margins('.lead+*{margin-block-start:4px!important;margin-top:8px}',html), {"card":4})

    def test_element_and_sibling_margins_share_priority_and_source_order(self):
        def result(css, inline=""):
            doc = Document("https://library.test/")
            doc.feed(f'<style>{css}</style><main><i class="lead"></i>'
                     f'<div class="tile" id="card" style="{inline}">Card</div></main>')
            doc.finish()
            return doc.top_margins[next(i for i,node in enumerate(doc.nodes) if node["ident"]=="card")]

        rule = '.lead+*{margin-block-start:-80px}'
        self.assertEqual(result(rule+'#card{margin-top:12px!important}'),12)
        self.assertEqual(result('#card{margin-top:18px}'+rule),18)
        self.assertEqual(result(rule+'.tile{margin-top:22px}'),22)
        self.assertEqual(result('.tile{margin-top:22px}'+rule),-80)
        self.assertEqual(result('.tile{margin-top:22px}'+rule+'.lead+*{margin-block-start:0}'),0)
        strong = '.lead+*{margin-block-start:-80px!important}'
        self.assertEqual(result(strong,'margin-top:7px'),-80)
        self.assertEqual(result(strong,'margin-top:7px!important'),7)
        self.assertEqual(result(strong+'#card{margin-top:12px!important;margin-top:3px}'),12)
        self.assertEqual(result(strong+'#card{margin-top:12px!important}#card{margin:0}'),12)

    def test_specificity_and_zero_reset(self):
        html = '<div class="library"><div class="stack"><p>A</p><p id="b">B</p></div></div>'
        self.assertEqual(margins(SCOPED+".stack>*+*{margin-top:2px}",html), {"b":16})
        self.assertEqual(margins(SCOPED+SCOPED.replace("1rem","0px"),html), {})
        self.assertEqual(margins(SCOPED+SCOPED.replace("--flip: 0","--flip: 1"),html), {})

    def test_reject_partial_selectors_and_unsupported_values(self):
        html = '<div class="library"><ul class="stack"><li>A</li><li id="b">B</li></ul></div>'
        for css in (SCOPED.replace("--flip: 0","--flip: 1"), SCOPED.replace("var(--flip)","var(--unknown)"),
                    SCOPED.replace("~"," + "), SCOPED.replace("1 -","1 +"), SCOPED.replace("1rem","5000rem"),
                    SCOPED.replace(".library", ".library:hover"), SCOPED.replace("]))","])) + li"),
                    ".stack :is(* + *){margin-top:1rem}", ".none,.stack>*+*{margin-top:1rem}",
                    ".stack>*+*{margin-top:10%;}", ".stack>*+*{content:';margin-top:4px;'}"):
            with self.subTest(css=css):
                self.assertEqual(margins(css,html), {})

    def test_excess_rules_do_not_apply_partial_cascade(self):
        html = '<ol class="stack"><li>A</li><li id="b">B</li></ol>'
        self.assertEqual(margins(".stack>*+*{margin-top:2px}"*129,html), {})


    def test_sibling_work_limit_is_all_or_nothing(self):
        html = '<ol class="stack">'+'<li>A</li>'*300+'</ol>'
        self.assertEqual(margins(".stack>*+*{margin-top:2px}"*110,html), {})
