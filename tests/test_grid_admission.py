import unittest

from test_page import Document, render


class GridAdmission(unittest.TestCase):
    def test_linked_thumbnails_keep_columns_with_spaced_grid_functions(self):
        cards = "".join(f'<a href="/{i}"><img src="/{i}.png">{i}</a>' for i in range(3))
        for tracks, columns in (("repeat( 3, minmax( 0 , 1fr ) )", [0, 1, 2]),
                                ("repeat(3,minmax(0px,1fr))", [0, 1, 2]),
                                ("repeat(3,minmax(0%,1fr))", [0, 1, 2]),
                                ("repeat(3,minmax(1px,1fr))", [0, 0, 0]),
                                ("repeat(3,minmax(0,1fr,2fr))", [0, 0, 0])):
            with self.subTest(tracks=tracks):
                page = f'<main style="display:grid;grid-template-columns:{tracks}">{cards}</main>'
                images = [r for r in render(page) if r["kind"] == "image"]
                self.assertEqual([(r["href"], r["tracks"][0]["column"]) for r in images],
                                 [(f"/{i}", col) for i, col in enumerate(columns)])

    def test_scoped_surfaces_and_responsive_columns_under_selector_cap(self):
        hints = "".join(f".hint{i}{{display:inline-flex}}" for i in range(360))
        elements = "".join(f'<i class="hint{i}"></i>' for i in range(360))
        page = f"""<style>.hide,.wait {{color:blue}}
            .group .hide {{display:none}} .group .wait {{visibility:hidden}}
            .group .item {{display:flex;flex-direction:column}}
            .group.raised .item {{background-color:#ffeb23}}
            .grid {{display:grid}}
            {hints}
            @media (min-width:800px) {{.wide {{grid-template-columns:repeat(3,minmax(0px,1fr))}}}}
            </style><main class="group raised grid wide">
            <section class="item">One</section><section class="item">Two</section>
            <section class="item">Three</section></main>
            <aside class="group"><section class="item">Outside</section>
            <div class="hide">Hidden</div><div class="wait">Waiting</div></aside>{elements}"""
        doc = Document("https://library.test/")
        doc.feed(page)
        css = doc.finish(width=1280)["css"]
        self.assertLessEqual(css.count("}"),120_000//len(doc.nodes))
        self.assertLessEqual(len(css),65536)
        for width,columns in ((390,1),(1280,3)):
            runs = render(page,width)
            text = {r["data"]:r for r in runs if r["kind"]=="text" and r["data"].strip()}
            self.assertEqual(set(text),{"One","Two","Three","Outside"})
            self.assertEqual(text["Two"]["tracks"][0]["cols"],columns)
            self.assertEqual(sum(r["background"]=="#ffeb23" for r in runs),3)
