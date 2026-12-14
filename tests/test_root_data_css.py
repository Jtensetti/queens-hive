"""Root data attributes gate entire views without exposing internal classes."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import Document, ENGINE, render
from browser import Session
from transport import Reply

SITE = "https://library.test/"
APP = """<!doctype html><html data-panel="find"><head><style>
    section {display:none}
    .unrelated, :root[data-panel="find"] #form,
    :root[data-panel='list'] #hits {display:block}
    </style></head><body>
    <button id="next">Next</button>
    <section id="form">Find books</section>
    <section id="hits"><a href="/item">Library</a></section>
    <script>
        const root=document.documentElement;
        document.getElementById("next").onclick=()=>{
            if (root.className) throw Error("Unexpected class");
            if (root.getAttribute("data-panel")==="find") root.setAttribute("data-panel","list");
            else root.removeAttribute("data-panel");
        };
    </script></body></html>"""


def text(runs):
    return [r["data"].strip() for r in runs if r["kind"]=="text" and r["data"].strip()]


class RootDataCSS(unittest.TestCase):
    def test_change_and_remove_state_in_same_document(self):
        reply=Reply(APP,SITE,"text/html","","","")
        with patch("browser.fetch",return_value=reply), closing(Session(SITE,"strict",ENGINE)) as page:
            button=next(i for i,t,a,_ in page.tree.dom if t=="button")
            first=page.render()
            self.assertIn("Find books",text(first["runs"]))
            self.assertNotIn("Library",text(first["runs"]))
            next_page=page.click(button)
            self.assertNotIn("Find books",text(next_page["runs"]))
            self.assertEqual([(r["data"],r["href"]) for r in next_page["runs"] if r["href"]],
                             [("Library",SITE+"item")])
            final=page.click(button)
            self.assertNotIn("Library",text(final["runs"]))
            self.assertNotIn("Find books",text(final["runs"]))
            self.assertEqual(page.listener_errors,0)

    def test_child_scope_exact_value_presence_and_unsupported_parts(self):
        html="""<!doctype html><html data-view="On" data-empty><head><style>
            p{display:none}
            :ROOT[DATA-VIEW = "On"] > body > #yes, :root[data-empty] #empty,
            :root[data-empty=''] #blank {display:block}
            :root[data-view=on] #wrong, :root[data-view] > #nested,
            :root[data-other] #missing, :root[data-view] :hover #hover,
            :root[data-view]#child, :root[data-view^='O'] #prefix {display:block}
        </style></head><body data-other>
        <p id=yes>Yes</p><p id=empty>Present</p><p id=blank>Blank</p>
        <p id=wrong>No</p><p id=nested>No</p><p id=missing>No</p>
        <p id=hover>No</p><p id=prefix>Prefix</p><p id=child>No</p></body></html>"""
        self.assertEqual(text(render(html)),["Yes","Present","Blank","Prefix"])

    def test_substring_word_and_dash_operators(self):
        html="""<!doctype html><html data-code="sv-SE" data-flags="a&#9;open   catalog" data-value="a,b">
        <head><style>
            p{display:none}
            :root[data-code$=SE] #end, :root[data-code*=v-S] #mid,
            :root[data-code|=sv] #dash, :root[data-code|=sv-SE] #whole,
            :root[data-flags~=open] #word, :root[data-value="a,b"] #comma {display:block}
            :root[data-code$=""] p, :root[data-code^=""] p, :root[data-code*=""] p,
            :root[data-flags~=""] p, :root[data-flags~=cat] p, :root[data-code|=s] p,
            :root[data-code^=SV] p, :root[data-code$=se] p {display:block}
        </style></head><body>
        <p id=end>End</p><p id=mid>Middle</p><p id=dash>Dash</p><p id=whole>Whole</p>
        <p id=word>Word</p><p id=comma>Comma</p><p>Hidden</p></body></html>"""
        self.assertEqual(text(render(html)),["End","Middle","Dash","Whole","Word","Comma"])

    def test_root_variable_cascade_changes_the_visible_panel(self):
        html="""<!doctype html><html data-panel="results"><head><style>
            :root[data-panel=results] {--visible:block}
            :root[data-panel=settings] {--visible:none}
            :root {--visible:none}
            p {display:var(--visible)}
        </style></head><body><p>Results</p></body></html>"""
        self.assertEqual(text(render(html)),["Results"])
        self.assertEqual(text(render(html.replace('data-panel="results"','data-panel="settings"'))),[])

    def test_quoted_values_are_not_selectors_or_comments(self):
        html="""<!doctype html><html data-name=".show" data-code="ab" data-text="x/**/y">
        <head><style>
            p{display:none}
            :root[data-name=":is(.show)"] p, :root[data-code="a/**/b"] p {display:block}
            :root[data-text="x/**/y"] /**/ :is(.show) {display:block}
        </style></head><body><p class=show>Literal</p><p>Hidden</p></body></html>"""
        self.assertEqual(text(render(html)),["Literal"])

    def test_an_id_outweighs_ten_classes_including_the_root_compound(self):
        html="""<!doctype html><html data-mode=wide><head><style>
            #one, #two, #three {display:block}
            .a.a.a.a.a.a.a.a.a.a, :root[data-mode] .b.b.b.b.b.b.b.b,
            :root[data-mode] > body > .c.c.c.c.c.c.c.c {display:none}
        </style></head><body>
        <p id=one class=a>Simple</p><p id=two class=b>Ancestor</p><p id=three class=c>Chain</p>
        </body></html>"""
        self.assertEqual(text(render(html)),["Simple","Ancestor","Chain"])

    def test_conditional_rank_is_two_classes_and_cascade_order_still_applies(self):
        html="""<html data-mode=wide><head><style>
            :root[data-mode=wide] .item {display:none}
            .a .item {display:block}
            .a.b .item.second {display:block}
            :root[data-mode] .item.second {display:none}
            #third {display:block}
        </style></head><body class="a b">
        <p class=item>Hidden</p><p class="item second">Hidden</p>
        <p class=item id=third>ID</p><p class=item style="display:block">Inline</p>
        </body></html>"""
        self.assertEqual(text(render(html)),["ID","Inline"])

    def test_marker_cannot_activate_author_rules_or_escape_the_layout_copy(self):
        html="""<html data-mode=wide><head><style>
            p{display:none}
            :root[data-mode] #target{display:block}
            .-qh-root-1 #secret{display:block}
        </style></head><body><span class="-qh-root-0"></span>
        <p id=target>OK</p><p id=secret>No</p></body></html>"""
        doc=Document(SITE)
        doc.feed(html)
        first=doc.finish()
        self.assertEqual(first,doc.finish())
        self.assertEqual(doc.nodes[1]["classes"],[])
        self.assertNotIn("class",doc.dom[1][2])
        self.assertEqual(text(render(html)),["OK"])
        custom={"site":SITE[:-1],"css":".-qh-root-1 #target#target{display:none}"}
        with patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                closing(Session(SITE,"strict",ENGINE,custom=custom)) as page:
            self.assertEqual(text(page.render()["runs"]),["OK"])
