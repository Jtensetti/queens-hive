"""Form-encoded Fetch from an isolated document through the host boundary."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from browser import Session
from session_cookies import Cookies
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))


class FetchForms(unittest.TestCase):
    def open(self, script, *, csp=False, block_js=False):
        addr = "https://archive.test/"
        doc = Reply(f"<p></p><script>{script}</script>", addr, "text/html", "", "", "", csp)
        with patch("browser.fetch", return_value=doc) as send:
            session = Session(addr, "strict", ENGINE, block_js=block_js)
        self.addCleanup(session.close)
        self.assertEqual(send.call_count, 1)
        return session

    def test_request_snapshot_and_no_replay(self):
        html = """<p></p><script>
            (async () => {
                const terms = new URLSearchParams("term=a&term=b");
                const r = new Request("find", {method:"post", body:terms, credentials:"omit"});
                terms.set("term","later");
                const copy = new Request(r);
                const result = await fetch(copy);
                const replay = await fetch(copy).then(()=>false, e=>e instanceof TypeError);
                await fetch("./next",{method:"POST",headers:[["content-type","application/x-www-form-urlencoded"]],body:"q=two"});
                await fetch("./empty",{method:"POST",body:new URLSearchParams()});
                document.querySelector("p").textContent = [r.bodyUsed,copy.bodyUsed,replay,await result.text()].join("/");
            })();
        </script>"""
        base = "https://catalog.test/"
        jar = Cookies()
        with patch("browser.fetch", side_effect=[Reply(html,base,"text/html","","","")] +
                   [Reply("ok",base+path,"text/plain","","","") for path in ("find","next","empty")]) as send:
            s = Session(base, "strict", ENGINE, jar=jar)
        self.addCleanup(s.close)
        self.assertEqual(s.status,"active")
        self.assertEqual([(c.args[0], c.kwargs["body"], c.kwargs["jar"]) for c in send.call_args_list[1:]],
                         [(base+"find",b"term=a&term=b",None), (base+"next",b"q=two",jar), (base+"empty",b"",jar)])
        self.assertIn("true/true/true/ok", [r["data"] for r in s.render()["runs"]])

    def test_rejected_before_network(self):
        s = self.open("""
            const opts={method:"POST",mode:"same-origin",body:new URLSearchParams({q:"abc"})};
            const requests=[
                fetch("http://archive.test/",opts), fetch("https://archive.test:444/",opts),
                fetch("https://archive.test:0/",opts), fetch("//other.test/",opts),
                fetch("https://user@archive.test/",opts), fetch("/",{...opts,method:"GET"}),
                fetch("/",{...opts,method:"PUT"}), fetch("/",{...opts,headers:{Cookie:"sid=1"}}),
                fetch("/",{...opts,headers:{"Content-Type":"application/json"}}),
                fetch("/",{...opts,headers:{"Content-Type":"application/x-www-form-urlencoded","X-Test":"1"}}),
                fetch("/",{...opts,body:"q=raw"}), fetch("/",{...opts,body:new FormData()}),
                fetch("/",{...opts,body:new URLSearchParams({q:"a".repeat(65535)})})
            ];
            Promise.all(requests.map(p=>p.then(()=>false,e=>e instanceof TypeError))).then(
                values=>document.querySelector("p").textContent=String(values.filter(Boolean).length));
        """)
        self.assertIn("13", [r["data"] for r in s.render()["runs"]])
        self.assertEqual(s.fetch_upload_bytes, 0)

    def test_disabled_script_cannot_send(self):
        script = 'fetch("/",{method:"POST",body:new URLSearchParams("q=x")})'
        for csp, profile in ((True,False), (False,True)):
            s = self.open(script, csp=csp, block_js=profile)
            self.assertIsNone(s.realm)
            self.assertEqual(s.fetch_count,0)

    def test_host_revalidates_wire_and_limits(self):
        s = self.open("")
        valid = dict(id=1,url=s.address,credentials="omit",mode="cors",method="POST",body="q=ok",
                     headers=[["content-type","application/x-www-form-urlencoded;charset=UTF-8"]])
        for change in (dict(method="GET"), dict(method="PATCH"), dict(credentials="invalid"),
                       dict(headers={}),dict(mode="no-cors"),dict(body="q=ä"),dict(body="q=%2"),
                       dict(body="q=x\n"), dict(body="x"*65537)):
            with self.subTest(change=list(change)), self.assertRaises(ValueError):
                s.fetch_request(valid | change)
        self.assertEqual(s.fetch_upload_bytes,0)
        for _ in range(4):
            self.assertEqual(s.fetch_request(valid | dict(body="x"*65536))[0],b"x"*65536)
        with self.assertRaises(ValueError):
            s.fetch_request(valid)
        self.assertEqual(s.fetch_request(valid | dict(method="GET",body=None,headers=[])),(None,{}))

    def test_icon_submit_label_and_enter_target(self):
        base="https://library.test/"
        html="""<form action="/find">
            <input type=search name=q>
            <button type=submit aria-label=" Sök " title="Wrong"><svg><title>Icon</title></svg></button>
            <button type=submit title="More"></button>
            <button type=submit aria-label="Duplicate"><span>Visible</span></button>
            <button hidden aria-label="Hidden"></button>
            <button disabled aria-label="Disabled"></button>
            <button style="display:none" title="CSS"></button>
        </form>"""
        with patch("browser.fetch",return_value=Reply(html,base,"text/html","","","",True,("script-src 'none'; form-action 'self'",))):
            s=Session(base,"strict",ENGINE)
            self.addCleanup(s.close)
            for _ in range(2):
                page=s.render()
                labels=[r["data"] for r in page["runs"] if r["kind"]=="text" and r["data"].strip()]
                self.assertEqual(labels,["Sök","More","Visible"])
            field,props=next(iter(page["controls"].items()))
            target=next(r["target"] for r in page["runs"] if r["data"]=="Sök")
            self.assertEqual(page["submitTargets"][str(props["form"])],target)
            self.assertFalse(any(row[1]=="button" and row[3]==["Sök"] for row in s.tree.dom))
        hit=base+"find?q=r%C3%B6da+hus"
        with patch("browser.fetch",return_value=Reply("<p>Hit</p>",hit,"text/html","","","")) as send:
            self.assertTrue(s.click(target,{field:"röda hus"})["navigated"])
            self.assertEqual(send.call_args.args[0],hit)
