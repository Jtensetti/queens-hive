"""Reproduce the recorded viewport and box measurements in isolated realms."""
from contextlib import closing
import json
import unittest

from test_page import Document, ENGINE, ROOT
from script import Realm


SITE = "https://library.test/"
FROZEN = json.loads((ROOT / "docs/results/geometry-3b804ee.json").read_text(encoding="utf-8"))
HTML = FROZEN["html"].replace("</style>", """
.item.short { height:26px }
.absent { display:none }
</style>""")
SETUP = """
    const box=document.getElementById("box");
    const a=document.getElementById("a"), b=document.getElementById("b");
    const bounds=el=>{
        const r=el.getBoundingClientRect();
        return [r.left,r.top,r.right,r.bottom];
    };
"""
# These cases each read a box before changing the same live document.
CHANGES = {
    "class": ("""
        const before=bounds(b);
        a.classList.add("short");
        const shorter=bounds(b);
        a.classList.remove("short");
        return [before,shorter,bounds(b)];
    """, [[18,56,418,100], [18,38,418,82], [18,56,418,100]]),
    "hidden parent": ("""
        const before=bounds(a);
        box.classList.add("absent");
        const hidden=[bounds(a),a.clientWidth,a.offsetHeight];
        box.classList.remove("absent");
        return [before,hidden,bounds(a)];
    """, [[18,12,418,56], [[0,0,0,0],0,0], [18,12,418,56]]),
    "old rectangle": ("""
        const old=a.getBoundingClientRect();
        a.style.width="120px";
        const current=bounds(a);
        return [[old.x,old.y,old.width,old.height],current,bounds(b)];
    """, [[18,12,400,44], [18,12,138,56], [18,56,418,100]]),
    "detach and reinsert": ("""
        const before=bounds(b);
        a.remove();
        const removed=[bounds(a),bounds(b)];
        box.appendChild(a);
        return [before,removed,bounds(a),bounds(b)];
    """, [[18,56,418,100], [[0,0,0,0],[18,12,418,56]], [18,56,418,100], [18,12,418,56]]),
    "scroll and restore": ("""
        const before=bounds(a);
        window.scrollTo(0,30);
        const scrolled=[bounds(a),bounds(b),a.offsetHeight];
        window.scrollTo(0,0);
        return [before,scrolled,bounds(a)];
    """, [[18,12,418,56], [[18,-18,418,26],[18,26,418,70],44], [18,12,418,56]]),
}
RESIZE = """
    const before=bounds(a);
    window.addEventListener("resize",()=>{
        document.title=JSON.stringify([before,bounds(a),a.clientWidth]);
    });
"""
RESIZED = [[18,12,418,56], [18,12,258,56], 236]


def css_html(css):
    return f"""<!doctype html><html><head><title>Geometry</title>
        <style>html,body{{margin:0}}main{{width:400px}}div{{width:90px;height:40px}}</style>
        <style id="rules">{css}</style></head>
        <body><main id="box"><div id="a" class="m"></div><div id="b"></div></main></body></html>"""


# Additional controls with no dependence on the original real-site reproduction.
# Each tuple contains author CSS, a measurement and its expected JSON value.
CSS_CASES = {
    "content and border boxes": ("""
        div{width:120px;height:60px;padding:4px 8px;border:2px solid}
        #b{box-sizing:border-box}
    """, """
        const sizes=el=>[el.clientWidth,el.clientHeight,el.offsetWidth,el.offsetHeight];
        return [sizes(a),sizes(b),bounds(b)];
    """, [[136,68,140,72], [116,56,120,60], [0,72,120,132]]),
    "live computed declaration": ("""
        #a{width:25%;padding-left:6px;border:3px solid;margin-left:4px}
    """, """
        const style=getComputedStyle(a);
        const read=()=>[style.width,style.boxSizing,style.paddingLeft,
                        style.getPropertyValue("border-left-width"),style.marginLeft,a.offsetWidth];
        const first=read();
        box.style.width="480px";
        const wider=read();
        a.style.boxSizing="border-box";
        return [first,wider,read()];
    """, [["100px","content-box","6px","3px","4px",112],
          ["120px","content-box","6px","3px","4px",132],
          ["120px","border-box","6px","3px","4px",120]]),
    "client rect list": ("#a{margin-left:10px}", """
        const list=a.getClientRects();
        a.hidden=true;
        b.remove();
        return [list.length,list.item(0).left,list[0].right,list.item(1),
                a.getClientRects().length,b.getClientRects().length];
    """, [1,10,100,None,0,0]),
    "stylesheet text replacement": ("#a{height:25px}", """
        const style=getComputedStyle(a);
        const before=[style.height,bounds(b)];
        document.getElementById("rules").textContent="#a{height:31px}";
        return [before,[style.height,bounds(b)]];
    """, [["25px",[0,25,90,65]], ["31px",[0,31,90,71]]]),
    "commas inside a functional selector": ("""
        .wrap:is(.x,.m,.z){width:3px}
        #b{width:95px}
    """, "return [a.offsetWidth,b.offsetWidth];", [90,95]),
    "invalid widths preserve valid declarations": ("""
        #a{width:131px;width:-22px}
        #b{width:122px;width:banana}
    """, "return [a.offsetWidth,b.offsetWidth];", [131,122]),
    "adjacent block margins": ("#a{margin-bottom:10px}#b{margin-top:17px}", """
        const positive=bounds(b);
        a.style.marginBottom="-10px";
        b.style.marginTop="-17px";
        return [positive,bounds(b)];
    """, [[0,57,90,97],[0,23,90,63]]),
    "scroll after shorter layout": ("#a{height:1200px}#b{display:none}", """
        const read=()=>[document.documentElement.scrollTop,window.scrollY,bounds(a)[1]];
        window.scrollTo(0,350);
        const first=read();
        a.style.height="900px";
        const shorter=read();
        a.style.height="200px";
        return [first,shorter,read()];
    """, [[350,350,-350],[100,100,-100],[0,0,0]]),
    "inline client size": ("", """
        const span=document.createElement("span");
        span.textContent="abc";
        a.appendChild(span);
        return [span.clientWidth,span.clientHeight];
    """, [0,0]),
    "flex row with a gap": ("main{display:flex;gap:24px}#b{width:100px}", """
        return [bounds(a),bounds(b),bounds(box)];
    """, [[0,0,90,40],[114,0,214,40],[0,0,400,40]]),
    "calculated block width": ("div{width:calc((100% + 24px) / 2 - 24px)}", """
        return [bounds(a),bounds(b)];
    """, [[0,0,188,40],[0,40,188,80]]),
    "calculated flex widths": ("""
        main{display:flex;gap:24px}
        div{width:calc((100% + 24px) / 2 - 24px)}
    """, "return [bounds(a),bounds(b)];", [[0,0,188,40],[212,0,400,40]]),
}


def page(html, source, width):
    tree = Document(SITE)
    tree.feed(html)
    tree.close()
    return closing(Realm(ENGINE, SITE, tree, [("s", source)], width, restricted=True))


def measure(code):
    return "document.title=JSON.stringify((()=>{" + SETUP + code + "})());"


class Geometry(unittest.TestCase):
    def title(self, realm):
        self.assertEqual(realm.errors, 0)
        self.assertEqual(realm.command({"op":"requests"}), [])
        snapshot = realm.command({"op":"snapshot"})
        self.assertEqual(snapshot["listenerErrors"], 0)
        return "".join(Document.from_snapshot(SITE, snapshot).titles)

    def test_recorded_chromium_rectangles(self):
        rows = FROZEN["rows"]
        self.assertEqual(len(rows), 27)
        self.assertEqual({(r["width"], r["case"]) for r in rows},
                         {(w, k) for w in (390, 1024, 1440) for k in FROZEN["script"]})
        for row in rows:
            name, width = row["case"], row["width"]
            with self.subTest(case=name, width=width):
                with page(FROZEN["html"], FROZEN["script"][name], width) as realm:
                    self.assertEqual(self.title(realm), row["chromium"])

    def test_repeated_measurement_in_one_document(self):
        for name, (code, expected) in CHANGES.items():
            with self.subTest(case=name), page(HTML, measure(code), 800) as realm:
                self.assertEqual(json.loads(self.title(realm)), expected)

    def test_resize_listener_reads_new_layout(self):
        with page(HTML, SETUP + RESIZE, 800) as realm:
            realm.command({"op":"resize", "width":480})
            self.assertEqual(json.loads(self.title(realm)), RESIZED)

    def test_measurement_alone_does_not_change_snapshot(self):
        with page(HTML, SETUP, 800) as realm:
            self.assertIsNotNone(realm.snapshot_if_changed())
            self.assertIs(realm.command("bounds(a); bounds(b); a.clientWidth; b.offsetHeight;", "s"), True)
            self.assertIsNone(realm.snapshot_if_changed())

    def test_cached_rules_rebind_live_ancestors_and_preserve_sheet_order(self):
        html="""<!doctype html><title>Start</title>
            <style>.group div{width:53px} .wide div{width:88px}</style>
            <style>.group div{width:71px}</style>
            <main class="group"><div></div><div style="width:29px"></div></main>"""
        script="""
            const group=document.querySelector("main");
            const [a,b]=group.children;
            const sizes=[];
            function check() { sizes.push([a.offsetWidth,b.offsetWidth]); }
            check();
            group.className="wide";
            check();
            group.className="group";
            const first=document.querySelector("style");
            first.parentNode.appendChild(first);
            check();
            first.textContent=".group div{width:64px}";
            check();
            b.style.width="32px";
            check();
            document.title=JSON.stringify(sizes);
        """
        with page(html,script,800) as realm:
            self.assertEqual(json.loads(self.title(realm)),[[71,29],[88,29],[53,29],[64,29],[64,32]])

    def test_styles_below_inert_contexts_never_enter_document_geometry(self):
        html="""<!doctype html><title>Start</title>
            <style>.guard{width:41px}</style><main class="guard"></main>"""
        script="""
            const box=document.querySelector('main');
            for (const tag of ['template','iframe','noscript','svg','math','object']) {
                const root=document.createElement(tag);
                const style=document.createElement('style');
                style.textContent='.guard{width:333px}';
                root.appendChild(style);
                document.body.appendChild(root);
            }
            document.title=String(box.getBoundingClientRect().width);
        """
        with page(html,script,800) as realm:
            self.assertEqual(self.title(realm),"41")

    def test_cached_declarations_follow_moves_and_hidden_ancestors(self):
        html="""<!doctype html><title>Start</title><style>
            main, section{width:200px} div{width:50%} section > div{width:75%}
            #narrow div{width:17px} .hidden{display:none} .compact div{width:26px}
            </style><main><div></div></main><section></section>"""
        script="""
            const a=document.querySelector("main"), b=document.querySelector("section");
            const item=a.firstElementChild, style=getComputedStyle(item);
            const widths=[item.offsetWidth];
            a.style.width="120px"; widths.push(item.offsetWidth);
            b.appendChild(item); widths.push(item.offsetWidth);
            b.className="hidden"; widths.push(item.offsetWidth);
            b.id="narrow"; b.className=""; widths.push(item.offsetWidth);
            b.removeAttribute("id"); widths.push(item.offsetWidth);
            document.body.className="compact"; widths.push(item.offsetWidth);
            a.appendChild(item); widths.push(item.offsetWidth);
            document.body.removeAttribute("class"); widths.push(style.width);
            document.title=JSON.stringify(widths);
        """
        with page(html,script,800) as realm:
            self.assertEqual(json.loads(self.title(realm)),[100,60,150,0,17,150,26,26,"60px"])

    def test_unstyled_rows_reflow_after_sidebar_change(self):
        html="""<title>Start</title><style>.narrow {width:50%;margin-left:auto}</style>
            <body><nav><div>One</div><div>Two</div></nav></body>"""
        script="""
            const nav=document.querySelector("nav"), first=nav.firstElementChild;
            const read=()=>[nav.offsetWidth, nav.offsetHeight,
                first.getBoundingClientRect().left, nav.lastElementChild.offsetWidth];
            const before=read();
            first.className="narrow";
            nav.lastElementChild.hidden=true;
            const after=read();
            first.className="";
            nav.lastElementChild.hidden=false;
            document.title=JSON.stringify([before,after,read()]);
        """
        for width in (390,1280):
            full=width-16
            initial=[full,38,8,full]
            with self.subTest(width=width), page(html,script,width) as realm:
                self.assertEqual(json.loads(self.title(realm)),
                                 [initial,[full,19,8+full//2,0],initial])

    def test_css_controls(self):
        for name, (css, code, expected) in CSS_CASES.items():
            with self.subTest(case=name), page(css_html(css), measure(code), 800) as realm:
                self.assertEqual(json.loads(self.title(realm)), expected)
