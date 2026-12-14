"""Load an unmodified, hash-locked library in the codegen-restricted page process."""
from contextlib import closing
import hashlib
from pathlib import Path
import sys

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from document import Document
from script import Realm

JQUERY_SHA256="fc9a93dd241f6b045cbff0481cf4e1901becd0e12fb45166a8f17f95823f0b1a"
URL="https://library.test/"
HTML="""<!doctype html><html><head><title>Library</title></head><body>
<form id="filters"><input type="search" name="q"><input type="checkbox" name="open" checked>
<input type="radio" name="area" value="all" checked><input type="radio" name="area" value="books">
<input name="skip" disabled value="ignored"><button>Search</button></form>
<p id="out"></p></body></html>"""
SCRIPT="""
if ($.fn.jquery!=="3.7.1" || !$.support.createHTMLDocument) throw Error("Library initialization");
const form=$("#filters");
form.on("submit",event=>{
    event.preventDefault();
    $("#out").text(form.serialize());
});
$("input[name=q]").val("bibliotek");
$("input[value=books]").prop("checked",true);
form.trigger("submit");
"""


def probe(path,engine):
    library=path.read_bytes()
    if hashlib.sha256(library).hexdigest()!=JQUERY_SHA256:
        raise ValueError("Unexpected jquery.min.js")
    tree=Document(URL)
    tree.feed(HTML)
    tree.close()
    with closing(Realm(engine,URL,tree,[("s",library.decode("utf-8")),("s",SCRIPT)],restricted=True)) as page:
        snapshot=page.command({"op":"snapshot"})
        if page.errors or snapshot.get("listenerErrors") or page.command({"op":"requests"}):
            raise RuntimeError(f"Unexpected script failure or request, failed scripts {page.failed_sources}")
        parsed=Document.from_snapshot(URL,snapshot)
        values=[kids for _,_,attrs,kids in parsed.dom if attrs.get("id")=="out"]
        if values!=[["q=bibliotek&open=on&area=books"]]:
            raise RuntimeError("Incorrect serialized search selection")
        if page.command('''globalThis.ajaxParsed=false;
            $.ajax({url:"/api",crossDomain:true}).done(data=>{ ajaxParsed=data?.ok===true });''',"s") is not True:
            raise RuntimeError("Could not start jQuery Ajax")
        requests=page.command({"op":"requests"})
        if len(requests)!=1 or requests[0]["url"]!=URL+"api":
            raise RuntimeError("Unexpected jQuery Ajax request")
        request=requests[0]
        if page.command({"op":"response","id":request["id"],"body":'{"ok":true}',"status":200,
                         "url":request["url"],"redirected":False,
                         "contentType":"application/json"}) is not True:
            raise RuntimeError("Could not deliver jQuery Ajax response")
        if page.command("if(!ajaxParsed) throw Error('JSON was not selected from Content-Type')","s") is not True:
            raise RuntimeError("jQuery did not parse JSON")
        print("PASS jQuery 3.7.1, restricted scripts, live filters and Content-Type JSON Ajax")


if __name__=="__main__":
    probe(Path(sys.argv[1]),Path(sys.argv[2]) if len(sys.argv)>2 else ROOT/".build/hive-page")
