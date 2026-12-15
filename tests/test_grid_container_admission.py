import unittest

from test_page import Document, render


class GridContainerAdmission(unittest.TestCase):
    def test_late_container_and_tracks_survive_inline_hints(self):
        hints = "".join(f".icon{i}{{display:inline-flex}}" for i in range(360))
        icons = "".join(f'<i class="icon{i}"></i>' for i in range(360))
        for surface in ("", ".list .card{background-color:#ffeb23}"):
            page = f"""<style>
                .jump {{position:absolute;clip-path:inset(50%)}}
                .private {{display:none}} .waiting {{visibility:hidden}}
                .card {{display:flex;flex-direction:column}} {surface}
                {hints}
                .list {{display:grid}}
                .single {{grid-template-columns:1fr}}
                @media (min-width:700px) {{.medium {{grid-template-columns:repeat(2,1fr)}}}}
                @media (min-width:1000px) {{.wide {{grid-template-columns:repeat(3,1fr)}}}}
                </style><a class="jump" href="#items">Skip</a>
                <span class="private">Private</span><span class="waiting">Waiting</span>
                <main id="items" class="list single medium wide">
                <a class="card" href="/one">One</a><a class="card" href="/two">Two</a>
                <a class="card" href="/three">Three</a></main>{icons}"""
            for width,cols in ((390,1),(900,2),(1280,3)):
                with self.subTest(width=width,surface=bool(surface)):
                    doc = Document("https://library.test/")
                    doc.feed(page)
                    css = doc.finish(width=width)["css"]
                    self.assertLessEqual(css.count("}"),120_000//len(doc.nodes))
                    self.assertLessEqual(len(css),65536)
                    runs = render(page,width)
                    self.assertEqual([r["href"] for r in runs if r["kind"]=="focusLink"],["#items"])
                    links = [r for r in runs if r["kind"]=="text" and r["data"].strip()]
                    self.assertEqual([r["href"] for r in links],["/one","/two","/three"])
                    self.assertTrue(all(r["tracks"] for r in links))
                    self.assertEqual([(r["tracks"][0]["row"],r["tracks"][0]["column"]) for r in links],
                                     [divmod(i,cols) for i in range(3)])
                    if surface:
                        self.assertEqual(sum(r["background"]=="#ffeb23" for r in runs),3)
