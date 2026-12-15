import unittest

from test_page import Document, render


class GridAdmission(unittest.TestCase):
    def test_scoped_surfaces_and_responsive_columns_under_selector_cap(self):
        hints = "".join(f".hint{i}{{display:inline-flex}}" for i in range(360))
        elements = "".join(f'<i class="hint{i}"></i>' for i in range(360))
        page = f"""<style>.hide,.wait {{color:blue}}
            .group .hide {{display:none}} .group .wait {{visibility:hidden}}
            .group .item {{display:flex;flex-direction:column}}
            .group.raised .item {{background-color:#ffeb23}}
            .grid {{display:grid}}
            {hints}
            @media (min-width:800px) {{.wide {{grid-template-columns:repeat(3,1fr)}}}}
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
