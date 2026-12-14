"""HTML attribute toggling, including rendering a fetched result list."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_page import ENGINE
from browser import Session
from transport import Reply


SITE = "https://library.test/"
TOGGLE = """<p data-mode="original"></p><script>
    const p=document.querySelector("p");
    p.textContent=JSON.stringify([
        p.toggleAttribute.length,
        p.toggleAttribute("DATA-MODE", "false"), p.dataset.mode,
        p.toggleAttribute("data-mode", null), p.getAttribute("data-mode"),
        p.toggleAttribute("data-mode", undefined), p.dataset.mode,
        p.toggleAttribute("data-mode"), p.toggleAttribute("data-mode"),
        p.toggleAttribute("data-mode", 0), p.hasAttribute("data-mode")
    ]);
</script>"""

NAMES = r"""<p></p><script>
    const p=document.querySelector("p"), results=[];
    for (const name of ["", " ", "\0", "\t", "\r", "\n", "\f", "/", ">", "="]) {
        try { p.toggleAttribute(name, false); results.push(false); }
        catch (e) { results.push(e instanceof DOMException && e.name==="InvalidCharacterError" && e.code===5); }
    }
    for (const run of [()=>p.toggleAttribute(), ()=>p.toggleAttribute(Symbol()),
                       ()=>p.toggleAttribute.call(document,"a")]) {
        try { run(); results.push(false); } catch (e) { results.push(e instanceof TypeError); }
    }
    let calls=0;
    results.push(p.toggleAttribute({toString(){++calls; return "DATA-Å";}}), calls===1,
        p.hasAttribute("data-Å"), !p.hasAttribute("data-å"), p.toggleAttribute("__proto__"),
        p.getAttribute("__proto__")==="", p.toggleAttribute("1:a"));
    p.textContent=results.every(Boolean) ? "passed" : JSON.stringify(results);
</script>"""

REACTIONS = """<x-hit></x-hit><p></p><script>
    const changes=[], hit=document.querySelector("x-hit");
    customElements.define("x-hit",class extends HTMLElement {
        static observedAttributes=["hidden"];
        attributeChangedCallback(name,old,value){changes.push([name,old,value]);}
        setAttribute(){throw Error("unexpected setAttribute");}
        removeAttribute(){throw Error("unexpected removeAttribute");}
    });
    const observer=new MutationObserver(()=>{});
    observer.observe(hit,{attributes:true,attributeOldValue:true});
    for (const force of [false,true,true,false,false]) hit.toggleAttribute("HIDDEN",force);
    const records=observer.takeRecords().map(r=>[r.attributeName,r.oldValue]);
    document.querySelector("p").textContent=JSON.stringify([changes,records]);
</script>"""

RESULTS = """<p>No hits</p><main hidden></main><script>
    fetch("/find").then(r=>r.json()).then(rows=>{
        document.querySelector("p").toggleAttribute("hidden",rows.length>0);
        const list=document.querySelector("main");
        list.toggleAttribute("hidden",!rows.length);
        list.replaceChildren(...rows.map(row=>{
            const link=document.createElement("a");
            link.textContent=row.title;
            link.href=row.path;
            return link;
        }));
    });
</script>"""


class ToggleAttributeTests(unittest.TestCase):
    def render(self, html, data=None):
        replies = [Reply(html, SITE, "text/html", "", "", "")]
        if data is not None:
            replies.append(Reply(data, SITE+"find", "application/json", "", "", ""))
        with patch("browser.fetch", side_effect=replies) as send, closing(Session(SITE, "strict", ENGINE)) as session:
            page = session.render()
        self.assertEqual(send.call_count, len(replies))
        self.assertEqual(page["javascript"], "active")
        self.assertEqual(page["scriptErrors"], 0)
        return [(r["data"],r["href"]) for r in page["runs"] if r["kind"]=="text" and r["data"].strip()]

    def test_force_and_omission(self):
        self.assertEqual(self.render(TOGGLE), [('[1,true,"original",false,null,true,"",false,true,false,false]', "")])

    def test_name_conversion_validation_and_receiver(self):
        self.assertEqual(self.render(NAMES), [("passed", "")])

    def test_only_real_changes_trigger_observers_and_custom_elements(self):
        self.assertEqual(self.render(REACTIONS),
            [('[[["hidden",null,""],["hidden","",null]],[["hidden",null],["hidden",""]]]', "")])

    def test_fetch_reveals_a_clickable_result_or_the_empty_state(self):
        self.assertEqual(self.render(RESULTS, '[{"title":"Alpha","path":"/one"}]'), [("Alpha", SITE+"one")])
        self.assertEqual(self.render(RESULTS, '[]'), [("No hits", "")])
