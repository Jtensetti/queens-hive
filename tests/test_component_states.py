"""Scoped display utilities on custom element state transitions."""
import json
import os
from pathlib import Path
import subprocess
import sys
import unittest

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from document import Document

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
PAGE = "https://example.test/"


def node(ref, content, classes="", tag="div", **attrs):
    return [ref,tag,{"class":classes,**attrs},[content] if isinstance(content,str) else content,False,None]


def visible(model):
    proc = subprocess.run([ENGINE],input=json.dumps(model),text=True,capture_output=True,check=True,timeout=10)
    return [r["data"] for r in json.loads(proc.stdout) if r["kind"]=="text" and r["data"].strip()]


class ComponentStateTests(unittest.TestCase):
    def test_scoped_results_and_local_pagination(self):
        tree = [
            node(1,".hidden{display:none}",tag="style"),
            node(90,[
                node(6,"Results","hidden group-[:state(has-results)]:block group-[:state(pending)]:opacity-50"),
                node(7,"Loading","hidden group-[:state(pending):not(:state(has-results))]:block"),
                node(8,"Empty","hidden group-[:not(:state(pending)):where(:not(:state(has-results)),:state(error))]:block"),
                node(4,"Pages","hidden [&:state(has-options)]:block","x-pages"),
            ],"group","x-list"),
            node(12,[node(10,"Other","hidden group-[:state(has-results)]:block")],"group","x-list"),
        ]
        for states, expected in (
                ({"90":["pending"]}, ["Loading"]),
                ({"90":[]}, ["Empty"]),
                ({"90":["has-results"]}, ["Results"]),
                ({"90":["has-results","pending"],"4":["has-options"]}, ["Results","Pages"]),
                ({"90":["error"],"12":["has-results"]}, ["Empty","Other"]),
                ({"4":["has-options"]}, ["Pages"]),
                ({}, [])):
            with self.subTest(states=states):
                doc=Document.from_snapshot(PAGE,dict(tree=tree,states=states))
                model=doc.finish()
                self.assertEqual(visible(model),expected)
                self.assertEqual(model,doc.finish())
                self.assertEqual(doc.nodes[3]["classes"],tree[1][3][0][2]["class"].split())

    def test_hidden_and_cascade(self):
        rule="hidden group-[:state(active)]:block"
        tree=[
            node(1,".hidden{display:none}#private{display:none}",tag="style"),
            node(2,[
                node(3,"Normal",rule),
                node(4,"Attribute",rule,hidden=""),
                node(5,"Inline",rule,style="display:none"),
                node(6,"Selector",rule,id="private"),
                node(7,"Wrong scope","hidden [&:state(active)]:block"),
                node(8,"Bad","hidden group-[:not(:unsupported):state(active)]:block"),
                node(9,"Collision","-qh-state-block"),
                node(10,"Dismiss","group-[:state(active)]:hidden"),
            ],"group","x-panel"),
            node(14,"Outside",rule),
        ]
        model=Document.from_snapshot(PAGE,dict(tree=tree,states={"2":["active"]})).finish()
        self.assertEqual(visible(model),["Normal","Collision"])

    def test_missing_sheet_and_state_bounds(self):
        tree=[node(1,[node(2,"First","hidden group-[:state(first)]:block"),
                      node(3,"Second","hidden group-[:state(second)]:block")],"group","x-tabs")]
        doc=Document.from_snapshot(PAGE,dict(tree=tree,states={"1":["second"]}))
        self.assertEqual(visible(doc.finish()),["Second"])
        for invalid in ([], {"1":"first"}, {"1":["first"]*129}, {"1":[None]}):
            with self.assertRaises(ValueError):
                Document.from_snapshot(PAGE,dict(tree=tree,states=invalid))
