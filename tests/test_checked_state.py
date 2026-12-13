"""Search filters in the isolated page and the host's confirmed form submission."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from browser import Session
from document import Document
from forms import form_index, request
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
URL = "https://library.test/"
HTML = """
<form id="filters" action="/search">
  <input id="open" name="open" type="checkbox" checked>
  <input id="all" name="area" type="radio" value="all" checked>
  <input id="kids" name="area" type="radio" value="kids">
  <button>Search</button>
</form>
<input id="books" type="radio" name="area" form="filters" value="books">
<form id="other"><input id="local" type="radio" name="area" checked></form>
<p id="out"></p>
"""


FIELDSETS = """
<form id="filters" action="/search">
  <fieldset disabled>
    <div>Filters</div>
    <legend>
      <span><input type="checkbox" name="active" checked></span>
      <fieldset disabled><input name="nested" value="skip"></fieldset>
    </legend>
    <legend><input name="second" value="skip"></legend>
    <input id="hidden" name="hidden" type="checkbox" checked>
    <button id="inactive">Inactive</button>
  </fieldset>
  <input name="q" value="abc">
  <datalist><input name="hint" value="skip"></datalist>
  <button id="submit">Search</button>
</form>
<fieldset disabled><input form="filters" name="outside" value="skip"></fieldset>
<p id="out"></p>
"""


class CheckedState(unittest.TestCase):
    def run_script(self, source, html=HTML):
        script = """
            const byId=id=>document.getElementById(id);
            const [filters,box,all,kids,books,local]=
                ["filters","open","all","kids","books","local"].map(byId);
            const entries=()=>String(new URLSearchParams(new FormData(filters)));
            const check=ok=>{ if (!ok) throw Error("check failed"); };
        """ + source + """
            byId("out").textContent=entries();
        """
        return self.run_page(html+"<script>"+script+"</script>")

    def run_page(self, markup):
        reply = Reply(markup, URL, "text/html", "TLS", "group", "cipher")
        with patch("browser.fetch", return_value=reply) as fetch:
            session = Session(URL, "compatible", ENGINE)
            self.addCleanup(session.close)
            self.assertEqual(fetch.call_count, 1)
        self.assertEqual(session.status, "active")
        self.assertEqual(session.realm.errors, 0)
        self.assertEqual(session.listener_errors, 0)
        return session

    def test_form_controls_are_live_and_in_tree_order(self):
        self.run_script("""
            const fields=filters.elements;
            check(fields===filters.elements && fields.length===5 && fields[0]===box);
            check(fields.item(4)===books && fields.namedItem("open")===box && fields.open===box);
            const group=fields.area;
            check(group.length===3 && group[2]===books && group.value==="all");
            group.value="kids";
            check(kids.checked && entries()==="open=on&area=kids");
            books.setAttribute("form","other");
            check(group.length===2 && fields.length===4 && fields.item(4)===null);
            const term=document.createElement("input");
            term.type="image"; term.name="q"; term.value="library";
            filters.append(term);
            check(fields.length===4 && !fields.namedItem("q"));
            term.type="search";
            check(fields.q===term && Array.from(fields).at(-1)===term && fields.length===5);
            term.remove();
            check(!fields.q && fields.length===4);
            filters.id="moved";
            check(document.getElementById("other").elements.length===2);
            filters.id="filters";
        """)

    def test_enabled_and_disabled_selectors_for_form_filters(self):
        self.run_script("""
            const fields=filters.elements;
            check(!filters.matches(":enabled") && !filters.matches(":disabled"));
            check(fields.active.matches(":enabled") && !fields.active.matches(":disabled"));
            check(fields.nested.matches(":disabled") && fields.second.matches(":disabled"));
            check(fields.hidden.matches(":disabled") && !fields.hidden.disabled);
            check(fields.outside.matches(":disabled") && fields.submit.matches(":enabled"));
            fields.hidden.closest("fieldset").removeAttribute("disabled");
            check(!fields.hidden.matches(":disabled") && fields.nested.matches(":disabled"));
        """,FIELDSETS)

    def test_wrapped_label_and_nested_link(self):
        self.run_script("""
            const label=document.createElement("label");
            const title=document.createElement("strong");
            const link=document.createElement("a");
            link.href="/help";
            link.addEventListener("click",event=>event.preventDefault());
            label.append(box,title,link);
            filters.appendChild(label);
            title.click();
            check(!box.checked);
            link.click();
            check(!box.checked);
            label.click();
            check(box.checked);
        """)

    def test_external_label_cancellation_and_radio_group(self):
        self.run_script("""
            const label=document.createElement("label");
            label.setAttribute("for","books");
            document.body.appendChild(label);
            label.addEventListener("click",event=>event.preventDefault(),{once:true});
            label.click();
            check(all.checked && !books.checked);
            label.click();
            check(!all.checked && books.checked && entries()==="open=on&area=books");
        """)

    def test_default_and_live_checkedness_and_clone(self):
        self.run_script("""
            check(box.checked===true && box.defaultChecked===true && box.value==="on");
            box.removeAttribute("checked");
            check(!box.checked && !box.defaultChecked);
            box.defaultChecked=true;
            check(box.checked && box.hasAttribute("checked"));
            box.checked=false;
            box.defaultChecked=false;
            box.defaultChecked=true;
            check(!box.checked && box.defaultChecked && entries()==="area=all");
            box.indeterminate=true;
            const copy=box.cloneNode(true).cloneNode(true);
            check(!copy.checked && copy.indeterminate && copy.defaultChecked);
            copy.removeAttribute("checked"); copy.setAttribute("checked","false");
            check(!copy.checked && copy.defaultChecked);
            copy.checked=true;
            check(!box.checked && copy.checked);
            box.checked=true;
            box.value="ja";
            check(box.getAttribute("value")==="ja" && entries()==="open=ja&area=all");
        """)

    def test_radio_groups_follow_form_tree_and_nonempty_name(self):
        self.run_script("""
            check(all.checked && local.checked && !kids.checked && !books.checked);
            kids.checked=true;
            check(!all.checked && all.defaultChecked && entries()==="open=on&area=kids");
            books.checked=true;
            check(!kids.checked && local.checked && entries()==="open=on&area=books");
            const detached=document.createElement("input");
            detached.type="radio"; detached.name="area"; detached.checked=true;
            check(books.checked);
            filters.append(detached);
            check(!books.checked && detached.checked && local.checked);
            detached.setAttribute("form","other");
            check(!local.checked && detached.checked && entries()==="open=on");
            detached.name="";
            local.name="";
            local.checked=true;
            check(local.checked && detached.checked);
        """)

    def test_checked_selector_distinguishes_live_from_default(self):
        self.run_script("""
            kids.checked=true;
            check(all.matches("[checked]") && !all.matches(":checked"));
            check(kids.matches("input:checked") && !kids.matches("[checked]"));
            check(filters.querySelectorAll(":checked").length===2);
            const text=document.createElement("input");
            text.checked=true;
            check(!text.matches(":checked"));
        """)

    def test_click_order_cancel_and_disabled(self):
        self.run_script("""
            const events=[];
            for (const type of ["click","input","change"])
                filters.addEventListener(type,e=>events.push(type+":"+e.target.checked));
            box.indeterminate=true;
            box.onclick=e=>{ check(!box.indeterminate); e.preventDefault(); };
            box.click();
            check(box.checked && box.indeterminate && events.join()==="click:false");
            box.onclick=null;
            box.click();
            check(!box.checked && !box.indeterminate);
            check(events.join()==="click:false,click:false,input:false,change:false");
            events.length=0;
            kids.onclick=e=>{ check(!all.checked); e.preventDefault(); };
            kids.click();
            check(all.checked && !kids.checked && events.join()==="click:true");
            kids.disabled=true;
            kids.click();
            check(events.length===1 && entries()==="area=all");
            kids.disabled=false;
            kids.onclick=null;
            kids.click();
            kids.click();
            check(events.join()==="click:true,click:true,input:true,change:true,click:true");
        """)

    def test_last_radio_wins_in_markup_and_deep_clone(self):
        self.run_script("""
            check(!all.checked && all.defaultChecked && kids.checked);
            all.checked=true;
            const copy=filters.cloneNode(true);
            check(copy.querySelector("#all").checked && !copy.querySelector("#kids").checked);
            copy.querySelector("#kids").checked=true;
            check(!copy.querySelector("#all").checked && all.checked && !kids.checked);
        """, HTML.replace('id="kids"', 'id="kids" checked'))

    def test_host_confirmation_matches_formdata(self):
        session = self.run_script("""
            box.checked=false;
            books.checked=true;
        """)
        self.assert_submission(session, "area=books")

    def test_disabled_fieldsets_and_datalist(self):
        session = self.run_script("""
            byId("hidden").click();
            check(byId("hidden").checked);
            check(entries()==="active=on&q=abc");
        """, FIELDSETS)
        self.assert_submission(session, "active=on&q=abc")

    def test_no_script_fieldsets_and_disabled_submitter(self):
        tree = Document(URL)
        tree.feed(FIELDSETS)
        tree.close()
        index = {attrs["id"]:i for i,(_,_,attrs,_) in enumerate(tree.dom) if "id" in attrs}
        self.assertEqual(request(tree,index["filters"],index["submit"],URL,{}), (URL+"search?active=on&q=abc",None))
        self.assertIsNone(form_index(tree,index["inactive"]))
        with self.assertRaises(ValueError):
            request(tree,index["filters"],index["inactive"],URL,{})

    def test_no_script_radio_defaults_preserve_order_and_ownership(self):
        for extra, expected in (("", "area=books&format=on"), ("disabled", "format=on")):
            with self.subTest(extra=extra):
                tree = Document(URL)
                tree.feed(f"""
                    <form id="filters" action="/search">
                      <input name="area" type="radio" checked value="all">
                      <button>Search</button>
                    </form>
                    <input form="filters" type="radio" name="area" checked value="books" {extra}>
                    <input form="filters" type="checkbox" name="format" checked>
                    <form><input type="radio" name="area" checked value="other"></form>
                    <template><input form="filters" type="radio" name="area" checked></template>
                """)
                tree.close()
                button = next(i for i,row in enumerate(tree.dom) if row[1]=="button")
                self.assertEqual(request(tree,1,button,URL,{}), (URL+"search?"+expected,None))

    def assert_submission(self, session, expected):
        actual = next(kids[0] for _, _, attrs, kids in session.tree.dom if attrs.get("id")=="out")
        self.assertEqual(actual, expected)
        page = session.render()
        target = next(r["target"] for r in page["runs"] if r["data"]=="Search")
        reply = Reply("<p>Books</p>", URL+"search?"+actual, "text/html", "TLS", "group", "cipher")
        with patch("browser.fetch", return_value=reply) as fetch:
            self.assertTrue(session.click(target)["navigated"])
            self.assertEqual(fetch.call_count, 1)
            self.assertEqual(fetch.call_args.args[0], reply.address)
