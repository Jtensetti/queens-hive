"""Case-sensitive null-namespace writes must use normal DOM change hooks."""
from contextlib import closing
import unittest
from test_page import Document, ENGINE
from script import Realm

SITE = "https://library.test/"
HTML = """<!doctype html><html><head><style>.wide{width:93px}</style></head>
<body><div class="tile" id="box"></div><svg><g class="a"></g>
<foreignObject><p>HTML</p></foreignObject></svg></body></html>"""
SCRIPT = """
const check = ok => { if (!ok) throw Error("check failed") };
const box = document.getElementById("box");
"""


class AttributeNS(unittest.TestCase):
    def execute(self, script):
        tree = Document(SITE)
        tree.feed(HTML)
        tree.close()
        with closing(Realm(ENGINE, SITE, tree, [("s", SCRIPT+script)], restricted=True)) as realm:
            self.assertEqual(realm.errors, 0)
            self.assertEqual(realm.command({"op":"requests"}), [])

    def test_class_change_and_removal_reach_indexes_layout_and_observers(self):
        self.execute("""
            const svg = document.querySelector("svg g.a");
            svg.setAttributeNS(null,"class","b");
            check(!document.querySelector("g.a") && document.querySelector("g.b")===svg);
            const observer=new MutationObserver(()=>{});
            observer.observe(box,{attributes:true,attributeOldValue:true});
            const list=document.getElementsByClassName("wide");
            box.setAttributeNS(null,"class","wide");
            box.setAttributeNS("","id","new-box");
            check(list.length===1 && box.offsetWidth===93 && box.matches(".wide"));
            check(document.getElementById("box")===null && document.getElementById("new-box")===box);
            box.removeAttributeNS(undefined,"class");
            check(list.length===0 && !box.hasAttribute("class") && box.offsetWidth!==93);
            const records=observer.takeRecords();
            check(records.length===3 && records.every(r=>r.attributeNamespace===null));
            check(records.map(r=>r.oldValue).join()==="tile,box,wide");
        """)

    def test_parsed_svg_keeps_namespace_and_owner_across_clone_and_move(self):
        self.execute("""
            const root=document.querySelector("svg"), group=root.firstElementChild;
            check(root instanceof SVGElement && group instanceof SVGElement && group instanceof Element);
            check(!(box instanceof SVGElement) && !root.ownerSVGElement && group.ownerSVGElement===root);
            check(group.tagName==="g" && group.namespaceURI==="http://www.w3.org/2000/svg");
            const paragraph=root.querySelector("p");
            check(!(paragraph instanceof SVGElement) && paragraph.namespaceURI===box.namespaceURI);
            const clone=root.cloneNode(true), child=clone.firstElementChild;
            check(child instanceof SVGElement && child.ownerSVGElement===clone);
            child.remove();
            check(child.ownerSVGElement===null && child.namespaceURI===group.namespaceURI);
            root.appendChild(child);
            check(child.ownerSVGElement===root && child.matches(".a"));
        """)

    def test_dynamic_svg_shapes_keep_owners_without_becoming_html_controls(self):
        self.execute("""
            const ns="http://www.w3.org/2000/svg";
            const other=document.implementation.createHTMLDocument();
            const group=other.createElementNS(ns,"g"), icon=document.querySelector("svg");
            check(group.ownerDocument===other && group.namespaceURI===ns);
            for (const tag of ["path","rect","circle","polygon","ellipse","polyline","line"])
                group.appendChild(other.createElementNS(ns,tag));
            icon.appendChild(group);
            const path=icon.querySelector("g > path");
            check(path instanceof SVGElement && path.ownerDocument===document && path.ownerSVGElement===icon);
            check(group.querySelectorAll("g circle").length===1 && path.cloneNode().namespaceURI===ns);
            for (const tag of ["script","iframe","input","a","foreignObject","image"]) {
                let denied=false;
                try { document.createElementNS(ns,tag); } catch (e) { denied=e.name==="NotSupportedError"; }
                check(denied);
            }
        """)

    def test_exact_case_empty_namespace_clone_and_dataset(self):
        self.execute("""
            box.setAttributeNS("","CLASS","other");
            check(box.getAttribute("CLASS")==="tile" && box.getAttributeNS(null,"CLASS")==="other");
            check(box.hasAttributeNS(undefined,"CLASS") && !box.matches(".other"));
            box.setAttributeNS(null,"data-foo-bar","a");
            box.setAttributeNS(null,"data-fooBar","b");
            check(Object.keys(box.dataset).join()==="fooBar" && box.dataset.fooBar==="a");
            const copy=box.cloneNode(true);
            check(copy.getAttributeNS(null,"CLASS")==="other" && copy.matches(".tile"));
            box.removeAttributeNS(null,"CLASS");
            check(!box.hasAttributeNS(null,"CLASS") && box.hasAttributeNS(null,"class"));
            check(!box.hasAttributeNS("urn:test","class") && box.getAttributeNS("urn:test","class")===null);
            box.removeAttributeNS("urn:test","class");
            check(box.className==="tile");
        """)

    def test_invalid_names_and_method_overrides(self):
        self.execute("""
            for (const [k,name] of [["","InvalidCharacterError"],["a b","InvalidCharacterError"],
                     ["b=","InvalidCharacterError"],[":a","InvalidCharacterError"],["a:","InvalidCharacterError"],
                     ["a:b","NamespaceError"],["xmlns","NamespaceError"]]) {
                let error;
                try {box.setAttributeNS(null,k,"x")} catch(e) {error=e}
                check(error instanceof DOMException && error.name===name);
            }
            for(const call of [()=>box.setAttributeNS(null,"k"),()=>box.removeAttributeNS(null),
                    ()=>box.hasAttributeNS(null),()=>box.getAttributeNS(null,Symbol())]){
                let error;
                try { call() } catch(e) { error=e }
                check(error instanceof TypeError);
            }
            box.setAttribute=box.removeAttribute=()=>{throw Error("override")};
            box.setAttributeNS(null,"class","a");
            check(box.matches(".a"));
            box.removeAttributeNS(null,"class");
            check(!box.matches(".a"));
        """)

    def test_removing_absent_attributes_preserves_property_handlers(self):
        self.execute("""
            const handler=()=>{};
            const observer=new MutationObserver(()=>{});
            observer.observe(box,{attributes:true});
            for (const key of ["onclick","onload"]) {
                box[key]=handler;
                box.removeAttributeNS(null,key);
                check(box[key]===handler);
                box.removeAttribute(key);
                check(box[key]===handler);
            }
            check(observer.takeRecords().length===0);
        """)

    def test_unsupported_namespaces_do_not_change_live_attributes_or_run_code(self):
        self.execute("""
            for (const k of ["id","class","href","onclick"]) {
                let error;
                try { box.setAttributeNS("urn:test",k,"bad") } catch(e) { error=e }
                check(error?.name==="NotSupportedError");
            }
            check(box.id==="box" && box.className==="tile" && !box.hasAttribute("href"));
            box.setAttributeNS(null,"onclick","document.title='bad'");
            box.dispatchEvent(new Event("click"));
            check(!box.onclick && document.title!=="bad");
        """)
