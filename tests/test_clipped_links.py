from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE, render
from browser import Session
from transport import Reply

SITE = "https://library.test/"
RULE = "position:absolute;clip-path:inset(50%);overflow:hidden;width:1px;height:1px"


class ClippedLinks(unittest.TestCase):
    def test_scoped_clipping_keeps_destination_and_excludes_flow(self):
        html = f"""<style>nav .jump {{{RULE}}} .jump:focus {{clip-path:none}}
            .grid {{display:grid;grid-template-columns:1fr 1fr}}</style>
            <nav class="grid"><a class="jump" href="#items">Jump <strong>ahead</strong></a>
            <p>Left</p><p>Right</p></nav><a class="jump" href="#other">Other</a>"""
        for width in (390,1024,1440):
            rows = render(html,width)
            focus = [r for r in rows if r["kind"]=="focusLink"]
            self.assertEqual("".join(r["data"] for r in focus),"Jump ahead")
            self.assertEqual(len({r["node"] for r in focus}),1)
            self.assertTrue(all(r["href"]=="#items" for r in focus))
            self.assertEqual([r["data"] for r in rows if r["kind"]=="text" and r["data"].strip()],
                             ["Left","Right","Other"])
            self.assertEqual([r["tracks"][0]["column"] for r in rows if r["data"] in ("Left","Right")],[0,1])

    def test_normal_flow_reset_hidden_and_partial_clip(self):
        html = f"""<style>a {{{RULE}}} .reset {{clip-path:none}} .normal {{position:static}}</style>
            <a href="/a" class="reset">Reset</a><a href="/b" class="normal">Normal</a>
            <a href="/c" style="clip-path:inset(10%)">Partial</a>
            <a href="/d" style="visibility:hidden">Hidden</a>
            <a href="/e" hidden>Absent</a><a href="/f">Focus</a>"""
        rows = render(html)
        self.assertEqual([r["data"] for r in rows if r["kind"]=="focusLink"],["Focus"])
        self.assertEqual([r["data"] for r in rows if r["kind"]=="text" and r["data"].strip()],
                         ["Reset","Normal","Partial"])

    def test_inline_clip_with_stylesheet_position(self):
        rows = render("""<style>.action {position:fixed}</style>
            <a class=action href="#next" style="clip-path:inset( 50% )">Start</a>
            <a class=action href="/news">News</a>""")
        self.assertEqual([(r["kind"],r["data"]) for r in rows if r["data"].strip()],
                         [("focusLink","Start"),("text","News")])

    def test_prevent_default_remains_on_anchor(self):
        html = f"""<a style="{RULE}" href="/x"><span>Go</span></a>
        <script>document.querySelector("a").addEventListener("click", e=>{{
            e.preventDefault();document.title="Activated";}})</script>"""
        with patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                closing(Session(SITE,"compatible",ENGINE)) as session:
            action, = [r for r in session.render()["runs"] if r["kind"]=="focusLink"]
            page = session.click(action["target"])
            self.assertEqual(page["title"],"Activated")
            self.assertFalse(page.get("follow"))
