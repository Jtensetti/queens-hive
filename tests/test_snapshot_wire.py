"""The DOM authority snapshot must not execute page-owned serializers."""
from contextlib import closing
import json
import unittest

from test_page import Document, ENGINE
from script import Realm


SITE = "https://library.test/"


ATTACK = r"""
const kept=document.getElementById("kept");
kept.localName="script";
kept.tagName="SCRIPT";
let redefine=false;
try { Object.defineProperty(kept,"localName",{value:"script"}); }
catch (error) { redefine=error instanceof TypeError; }
document.title=[kept.localName,kept.tagName,redefine].join("|");

const poisonDefine=Object.defineProperty;
poisonDefine(Array.prototype,"0",{
    configurable:true,
    set(value){
        poisonDefine(this,"0",{value:"FORGED INDEX",writable:true,
            enumerable:true,configurable:true});
    }
});
const policy=document.createElement("meta");
policy.setAttribute("http-equiv","Content-Security-Policy");
policy.setAttribute("content","style-src 'none'");
document.head.appendChild(policy);
policy.remove();

Object.prototype.toJSON=function(){
    return {tree:[[999,"title",{},["FORGED OBJECT"],false,null]]};
};
Array.prototype.toJSON=function(){ return ["FORGED ARRAY"]; };
Array.prototype.map=function(){ return ["FORGED MAP"]; };
Array.prototype[Symbol.iterator]=function*(){ yield "FORGED ITERATOR"; };
Map.prototype[Symbol.iterator]=function*(){ yield [999,kept]; };
Set.prototype[Symbol.iterator]=function*(){ yield {toJSON(){ return "FORGED SET"; }}; };
WeakMap.prototype.get=function(){ throw new Error("FORGED WEAKMAP"); };
Map.prototype.get=function(){ throw new Error("FORGED MAP GET"); };
Map.prototype.has=function(){ throw new Error("FORGED MAP HAS"); };
Map.prototype.forEach=function(){ throw new Error("FORGED MAP LOOP"); };
Set.prototype.forEach=function(){ throw new Error("FORGED SET LOOP"); };
String.prototype.toLowerCase=function(){ throw new Error("FORGED LOWER"); };
String.prototype.trim=function(){ throw new Error("FORGED TRIM"); };
String.prototype.charCodeAt=function(){ throw new Error("FORGED UTF8"); };
Object.getOwnPropertyDescriptor=function(){ throw new Error("FORGED DESCRIPTOR"); };
Object.create=function(){ throw new Error("FORGED CREATE"); };
Object.defineProperty=function(){ throw new Error("FORGED DEFINE"); };
"""


class SnapshotWireTests(unittest.TestCase):
    def test_snapshot_ignores_poisoned_serializers_and_keeps_element_identity(self):
        tree=Document(SITE)
        tree.feed("<!doctype html><html><head><title>start</title></head>"
                  "<body><p id='kept'>truth</p></body></html>")
        tree.close()
        with closing(Realm(ENGINE,SITE,tree,[("s",ATTACK)],framed=True,defer_ready=True)) as page:
            snapshot=page.command({"op":"snapshot"})

        text=json.dumps(snapshot,ensure_ascii=False)
        self.assertIn("truth",text)
        self.assertNotIn("FORGED",text)
        rendered=Document.from_snapshot(SITE,snapshot)
        self.assertEqual("".join(rendered.titles),"p|P|true")
        self.assertEqual(snapshot["metaCSPActivations"],{
            "policies":["style-src 'none'"], "overflow":False,
        })


if __name__ == "__main__":
    unittest.main()
