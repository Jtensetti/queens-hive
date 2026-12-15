"""Element.insertAdjacentElement follows the browser DOM insertion algorithm."""
import os
from pathlib import Path
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from document import Document
from script import Realm

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
URL = "https://library.test/"


class InsertAdjacentElementTests(unittest.TestCase):
    def setUp(self):
        tree = Document(URL)
        tree.feed("""<main id="root"><section id="target"><b id="existing"></b></section>
                     <footer id="tail"></footer></main><p id="out">not run</p>""")
        tree.close()
        self.page = Realm(ENGINE, URL, tree, [], restricted=True)
        self.addCleanup(self.page.close)

    def js(self, source):
        result = self.page.command("""
            const check=ok=>{if (!ok) throw Error("check failed")};
            const root=document.getElementById("root");
            const target=document.getElementById("target");
        """ + source, "s")
        self.assertIs(result, True)

    def test_all_positions_are_case_insensitive_and_return_the_element(self):
        self.js("""
            const before=document.createElement("i"), first=document.createElement("u");
            const last=document.createElement("strong"), after=document.createElement("small");
            before.id="before"; first.id="first"; last.id="last"; after.id="after";
            check(Element.prototype.insertAdjacentElement.length===2);
            check(target.insertAdjacentElement("BEFOREBEGIN",before)===before);
            check(target.insertAdjacentElement("AfterBegin",first)===first);
            check(target.insertAdjacentElement("beforeend",last)===last);
            check(target.insertAdjacentElement("afterend",after)===after);
            check(root.children.map(n=>n.id).join()==="before,target,after,tail");
            check(target.children.map(n=>n.id).join()==="first,existing,last");
        """)

    def test_validation_detached_targets_and_document_hierarchy(self):
        self.js("""
            const candidate=document.createElement("i"), holder=document.createElement("aside");
            const detached=document.createElement("div"), inside=document.createElement("em");
            holder.append(candidate);
            check(detached.insertAdjacentElement("beforebegin",candidate)===null);
            check(candidate.parentNode===holder);
            check(detached.insertAdjacentElement("afterend",candidate)===null);
            check(candidate.parentNode===holder);
            check(detached.insertAdjacentElement("afterbegin",inside)===inside && inside.parentNode===detached);
            check(detached.insertAdjacentElement("beforeend",inside)===inside && detached.lastChild===inside);

            const expect=(name,run)=>{let actual="none"; try { run() } catch(e) { actual=e.name } check(actual===name)};
            expect("TypeError",()=>target.insertAdjacentElement("bogus",null));
            expect("SyntaxError",()=>target.insertAdjacentElement("bogus",candidate));
            expect("TypeError",()=>target.insertAdjacentElement("beforeend",document));
            expect("TypeError",()=>target.insertAdjacentElement("beforeend",document.createDocumentFragment()));
            expect("TypeError",()=>target.insertAdjacentElement(Symbol(),candidate));
            expect("TypeError",()=>Element.prototype.insertAdjacentElement.call({},"beforeend",candidate));
            expect("HierarchyRequestError",()=>document.documentElement.insertAdjacentElement("beforebegin",candidate));
            expect("HierarchyRequestError",()=>document.documentElement.insertAdjacentElement(
                "beforebegin",document.documentElement));
            check(candidate.parentNode===holder && document.documentElement.parentNode===document);
        """)

    def test_move_uses_normal_mutation_lifecycle_and_sitevision_pattern(self):
        self.js("""
            const existing=document.getElementById("existing"), records=[];
            let connected=0, disconnected=0;
            customElements.define("search-hit",class extends HTMLElement {
                connectedCallback(){connected++}
                disconnectedCallback(){disconnected++}
            });
            const hit=document.createElement("search-hit");
            root.insertBefore(hit,target);
            const observer=new MutationObserver(rows=>records.push(...rows));
            observer.observe(root,{childList:true});

            check(hit.insertAdjacentElement("beforebegin",hit)===hit);
            const move=observer.takeRecords();
            check(move.length===2 && move[0].removedNodes[0]===hit && move[1].addedNodes[0]===hit);
            check(disconnected===1 && connected===2);

            const list=document.createElement("ul"), row=document.createElement("li");
            row.textContent="Bibliotek"; list.append(row);
            check(target.insertAdjacentElement("beforeend",list)===list);
            check(target.lastChild===list && target.querySelector("li").textContent==="Bibliotek");
            check(document.getElementById("existing")===existing);
        """)


if __name__ == "__main__":
    unittest.main()
