"""One script-visible history entry. Replacing it must never navigate the host."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
START = "https://library.test:8080/books/index?q=old#intro"


class HistoryReplace(unittest.TestCase):
    def check_script(self, script, *, base="", resource=None):
        html = base + """<p id="out">not run</p><script>
            function check(ok) { if (!ok) throw new Error("failed check"); }
            (async () => {
        """ + script + """
                document.getElementById("out").textContent="passed";
            })();
        </script>"""
        replies = [Reply(html,START,"text/html","","","")]
        if resource:
            replies.append(Reply("results",resource,"text/plain","","",""))
        with patch("browser.fetch",side_effect=replies) as send:
            session=Session(START,"strict",ENGINE)
            self.addCleanup(session.close)
            self.assertEqual(session.status,"active")
            self.assertEqual(session.address,START)
            self.assertEqual([call.args[0] for call in send.call_args_list],[r.address for r in replies])
            self.assertTrue(any(tag=="p" and kids==["passed"] for _,tag,_,kids in session.tree.dom))

    def test_change_query_and_relative_path_without_navigation(self):
        self.check_script("""
            const loc=location;
            check(history.state===null && history.length===1);
            const params=new URLSearchParams({q:"öppet & lån"});
            history.replaceState({page:1},"","?"+params);
            check(loc===document.location && loc===location && loc.hash==="" && loc.search==="?q=%C3%B6ppet+%26+l%C3%A5n");
            check(loc.href==="https://library.test:8080/books/index"+loc.search);
            history.replaceState(null,"","../hits/page?x=2#row");
            check(loc.pathname==="/hits/page" && loc.search==="?x=2" && loc.hash==="#row");
            history.replaceState({page:2},"","#other");
            check(String(location)===document.URL && document.URL==="https://library.test:8080/hits/page?x=2#other");
            check(document.baseURI===document.URL && new Request("?q=3").url==="https://library.test:8080/hits/page?q=3");
            check(await (await fetch("./more")).text()==="results");
        """,resource="https://library.test:8080/hits/more")

    def test_explicit_base_keeps_resolving_relative_requests(self):
        self.check_script("""
            history.replaceState(null,"","/new/page");
            history.replaceState(null,"","find?q=books");
            check(location.pathname==="/fixed/find" && document.baseURI==="https://library.test:8080/fixed/");
            check(new Request("next").url==="https://library.test:8080/fixed/next");
        """,base='<base href="/fixed/">')

    def test_failure_is_atomic_and_authority_is_immutable(self):
        self.check_script("""
            history.replaceState({n:1},"","https://LIBRARY.test:8080/one");
            const saved=location.href;
            for (const bad of ["https://other.test/", "//other.test/x", "http://library.test:8080/x",
                "https://library.test/x", "https://library.test:0/x", "https://user@library.test:8080/",
                "javascript:void(0)", "blob:https://library.test:8080/x", "x".repeat(8193)]) {
                let error;
                try { history.replaceState("bad","",bad); } catch (e) { error=e.name; }
                check(error==="SecurityError" && location.href===saved && history.state.n===1);
            }
            history.replaceState("ok","",null);
            history.replaceState("also ok","","");
            check(location.href===saved && history.state==="also ok" && history.length===1);
        """)

    def test_bounded_snapshot_preserves_shared_references(self):
        self.check_script("""
            const first={name:"first"};
            const s={a:first,b:[first]}; s.self=s;
            history.replaceState(s,"");
            first.name="mutated";
            const saved=history.state;
            check(saved!==s && saved.a.name==="first" && saved.self===saved && saved.a===saved.b[0]);
            for (const bad of [()=>1, document.body, {fn:()=>1}, "x".repeat(65537), new Array(99999)]) {
                let error;
                try { history.replaceState(bad,"","/changed"); } catch (e) { error=e.name; }
                check(error==="DataCloneError" && history.state===saved && location.pathname==="/books/index");
            }
        """)

    def test_submit_then_follow_replaces_visible_entry_without_an_extra_load(self):
        html="""<form><input type="search" name="q"><button>Search</button></form>
            <a href="item">Result</a>
            <script>
                document.querySelector("form").addEventListener("submit", e=>{
                    e.preventDefault();
                    const query=document.querySelector("input").value;
                    history.replaceState(null,"","/search/list?"+new URLSearchParams({q:query}));
                });
                document.querySelector("a").addEventListener("click", ()=>{
                    history.replaceState(null,"","#selected");
                });
            </script>"""
        with patch("browser.fetch",return_value=Reply(html,START,"text/html","","","")) as send:
            session=Session(START,"strict",ENGINE)
            self.addCleanup(session.close)
            page=session.render()
            field=next(iter(page["controls"]))
            button=page["submitTargets"][str(page["controls"][field]["form"])]
            for query,escaped in (("library","library"),("öppet & lån","%C3%B6ppet+%26+l%C3%A5n")):
                results=session.click(button,{field:query})
                expected="https://library.test:8080/search/list?q="+escaped
                self.assertEqual(results["address"],expected)
                self.assertNotIn("navigated",results)
                self.assertEqual(results["scriptErrors"],0)
            hit=next(r for r in results["runs"] if r["data"]=="Result")
            self.assertEqual(hit["href"],"https://library.test:8080/search/item")
            clicked=session.click(hit["target"])
            self.assertEqual(clicked["address"],expected+"#selected")
            self.assertEqual(clicked["follow"],hit["href"])
            self.assertEqual(session.address,START)
            send.assert_called_once()

    def test_host_revalidates_replacement_before_publishing(self):
        with patch("browser.fetch",return_value=Reply("<p>Page</p>",START,"text/html","","","")):
            session=Session(START,"strict",ENGINE)
        with patch.object(session,"realm") as realm:
            realm.command.return_value={"requests":[],"frames":[]}
            realm.errors=0
            for bad in ("hive:home","https://library.test:444/","http://library.test:8080/x",
                        "https://other.test:8080/", "https://user@library.test:8080/",
                        "https://library.test:8080/a\nb","https://library.test:8080/"+"x"*8192,{},17):
                with self.subTest(bad=str(bad)[:40]):
                    realm.snapshot_if_changed.return_value={"tree":[],"historyURL":bad}
                    with self.assertRaises(ValueError):
                        session.update()
                    self.assertEqual(session.document_url,START)
            realm.snapshot_if_changed.return_value={"tree":[[1,"a",{"href":"book"},["read"],False,None]],
                                                    "historyURL":"https://library.test:8080/hits/page"}
            session.update()
            self.assertEqual(session.resolve("book"),"https://library.test:8080/hits/book")
            self.assertEqual(session.render()["address"],"https://library.test:8080/hits/page")
            realm.snapshot_if_changed.return_value={"tree":[[1,"base",{"href":"fixed/"},[],False,None]],
                                                    "historyURL":"https://library.test:8080/hits/page"}
            session.update()
            self.assertEqual(session.resolve("book"),"https://library.test:8080/books/fixed/book")
