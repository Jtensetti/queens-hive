"""Same-document history must preserve the live page and its loaded origin."""
import json
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit

from test_history_replace import ENGINE, START
from browser import Session
from transport import Reply

FIRST = "https://library.test:8080/hits/page?q=one#first"
SECOND = FIRST.replace("#first","#second")
BRANCH = FIRST.replace("page?q=one#first","new?q=two#third")
HASH = "#%C3%B6%20&%20#?/"
FRAGMENT = START.split("#")[0] + HASH
PAGE = """<!doctype html><html><head><meta charset="utf-8"></head><body>
    <button id="first">First</button><button id="second">Second</button>
    <button id="branch">Branch</button><button id="replace">Replace</button>
    <button id="hash">Fragment</button><button id="same">Same</button>
    <button id="back">Back</button><button id="forward">Forward</button>
    <button id="minus">Earlier</button><button id="plus">Later</button>
    <button id="clear">Clear</button><button id="reject">Reject</button>
    <p id="out"></p><a href="book">Book</a>
    <script>
    const initial=history.length, events=[], output=document.getElementById("out");
    function show() {
        output.textContent=JSON.stringify([history.length-initial,history.state?.page ?? null,
            location.hash,events]);
    }
    function bind(id,fn) {
        document.getElementById(id).onclick=()=>{events.length=0; fn(); show()};
    }
    window.addEventListener("popstate",e=>{
        events.push([e.type,e.state?.page ?? null,e.state===history.state]); show();
    });
    window.addEventListener("hashchange",e=>{
        events.push([e.type,e.oldURL,e.newURL]); show();
    });
    bind("first",()=>{
        const data={page:1};
        history.pushState(data,"","/hits/page?q=one#first");
        data.page=99;
    });
    bind("second",()=>{
        history.state.page=88;
        history.pushState({page:2},"","#second");
    });
    bind("branch",()=>history.pushState({page:3},"","new?q=two#third"));
    bind("replace",()=>history.replaceState({page:4},"","#edited"));
    bind("hash",()=>{location.hash="ö & #?/"});
    bind("same",()=>history.pushState({page:5},""));
    bind("back",()=>history.back());
    bind("forward",()=>history.forward());
    bind("minus",()=>history.go(-1));
    bind("plus",()=>history.go(1));
    bind("clear",()=>{});
    bind("reject",()=>{
        const entry=history.state;
        let same=true;
        for (const [data,url,name] of [
            [null,"https://other.test:8080/search","SecurityError"],
            [null,"https://library.test/search","SecurityError"],
            [null,"http://library.test:8080/search","SecurityError"],
            [{bad:()=>0},"/bad","DataCloneError"]
        ]) {
            let error;
            try { history.pushState(data,"",url); } catch (e) { error=e.name; }
            if (error!==name || history.state?.page!==entry.page) throw Error("entry changed");
            same=same && history.state===entry;
        }
        document.getElementById("reject").setAttribute("data-same",String(same));
    });
    show();
    </script></body></html>"""


def expected_output(url, length, state, previous):
    events = []
    if previous is not None:
        events.append(["popstate", state, True])
        if previous.partition("#")[1:] != url.partition("#")[1:]:
            events.append(["hashchange", previous, url])
    fragment = urlsplit(url).fragment
    return [length-1, state, "#"+fragment if fragment else "", events]


class HistoryPush(unittest.TestCase):
    def open(self, html=PAGE):
        send=self.enterContext(patch("browser.fetch",return_value=Reply(html,START,"text/html","","","")))
        self.addCleanup(send.assert_called_once)
        self.session=Session(START,"strict",ENGINE)
        self.addCleanup(self.session.close)
        first=self.session.render()
        self.assertEqual(first["javascript"],"active")
        self.assertEqual(first["scriptErrors"],0)
        return first

    def step(self,action,url,index,length,state,previous=None):
        if isinstance(action,int):
            frame=self.session.traverse(action)
        else:
            target=next(i for i,t,a,_ in self.session.tree.dom if t=="button" and a.get("id")==action)
            frame=self.session.click(target)
        self.assertEqual(frame["scriptErrors"],0,action)
        self.assertNotIn("navigated",frame)
        self.assertEqual(self.session.address,START)
        self.assertEqual(frame["address"],url)
        self.assertEqual((frame["documentIndex"],frame["documentLength"]),(index,length))
        text=next(kids[0] for _,t,a,kids in self.session.tree.dom if t=="p" and a.get("id")=="out")
        self.assertEqual(json.loads(text),expected_output(url,length,state,previous),action)
        if action=="reject":
            # WebKit preserves the value but returns a fresh object here.
            # Crownboard also preserves identity, as do Chromium and Firefox.
            attrs=next(a for _,_,a,_ in self.session.tree.dom if a.get("id")=="reject")
            self.assertEqual(attrs["data-same"],"true")
        return frame

    def test_js_traversal_restores_cloned_state_and_event_order(self):
        self.open()
        page=self.step("first",FIRST,1,2,1)
        self.assertEqual(next(r["href"] for r in page["runs"] if r["data"]=="Book"),
                         "https://library.test:8080/hits/book")
        self.step("second",SECOND,2,3,2)
        self.step("back",FIRST,1,3,1,SECOND)
        self.step("forward",SECOND,2,3,2,FIRST)
        self.step("minus",FIRST,1,3,1,SECOND)
        self.step("plus",SECOND,2,3,2,FIRST)

    def test_native_traversal_preserves_forward_after_rejection_and_prunes_on_push(self):
        self.open()
        self.step("first",FIRST,1,2,1)
        self.step("second",SECOND,2,3,2)
        self.step(-1,FIRST,1,3,1,SECOND)
        self.step("reject",FIRST,1,3,1)
        self.step(1,SECOND,2,3,2,FIRST)
        self.step("clear",SECOND,2,3,2)
        self.step(-1,FIRST,1,3,1,SECOND)
        self.step("branch",BRANCH,2,3,3)
        self.step("forward",BRANCH,2,3,3)

    def test_hash_assignment_encodes_once_and_duplicate_is_a_noop(self):
        self.open()
        self.step("hash",FRAGMENT,1,2,None,START)
        self.step("hash",FRAGMENT,1,2,None)
        self.step("back",START,0,2,None,FRAGMENT)
        self.step("forward",FRAGMENT,1,2,None,START)

    def test_empty_location_fragment_keeps_delimiter_and_deduplicates(self):
        self.open(PAGE.replace('location.hash="ö & #?/"','location.hash=""'))
        empty=START.split("#")[0]+"#"
        self.step("hash",empty,1,2,None,START)
        self.step("hash",empty,1,2,None)
        self.step("back",START,0,2,None,empty)

    def test_distinct_state_at_identical_url_and_replace_after_back(self):
        self.open()
        self.step("first",FIRST,1,2,1)
        self.step("same",FIRST,2,3,5)
        self.step("back",FIRST,1,3,1,FIRST)
        edited=FIRST.replace("#first","#edited")
        self.step("replace",edited,1,3,4)
        self.step("forward",FIRST,2,3,5,edited)
        self.step("back",edited,1,3,4,FIRST)

    def test_invalid_native_deltas_never_reload_or_move(self):
        self.open()
        self.step("first",FIRST,1,2,1)
        self.step("second",SECOND,2,3,2)
        for delta in (0,1,-2,-1.0,"-1",None):
            with self.subTest(delta=delta):
                frame=self.session.traverse(delta)
                self.assertEqual((frame["address"],frame["documentIndex"],frame["documentLength"]),
                                 (SECOND,2,3))

    def test_native_traversal_restores_each_scroll_position_once(self):
        self.open(PAGE.replace("</body>", "<p>Row</p>"*120+"</body>"))
        self.session.sync_scroll(310)
        self.step("first",FIRST,1,2,1)
        self.session.sync_scroll(780)
        self.assertEqual(self.step(-1,START,0,2,None,FIRST).get("scrollY"),310)
        self.assertNotIn("scrollY",self.session.render())
        self.step("clear",START,0,2,None)
        self.session.sync_scroll(125)
        self.assertEqual(self.step(1,FIRST,1,2,1,START).get("scrollY"),780)
        self.step("clear",FIRST,1,2,1)
        self.assertEqual(self.step(-1,START,0,2,None,FIRST).get("scrollY"),125)

    def test_document_quota_rejects_without_partial_commit(self):
        frame=self.open("""<p></p><script>
            for(let i=1;i<32;i++) history.pushState({i},"","?n="+i);
            let error;
            try { history.pushState(null,"","?n=32"); } catch(e) { error=e.name; }
            document.querySelector("p").textContent=[error,history.state.i,history.length].join("/");
        </script>""")
        self.assertEqual(frame["address"],START.split("?")[0]+"?n=31")
        self.assertEqual((frame["documentIndex"],frame["documentLength"]),(31,32))
        self.assertIn("QuotaExceededError/31/32",[r["data"] for r in frame["runs"]])

    def test_host_rejects_malformed_renderer_history_before_updating_address(self):
        self.open()
        fields=dict(documentIndex=1,documentLength=2,documentRevision=1)
        valid=dict(tree=[],historyURL=FIRST,**fields)
        with patch.object(self.session,"realm") as realm:
            realm.command.return_value=[]
            realm.errors=0
            for change in [
                {"documentIndex":-1},{"documentIndex":True},{"documentIndex":2},
                {"documentLength":1,"documentIndex":0},{"documentLength":33,"documentRevision":32},
                {"documentLength":2.0},{"documentRevision":False},{"documentRevision":0},
                {"documentRevision":2**31},{"historyURL":"https://other.test:8080/"},
                {"historyURL":None},*[{key:None} for key in fields]
            ]:
                with self.subTest(change=change):
                    realm.snapshot_if_changed.return_value={k:v for k,v in (valid|change).items() if v is not None}
                    with self.assertRaises(ValueError):
                        self.session.update()
                    self.assertEqual(self.session.document_url,START)
