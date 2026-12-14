"""Live ordered token sets and honest relation capability checks."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from transport import Reply


CASES = {
    "relations": """
        const node=document.createElement("link"), list=node.relList;
        const ok=[list instanceof DOMTokenList, list===node.relList, !("relList" in p),
            list.supports("StyleSheet"), !list.supports("unknown-relation")];
        node.rel="  next  next   Prev ";
        ok.push(list.value===node.rel, String(list)===node.rel, list.length===2,
            list[0]==="next", list.item(1)==="Prev", list[2]===undefined, list.item(2)===null,
            !list.contains("prev"), list.contains("Prev"), !list.contains("two words"));
        node.setAttribute("rel","a b a c");
        ok.push([...list].join(",")==="a,b,c", list.replace("a","c"), node.rel==="c b");
        node.relList="a b c";
        ok.push(list.replace("c","a"), node.rel==="a b", !list.replace("c","d"));
        node.removeAttribute("rel");
        ok.push(!list.length, !list.toggle("hint",false), !node.hasAttribute("rel"));
        for (const tag of ["a","area","form"]) {
            const el=document.createElement(tag);
            el.relList.add("one","two");
            ok.push(el.rel==="one two", !el.relList.supports("stylesheet"));
        }
    """,
    "classes": """
        const list=p.classList;
        const ok=[list===p.classList, list instanceof DOMTokenList];
        list.value="  base   base test ";
        ok.push(list.toggle("test",true),list.value==="  base   base test ");
        list.add("test","next");
        list.remove("base");
        ok.push(p.className==="test next",p.matches(".next"),list.toggle("extra"),
            !list.toggle("next"),[...list.keys()].join()==="0,1",
            [...list.values()].join()==="test,extra",[...list.entries()][1][1]==="extra");
        const seen=[];
        list.forEach((v,i,self)=>seen.push(self===list && self[i]===v));
        ok.push(seen.join()==="true,true");
        p.classList="fresh";
        ok.push(list[0]==="fresh", !(1 in list), Object.keys(list).join()==="0");
    """,
    "validation": """
        const list=p.classList, ok=[];
        p.className="keep";
        for (const [run,name] of [
            [()=>list.add("new","bad name"),"InvalidCharacterError"],
            [()=>list.remove("keep",""),"SyntaxError"],
            [()=>list.toggle(" "), "InvalidCharacterError"],
            [()=>list.replace("missing",""),"SyntaxError"],
            [()=>list.supports("keep"),"TypeError"],
            [()=>list.contains(),"TypeError"],
            [()=>list.add(Symbol()),"TypeError"],
            [()=>new DOMTokenList(),"TypeError"]
        ]) {
            try {run();ok.push(false)} catch(e) {ok.push(e.name===name)}
        }
        ok.push(p.className==="keep");
    """,
}


def fixture(code):
    return ("<p></p><script>const p=document.querySelector('p');" + code +
            "p.textContent=ok.every(Boolean)?'pass':JSON.stringify(ok);</script>")


class TokenListTests(unittest.TestCase):
    def check_fixture(self, code):
        response = Reply(fixture(code), "https://example.test/", "text/html", "", "", "")
        with patch("browser.fetch", return_value=response) as send, \
                closing(Session(response.address, "strict", ENGINE)) as session:
            page = session.render()
            self.assertEqual(page["scriptErrors"], 0)
            self.assertEqual([r["data"] for r in page["runs"] if r["kind"]=="text"], ["pass"])
            send.assert_called_once()

    def test_live_attributes(self):
        for name, code in CASES.items():
            with self.subTest(name=name):
                self.check_fixture(code)

    def test_inert_form_and_out_of_bounds_indexes(self):
        self.check_fixture("""
            const doc=document.implementation.createHTMLDocument();
            doc.body.innerHTML="<form></form>";
            const form=doc.body.firstElementChild, list=form.relList;
            list.add("next");
            const ok=[form instanceof HTMLFormElement, list[0]==="next", form.rel==="next"];
            Array.prototype[45]="inherited";
            try {
                ok.push(list.item(45)===null, list[45]===undefined, !(45 in list),
                        Object.getOwnPropertyDescriptor(list,"45")===undefined);
            } finally { delete Array.prototype[45]; }
        """)

    def test_unsupported_resource_hints_do_not_start_network_work(self):
        self.check_fixture("""
            const list=document.createElement("link").relList;
            if(list.supports("prefetch")) fetch("/unexpected");
            const ok=[!list.supports("prefetch"), !list.supports("preload"),
                      !list.supports("modulepreload"), !list.supports("preconnect")];
        """)
