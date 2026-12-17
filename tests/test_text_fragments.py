"""Conservative markup insertion for search summaries and result snippets."""
from contextlib import closing
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from document import Document
from script import Realm
from transport import Reply
from visuals import menu_label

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

    def test_search_rows_support_selection_replacement_and_live_indexes(self):
        realm,snap=self.check_script(r"""
            const rows=list.getElementsByClassName("hit");
            const html='<section class="hits"><ol><li id="result" class="hit">'+
                '<div><span class="title">Sök &amp; hitta</span></div></li>'+
                '<li class="hit" id="result">B</li></ol></section>';
            list.innerHTML=html;
            check(list.innerHTML===html && rows.length===2);
            check(list.querySelector(".hits > ol > .hit .title").textContent==="Sök & hitta");
            const first=rows[0], second=rows[1], original=list.querySelectorAll(".hit");
            check(document.getElementById("result")===first);
            first.remove();
            check(document.getElementById("result")===second && rows.length===1);
            list.innerHTML='<ul><li class="hit" id="last">Ny träff</li></ul>';
            check(!document.getElementById("result") && !second.isConnected);
            check(original[0]===first && rows.length===1 && rows[0]===document.getElementById("last"));
            check(list.innerText==="Ny träff");
        """)
        doc=Document.from_snapshot(URL,snap)
        self.assertTrue(any(tag=="li" and attrs.get("id")=="last" and kids==["Ny träff"]
                            for _,tag,attrs,kids in doc.dom))

    def test_quoted_values_are_decoded_once_and_serialized_as_data(self):
        self.check_script(r"""
            const template=document.createElement("template");
            template.innerHTML="<DIV ID='item&amp;1' ClAsS='a&quot; onclick=&quot;x &amp;lt; &lt;b&gt;&nbsp;'>ok</DIV>";
            check(!document.getElementById("item&1"));
            const child=template.content.firstElementChild;
            check(child.id==="item&1" && child.className==='a" onclick="x &lt; <b>\u00a0');
            const saved=template.innerHTML;
            check(saved.includes("a&quot; onclick=&quot;x &amp;lt; &lt;b&gt;&nbsp;"));
            list.innerHTML=saved;
            const copy=document.getElementById("item&1");
            check(copy!==child && copy.className===child.className && copy.textContent==="ok");
            check(!copy.hasAttribute("onclick") && !copy.querySelector("b"));
        """)

    def test_decorative_icon_roundtrips_and_label_stays_clickable(self):
        html = """<a id="jump" href="#items"></a><script>
            const link=document.getElementById("jump");
            link.innerHTML='<span ARIA-HIDDEN="true">↓</span> <span id="label">Results</span>';
            link.innerHTML=link.innerHTML;
            link.addEventListener("click", e=>{
                e.preventDefault();
                document.title=e.target.id;
            });
        </script>"""
        with patch("browser.fetch",return_value=Reply(html,URL,"text/html","","","")), \
                closing(Session(URL,"compatible",ENGINE)) as session:
            runs=[r for r in session.render()["runs"] if r["kind"]=="text" and r["data"].strip()]
            self.assertEqual([r["data"].strip() for r in runs],["↓","Results"])
            self.assertTrue(all(r["href"]==URL+"#items" for r in runs))
            self.assertEqual(menu_label(session.tree.dom[session.tree.ids["jump"]]),"Results")
            self.assertEqual(session.click(runs[1]["target"])["title"],"label")

    def test_adjacent_positions_preserve_existing_nodes_and_order(self):
        self.check_script("""
            list.innerHTML="<b>middle</b>";
            const original=list.firstChild;
            list.insertAdjacentHTML("AFTERBEGIN",'<span id="one">1</span>2');
            list.insertAdjacentHTML("beforeend","3<i>4</i>");
            original.insertAdjacentHTML("beforebegin","<b>A</b>B");
            original.insertAdjacentHTML("afterend","<b>C</b>D");
            check(list.textContent==="12ABmiddleCD34" && list.childNodes[4]===original);
            check(document.getElementById("one")===list.firstChild);
        """)

    def test_adjacent_markup_preserves_sink_limits_and_context(self):
        self.check_script("""
            const raw='<div id="early"></div><img src="/x">';
            list.insertAdjacentHTML("beforeend",raw);
            check(!document.getElementById("early") && list.textContent===raw);
            const el=document.createElement("textarea");
            el.insertAdjacentHTML("afterbegin","<b>&amp;</b>");
            check(!el.firstElementChild && el.textContent==="<b>&</b>");
            for (const [node,pos,value,name] of [
                [list,"bad","x","SyntaxError"], [el,"beforebegin","x","NoModificationAllowedError"],
                [document.documentElement,"afterend","x","NoModificationAllowedError"],
                [list,"afterbegin","x".repeat(65537),"RangeError"]]) {
                let error;
                try { node.insertAdjacentHTML(pos,value); } catch (e) { error=e.name; }
                check(error===name);
            }
            check(list.textContent===raw);
        """)

    def test_adjacent_control_selects_media_on_click(self):
        html = """<section id="list"></section><video controls><source></video>
        <script>
        document.addEventListener("DOMContentLoaded",()=>{
            document.getElementById("list").insertAdjacentHTML("beforeend",'<span id="choice">Select</span>');
            document.getElementById("choice").addEventListener("click",()=>{
                document.querySelector("source").src="film.mp4";
                document.querySelector("video").load();
            });
        });
        </script>"""
        with patch("browser.fetch",return_value=Reply(html,URL,"text/html","","","")), \
                patch("media.fetch") as film, closing(Session(URL,"compatible",ENGINE)) as session:
            page=session.render()
            self.assertEqual(page["scriptErrors"],0)
            target,=[r["target"] for r in page["runs"] if r["data"]=="Select"]
            self.assertGreaterEqual(target,0)
            self.assertEqual([r["videoURL"] for r in session.click(target)["runs"] if r.get("videoURL")],
                             [URL+"film.mp4"])
            film.assert_not_called()

    def test_unknown_attributes_or_markup_reject_the_entire_fragment(self):
        self.check_script(r"""
            for(const tail of ['<div onclick="go()"></div>', '<span href="/next"></span>',
                    '<section style="color:red"></section>', '<li class=hit></li>',
                    '<div class="x"id="y"></div>', '<div id="x" ID="y"></div>',
                    '<span aria-hidden="true" ARIA-HIDDEN="false"></span>',
                    '<span aria-hidden="true" onclick="go()"></span>',
                    '<ul></ul id="x">', '<section/>','<span id="broken></span>',
                    '<div is="custom-item"></div>','<img src="/icon">','<form></form>']) {
                const raw='<div id="early">OK</div>'+tail;
                list.innerHTML=raw;
                check(!list.firstElementChild && list.textContent===raw);
                check(!document.getElementById("early"));
            }
        """)

    def test_text_contexts_do_not_parse_structural_children(self):
        self.check_script("""
            for(const name of ["title","textarea","script","style"]){
                const element=document.createElement(name);
                element.innerHTML="<span>A &amp; B</span>";
                const raw=name==="style" || name==="script";
                check(!element.firstElementChild);
                check(element.textContent===(raw ? "<span>A &amp; B</span>" : "<span>A & B</span>"));
                check(element.innerHTML===(raw ? "<span>A &amp; B</span>" : "&lt;span&gt;A &amp; B&lt;/span&gt;"));
                element.innerHTML="";
                check(!element.firstChild);
            }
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
            for (const raw of ["x".repeat(65537),"<br>".repeat(513),"<em>".repeat(17),
                    '<span class="row"></span>'.repeat(513),"<section>".repeat(17)]) {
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
