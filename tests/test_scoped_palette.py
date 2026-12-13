"""Variable-driven result cards must use the palette at their own position."""
import unittest

from test_page import render


def page(css, body):
    return """<!doctype html><html><head><style>
        :root { --deep:#051383; --paper:#e5edf0; --surface:var(--deep); --ink:#28201e }
        .card { display:flex; background-color:var(--surface); color:var(--ink) }
    """ + css + "</style></head>" + body + "</html>"


class ScopedPalette(unittest.TestCase):
    def check_palette(self, markup, expected, width=1024):
        runs = render(markup,width)
        fills = {r["node"]:r["background"] for r in runs if r.get("background")}
        self.assertEqual([(r["data"],fills.get(r["node"]),r["color"])
                          for r in runs if r["kind"]=="text" and r["data"].strip()],expected)

    def test_body_class_overrides_dark_result_background(self):
        markup = page(".catalogue { --surface:var(--paper) }",
                      '<body class="catalogue"><main><a class="card" href="/books">Books</a></main></body>')
        self.check_palette(markup,[("Books","#e5edf0","#28201e")])

    def test_body_rule_contributes_both_colors(self):
        markup = page("body { --surface:#fffaf0; --ink:#264536 }",
                      '<body><main><p class="card">Results</p></main></body>')
        self.check_palette(markup,[("Results","#fffaf0","#264536")])

    def test_sibling_palettes_do_not_leak_into_each_other(self):
        markup = page("""
            .morning { --surface:#ffeb23; --ink:#221100 }
            .evening { --surface:#263345; --ink:#ffffff }
        """, """<body>
            <section class="morning"><p class="card">First</p></section>
            <section class="evening"><p class="card">Second</p></section>
            <section><p class="card">Outside</p></section></body>""")
        self.check_palette(markup,[("First","#ffeb23","#221100"),("Second","#263345","#ffffff"),
                                   ("Outside","#051383","#28201e")])

    def test_nearer_declaration_beats_inheritance_even_if_earlier(self):
        markup = page("""
            .featured { --surface:#99eedd }
            .list { --surface:#fff5da; --ink:#213345 }
        """, """<body><main class="list">
            <section class="featured"><p class="card">Inside</p></section>
            <p class="card">Below</p></main></body>""")
        self.check_palette(markup,[("Inside","#99eedd","#213345"),("Below","#fff5da","#213345")])

    def test_alias_is_computed_where_it_is_defined(self):
        # --surface was computed on :root. --ink is recomputed on .list.
        # Overriding their inputs farther down should not change either value.
        markup = page("""
            .list { --deep:#ff0000; --ink:var(--paper) }
            .near { --paper:#111111 }
        """, """<body><section class="list"><div class="near">
            <p class="card">Inherited</p></div></section></body>""")
        self.check_palette(markup,[("Inherited","#051383","#e5edf0")])

    def test_media_overrides_only_in_the_active_scope(self):
        markup = page("""
            .list { --surface:#ffffff }
            @media (min-width:800px) { .list { --surface:#334455; --ink:#f0f3f5 } }
            @media print { .list { --surface:#ff0000 } }
        """, '<body><section class="list"><p class="card">Card</p></section></body>')
        for width, colors in ((390,("#ffffff","#28201e")), (1024,("#334455","#f0f3f5"))):
            with self.subTest(width=width):
                self.check_palette(markup,[("Card",*colors)],width)

    def test_missing_root_member_and_nested_fallback(self):
        markup = page("""
            body.theme { --local:var(--paper,#fff) }
            .grid .result { display:flex; background:var(--local,var(--deep,#fff)) }
            .special { --local:var(--absent) }
        """, """<body class="theme"><main class="grid">
            <a class="result">Available</a><a class="result special">Fallback</a>
            <a class="result" style="background:#ace">Inline</a></main></body>""")
        self.check_palette(markup,[("Available","#e5edf0",""),("Fallback","#051383",""),
                                   ("Inline","#aaccee","")])

    def test_priority_and_sibling_isolation_with_matching_ids(self):
        markup = page("""
            #local { --ink:#ff0000 }
            .high { --ink:#123456!important }
            .high { --ink:#234567 }
            #local.card { background-color:#abc }
        """, """<body><p id="local" class="high card">Selected</p>
                <p class="card">Other</p></body>""")
        self.check_palette(markup,[("Selected","#aabbcc","#123456"),("Other","#051383","#28201e")])
