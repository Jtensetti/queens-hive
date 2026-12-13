"""Activate search filters through the wire used by the native canvas."""
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from document import Document
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
URL = "https://library.test/"
FILTERS = """
<form id="search" action="/find">
  <input type="search" name="q">
  <label><input id="open" type="checkbox" name="open" value="only"> Öppet <strong>nu</strong></label>
  <input type="radio" name="area" id="all" value="all" checked>
  <label for="all">Alla</label>
  <button>Sök</button>
</form>
<label for="kids">Barn</label>
<input id="kids" form="search" type="Radio" name="area" value="kids">
<form><input id="other" type="radio" name="area" checked aria-label="Annan grupp"></form>
"""


def toggles(page):
    return [r for r in page["runs"] if r["kind"]=="toggle"]


def text_input(page):
    return next(r for r in page["runs"] if r["kind"]=="input")


class FilterControls(unittest.TestCase):
    def open(self, html, *, status=200, **options):
        reply = Reply(html,URL,"text/html","TLS","group","cipher",status=status)
        with patch("browser.fetch",return_value=reply):
            session = Session(URL,"compatible",ENGINE,**options)
        self.addCleanup(session.close)
        return session

    def test_search_and_change_radio_before_explicit_submit(self):
        for script in ("", "<script>document.body.id='ready'</script>"):
            with self.subTest(script=bool(script)):
                session = self.open(FILTERS+script)
                page = session.render()
                rows = toggles(page)
                self.assertEqual([(r["controlLabel"],r["visual"],r["data"]) for r in rows], [
                    ("Öppet nu","checkbox","0"), ("Alla","radio","1"),
                    ("Barn","radio","0"), ("Annan grupp","radio","1")])
                self.assertTrue(all(r["href"]=="" and r["target"]>0 for r in rows))
                q = str(text_input(page)["target"])
                self.assertEqual(set(page["controls"]),{q})
                self.assertEqual(session.fields,{q})
                self.assertIn("Alla",[r["data"].strip() for r in page["runs"] if r["kind"]=="text"])
                with patch("browser.fetch") as network:
                    page = session.click(rows[0]["target"],{q:"å ä",str(rows[0]["target"]):"wrong"})
                    self.assertEqual(toggles(page)[0]["data"],"1")
                    page = session.click(rows[2]["target"])
                    self.assertEqual([r["data"] for r in toggles(page)],["1","0","1","1"])
                    self.assertEqual(text_input(session.resize(390))["data"],"å ä")
                    network.assert_not_called()
                target = next(iter(page["submitTargets"].values()))
                result = URL+"find?q=%C3%A5+%C3%A4&open=only&area=kids"
                with patch("browser.fetch",return_value=Reply(FILTERS,result,"text/html","","","")) as network:
                    page = session.click(target)
                    self.assertTrue(page["navigated"])
                    self.assertEqual(network.call_count,1)
                    self.assertEqual(network.call_args.args[0],result)
                    self.assertEqual(text_input(page)["data"],"")
                    self.assertEqual(toggles(page)[0]["data"],"0")

    def test_mixed_and_canceled_activation(self):
        session = self.open(FILTERS+"""<p></p><script>
            const box=document.getElementById("open"), out=document.querySelector("p");
            box.indeterminate=true;
            box.addEventListener("click", e=>e.preventDefault(),{once:true});
            box.addEventListener("change",()=>out.textContent=String(new URLSearchParams(
                new FormData(document.getElementById("search")))));
        </script>""")
        page = session.render()
        row = toggles(page)[0]
        self.assertEqual(row["data"],"mixed")
        page = session.click(row["target"],{str(text_input(page)["target"]):"bok"})
        self.assertEqual(toggles(page)[0]["data"],"mixed")
        self.assertEqual(text_input(page)["data"],"bok")
        page = session.click(row["target"])
        self.assertEqual(toggles(page)[0]["data"],"1")
        self.assertIn("q=bok&open=only&area=all",[r["data"] for r in page["runs"]])
        self.assertNotIn("mixedInputs",session.realm.command({"op":"snapshot"}))

    def test_omitted_and_disabled_controls(self):
        markup = """
        <template><input type="checkbox"></template>
        <input type="checkbox" hidden><div style="display:none"><input type="radio"></div>
        <datalist><input type="checkbox"></datalist>
        <input type="radio" name="group" checked>
        <fieldset disabled>
          <legend><input type="checkbox" aria-label="Tillgänglig"></legend>
          <input type="radio" name="group" checked>
        </fieldset>
        <input type="checkbox" name="disabled" checked disabled>
        """
        for script in ("","<script>document.onclick=()=>{throw Error('disabled')}</script>"):
            with self.subTest(script=bool(script)):
                session = self.open(markup+script)
                page = session.render()
                rows = toggles(page)
                self.assertEqual([r["data"] for r in rows],["0","0","1","1"])
                self.assertEqual([r["target"]>0 for r in rows],[True,True,False,False])
                self.assertEqual(rows[1]["controlLabel"],"Tillgänglig")
                for row in rows[2:]:
                    self.assertEqual(row["target"],-1)
                    ref = session.tree.nodes[row["node"]]["ref"]
                    page = session.click(ref)
                    self.assertEqual(page["scriptErrors"],0)
                    self.assertEqual(toggles(page),rows)
        denied = self.open(markup,status=403).render()
        self.assertEqual(toggles(denied),[])
        self.assertFalse(denied["interactive"])

    def test_standalone_filter_and_stopped_scripts(self):
        session = self.open('<a href="/elsewhere"><input type="checkbox" name="on"></a>'
                            '<script>throw Error("blocked")</script>',block_js=True)
        page = session.render()
        self.assertTrue(page["interactive"])
        self.assertEqual(page["javascript"],"blocked-profile")
        box, = toggles(page)
        self.assertEqual((box["controlLabel"],box["href"]),("on",""))
        page = session.click(box["target"])
        self.assertNotIn("follow",page)
        self.assertEqual(toggles(page)[0]["data"],"1")

    def test_post_stays_pending_and_hidden_values_never_reach_canvas(self):
        session = self.open("""<form method="post"><input type="password" name="password">
            <input type="checkbox" name="filter" value="internal-value">
            <button>Send</button></form>""")
        page = session.render()
        ref = str(text_input(page)["target"])
        box, = toggles(page)
        with patch("browser.fetch") as network:
            page = session.click(box["target"],{ref:"private password"})
            network.assert_not_called()
        self.assertNotIn("private password",json.dumps(page))
        self.assertNotIn("internal-value",json.dumps(page))

    def test_mixed_snapshot_is_bounded_and_refers_to_live_nodes(self):
        for invalid in ("1",[True],[2],[1]*10001):
            with self.subTest(case=type(invalid)), self.assertRaises(ValueError):
                Document.from_snapshot(URL,{"tree":[[1,"input",{"type":"checkbox"},[],False,"on"]],
                                            "mixedInputs":invalid})

    def test_wrapped_and_external_label_activation(self):
        for script in ("", "<script>document.body.id='ok'</script>"):
            with self.subTest(script=bool(script)):
                session = self.open(FILTERS+script)
                page = session.render()
                for word,expected in [("nu",["1","1","0","1"]),("Barn",["1","0","1","1"])]:
                    label = next(r for r in page["runs"] if r["data"].strip()==word)
                    self.assertGreater(label["target"],0)
                    with patch("browser.fetch") as send:
                        page = session.click(label["target"])
                        send.assert_not_called()
                    self.assertEqual([r["data"] for r in toggles(page)],expected)

    def test_label_cancellation_nested_links_and_disabled(self):
        session = self.open("""<label for="flag"><b>Filter</b>
            <a href="/info">Help</a></label>
            <input id="flag" type="checkbox">
            <label><input disabled type="checkbox">Blocked</label>
            <label for="missing">Missing</label>
            <script>document.querySelector("label").addEventListener("click",
                e=>e.preventDefault(),{once:true})</script>""")
        page = session.render()
        items = {r["data"].strip():r for r in page["runs"] if r["kind"]=="text"}
        self.assertEqual(items["Help"]["href"],URL+"info")
        self.assertEqual(items["Blocked"]["target"],-1)
        self.assertEqual(items["Missing"]["target"],-1)
        target = items["Filter"]["target"]
        self.assertEqual(toggles(session.click(target))[0]["data"],"0")
        self.assertEqual(toggles(session.click(target))[0]["data"],"1")

    def test_datalist_controls_and_options_not_painted(self):
        page = self.open('<datalist><input name="wrong"><option>Hidden hint</option></datalist>').render()
        self.assertFalse(page["controls"])
        self.assertNotIn("Hidden hint",str(page["runs"]))
