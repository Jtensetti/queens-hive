"""Small offline behavior comparisons. Not Web Platform Tests or live search results."""
import base64
import hashlib
import json

SITE = "https://library.test/"
POLICY = "script-src 'self'; connect-src 'none'"
INDEX = "/dist/main.js"
LABEL = "/shared/name.js?v=1"
IMPORT = 'import {label} from "../shared/name.js?v=1";document.title=label+globalThis.count'
HELPER = 'globalThis.count=(globalThis.count||0)+1; export const label="Öppet "'


def cases():
    # Keep unsupported cases in the same list, including resources that a
    # reference browser can fetch even without their own module element.
    fixtures = [
        ("import-first", [INDEX,LABEL], {INDEX:IMPORT,LABEL:HELPER}, "Öppet 1"),
        ("dependency-first", [LABEL,INDEX], {INDEX:IMPORT,LABEL:HELPER}, "Öppet 1"),
        ("entry-twice", [INDEX,INDEX], {INDEX:'document.title+="!"'}, "Start!"),
        ("shared-sibling", [INDEX,"/dist/b.js",LABEL],
         {INDEX:IMPORT,LABEL:HELPER,"/dist/b.js":'import "/shared/name.js?v=1";document.title+=count'}, "Öppet 11"),
        ("two-queries", [INDEX,LABEL,"/shared/name.js?v=2"],
         {INDEX:'import "/shared/name.js?v=1";import "/shared/name.js?v=2";document.title="V"+count',
          LABEL:HELPER,"/shared/name.js?v=2":HELPER}, "V2"),
        ("re-export", [INDEX,"/dist/link.js",LABEL],
         {INDEX:'import {label} from "./link.js";document.title=label+"nu"',
          "/dist/link.js":'export {label} from "../shared/name.js?v=1"',LABEL:HELPER}, "Öppet nu"),
        ("top-level-await", [INDEX], {INDEX:'document.title=await Promise.resolve("Klar")'}, "Klar"),
        ("export-then", [INDEX], {INDEX:'export function then(){document.title="Fel"};document.title="Klar"'}, "Klar"),
        ("abort-once", [INDEX], {INDEX:'''const c=new AbortController();let n=0;
            c.signal.addEventListener("abort",()=>n++);c.abort("stopp");c.abort("sent");
            document.title=c.signal.reason+" "+n'''}, "stopp 1"),
        ("abort-before-fetch", [INDEX], {INDEX:'''const c=new AbortController();c.abort();
            fetch("/never",{signal:c.signal}).catch(e=>{document.title=e.name})'''}, "AbortError"),
        ("unlisted-import", [INDEX], {INDEX:IMPORT,LABEL:HELPER}, "Öppet 1"),
        ("cycle", [INDEX,"/dist/b.js"],
         {INDEX:'import "./b.js";document.title+="A"',"/dist/b.js":'import "./main.js";document.title+="B"'}, "StartBA"),
        ("absolute-url", [INDEX,LABEL], {INDEX:IMPORT.replace("../",SITE),LABEL:HELPER}, "Öppet 1"),
        ("dot-segment", [INDEX,LABEL], {INDEX:IMPORT.replace("../","/dist/../"),LABEL:HELPER}, "Öppet 1"),
    ]
    for name,entries,sources,expected in fixtures:
        files={path:source.encode() for path,source in sources.items()}
        html='<!doctype html><meta charset=utf-8><title>Start</title><body><main></main>'
        for path in entries:
            digest=base64.b64encode(hashlib.sha384(files[path]).digest()).decode()
            html+=f'<script type="module" src="{path}" integrity="sha384-{digest}"></script>'
        yield name,html,files,expected


def crownboard():
    from test_page_modules import PageModules
    result={}
    for name,html,files,expected in cases():
        page,requests=PageModules().open(html,files,POLICY,SITE)
        result[name]=dict(title=page["title"],expected=expected,matched=page["title"]==expected,
                          requests=requests,scriptErrors=page["scriptErrors"])
    return result


if __name__=="__main__":
    print(json.dumps(crownboard(),ensure_ascii=False,indent=2))
