"""Return in a scripted search field must not imply a form submit or a click."""
from contextlib import redirect_stdout
import io
import json
import sys
from types import SimpleNamespace
import unittest
from unittest.mock import patch

from test_page import ENGINE
import browser
from transport import Reply

URL = "https://library.test/"
POLICY = "script-src 'nonce-Y29kZQ==';connect-src 'self'"
SCRIPT = """
const field=document.querySelector("input");
for (const name of ["input","change","submit","click"]) {
    document.addEventListener(name,e=>document.title+=" "+e.type+":"+e.target.value);
}
"""


class SearchCommit(unittest.TestCase):
    def live(self, markup, events, *, script=SCRIPT, policy=POLICY, status=200, blocked=False, response=None):
        html = markup+"<title>Start</title>"+'<script nonce="Y29kZQ==">'+script+'</script>'
        reply = Reply(html,URL,"text/html","","","",True,(policy,),status)
        replies = [reply] + ([response] if response is not None else [])
        job = dict(address=URL,mode="compatible",live=True,blockJS=blocked)
        lines = b"".join(json.dumps(line).encode()+b"\n" for line in (job,*events))
        output = io.StringIO()
        with patch.object(sys,"argv",["test",str(ENGINE)]),patch.object(sys,"stdin",SimpleNamespace(buffer=io.BytesIO(lines))), \
                patch("browser.fetch",side_effect=replies) as fetch,redirect_stdout(output):
            browser.main()
        self.assertEqual(fetch.call_count,len(replies))
        pages = [json.loads(line) for line in output.getvalue().splitlines()]
        self.assertEqual(len(pages),1+len(events))
        return pages,fetch

    def commit(self,value="sök"):
        return dict(op="commitSearch",node=1,value=value)

    def test_return_commits_one_field_once_and_never_activates(self):
        markup = '<input type=search><input type=password><input type=search><button>Go</button>'
        first = self.commit("blå")
        events = [dict(first,edits={"2":"private","3":"other"}),first,self.commit("")]
        pages,_ = self.live(markup,events)
        self.assertEqual(pages[0]["controls"]["1"]["form"],-1)
        self.assertEqual([p["title"] for p in pages],
                         ["Start","Start input:blå change:blå","Start input:blå change:blå",
                          "Start input:blå change:blå input: change:"])
        for page in pages:
            self.assertEqual(page["scriptErrors"],0)
            self.assertNotIn("private",json.dumps(page))
            self.assertNotIn("other",json.dumps(page))
            self.assertEqual(page["address"],URL)
            self.assertFalse(page.get("navigated") or page.get("follow"))
        self.assertEqual([r["data"] for r in pages[1]["runs"] if r["kind"]=="input"],["blå","",""])

    def test_dynamic_results_and_same_origin_history(self):
        script = """
        const field=document.querySelector("input");
        field.addEventListener('change',async ()=>{
            const q=encodeURIComponent(field.value);
            const data=await (await fetch("/find?q="+q)).json();
            const link=document.createElement("a");
            link.href=data.path;
            link.textContent=data.title;
            document.querySelector("main").replaceChildren(link);
            history.replaceState({},"","?q="+q);
        });
        """
        hits = Reply('{"path":"/library","title":"Bibliotek"}',URL+"find?q=books","application/json","","","")
        (first,second),get = self.live('<input type=search><main></main>',[self.commit("books")],
                                      script=script,response=hits)
        self.assertEqual(get.call_args.args[0],URL+"find?q=books")
        self.assertEqual(second["address"],URL+"?q=books")
        self.assertEqual(second["scriptErrors"],0)
        self.assertTrue(any(r["data"]=="Bibliotek" and r["href"]==URL+"library" for r in second["runs"]))

    def test_disallowed_or_missing_controls_do_not_receive_edits(self):
        markup = """
        <input type=search disabled><input type=search readonly><input type=search hidden>
        <input type=search style="display:none"><input type=password><input type=text>
        <input type=search form=missing><form><input type=search><button>Submit</button></form>
        <fieldset disabled><input type=search></fieldset>
        <section inert><input type=search></section>
        """
        pages,_ = self.live(markup,[dict(self.commit(),node=n) for n in range(1,18)])
        self.assertTrue(all(p["title"]=="Start" for p in pages))

    def test_http_profile_policy_and_connection_guards(self):
        for options in ({"blocked":True},{"status":403},{"policy":"script-src 'none'"}):
            pages,_ = self.live('<input type=search>',[self.commit()],**options)
            self.assertTrue(all(p["title"]=="Start" for p in pages))
        script = """document.querySelector("input").addEventListener("input",()=>{
            fetch("/search").then(()=>document.title="sent",()=>document.title="blocked");
        })"""
        (_,page),_ = self.live('<input type=search>',[self.commit()],script=script,
                               policy="script-src 'nonce-Y29kZQ==';connect-src 'none'")
        self.assertEqual(page["title"],"blocked")

    def test_script_can_remove_field_while_handling_input(self):
        script = """document.querySelector("input").addEventListener("input",e=>{
            e.target.remove();document.title="removed"
        })"""
        pages,_ = self.live('<input type=search>',[self.commit(),self.commit("more")],script=script)
        self.assertEqual([p["title"] for p in pages],["Start","removed","removed"])
        self.assertEqual(pages[-1]["controls"],{})
