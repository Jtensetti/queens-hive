"""Resolve constrained CSS screen lengths before passing text to the renderer."""
import unittest

from test_page import Document, render
from styles import properties


class FluidType(unittest.TestCase):
    def test_clamp_respects_width_and_root_variable(self):
        page = """<style>:root { --minimum: 1rem; --maximum: 1.5rem }
            .news h3 { font-size:clamp(var(--minimum), 2vw, var(--maximum)) }
            </style><section class="news"><h3>Title</h3></section>"""
        for width, expected in ((390,"16px"), (1024,"20.48px"), (1920,"24px")):
            with self.subTest(width=width):
                title, = [r for r in render(page,width) if r["data"]=="Title"]
                self.assertEqual(title["size"], expected)

    def test_resizing_same_document_recalculates_viewport_units(self):
        doc = Document("https://example.test/")
        doc.feed("""<style>:root {--fluid: 2.5VW}
            p {font-size:var(--fluid)}</style><p>Body</p>""")
        for width, expected in ((800,"20px"), (900,"22.5px"), (800,"20px")):
            self.assertEqual(doc.finish(width=width)["css"], "p{font-size:"+expected+"}")
            self.assertTrue(doc.responsive)

    def test_min_max_and_inverted_clamp_bounds(self):
        page = """<style>
            h1 {font-size:MIN(41px, 5vw, 2.4rem)}
            h2 {font-size:max(1rem, 2vw, 12px)}
            h3 {font-size:clamp(22px, 3vw, 18px)}
            </style><h1>A</h1><h2>B</h2><h3>C</h3>"""
        self.assertEqual([r["size"] for r in render(page,900) if r["kind"]=="text"],
                         ["38.4px","18px","22px"])

    def test_invalid_or_unsupported_math_preserves_previous_declaration(self):
        for value in ("clamp(1rem,3vw)", "min(12px,)", "max(1vw,2em)", "max(,)",
                      "clamp(14px,calc(1vw + 2px),20px)", "min(1vw)tail",
                      "max("+("1px,"*70)+"4vw)", "999999vw", "1.2.3vw"):
            with self.subTest(value=value):
                props = properties("font-size:19px;font-size:"+value, {}, 1024)
                self.assertEqual(props["font-size"], "19px")

    def test_direct_pixel_input_keeps_precision(self):
        self.assertEqual(properties("font-size:16.666667px", {}, 800),
                         {"font-size":"16.666667px"})

    def test_static_math_does_not_require_resize(self):
        doc = Document("https://example.test/")
        doc.feed("<style>p{font-size:min(1.2rem,30px)}</style><p>Text</p>")
        self.assertEqual(doc.finish()["css"], "p{font-size:19.2px}")
        self.assertFalse(doc.responsive)

    def test_inline_size_and_resize_do_not_mutate_source(self):
        doc = Document("https://example.test/")
        doc.feed('<p style="color:#abcdef; font-size:clamp(1rem, 3vw, 2rem)">Card</p>')
        for width, expected in ((390,"16px"), (900,"27px"), (1920,"32px"), (390,"16px")):
            node = doc.finish(width=width)["nodes"][-1]
            self.assertEqual(node["style"], "color:#abcdef;font-size:"+expected)
            self.assertTrue(doc.responsive)
