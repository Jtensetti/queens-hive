"""Block link geometry belongs to the anchor, not every descendant with its href."""
import unittest
from unittest.mock import patch
from test_page import ENGINE
from browser import Session
from transport import Reply

SITE = "https://library.test/"


class LinkBoxTest(unittest.TestCase):
    def open(self, markup):
        with patch("browser.fetch",return_value=Reply(markup,SITE,"text/html","","","")):
            session = Session(SITE,"compatible",ENGINE)
        self.addCleanup(session.close)
        return session

    def test_scoped_padding_and_sibling_offset_once_per_link(self):
        session = self.open("""<style>.catalog :is(.pad){padding:1.5rem}
            .catalog :is(.stack>:not([hidden])~:not([hidden])){--rev:0;
             margin-top:calc(1rem * calc(1 - var(--rev)));margin-bottom:calc(1rem * var(--rev))}
            .row{display:flex;background:#e5edf0}.zero{list-style-type:none;padding:0}
            </style><main class="catalog"><ol class="zero stack">
            <li><a href="/one" class="row pad"><div><strong>One</strong></div></a></li>
            <li hidden>Hidden</li><li><a href="/two" class="row pad"><div>Two</div></a></li>
            </ol></main><a href="/three" class="row pad">Three</a>""")
        for width in (390,1024,1440):
            rows = session.resize(width)["runs"]
            self.assertEqual([(r["href"].split("/")[-1],r["linkBox"]) for r in rows if "linkBox" in r],
                             [("one","start:1.5rem"),("one","end"),("two","start:1.5rem"),("two","end"),
                              ("three","start:0"),("three","end")])
            self.assertEqual([r["marginTop"] for r in rows if "marginTop" in r],[16])
            self.assertEqual([r["indent"] for r in rows if r["data"] in ("One","Two")],[0,0])

    def test_skip_inline_invalid_closed_and_inert_links(self):
        rows = self.open("""<style>.box{display:block;padding:30px}</style>
            <a href="/inline">Plain</a><a class="box">No link</a>
            <a class="box" href="javascript:void(0)">Bad</a>
            <dialog><a class="box" href="/closed">Closed</a></dialog>
            <a inert class="box" href="/inert">Inactive</a>
            <a class="box" href="/active">Active<span inert>Ignore</span></a>""").render()["runs"]
        self.assertFalse(any("linkBox" in r for r in rows))
        self.assertEqual([r["data"] for r in rows if r["kind"]=="text" and r["href"]],["Plain","Active"])

    def test_no_extended_click_area_over_controls(self):
        session = self.open('<a href="/news" style="display:block">News<input name="name"></a>')
        page = session.render()
        self.assertFalse(any("linkBox" in r for r in page["runs"]))
        self.assertEqual(len(page["controls"]),1)

    def test_direct_grid_and_flex_links_keep_their_own_card_box(self):
        session = self.open("""<style>
            main{display:grid;grid-template-columns:repeat(2,1fr)}
            @media(max-width:600px){main{display:inline-flex;flex-direction:column}}
            a{padding:16px 24px;background:#def}</style>
            <main><a href="/one"><strong>One</strong></a>
            <a href="/two" style="display:inline-grid">Two</a>
            <p><a href="/inline">Inline</a></p>
            <a href="/partial"><input name="name"></a></main>
            <script>let clicks=0;document.querySelector('a').onclick=e=>{
                e.preventDefault();document.title=String(++clicks);
            }</script>""")
        for width, cells, count in [(390,[(0,0),(1,0)],"1"),(1280,[(0,0),(0,1)],"2")]:
            runs = session.resize(width)["runs"]
            links = [r for r in runs if "linkBox" in r]
            self.assertEqual([r["linkBox"] for r in links], ["start:16px 24px","end"]*2)
            self.assertEqual([r["background"] for r in links[::2]], ["#ddeeff"]*2)
            self.assertEqual([(t["row"],t["column"]) for r in links[::2]
                              for t in r["tracks"]],cells)
            clicked = session.click(links[0]["target"],pointer=True)
            self.assertEqual(clicked["title"],count)
            self.assertNotIn("follow",clicked)

    def test_dynamic_grid_link_keeps_its_cancelable_target(self):
        session = self.open("""<style>
            a{display:grid;padding:2px 6px}#first{padding:10px 20px 30px 40px}
            </style><main></main><script>
            let a=document.createElement("a");a.href="/book";a.id="first";
            let child=document.createElement("span");child.textContent="Title";a.append(child);
            a.addEventListener("click", e=>{e.preventDefault();document.title="Clicked";});
            document.querySelector("main").append(a);
            </script>""")
        page = session.render()
        start,end = [r for r in page["runs"] if "linkBox" in r]
        self.assertEqual((start["linkBox"],end["linkBox"]),("start:10px 20px 30px 40px","end"))
        self.assertGreaterEqual(start["target"],0)
        self.assertEqual(start["node"],end["node"])
        clicked = session.click(start["target"])
        self.assertEqual(clicked["title"],"Clicked")
        self.assertNotIn("follow",clicked)

    def test_responsive_spacing_and_explicit_inline_padding(self):
        session = self.open("""<style>
            @media (min-width:700px){.list > * + *{margin-top:20px}}
            a{display:block;padding:12px}
            </style><div class=list><a href="/a" style="padding:3px 4px">A</a>
            <a href="/b" style="padding:0">B</a></div>""")
        for width, margins in [(390,[]),(1024,[20]),(390,[])]:
            rows = session.resize(width)["runs"]
            self.assertEqual([r["marginTop"] for r in rows if "marginTop" in r],margins)
            self.assertEqual([r["linkBox"] for r in rows if "linkBox" in r],
                             ["start:3px 4px","end","start:0","end"])
