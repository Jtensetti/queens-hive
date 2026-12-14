"""Visual overflow affects paint and hit targets, never DOM order or form state."""
from unittest.mock import patch
import unittest

from test_page import ENGINE
from browser import Session
from transport import Reply

SITE = "https://panels.test/"
BASE = """<!doctype html><html><head><title>Start</title>
<style>
html,body{margin:0}
main{width:218px; overflow-x:hidden}
section{display:flex;gap:12px}
article{flex-shrink:0;width:218px;height:40px}
</style></head><body>
<button>Next</button><main><section style="transform:translateX(0px)">
<article><a href="/first">Alpha</a></article>
<article><a href="/second">Bravo</a></article>
<article><a href="/third">Charlie</a></article>
</section></main>
<script>
const row=document.querySelector("section");
const items=row.children;
function shift(n) {
  row.style.transform="translateX("+n+"px)";
  document.title=JSON.stringify(Array.from(items,n=>n.getBoundingClientRect().left));
}
document.querySelector("button").addEventListener("click",()=>shift(-230));
shift(0);
</script></body></html>"""


class TranslatedStrip(unittest.TestCase):
    def open(self, markup=BASE):
        reply=Reply(markup,SITE,"text/html","","","")
        with patch("browser.fetch",return_value=reply):
            session=Session(SITE,"strict",ENGINE)
        self.addCleanup(session.close)
        return session

    def links(self,page):
        self.assertEqual(page["scriptErrors"],0)
        return [r["data"].strip() for r in page["runs"] if r["kind"]=="text" and r["href"] and r["data"].strip()]

    def test_move_changes_paint_and_click_targets_but_not_dom(self):
        session=self.open()
        first=session.render()
        self.assertEqual(first["title"],"[0,230,460]")
        self.assertEqual(self.links(first),["Alpha"])
        old=next(r["target"] for r in first["runs"] if r["data"]=="Alpha")
        button=next(r["target"] for r in first["runs"] if r["data"]=="Next")
        after=session.click(button)
        self.assertEqual(after["title"],"[-230,0,230]")
        self.assertEqual(self.links(after),["Bravo"])
        self.assertNotIn(old,session.links)
        self.assertEqual(sum(n["tag"]=="article" and not n["hidden"] for n in session.tree.nodes),3)
        self.assertTrue(session.evaluate("shift(0)"))
        session.update()
        self.assertEqual(self.links(session.render()),["Alpha"])

    def test_keep_partial_intersections_and_do_not_guess_flex_shrinkage(self):
        session=self.open()
        session.render()
        self.assertTrue(session.evaluate("shift(-50)"))
        session.update()
        self.assertEqual(self.links(session.render()),["Alpha","Bravo"])
        for css in (BASE.replace("overflow-x:hidden","overflow:visible"),
                    BASE.replace("flex-shrink:0","flex-shrink:1"),
                    BASE.replace("display:flex","display:flex;flex-wrap:wrap")):
            with self.subTest(sheet=css[:170]):
                self.assertEqual(self.links(self.open(css).render()),["Alpha","Bravo","Charlie"])

    def test_keep_links_when_flex_sizes_or_order_are_unresolved(self):
        for rule in ("article{width:auto}", "article.special{width:auto}",
                     "section{flex-direction:row-reverse}", "section{flex-direction:column-reverse}"):
            with self.subTest(rule=rule):
                s=self.open(BASE.replace("<article>",'<article class="special">',1).replace("</style>",rule+"</style>"))
                self.assertEqual(self.links(s.render()),["Alpha","Bravo","Charlie"])

    def test_clipping_is_part_of_the_paint_cache_key(self):
        session=self.open()
        self.assertEqual(self.links(session.render()),["Alpha"])
        with patch.object(session.realm,"command",return_value=[]):
            self.assertEqual(self.links(session.render()),["Alpha","Bravo","Charlie"])
        self.assertEqual(self.links(session.render()),["Alpha"])

    def test_stopped_measurement_keeps_the_document_readable(self):
        session=self.open()
        with patch.object(session.realm,"command",side_effect=ValueError("Layout limit")):
            page=session.render()
        self.assertEqual(page["javascript"],"stopped")
        self.assertIsNone(session.realm)
        self.assertEqual(self.links(page),["Alpha","Bravo","Charlie"])

    def test_shorthand_preserves_math_and_partial_links(self):
        s=self.open(BASE.replace("width:218px; overflow-x:hidden",
            "width:250px; box-sizing:border-box; padding:0 calc(8px * 2); overflow-x:hidden"))
        first=s.render()
        self.assertEqual(first["title"],"[16,246,476]")
        self.assertEqual(self.links(first),["Alpha","Bravo"])

    def test_reject_invalid_clip_result(self):
        session=self.open()
        with patch.object(session.realm,"command",return_value=[False]):
            with self.assertRaises(ValueError):
                session.render()
