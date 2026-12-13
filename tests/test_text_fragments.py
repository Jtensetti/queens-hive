"""Conservative markup insertion for search summaries and result snippets."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from document import Document
from script import Realm

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
URL = "https://library.test/"
HTML = '<section id="list"></section><p id="out">not run</p>'


class TextFragments(unittest.TestCase):
    def check_script(self, script):
        tree=Document(URL)
        tree.feed(HTML)
        tree.close()
        source="""
            const list=document.getElementById("list"), out=document.getElementById("out");
            function check(ok) { if (!ok) throw new Error("failed check"); }
        """+script+"""
            out.textContent="passed";
        """
        realm=Realm(ENGINE,URL,tree,[("s",source)])
        self.addCleanup(realm.close)
        self.assertEqual(realm.errors,0)
        self.assertEqual(realm.command({"op":"requests"}),[])
        snap=realm.command({"op":"snapshot"})
        doc=Document.from_snapshot(URL,snap)
        self.assertTrue(any(attrs.get("id")=="out" and kids==["passed"] for _,_,attrs,kids in doc.dom))
        return realm,snap

    def test_format_and_entities(self):
        self.check_script(r"""
            list.innerHTML="<B>2</B> tr&auml;ffar <em>p&#229; <mark>r&#xF6;d</mark></em><br/>A &amp; B";
            check(list.querySelector("em mark").textContent==="röd");
            check(list.innerText==="2 träffar på röd\nA & B");
            check(list.innerHTML==="<b>2</b> träffar <em>på <mark>röd</mark></em><br>A &amp; B");
            list.innerHTML="&lt;b&gt;&amp;lt;&#0;&#xD800;&#x110000;";
            check(!list.firstElementChild && list.textContent==="<b>&lt;���");
            const t=document.createElement("template");
            t.innerHTML="<strong><i>Hej</i></strong>";
            check(!t.firstChild && t.content.querySelector("strong i").textContent==="Hej");
            list.innerHTML=null;
            check(!list.firstChild);
        """)

    def test_no_active_content_and_no_partial_parse(self):
        self.check_script(r"""
            for (const raw of ["<b>hit</b><img src='/pixel'>","<script>fetch('/bad')</script>",
                            "<i onclick='fetch(1)'>x</i>","<a href='/search'>next</a>","<b>x</i>","<b>open"]) {
                list.innerHTML=raw;
                check(!list.firstElementChild && list.textContent===raw);
                check(!list.innerHTML.includes("<"));
            }
            list.innerText="<b>&amp;</b>\r\nnext";
            check(list.innerText==="<b>&amp;</b>\nnext" && !list.querySelector("b"));
            check(list.querySelectorAll("br").length===1);
        """)

    def test_oversize_keeps_previous_children(self):
        self.check_script("""
            list.innerHTML="<b>old</b>";
            const old=list.firstChild;
            for (const raw of ["x".repeat(65537),"<br>".repeat(513),"<em>".repeat(17)]) {
                let rejected=false;
                try { list.innerHTML=raw; } catch(e) { rejected=e instanceof RangeError; }
                check(rejected && list.firstChild===old);
            }
        """)

    def test_scroll_last_connected_target_once(self):
        realm,snap=self.check_script("""
            out.scrollIntoView();
            list.scrollIntoView({behavior:"smooth",block:"start"});
            document.createElement("i").scrollIntoView();
        """)
        self.assertEqual(snap["scrollToNode"],1)
        self.assertNotIn("scrollToNode",realm.command({"op":"snapshot"}))
        realm.command("list.scrollIntoView(); list.remove();","s")
        self.assertNotIn("scrollToNode",realm.command({"op":"snapshot"}))
