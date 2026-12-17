import unittest

from test_page import Document, render


class GridBreakpointBudget(unittest.TestCase):
    def page(self, *, other="", modifier=""):
        # 348 nodes leave 344 selector slots, one short at the wide breakpoint.
        hints = "".join(f".h{i}{{display:block}}" for i in range(341))
        fillers = "".join(f'<b class="h{i} {other if i == 0 else ""}"></b>' for i in range(341))
        return rf"""<style>
          .hidden {{display:none}}
          .cards {{display:grid}}
          {hints}
          @media (min-width:700px) {{.cols\@md {{grid-template-columns:repeat(2,1fr){modifier}}}}}
          @media (min-width:1000px) {{.cols\@lg {{grid-template-columns:repeat(3,1fr)}}}}
          </style><main class="cards cols@md cols@lg">
          <a href="/one">One</a><a href="/two">Two</a><a href="/three">Three</a>
          <a class="hidden">Hidden</a></main>{fillers}"""

    def test_equal_matches_keep_the_last_active_breakpoint(self):
        for width, cols in ((390,1), (900,2), (1280,3)):
            with self.subTest(width=width):
                page = self.page()
                doc = Document("https://library.test/")
                doc.feed(page)
                css = doc.finish(width=width)["css"]
                self.assertLessEqual(css.count("}"), 120_000 // len(doc.nodes))
                self.assertLessEqual(len(css), 65536)
                links = [r for r in render(page, width) if r["kind"] == "text" and r["data"].strip()]
                self.assertEqual([r["href"] for r in links], ["/one","/two","/three"])
                self.assertEqual([(r["tracks"][0]["row"], r["tracks"][0]["column"]) for r in links],
                                 [divmod(i, cols) for i in range(3)])

    def test_preserve_shared_or_protected_track(self):
        for options in (dict(other="cols@md"), dict(other="cols@lg"), dict(modifier=" !important"),
                        dict(modifier=";background-color:#ffeb23")):
            with self.subTest(options=options):
                doc = Document("https://library.test/")
                doc.feed(self.page(**options))
                self.assertIn(".cols@md{grid-template-columns:repeat(2,1fr)", doc.finish()["css"])
