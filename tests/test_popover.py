"""Popover state in the isolated DOM, Bee layout and native click path."""
from contextlib import closing
import json
import unittest
from unittest.mock import patch

from test_geometry import SITE, page
from test_page import Document, ENGINE
from browser import Session
from transport import Reply


HTML = """<!doctype html><html><head><title>[]</title>
<style>#panel{width:128px;height:40px}</style></head><body>
<button id="invoker" type="button" popovertarget="panel"><span>Choose</span></button>
<div id="panel" popover="auto"><a href="/news">Option one</a></div>
<div id="sibling" popover>Other menu</div>
<div id="manual" popover="manual">Help</div>
<p>Always visible</p></body></html>"""
SETUP = """
const panel=document.getElementById('panel'),invoker=document.getElementById('invoker');
const other=document.getElementById('sibling'),help=document.getElementById('manual');
const log=[];
function save(v) {log.push(v); document.title=JSON.stringify(log)}
"""
ACTIONS = SETUP + """
function sample(){
    save([panel.matches(':popover-open'),panel.offsetWidth,
          Array.from(document.querySelectorAll(':popover-open'),n=>n.id)]);
}
sample();
invoker.click(); sample();
other.showPopover(); sample();
help.showPopover(); panel.showPopover(); sample();
panel.hidePopover(); sample();
panel.addEventListener('beforetoggle',e=>e.preventDefault(),{once:true});
save(panel.togglePopover(true)); sample();
panel.showPopover(); panel.remove(); sample();
"""
# Default popover padding (4px) and border (3px) on each side.
EXPECTED = [[False,0,[]],[True,142,["panel"]],[False,0,["sibling"]],
            [True,142,["panel","manual"]],[False,0,["manual"]],False,
            [False,0,["manual"]],[False,0,["manual"]]]


class Popovers(unittest.TestCase):
    def observe(self,script):
        with page(HTML,script,1280) as realm:
            self.assertEqual(realm.errors,0)
            self.assertEqual(realm.command({"op":"requests"}),[])
            snapshot=realm.command({"op":"snapshot"})
            self.assertEqual(snapshot["listenerErrors"],0)
            return json.loads("".join(Document.from_snapshot(SITE,snapshot).titles))

    def test_api_auto_manual_cancel_and_removal(self):
        self.assertEqual(self.observe(ACTIONS),EXPECTED)

    def test_close_event_and_invalid_state(self):
        self.assertEqual(self.observe(SETUP+"""
            for(const type of ['beforetoggle','toggle']) panel.addEventListener(type,e=>{
                save([type,e.oldState,e.newState,e.cancelable,e.source===invoker]);
            });
            invoker.click(); invoker.click();
            try{invoker.showPopover()}catch(e){save(e.name)}
            other.remove();
            try{other.showPopover()}catch(e){save(e.name)}
        """),[["beforetoggle","closed","open",True,True],
              ["beforetoggle","open","closed",False,True],"NotSupportedError",
              "InvalidStateError",["toggle","closed","closed",False,True]])

    def test_closed_content_is_absent_and_native_button_can_reopen_it(self):
        html=HTML.replace("</body>","<script>document.title='ready'</script></body>")
        reply=Reply(html,SITE,"text/html","","","")
        with patch("browser.fetch",return_value=reply),closing(Session(SITE,"strict",ENGINE)) as s:
            frame=s.render()
            for opened in [False,True,False,True]:
                labels={r["data"].strip():r["target"] for r in frame["runs"] if r["kind"]=="text"}
                self.assertIn("Always visible",labels)
                self.assertEqual("Option one" in labels,opened)
                self.assertNotIn("Other menu",labels)
                self.assertGreaterEqual(labels["Choose"],0)
                frame=s.click(labels["Choose"])

    def test_static_markup_keeps_the_panel_out_of_layout(self):
        reply=Reply(HTML,SITE,"text/html","","","")
        with patch("browser.fetch",return_value=reply),closing(Session(SITE,"strict",ENGINE,block_js=True)) as s:
            self.assertIsNone(s.realm)
            text=" ".join(r["data"] for r in s.render()["runs"])
            self.assertNotIn("Option one",text)
            self.assertIn("Choose",text)
            frame=s.render()
            self.assertTrue(frame["interactive"])
            for show in (True,False):
                button=next(r for r in frame["runs"] if r["data"].strip()=="Choose")
                frame=s.click(button["target"])
                self.assertEqual(any("Option one" in r["data"] for r in frame["runs"]),show)
                self.assertIsNone(s.realm)

    def test_invalid_snapshot_cannot_mark_arbitrary_elements_open(self):
        for invalid in [[1],[2],[True],[1,1],"1"]:
            with self.subTest(invalid=invalid),self.assertRaises(ValueError):
                Document.from_snapshot(SITE,dict(tree=[[1,"p",{},[],False,None]],openPopovers=invalid))
