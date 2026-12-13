"""User interaction, script activation and form submission have different rules."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from transport import Reply

SITE = "https://library.test/"
ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))


def text(page):
    return [r["data"].strip() for r in page["runs"] if r["kind"]=="text" and r["data"].strip()]


class InertSurface(unittest.TestCase):
    def open(self, markup):
        with patch("browser.fetch",return_value=Reply(markup,SITE,"text/html","","","")):
            s = Session(SITE,"compatible",ENGINE)
        self.addCleanup(s.close)
        return s

    def test_inert_and_closed_search_panels_cannot_submit(self):
        panels = """
        <form inert="false" aria-hidden="true">
            <input type="search" name="s" placeholder="Unavailable">
            <input type="password" value="never-paint">
            <button><span>First</span></button>
            <a href="/unused" style="display:block"><b>Other link</b></a>
        </form>
        <dialog><form><input type="search" name="s"><button>Second</button></form></dialog>
        <dialog open><form><input type="search" name="q"><button>Third</button></form></dialog>
        """
        for script in ("",'<script>document.onclick=()=>{throw Error("unexpected")}</script>'):
            with self.subTest(script=bool(script)):
                s = self.open(panels+script)
                page = s.render()
                self.assertEqual([c["name"] for c in page["controls"].values()],["q"])
                self.assertEqual(len(page["submitTargets"]),1)
                self.assertNotIn("never-paint",json.dumps(page))
                self.assertIn("Unavailable",text(page))
                self.assertNotIn("Second",text(page))
                self.assertIn("Third",text(page))
                for label in ("First","Other link"):
                    row, = [r for r in page["runs"] if r["data"]==label]
                    self.assertEqual((row["target"],row["href"]),(-1,""))
                    self.assertNotIn("linkBox",row)
                    with patch("browser.fetch") as request:
                        page=s.click(s.tree.dom[row["node"]][0])
                        self.assertEqual(page["scriptErrors"],0)
                        self.assertNotIn("follow",page)
                        request.assert_not_called()

    def test_inert_controls_remain_successful_in_an_active_form(self):
        markup = """
        <form action="/find">
           <div inert><input name="category" value="books"><input type="checkbox" name="new" checked></div>
           <dialog><input name="language" value="sv"></dialog>
           <input type="search" name="q"><button>Find</button>
        </form>"""
        for script in ("",'''<p></p><script>
            document.querySelector("p").textContent=String(new URLSearchParams(new FormData(document.querySelector("form"))))
            </script>'''):
            with self.subTest(script=bool(script)):
                s = self.open(markup+script)
                page = s.render()
                if script:
                    self.assertIn("category=books&new=on&language=sv&q=",text(page))
                self.assertIn("books",text(page))
                box, = [r for r in page["runs"] if r["kind"]=="toggle"]
                self.assertEqual((box["target"],box["data"]),(-1,"1"))
                q, = page["controls"]
                inactive_ref = str(s.tree.dom[box["node"]][0])
                target, = page["submitTargets"].values()
                result = SITE+"find?category=books&new=on&language=sv&q=test"
                with patch("browser.fetch",return_value=Reply("<p>Result</p>",result,"text/html","","","")) as send:
                    page = s.click(target,{q:"test",inactive_ref:"ignore"})
                    self.assertTrue(page["navigated"])
                    self.assertEqual(send.call_args.args[0],result)

    def test_inert_links_labels_menus_and_video_stay_inactive(self):
        s = self.open("""
        <header><a href="/"><img alt="Home"></a>
           <button aria-controls="items">Menu</button>
           <button inert aria-controls="items">Busy</button>
           <nav id="items" hidden><a href="/ok">Active</a>
             <div inert><a href="/no">Inactive</a></div>
             <dialog><a href="/closed">Closed</a></dialog>
           </nav>
        </header>
        <label for="active">Choose <span inert>Ignore</span></label><input id="active" type="checkbox">
        <label for="busy">Outside</label>
        <section inert><input id="busy" type="radio"><label for="active">Inside</label>
             <video src="/film.mp4"></video></section>
        """)
        page = s.render()
        menus = [(r["data"],r["menu"]) for r in page["runs"] if r.get("menu")]
        self.assertEqual(menus,[("Menu",[dict(label="Active",url=SITE+"ok")])])
        self.assertFalse(any("videoURL" in r for r in page["runs"]))
        self.assertEqual([r["data"].strip() for r in page["runs"] if r.get("visual")=="filter-label"],["Choose"])

    def test_delegated_handler_does_not_create_a_native_shortcut_into_an_inert_panel(self):
        s = self.open("""
        <label for="item">Filter</label>
        <div inert><input type="checkbox" id="item"></div>
        <script>document.onclick = () => {};</script>""")
        page = s.render()
        label, = [r for r in page["runs"] if r["data"]=="Filter"]
        self.assertNotEqual(label.get("visual"),"filter-label")
        self.assertGreater(label["target"],0)
        page = s.click(label["target"])
        box, = [r for r in page["runs"] if r["kind"]=="toggle"]
        self.assertEqual((box["target"],box["data"]),(-1,"0"))

    def test_script_can_click_and_reopen_while_inert_prevents_focus(self):
        s = self.open("""
        <section inert><input type="checkbox" id="x"><a href="/item">Item</a></section>
        <dialog><a href="/more">More</a></dialog><button>Switch</button><p></p>
        <script>
         const box=document.querySelector("input"), panel=document.querySelector("section");
         const dialog=document.querySelector("dialog");
         box.focus();
         box.click();
         document.querySelector("p").textContent=[panel.inert,box.inert,dialog.open,
            document.activeElement===box,box.checked].join("/");
         document.querySelector("button").onclick=()=>{
            panel.inert=!panel.inert;
            dialog.open=!dialog.open;
         }
        </script>""")
        page = s.render()
        self.assertIn("true/false/false/false/true",text(page))
        for active in (False,True,False):
            self.assertEqual("More" in text(page),active)
            self.assertEqual([r["data"] for r in page["runs"] if r["href"]],["Item","More"] if active else [])
            toggle, = [r for r in page["runs"] if r["kind"]=="toggle"]
            self.assertEqual(toggle["target"]>=0,active)
            self.assertEqual(toggle["data"],"1")
            button, = [r for r in page["runs"] if r["data"]=="Switch"]
            page = s.click(button["target"])
            self.assertEqual(page["scriptErrors"],0)
