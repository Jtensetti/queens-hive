"""Private in-memory Web Storage. No network, history entries or shared profiles."""
import json
import unittest
from unittest.mock import patch

from test_page import Document, ENGINE
from script import Realm
from transport import Reply

SITE="https://library.test"
URL=SITE+"/search"
POLICY="script-src 'nonce-Y29kZQ==';connect-src 'none'"
START={"site":SITE,"local":[["theme","Ö"]],"session":[["query","first"]]}


class Storage(unittest.TestCase):
    def realm(self,site=URL):
        doc=Document(site)
        doc.feed('<title>Title</title><p>Text</p>')
        doc.close()
        page=Realm(ENGINE,site,doc,[],restricted=True)
        self.addCleanup(page.close)
        return page

    def execute(self,code,realm=None):
        page=realm or self.realm()
        self.assertIs(page.command('(()=>{const ok=value=>{if(!value)throw Error()};'+code+'})()','s'),True)
        return page

    def test_feature_use_and_web_storage_methods(self):
        realm=self.execute("""
            ok(typeof navigator.platform==="string" && navigator.platform.indexOf("Win")===-1);
            ok(devicePixelRatio===1 && window.localStorage instanceof Storage);
            ok(localStorage===window.localStorage && sessionStorage!==localStorage);
            const s=localStorage;
            ok(s.length===0 && s.getItem("unset")===null && s.key(0)===null);
            ok(s.setItem("1",null)===undefined);
            s.setItem(2,123); s.setItem(1,false);
            ok(s.key(0)==="1" && s.key(1)==="2" && s.key(-1)===null);
            ok(s.length===2 && s.getItem(1)==="false" && s.getItem("2")==="123");
            ok(sessionStorage.getItem("1")===null);
            s.removeItem("missing"); s.removeItem(1);
            ok(s.length===1 && s.key(0)==="2");
            s.clear(); s.clear(); ok(s.length===0);
            let errors=0;
            for(const f of [()=>new Storage(),()=>s.setItem("only"),()=>s.getItem(),()=>s.key(),
                ()=>s.removeItem(),()=>s.setItem.call({},"a","b"),()=>s.getItem(Symbol())]){
                try{f()}catch(e){if(e instanceof TypeError) errors++}
            }
            ok(errors===7);
        """)
        self.assertEqual(realm.command({"op":"requests"}),[])

    def test_named_keys_do_not_modify_the_prototype_or_shadow_methods(self):
        self.execute("""
            const s=localStorage;
            s.value=42; s["ö"]="å";
            ok(s.getItem("value")==="42" && s["ö"]==="å" && "value" in s);
            ok(Object.keys(s).join(",")==="value,ö");
            delete s.value; ok(!("value" in s));
            for(const name of ["length","clear","constructor","__proto__","getItem","toString"]){
                s.setItem(name,"saved");ok(s.getItem(name)==="saved");
            }
            ok(s.length===7 && typeof s.clear==="function" && s.constructor===Storage);
            ok(Object.getPrototypeOf(s)===Storage.prototype && !({}).saved);
            s.clear(); ok(Object.keys(s).length===0 && s.missing===undefined);
        """)

    def test_limit_is_atomic_and_uses_utf16_units_per_area(self):
        self.execute("""
            const s=localStorage;
            function over(f){try{f()}catch(e){return e.name==="QuotaExceededError" && e.code===22}}
            s.setItem("ab","🐝".repeat(8191));
            ok(over(()=>s.setItem("ab","🐝".repeat(8192))));
            ok(over(()=>s.setItem("c","")));
            ok(s.length===1 && s.getItem("ab").length===16382);
            s.setItem("ab","short");s.removeItem("ab");
            for(let i=0;i<128;i++)s.setItem(i,"");
            ok(over(()=>s.setItem("extra","x")));
            s.setItem(1,"ok");sessionStorage.setItem("extra","x");
            ok(s.length===128 && s.getItem(1)==="ok" && sessionStorage.length===1);
        """)

    def test_snapshots_and_detached_documents_never_share_storage(self):
        r=self.execute('localStorage.setItem("private","not-in-tree");sessionStorage.setItem("tab","secret")')
        snapshot=json.dumps(r.command({"op":"snapshot"}))
        self.assertNotIn("not-in-tree",snapshot)
        self.assertNotIn("secret",snapshot)
        self.execute('ok(localStorage.length===0 && sessionStorage.length===0)')
        self.execute('ok(typeof localStorage==="undefined" && typeof sessionStorage==="undefined")',self.realm("hive:home"))


class Bridge(unittest.TestCase):
    def live(self, script, *, address=URL, status=200, policy=POLICY, events=(), form="", destination=None, **options):
        import browser
        import io
        import sys
        from contextlib import redirect_stdout
        from types import SimpleNamespace
        job={"address":URL,"mode":"compatible","live":True,"webStorage":START,**options}
        raw=b"".join(json.dumps(line).encode()+b"\n" for line in (job,*events))
        markup=((form or '<base href="https://elsewhere.test/">')+'<title>Search</title><p>Results</p>'
                + (f'<script nonce="Y29kZQ==">{script}</script>' if script else ''))
        reply=Reply(markup,address,"text/html","","","",bool(policy),(policy,) if policy else (),status)
        replies=[reply,destination] if destination else [reply]
        output=io.StringIO()
        with patch.object(sys,"argv",["test",str(ENGINE)]),patch.object(sys,"stdin",SimpleNamespace(buffer=io.BytesIO(raw))), \
                patch("browser.fetch",side_effect=replies) as fetch,redirect_stdout(output):
            browser.main()
        self.assertEqual(fetch.call_count,len(replies))
        return [json.loads(line) for line in output.getvalue().splitlines()]

    def test_seed_and_dirty_only_end_to_end(self):
        page,=self.live("""
            if(localStorage.theme!=="Ö" || sessionStorage.query!=="first")throw Error();
            localStorage.theme="green"; sessionStorage.setItem("page",2);
        """)
        self.assertEqual(page["scriptErrors"],0)
        expected={"site":SITE,"local":[["theme","green"]],"session":[["query","first"],["page","2"]]}
        self.assertEqual(page.pop("webStorage"),expected)
        self.assertNotIn("green",json.dumps(page))
        self.assertNotIn("first",json.dumps(page))
        page,=self.live('localStorage.theme="green";sessionStorage.page=2',webStorage=expected)
        self.assertNotIn("webStorage",page)
        page,=self.live('localStorage.clear();sessionStorage.clear()',webStorage=expected)
        self.assertEqual(page["webStorage"],dict(site=SITE,local=[],session=[]))

    def test_changes_without_dom_edits_and_late_script(self):
        commands=[dict(op="script",source=code) for code in (
            'localStorage.setItem("a","b")','localStorage.setItem("a","b")','delete localStorage.a')]
        initial,write,same,delete=self.live("",policy="",events=commands)
        self.assertNotIn("webStorage",initial)
        self.assertEqual(write["webStorage"]["local"],START["local"]+[["a","b"]])
        self.assertNotIn("webStorage",same)
        self.assertEqual(delete["webStorage"],START)

    def test_transport_owns_origin_after_redirects(self):
        source='if(localStorage.length || sessionStorage.length) throw Error();localStorage.newKey="value"'
        for target in ("https://elsewhere.test/",SITE+":8443/search","https://library.test.example/"):
            page,=self.live(source,address=target)
            self.assertEqual(page["javascript"],"active")
            self.assertEqual(page["scriptErrors"],0)
            self.assertNotIn("webStorage",page)
        page,=self.live(source,webStorage=dict(START,site="https://elsewhere.test"))
        self.assertEqual(page["webStorage"],dict(site=SITE,local=[["newKey","value"]],session=[]))
        page,=self.live("sessionStorage.clear()",address=SITE+":443/other")
        self.assertEqual(page["webStorage"],dict(START,session=[]))

    def test_blocked_or_noninteractive_documents_never_return_seed(self):
        for opts in (dict(status=403),dict(status=429),dict(status=202),dict(blockJS=True),
                     dict(policy="script-src 'none'"),dict(live=False)):
            page,=self.live('if(typeof localStorage!=="undefined")localStorage.theme="green"',**opts)
            self.assertNotIn("webStorage",page)
            self.assertNotIn("first",json.dumps(page))
            self.assertEqual(page["scriptErrors"],0)

    def test_validation_is_atomic_and_distrusts_renderer(self):
        from web_storage import WebStorage
        from unittest.mock import Mock
        state=WebStorage(URL,START)
        self.assertFalse(state.accepts("http://library.test"))
        self.assertFalse(state.accepts("hive:home"))
        self.assertTrue(state.accepts(SITE+":443/next"))
        renderer=Mock()
        for update in ([], START, {"local":[]}, {"local":[],"session":[],"site":SITE},
                       *({"local":[],"session":bad} for bad in (
                           [["a","b"],["a","c"]], ["ab"], [["k",1]], [["a","b","c"]], [["k","\ud800"]],
                           [["k","🐝"*8192]], [[str(i),""] for i in range(129)]))):
            renderer.command.return_value=update
            with self.assertRaises(ValueError):
                state.capture(renderer)
            self.assertIsNone(state.take())
            self.assertEqual(state.areas["local"],START["local"])
            self.assertEqual(state.areas["session"],START["session"])
        renderer.command.return_value={"local":[["é","one"],["e\u0301","two"]],"session":[]}
        state.capture(renderer)
        self.assertEqual(state.take(),dict(renderer.command.return_value,site=SITE))
        self.assertIsNone(state.take())

    def test_submit_update_belongs_to_source_even_when_target_is_static(self):
        from browser import Session
        from contextlib import closing
        form='<form action="/find"><input name="q" value="test"><button>Find</button></form>'
        script='document.querySelector("form").addEventListener("submit",()=>{localStorage.theme="green"})'
        source=Reply(form+f'<script nonce="Y29kZQ==">{script}</script>',URL,"text/html","","","",True,(POLICY,))
        with patch("browser.fetch",return_value=source),closing(Session(URL,"compatible",ENGINE)) as probe:
            button=next(iter(probe.render()["submitTargets"].values()))
        options=dict(form=form,events=[dict(op="click",node=button)])
        for address,policy,code in ((SITE+"/find","",None),(SITE+"/find","script-src 'none'",None),
                    ("https://elsewhere.test/","",'if(localStorage.length)throw Error();localStorage.theme="other"'),
                    (SITE+"/find","",'if(localStorage.theme!=="green")throw Error();localStorage.theme="later"')):
            target=Reply("<p>Results</p>"+(f"<script>{code}</script>" if code else ""),
                         address,"text/html","","","",bool(policy),(policy,) if policy else ())
            first,second=self.live(script,destination=target,**options)
            self.assertNotIn("submittedStorage",first)
            self.assertTrue(second["navigated"])
            self.assertEqual(second["submittedStorage"],dict(START,local=[["theme","green"]]))
            self.assertEqual(second["scriptErrors"],0)
            if code and address.startswith(SITE+"/"):
                self.assertEqual(second["webStorage"],dict(START,local=[["theme","later"]]))
            else:
                self.assertNotIn("webStorage",second)
            if address.startswith(SITE+"/") and not policy and not code:
                page,=self.live('if(localStorage.theme!=="green") throw Error()',webStorage=second["submittedStorage"])
                self.assertEqual(page["scriptErrors"],0)
