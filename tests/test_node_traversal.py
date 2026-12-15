"""DOM traversal includes text nodes unless an element-only getter is requested."""
import os
from pathlib import Path
import sys
import unittest

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from document import Document
from script import Realm

ENGINE=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
URL="https://library.test/"
HTML='<main id="box">a<b>b</b>c<i>d</i>e</main><p id="out"></p>'


class NodeTraversal(unittest.TestCase):
    def check_script(self, script):
        tree=Document(URL)
        tree.feed(HTML)
        tree.close()
        source="""
            function check(ok) { if (!ok) throw new Error("failed check"); }
            const box=document.getElementById("box");
        """+script+"""
            document.getElementById("out").textContent="passed";
        """
        realm=Realm(ENGINE,URL,tree,[("s",source)])
        self.addCleanup(realm.close)
        self.assertEqual(realm.errors,0)
        self.assertEqual(realm.command({"op":"requests"}),[])
        snap=realm.command({"op":"snapshot"})
        self.assertEqual(snap["listenerErrors"],0)
        doc=Document.from_snapshot(URL,snap)
        self.assertTrue(any(attrs.get("id")=="out" and kids==["passed"] for _,_,attrs,kids in doc.dom))

    def test_text_siblings_and_element_siblings(self):
        self.check_script("""
            const [a,b,c,d,e]=box.childNodes;
            check(box.lastChild===e && box.lastElementChild===d && box.childElementCount===2);
            check(a.previousSibling===null && a.previousElementSibling===null);
            check(e.nextSibling===null && e.nextElementSibling===null);
            check(b.previousSibling===a && b.nextSibling===c && d.previousSibling===c);
            check(b.previousElementSibling===null && d.nextElementSibling===null);
            check(b.nextElementSibling===d && d.previousElementSibling===b);
            check(c.previousElementSibling===b && c.nextElementSibling===d);
            check(a.nextElementSibling===b && e.previousElementSibling===d);
            check(a.lastChild===null && !("childElementCount" in a));
            check(document.lastElementChild===document.documentElement && document.childElementCount===1);
            check(document.previousSibling===null && !("nextElementSibling" in document));
        """)

    def test_prepend_converts_strings_and_moves_before_the_first_remaining_child(self):
        self.check_script("""
            const [a,b,c,d,e]=box.childNodes;
            check(!("prepend" in a));
            box.prepend(d,"-",a,d);
            check(box.textContent==="-adbce" && box.childNodes[1]===a && d.nextSibling===b);
            const part=document.createDocumentFragment();
            part.prepend("å",null,3);
            box.prepend(part);
            check(!part.firstChild && box.textContent==="ånull3-adbce");
            const saved=box.textContent;
            try { box.prepend(b,Symbol()); } catch(e) { check(e instanceof TypeError); }
            check(box.textContent===saved);
            let hierarchy=0;
            for (const op of [()=>box.prepend(box),()=>b.prepend(box),()=>document.prepend("x")]) {
                try { op(); } catch(e) { if(e.name==="HierarchyRequestError") hierarchy++; }
            }
            check(hierarchy===3 && box.textContent===saved);
        """)

    def test_prepend_emits_one_compound_mutation(self):
        self.check_script("""
            const observer=new MutationObserver(()=>{});
            observer.observe(box,{childList:true});
            const next=box.firstChild, img=document.createElement("img");
            box.prepend("new",img);
            const rows=observer.takeRecords();
            check(rows.length===1 && rows[0].addedNodes.length===2);
            check(rows[0].previousSibling===null && rows[0].nextSibling===next);
            check(rows[0].addedNodes[1]===img && img.nextSibling===next);
        """)

    def test_moves_and_empty_fragments(self):
        self.check_script("""
            const f=document.createDocumentFragment(), b=box.firstElementChild, d=box.lastElementChild;
            check(f.lastChild===null && f.lastElementChild===null && f.childElementCount===0);
            f.append("1",d,"2","3",b,"4");
            check(f.childElementCount===2 && f.lastElementChild===b && f.lastChild.data==="4");
            check(box.childElementCount===0 && box.lastElementChild===null && box.lastChild.data==="e");
            check(d.nextElementSibling===b && b.previousElementSibling===d);
            box.insertBefore(f,box.firstChild);
            check(f.lastChild===null && f.childElementCount===0);
            check(box.childElementCount===2 && box.lastElementChild===b && b.previousElementSibling===d);
            box.insertBefore(b,d);
            check(box.lastElementChild===d && b.nextSibling===d && d.previousElementSibling===b);
            b.remove();
            check(b.previousSibling===null && b.nextSibling===null);
            check(b.previousElementSibling===null && b.nextElementSibling===null);
            check(d.previousElementSibling===null && d.previousSibling.data==="1");
            box.replaceChildren();
            check(box.lastChild===null && box.childElementCount===0 && box.lastElementChild===null);
        """)

    def test_repeated_deep_clone_keeps_child_order(self):
        self.check_script("""
            const div=document.createElement("div"), input=document.createElement("input");
            input.setAttribute("type","radio");
            input.setAttribute("checked","checked");
            div.append(" ",input);
            const copy=div.cloneNode(true).cloneNode(true), tail=copy.lastChild;
            check(tail!==input && tail===copy.lastElementChild && tail.parentNode===copy);
            check(tail.hasAttribute("checked") && tail.previousSibling===copy.firstChild);
            check(copy.firstChild!==div.firstChild && copy.firstChild.nextElementSibling===tail);
            check(div.cloneNode(false).lastChild===null);
            tail.remove();
            check(copy.childElementCount===0 && div.lastChild===input && input.parentNode===div);
        """)


if __name__=="__main__":
    unittest.main()
