"""Off-screen HTML documents used for parsing fragments and feature detection."""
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


class HTMLDocumentTests(unittest.TestCase):
    def run_js(self,source):
        tree = Document(URL)
        tree.feed('<html><head><title>Library</title></head><body><p id="out">not run</p></body></html>')
        tree.close()
        js = """
            const check=ok=>{if (!ok) throw Error("check failed")};
            const out=document.querySelector("#out");
            const create=(...args)=>document.implementation.createHTMLDocument(...args);
        """ + source + """
            check(document.title==="Library" && document.getElementById("out")===out);
            out.textContent="passed";
        """
        realm = Realm(ENGINE,URL,tree,[("s",js)],restricted=True)
        self.addCleanup(realm.close)
        self.assertEqual(realm.errors,0)
        self.assertEqual(realm.command({"op":"requests"}),[])
        snap = realm.command({"op":"snapshot"})
        self.assertEqual(snap["listenerErrors"],0)
        doc = Document.from_snapshot(URL,snap)
        self.assertTrue(any(attrs.get("id")=="out" and kids==["passed"] for _,_,attrs,kids in doc.dom))

    def test_structure_and_distinct_title_arguments(self):
        self.run_js("""
            const d=create("  Library  &  <books> ");
            check(document.implementation===document.implementation && d.implementation!==document.implementation);
            check(d instanceof Document && d.defaultView===null && d.location===null && document.defaultView===window);
            check(d.contentType==="text/html" && d.URL==="about:blank" && d.readyState==="complete");
            check(d.childNodes.length===2 && d.firstChild===d.doctype && d.doctype.nodeType===10);
            check(d.doctype.name==="html" && d.doctype.ownerDocument===d);
            check(d.documentElement===d.lastChild && d.body.isConnected && d.body.ownerDocument===d);
            check(d.head.nextElementSibling===d.body && d.head.firstChild.localName==="title");
            check(d.title==="Library & <books>" && d.head.firstChild.textContent==="  Library  &  <books> ");
            check(!create().head.firstChild && !create(undefined).head.firstChild && create(null).title==="null");
            check(create("").head.firstChild.childNodes.length===1);
        """)

    def test_inert_sibling_forms_and_no_active_content(self):
        self.run_js("""
            const d=create("");
            d.body.innerHTML="<form></form><form></form>";
            check(d.body.childNodes.length===2 && d.body.children.every(n=>n.ownerDocument===d));
            check(d.querySelectorAll("form").length===2 && !document.querySelector("form"));
            const bad="<form></form><img src='/beacon'><script>fetch('/bad')</script>";
            d.body.innerHTML=bad;
            check(!d.body.firstElementChild && d.body.textContent===bad);
            const fn=window.onload;
            d.body.onload=()=>{throw Error("must not run")};
            check(window.onload===fn);
            d.body.focus();
            check(document.activeElement!==d.body);
        """)

    def test_lookup_and_transfer_do_not_mix_document_trees(self):
        self.run_js("""
            let connected=0;
            customElements.define("search-results",class extends HTMLElement {
                connectedCallback(){connected++}
            });
            const d=create(), list=d.createElement("search-results");
            list.id="out";
            d.body.append(list);
            check(connected===0 && d.getElementById("out")===list && d.querySelector("#out")===list);
            check(document.querySelector("#out")===out);
            list.id="results";
            const text=d.createTextNode("two matches");
            list.append(text);
            document.body.append(list);
            check(connected===1 && document.getElementById("results")===list && !d.getElementById("results"));
            check(text.ownerDocument===document);
            d.body.append(list);
            check(!document.getElementById("results") && text.ownerDocument===d);
        """)
