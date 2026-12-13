"""Navigation query and form fields in the page's isolated JavaScript realm."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
HTML = """<form id="f"><input name="field" value="old"><input type="hidden" name="a" value="1">
<input type="checkbox" name="done" checked><input type="checkbox" name="skip">
<textarea name="note">Å</textarea><button type="submit" name="go" value="yes">Go</button>
<fieldset disabled><input name="skip" value="disabled"></fieldset>
<select name="s" multiple><option selected value="b">B</option><option selected> C </option></select>
</form><input form="f" name="a" value="2"><p></p>"""
SCRIPT = """
const form=document.getElementById("f");
form.querySelector("input").value=new URLSearchParams(location.search).get("q");
const data=new FormData(form,form.querySelector("button"));
const before=new URLSearchParams(data);
const ok=data.getAll("a").join("/") === "1/2" && !data.has("skip") && !new FormData(form).has("go");
data.set("a","3");
data.delete("s");
data.append("extra","x");
const after=new URLSearchParams(data);
document.querySelector("p").textContent=ok ? [before,after,location.hash,location.port].join("|") : "failed";
"""
EXPECTED = ("field=r%C3%B6da+hus&a=1&done=on&note=%C3%85&go=yes&s=b&s=C&a=2|"
            "field=r%C3%B6da+hus&a=3&done=on&note=%C3%85&go=yes&extra=x|#t|8080")


class FormTest(unittest.TestCase):
    def test_from_dom_and_location(self):
        address = "https://example.test:8080/path?q=r%C3%B6da+hus#t"
        reply=Reply(HTML+"<script>"+SCRIPT+"</script>",address,"text/html","TLS","group","cipher")
        with patch("browser.fetch",return_value=reply) as fetch:
            session=Session(address,"compatible",ENGINE)
            self.addCleanup(session.close)
            self.assertEqual(fetch.call_count,1)
        self.assertEqual(session.status,"active")
        self.assertEqual(session.realm.errors,0)
        self.assertTrue(any(tag=="p" and children==[EXPECTED] for _,tag,_,children in session.tree.dom))
