"""Use the same DOM and assertions for Crownboard and isolated reference runs."""
from contextlib import closing
import unittest
from test_page import Document, ENGINE
from script import Realm

SITE = "https://library.test/"
HTML = """<!doctype html><html><head></head><body><main id="box">
<a id="a" class="x+y">A</a> text <span id="b">B</span>
<a id="c">C</a><!-- gap --><a id="d"><b id="leaf">D</b></a>
<span id="e">E</span><a id="f">F</a>
</main></body></html>"""
SCRIPT = """
const check = ok => { if (!ok) throw Error("check failed") };
const byId = id => document.getElementById(id);
const box = byId("box"), leaf = byId("leaf");
const ids = q => Array.from(box.querySelectorAll(q), n => n.id).join();
"""


class StructuralSelectors(unittest.TestCase):
    def execute(self, script):
        tree = Document(SITE)
        tree.feed(HTML)
        tree.close()
        with closing(Realm(ENGINE, SITE, tree, [("s", SCRIPT+script)], restricted=True)) as realm:
            self.assertEqual(realm.errors, 0)
            self.assertEqual(realm.command({"op":"requests"}), [])

    def test_root_is_bound_to_the_document(self):
        self.execute("""
            check(document.querySelector(":root")===document.documentElement);
            check(leaf.closest(":root")===document.documentElement);
            check(box.querySelector(":root")===null && !box.matches(":root"));
            const other=document.implementation.createHTMLDocument();
            check(other.body.closest(":root")===other.documentElement);
            check(!document.createElement("html").matches(":root"));
        """)

    def test_child_indices_count_only_elements(self):
        self.execute("""
            check(ids(":scope > :nth-child(odd)")==="a,c,e");
            check(ids(":scope > :nth-last-child(even)")==="a,c,e");
            check(ids(":scope > :nth-child(-2n + 5)")==="a,c,e");
            check(ids(":scope > :nth-child(3N-1)")==="b,e");
            check(ids(":scope > :nth-last-child(n + 4)")==="a,b,c");
            check(ids("a:nth-child(0n+4)")==="d" && ids(":nth-child(-3)")==="");
            check(leaf.closest("a:nth-last-child(3)")===byId("d"));
        """)

    def test_indices_by_type_restart_for_each_parent(self):
        self.execute("""
            check(ids("a:nth-of-type(even)")==="c,f");
            check(ids("a:nth-last-of-type(2n + 1)")==="c,f");
            check(ids("span:nth-last-of-type(-n+1)")==="e");
            check(ids(":nth-of-type(1)")==="a,b,leaf");
            check(box.querySelector("main > :nth-child(4) > :nth-of-type(1)")===leaf);
            check(document.createElement("p").matches(":nth-child(1):nth-last-of-type(1)"));
        """)

    def test_siblings_can_match_outside_the_query_root(self):
        self.execute(r"""
            check(ids(".x\\+y+span")==="b");
            check(ids("#b ~ a")==="c,d,f");
            check(ids("#a + span ~ a + a")==="d");
            check(byId("d").querySelector("#b + a + a > b")===leaf);
            check(byId("c").querySelector(":scope + a")===null);
            check(leaf.closest("span ~ a:nth-child(4)")===byId("d"));
            check(ids(":is(#c + a, span ~ span)")==="d,e");
        """)

    def test_cached_queries_follow_inserts_removals_and_moves(self):
        self.execute("""
            const q="span + a:nth-of-type(2)", old=box.querySelectorAll(q);
            check(old.length===1 && old[0]===byId("c"));
            const a=byId("a");
            a.remove();
            check(ids(q)==="" && ids("#b ~ a")==="c,d,f");
            box.insertBefore(a,byId("d"));
            check(ids(q)==="" && a.matches("a + a:nth-child(3)"));
            box.appendChild(byId("b"));
            check(ids("#b ~ a")==="" && old[0]===byId("c"));
        """)

    def test_relative_siblings_follow_the_anchor_and_match_their_own_children(self):
        self.execute("""
            check(ids("a:has(+ span)")==="a,d");
            check(ids("a:has(~ span)")==="a,c,d");
            check(ids(":scope > :has(+ a > b)")==="c");
            check(ids(":scope > :has(~ a > b)")==="a,b,c");
            check(box.matches(":has(> span + a + a > b)"));
            check(!byId("c").matches(":has(+ span)") && byId("c").matches(":has(~ span)"));
            byId("d").remove();
            check(ids("a:has(+ span)")==="a,c" && !box.matches(":has(> span + a + a > b)"));
        """)

    def test_many_siblings_do_not_exhaust_the_scan_budget(self):
        self.execute("""
            const list=document.createElement("section");
            for(let i=0;i<600;i++) list.appendChild(document.createElement("div"));
            check(list.querySelectorAll(".missing ~ div").length===0);
            check(list.querySelectorAll("div:has(~ .missing)").length===0);
            list.children[300].className="found";
            check(list.querySelectorAll(".found ~ div").length===299);
            check(list.querySelectorAll("div:has(~ .found)").length===300);
        """)

    def test_invalid_formulas_and_combinators_raise_syntax_error(self):
        self.execute("""
            for(const q of [":nth-child()",":nth-child(2 n)",":nth-of-type(n 2)",
                ":nth-last-child(+ 2)",":nth-last-of-type(1.5)",":nth-child(2n+-1)",
                "+ a","a +","~ b","div ~ > a","a++span"]) {
                let error;
                try { box.querySelector(q) } catch(e) { error=e }
                check(error instanceof DOMException && error.name==="SyntaxError");
            }
        """)
