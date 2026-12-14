"""Dynamically constructed HTML elements must reject malformed names in JS."""
import json
import unittest
from contextlib import closing

from test_page import Document, ENGINE
from script import Realm


NAMES = r"""
const names=["", ".tile", "#id", "7up", "-item", "a b", "a/b", "a>", "a\0", "a\n",
             "_!", ":?", "DIV", "X-Åä", "ÄÖ", "_x", ":x", "a=b", "a!", "a.b"];
const result=[];
function probe(make) {
    try {
        const n=make();
        result.push(n.localName+"/"+n.tagName);
    } catch (e) {
        result.push(e instanceof DOMException && e.name==="InvalidCharacterError" && e.code===5
                    ? "invalid" : e.name);
    }
}
for (const name of names) probe(()=>document.createElement(name));
for (let i=0;i<140;i++) document.createElement("x-row-"+i);
probe(()=>document.createElement(".invalid"));
probe(()=>document.createElement("X-Öz"));
probe(()=>document.createElement());
probe(()=>document.createElement(Symbol()));
let calls=0;
probe(()=>document.createElement({toString(){ calls++; return "BuTToN" }}));
result.push(calls);
document.title=JSON.stringify(result);
"""


class ElementName(unittest.TestCase):
    def test_validate_before_allocating_and_fold_only_ascii(self):
        site="https://library.test/"
        doc=Document(site)
        doc.feed("<html><head><title>Start</title></head><body></body></html>")
        doc.close()
        with closing(Realm(ENGINE,site,doc,[("s",NAMES)],restricted=True)) as realm:
            self.assertEqual(realm.errors,0)
            snapshot=realm.command({"op":"snapshot"})
            self.assertEqual(json.loads("".join(Document.from_snapshot(site,snapshot).titles)),
                             ["invalid"]*12+["div/DIV","x-Åä/X-Åä","ÄÖ/ÄÖ","_x/_X",":x/:X",
                                             "a=b/A=B","a!/A!","a.b/A.B","invalid","x-Öz/X-ÖZ","TypeError","TypeError",
                                             "button/BUTTON",1])
