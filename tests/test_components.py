"""Small browser-independent fixtures for autonomous elements and inert templates."""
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

LIFECYCLE = """<city-search id="s" term="first"><input></city-search><p></p><script>
    const calls=[], original=document.getElementById("s");
    original.addEventListener("ready",()=>calls.push("ready"));
    const pending=customElements.whenDefined("city-search");
    class Search extends HTMLElement {
        static observedAttributes=["term"];
        #id;
        constructor() {
            super();
            this.#id=this.id;
            this.ui=this.attachInternals();
            calls.push("init");
        }
        connectedCallback() {
            this.ui.states.add("active");
            calls.push("on-"+this.#id);
            this.dispatchEvent(new Event("ready"));
        }
        disconnectedCallback() { this.ui.states.delete("active"); calls.push("off"); }
        attributeChangedCallback(name,old,value) { calls.push(String(old)+">"+value); }
    }
    customElements.define("city-search",Search);
    original.setAttribute("term","second");
    original.removeAttribute("term");
    original.removeAttribute("term");
    original.remove();
    const detached=!original.ui.states.has("active");
    document.body.append(original);
    pending.then(C=>{
        const same=C===Search && customElements.get("city-search")===C && original instanceof C &&
            original===document.getElementById("s") && original.ui.states.has("active") && detached;
        document.querySelector("p").textContent=[same,...calls].join("|");
    });
</script>"""

TEMPLATE = """<template id="row"><article><a id="hit">Hidden</a><template><b>Nested</b></template></article></template>
<p></p><script>
    const row=document.getElementById("row"), target=row.content.querySelector("a");
    const inert=!document.getElementById("hit") && !target.isConnected && !row.firstChild;
    const empty=row.content.cloneNode(false), copy=row.content.cloneNode(true);
    const link=copy.getElementById("hit");
    link.textContent="Result"; link.href="/book";
    document.body.append(copy);
    const nested=document.querySelector("article template").content.querySelector("b");
    document.querySelector("p").textContent=String(inert && !empty.firstChild && !copy.firstChild &&
        !row.cloneNode(false).content.firstChild && target.textContent==="Hidden" && !target.isConnected &&
        link===document.getElementById("hit") && nested.textContent==="Nested" && !nested.isConnected);
</script>"""

CREATION = """<p></p><script>
    const log=[], part=document.createDocumentFragment(), early=document.createElement("test-card");
    part.append(early);
    class Card extends HTMLElement {
        constructor() {super(); log.push("new")}
        connectedCallback() {log.push("on")}
        disconnectedCallback() {log.push("off")}
    }
    customElements.define("test-card",Card);
    const lazy=!(early instanceof Card);
    customElements.upgrade(part); customElements.upgrade(part);
    const late=document.createElement("TEST-CARD"), direct=new Card();
    part.append(late,direct); document.body.append(part); direct.remove();
    let errors=0;
    for (const [name,ctor] of [["test-other",Card],["test-card",class extends HTMLElement{}],
                               ["invalid",class extends HTMLElement{}]]) {
        try {customElements.define(name,ctor)} catch(e) {errors++}
    }
    document.querySelector("p").textContent=[lazy,early instanceof Card,late instanceof Card,
        direct.localName,errors,...log].join("|");
</script>"""

SEARCH = """<book-results data-path="./find"><template><a></a></template></book-results><script>
    customElements.define("book-results",class extends HTMLElement {
        async connectedCallback() {
            const response=await fetch(this.dataset.path,{method:"POST",body:new URLSearchParams(location.search)});
            for (const row of await response.json()) {
                const fragment=this.querySelector("template").content.cloneNode(true);
                const link=fragment.querySelector("a");
                link.textContent=row.title;
                link.href=row.path;
                this.append(fragment);
            }
        }
    });
</script>"""


class Components(unittest.TestCase):
    def page(self, html, data=None):
        url="https://library.test/books/?q=hive"
        replies=[Reply(html,url,"text/html","","","")]
        if data:
            replies.append(Reply(data,"https://library.test/books/find","application/json","","",""))
        with patch("browser.fetch",side_effect=replies) as send:
            session=Session(url,"strict",ENGINE)
            self.addCleanup(session.close)
            page=session.render()
        self.assertEqual(page["javascript"],"active")
        self.assertEqual(page["scriptErrors"],0)
        if data:
            self.assertEqual(send.call_args.args[0],replies[1].address)
            self.assertEqual(send.call_args.kwargs["body"],b"q=hive")
        return [r for r in page["runs"] if r["kind"]=="text" and r["data"].strip()]

    def test_existing_element_identity_and_callbacks(self):
        self.assertEqual([r["data"] for r in self.page(LIFECYCLE)],
                         ["true|init|null>first|on-s|ready|first>second|second>null|off|on-s|ready"])

    def test_inert_templates_and_independent_clones(self):
        rows=self.page(TEMPLATE)
        self.assertEqual([r["data"] for r in rows],["true","Result"])
        self.assertEqual(rows[1]["href"],"https://library.test/book")

    def test_creation_and_detached_upgrade(self):
        self.assertEqual([r["data"] for r in self.page(CREATION)],
                         ["true|true|true|test-card|3|new|new|new|on|on|on|off"])

    def test_component_fetch_and_results(self):
        rows=self.page(SEARCH,'[{"title":"Alpha","path":"/one"},{"title":"Beta","path":"/two"}]')
        self.assertEqual([(r["data"],r["href"]) for r in rows],
                         [("Alpha","https://library.test/one"),("Beta","https://library.test/two")])

    def test_inert_page_metadata_and_controls_before_script(self):
        from document import Document
        from forms import request
        from media import candidates
        url="https://library.test/books/"
        tree=Document(url)
        tree.feed("""<form id="catalog" action="./find"><input name="q" value="books">
            <template><base href="/unexpected/"><title>Hidden</title>
            <style>body{display:none}</style><link rel="stylesheet" href="/inactive.css">
            <input name="extra" value="inactive"><input form="catalog" name="unrelated">
            <img src="/inactive.png"><video src="/inactive.mp4"></video></template><button>Search</button></form>""")
        tree.close()
        button=next(i for i,row in enumerate(tree.dom) if row[1]=="button")
        self.assertEqual(request(tree,1,button,url,{}),("https://library.test/books/find?q=books",None))
        self.assertEqual((tree.titles,tree.styles,tree.images),([],[],{}))
        self.assertEqual(candidates(tree,url,[]),{})
