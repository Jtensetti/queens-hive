import unittest

from test_page import Document, render


class ClippedGrid(unittest.TestCase):
    def page(self, *, trailing=False, split=False):
        display = "inline-flex" if trailing else "inline-block"
        hints = "".join(f".hint{i}{{display:{display};position:relative}}" for i in range(360))
        elements = "".join(f'<b class="hint{i}"></b>' for i in range(360))
        columns = "@media (min-width:800px){.wide{grid-template-columns:repeat(3,1fr)}}"
        position = ".pin{display:inline-block;position:absolute}" if split else ""
        return f"""<style>
            .jump {{clip-path:inset(50%);{"" if split else "position:absolute"}}}
            .hidden {{display:none}} .waiting {{visibility:hidden}}
            .cards {{display:grid}}
            .tile {{display:flex;flex-direction:column}}
            .cards .tile {{background-color:#ffeb23}}
            {hints + columns if trailing else columns + hints}
            {position}</style>
            <a class="jump pin" href="#items">Skip</a>
            <div class="hidden">Hidden</div><div class="waiting">Waiting</div>
            <main id="items" class="cards wide"><div class="tile">One</div>
            <div class="tile">Two</div><div class="tile">Three</div></main>{elements}"""

    def test_position_hints_do_not_evict_grid_or_hidden_rules(self):
        for width,columns in ((390,1),(1024,3)):
            with self.subTest(width=width):
                page = self.page()
                runs = render(page,width)
                focus = [(r["data"],r["href"]) for r in runs if r["kind"]=="focusLink"]
                self.assertEqual(focus,[("Skip","#items")])
                visible = [r for r in runs if r["kind"]=="text" and r["data"].strip()]
                self.assertEqual([r["data"] for r in visible],["One","Two","Three"])
                self.assertEqual([r["tracks"][0]["cols"] for r in visible],[columns]*3)

    def test_late_columns_and_surfaces_share_the_existing_budget(self):
        page = self.page(trailing=True)
        doc = Document("https://library.test/")
        doc.feed(page)
        css = doc.finish(width=1280)["css"]
        self.assertLessEqual(css.count("}"),120_000//len(doc.nodes))
        self.assertLessEqual(len(css),65536)
        runs = render(page,1280)
        self.assertEqual(sum(r["background"]=="#ffeb23" for r in runs),3)
        second, = [r for r in runs if r["data"]=="Two"]
        self.assertEqual(second["tracks"][0]["column"],1)
        self.assertEqual(sum(r["kind"]=="focusLink" for r in runs),1)

    def test_separate_position_rule_still_clips_the_link(self):
        runs = render(self.page(split=True))
        self.assertEqual([(r["href"],r["data"]) for r in runs if r["kind"]=="focusLink"],
                         [("#items","Skip")])
