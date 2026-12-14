"""HTML parsed for search results stays separate until nodes are moved."""
from contextlib import closing
import unittest
from unittest.mock import patch

import test_html_document
from browser import Session
from transport import Reply


HOME = """<!doctype html><html data-panel="find"><head><style>
    #results {display:none}
    :root[data-panel="list"] #results {display:block}
</style></head><body><button>Find</button><main id="results"></main>
<script>
document.querySelector("button").onclick=async()=>{
    const response=await fetch("/find?q=books");
    const page=new DOMParser().parseFromString(await response.text(),"text/html");
    const hit=page.querySelector(".hit");
    document.querySelector("#results").replaceChildren(hit);
    document.documentElement.setAttribute("data-panel","list");
};
</script></body></html>"""
RESULT = """<!doctype html><html lang="en"><head><title>Results</title></head>
<body><nav><a href="/old">Old</a></nav>
<article class="hit"><h2><a href="/book?id=1&amp;page=2">Library</a></h2></article></body></html>"""


class DOMParserTests(unittest.TestCase):
    run_js = test_html_document.HTMLDocumentTests.run_js

    def test_click_to_html_response_to_visible_link(self):
        site=test_html_document.URL
        for href,expected in [("/book?id=1&amp;page=2",site+"book?id=1&page=2"),
                              ("javascript:bad()",""),("hive:keys","")]:
            with self.subTest(href=href):
                result=RESULT.replace("/book?id=1&amp;page=2",href)
                replies=[Reply(HOME,site,"text/html","","",""),
                         Reply(result,site+"find?q=books","text/html","","","")]
                with patch("browser.fetch",side_effect=replies) as send, \
                        closing(Session(site,"strict",test_html_document.ENGINE)) as page:
                    self.assertFalse(any(r["href"] for r in page.render()["runs"]))
                    self.assertEqual(send.call_count,1)
                    button=next(i for i,t,a,_ in page.tree.dom if t=="button")
                    after=page.click(button)
                    self.assertEqual([c.args[0] for c in send.call_args_list],[site,site+"find?q=books"])
                    self.assertEqual(after["scriptErrors"],0)
                    self.assertEqual([r["href"] for r in after["runs"] if r["data"]=="Library"],[expected])
                    self.assertFalse(any(r["data"]=="Old" for r in after["runs"]))
                    self.assertFalse(any(r["href"] and r["href"]!=expected for r in after["runs"]))

    def test_html_skeleton_context_and_title(self):
        self.run_js("""
            const parser=new DOMParser();
            const empty=parser.parseFromString("", "text/html");
            check(empty instanceof Document && !empty.doctype && empty.documentElement===empty.firstChild);
            check(empty.head.nextElementSibling===empty.body && !empty.body.firstChild);
            const d=parser.parseFromString('<!doctype html><html><head><title> Find  &amp; go </title></head>'+
                '<body><main><h2>Books</h2><p class="hit">A &amp; B</p></main></body></html>', "text/html");
            check(d!==empty && d!==document && d.contentType==="text/html");
            check(d.URL===document.URL && d.documentURI===document.URL && d.baseURI===document.URL);
            check(d.defaultView===null && d.location===null && d.documentElement.ownerDocument===d);
            check(d.doctype.name==="html" && d.title==="Find & go" && d.head.firstElementChild.localName==="title");
            check(d.querySelector("main > h2").textContent==="Books");
            check(d.querySelector("p.hit").textContent==="A & B" && !document.querySelector(".hit"));
        """)

    def test_search_result_adoption_does_not_mix_id_indexes(self):
        self.run_js("""
            const d=new DOMParser().parseFromString('<section id="out"><div id="result">Book</div></section>',"text/html");
            const row=d.getElementById("out"), hit=row.querySelector("#result"), label=hit.firstChild;
            check(row!==out && hit.isConnected && label.ownerDocument===d);
            const copy=row.cloneNode(true);
            d.body.appendChild(copy);
            check(d.getElementById("result")===hit && copy.querySelector("#result")!==hit);
            check(!document.getElementById("result") && document.getElementById("out")===out);
            document.body.appendChild(hit);
            check(hit.ownerDocument===document && label.ownerDocument===document);
            check(document.getElementById("result")===hit && d.getElementById("result")===copy.firstChild);
            row.appendChild(hit);
            check(!document.getElementById("result") && d.getElementById("result")===hit && label.ownerDocument===d);
        """)

    def test_invalid_type_and_missing_arguments(self):
        self.run_js("""
            const parser=new DOMParser();
            for (const args of [[],["text"],["text","text/plain"],["text","TEXT/HTML"],["text","text/html; charset=utf-8"]]) {
                let rejected=false;
                try { parser.parseFromString(...args); } catch(e) { rejected=e instanceof TypeError; }
                check(rejected);
            }
            let failed=false;
            try { parser.parseFromString.call({}, "text", "text/html"); } catch(e) { failed=e instanceof TypeError; }
            check(failed);
        """)

    def test_unsupported_xml_never_falls_back_to_html(self):
        self.run_js("""
            const parser=new DOMParser();
            for (const type of ["text/xml","application/xml","application/xhtml+xml","image/svg+xml"]) {
                let rejected=false;
                try { parser.parseFromString("<div/>",type); } catch(e) { rejected=true; }
                check(rejected);
            }
        """)

    def test_no_script_handlers_or_resource_loads_on_parse_and_adoption(self):
        self.run_js("""
            const parser=new DOMParser();
            window.ran=false;
            for (const payload of ["<script>window.ran=true;fetch('/bad')</script>",
                    "<img src='/image'>","<iframe src='/frame'></iframe>",
                    "<p onclick='window.ran=true'>show</p>"]) {
                const d=parser.parseFromString("<div>before</div>"+payload,"text/html");
                check(!d.querySelector("script,img,iframe,[onclick]"));
                const sink=document.createElement("div");
                document.body.appendChild(sink);
                while (d.body.firstChild) sink.appendChild(d.body.firstChild);
                check(!window.ran && !sink.querySelector("script,img,iframe,[onclick]"));
                sink.remove();
            }
        """)

    def test_parse_limits_do_not_change_prior_documents(self):
        self.run_js("""
            const parser=new DOMParser();
            const saved=parser.parseFromString("<p>Old</p>","text/html");
            for (const markup of ["x".repeat(65537),"<br>".repeat(513),"<div>".repeat(17)+"</div>".repeat(17)]) {
                let rejected=false;
                try { parser.parseFromString(markup,"text/html"); } catch(e) { rejected=e instanceof RangeError; }
                check(rejected && saved.body.firstChild.textContent==="Old");
            }
            check(parser.parseFromString("<p>New</p>","text/html").body.firstChild.textContent==="New");
        """)
