"""Only reuse admitted external sizing rules, after the first real render."""
from unittest.mock import patch
import unittest

from test_page import Document, ENGINE
from browser import Session
from styles import measurement_sheets, selector_names
from transport import Reply

SITE = "https://library.test/"
POLICY = "script-src 'nonce-Y29kZQ=='; style-src 'self' 'unsafe-inline'"
LINK = '<link rel="stylesheet" href="layout.css">'
MARKUP = """<html><head><title>Start</title>%s</head><body>
    <main><div class="tile" id="item">One</div></main>
    <input type="search"><button>Measure</button>
    <script nonce="Y29kZQ==">
        const box=document.getElementById("item");
        function measure(){document.title=String(box.offsetWidth)}
        document.querySelector("button").addEventListener("click",measure);
        document.querySelector("input").addEventListener("change",measure);
        window.addEventListener("resize",measure);
    </script></body></html>"""


class MeasurementSheets(unittest.TestCase):
    def open_page(self, sheets, links=LINK, policy=POLICY, custom=None):
        reply = Reply(MARKUP%links,SITE,"text/html","","","",bool(policy),(policy,) if policy else ())
        network = patch("browser.fetch",return_value=reply)
        assets = patch("browser.assets",return_value={SITE+k:v for k,v in sheets.items()})
        self.network = network.start()
        self.assets = assets.start()
        self.addCleanup(network.stop)
        self.addCleanup(assets.stop)
        s = Session(SITE,"strict",ENGINE,custom=custom)
        self.addCleanup(s.close)
        self.assertEqual(s.status,"active")
        return s

    def test_allowed_styles_follow_link_order_and_update_before_resize(self):
        sheets = {"layout.css":".tile{width:93px} @media(min-width:900px){.tile{width:211px}}"}
        links = "<style>.tile{width:37px}</style>"+LINK
        s = self.open_page(sheets,links)
        with patch("browser.measurement_sheets",wraps=measurement_sheets) as project:
            page = s.render()
            project.assert_not_called()
            button = next(r["target"] for r in page["runs"] if r["data"]=="Measure")
            self.assertEqual(s.click(button)["title"],"211")
            self.assertEqual(s.resize(600)["title"],"93")
        self.network.assert_called_once()
        self.assets.assert_called_once()
        self.assertEqual(self.assets.call_args.args[0],[(SITE+"layout.css",SITE+"layout.css")])

    def test_later_style_and_inline_mutation_win_without_resending_sheet(self):
        links = LINK+"<style>.tile{width:53px}</style>"
        s = self.open_page({"layout.css":".tile{width:24px}"},links,None)
        s.render()
        with patch.object(s.realm,"command",wraps=s.realm.command) as send, \
                patch("browser.measurement_sheets",wraps=measurement_sheets) as project:
            self.assertTrue(s.evaluate("measure()"))
            s.update()
            self.assertEqual(s.render()["title"],"53")
            self.assertTrue(s.evaluate("box.style.width='81px';measure()"))
            s.update()
            self.assertEqual(s.render()["title"],"81")
            project.assert_called_once()
            messages = [c.args[0] for c in send.call_args_list if isinstance(c.args[0],dict)
                        and c.args[0]["op"]=="layoutStyles"]
            self.assertEqual(messages,[dict(op="layoutStyles",sheets=[["layout.css",".tile{width:24px}"]])])
        self.assets.assert_called_once()

    def test_only_external_geometry_and_no_custom_rules_reach_the_realm(self):
        custom = {"site":SITE.rstrip("/"),"css":"#item{width:333px!important}"}
        s = self.open_page({"layout.css":".tile{width:72px}"},LINK,None,custom)
        page = s.render()
        target = next(r["target"] for r in page["runs"] if r["kind"]=="input")
        self.assertEqual(s.commit_search(target,"books")["title"],"72")
        self.assertTrue(s.evaluate('document.querySelector("link").remove()'))
        s.update()
        s.render()
        with patch.object(s.realm,"command",wraps=s.realm.command) as send:
            self.assertTrue(s.evaluate("measure()"))
            send.assert_any_call({"op":"layoutStyles","sheets":[]})
        self.assets.assert_called_once()

    def test_policy_denied_sheet_never_contributes_even_if_cached(self):
        links = "<style>.tile{width:37px}</style>"+LINK
        s = self.open_page({},links,POLICY+"; style-src-elem 'unsafe-inline'")
        s.sheets[SITE+"layout.css"] = ".tile{width:333px}"
        page = s.render()
        target = next(r["target"] for r in page["runs"] if r["kind"]=="input")
        self.assertEqual(s.commit_search(target,"books")["title"],"37")
        self.assets.assert_not_called()

    def test_projection_only_transfers_layout_values_and_known_selectors(self):
        doc = Document(SITE)
        doc.feed(MARKUP%LINK)
        doc.close()
        css = """
            .absent {height:999px}
            @keyframes slide { from {width:13px} }
            main > div.tile, .absent { color:#bada55; border: 2px solid red;
                background:url(/secret); --private:55px; padding: 2px 3px; width: 52px !important; }
            .tile { display:url(/secret);height:var(--private);font-size:"private"; }
            main:is(.a,.tile,.z) {width:23px}
            #item {width:calc(100% - 24px); height:4rem}
        """
        self.assertEqual(measurement_sheets({"layout.css":css},selector_names(doc.nodes),800),[["layout.css",
            "main > div.tile{border:2px solid;padding:2px 3px;width:52px!important}"
            "#item{width:calc(100% - 24px);height:4rem}"]])
        rules = measurement_sheets({"layout.css":".tile{width:1px}"*2600},selector_names(doc.nodes),800)
        self.assertEqual(rules[0][1].count("{"),512)
