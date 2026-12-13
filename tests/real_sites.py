"""Navigate public sites through the shipping host and Bee engine. Record each observable check."""
import argparse
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone
import json
import os
from pathlib import Path
import sys
import time

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "host"))
from browser import Session

SITES = [
    ("MDN superheroes", "https://mdn.github.io/learning-area/javascript/oojs/json/heroes-finished.html", "heroes"),
    ("MDN shopping list","https://mdn.github.io/learning-area/javascript/apis/document-manipulation/shopping-list-finished.html","shopping"),
    ("MDN CSS Grid","https://mdn.github.io/css-examples/css-cookbook/columns-grid--download.html","columns"),
    ("Hacker News","https://news.ycombinator.com/news","stories"),
    ("Trelleborg utan www","https://trelleborg.se/","municipality"),
    ("Trelleborgs kommun","https://www.trelleborg.se/","municipality"),
    ("Svenska Wikipedia","https://sv.wikipedia.org/wiki/Trelleborg","article"),
    ("IANA","https://www.iana.org/help/example-domains","reference"),
]


def check_document(page, test, session):
    text = [r for r in page["runs"] if r["kind"]=="text" and r["data"].strip()]
    if test == "heroes":
        words = {r["data"].strip() for r in text}
        assert {"Super Hero Squad","Molecule Man","Madame Uppercut","Eternal Flame"} <= words, f"Fetched cards missing; JS {page['javascript']}, {page['scriptErrors']} errors, {len(words)} text runs"
        assert page["javascript"] == "active" and page["scriptErrors"] == 0, "Script failed"
        return "Page fetched JSON and inserted its squad heading and three hero cards into the DOM"
    if test == "shopping":
        add = next(r["target"] for r in text if r["data"].strip()=="Add item")
        field = next(r for r in page["runs"] if r["kind"]=="input")
        item = "Crownboard test item"
        added = session.click(add,{str(field["target"]):item})
        assert any(r["data"]==item for r in added["runs"]), "New list item missing"
        delete = next(r["target"] for r in added["runs"] if r["data"]=="Delete")
        removed = session.click(delete)
        assert not any(r["data"] in (item, "Delete") for r in removed["runs"]), "List item survived delete"
        assert removed["scriptErrors"] == 0, "Script exception during interaction"
        return "Text input, Add item, rendered DOM mutation, Delete and removal"
    if test == "columns":
        a,b = [next(r for r in text if needle in r["data"]) for needle in ("Veggies","Gumbo")]
        one,two = a["tracks"][-1],b["tracks"][-1]
        assert (one["owner"],one["row"],one["column"],one["cols"])==(two["owner"],two["row"],0,2) and two["column"]==1, "Missing two-column grid"
        return "First two paragraphs occupy columns 1 and 2 of the same grid row"
    visible = " ".join(r["data"] for r in text).casefold()
    hrefs = {r["href"] for r in text if r["href"].startswith("https://")}
    if test=="stories":
        assert "hacker news" in visible and len(hrefs)>=30 and any("item?id=" in u for u in hrefs), "News or discussion links missing"
        return "News feed with article and discussion links"
    if test=="municipality":
        assert "trelleborg" in visible and len(hrefs)>=10, "Municipal navigation or content missing"
        return "Municipality name and at least ten HTTPS links"
    if test=="article":
        assert "trelleborg" in visible and "skåne" in visible and len(hrefs)>=10, "Article text or links missing"
        return "Article text about Trelleborg and Skåne with navigation"
    assert "example domain" in visible and any("rfc2606" in u.lower() for u in hrefs), "IANA article text or RFC 2606 link missing"
    return "IANA article text and RFC 2606 reference"


def probe(job):
    (name,url,test), mode = job
    result = dict(name=name,url=url,mode=mode)
    session = None
    start = time.monotonic()
    try:
        engine = Path(os.environ.get("HIVE_ENGINE",ROOT / ".build/hive-page"))
        session = Session(url,mode,engine)
        result["security"] = session.security
        page = session.render()
        result.update(finalAddress=page["address"],title=page["title"],javascript=page["javascript"],
                      scriptErrors=page["scriptErrors"],runs=len(page["runs"]),
                      links=len({r["href"] for r in page["runs"] if r["href"]}))
        result["check"] = check_document(page,test,session)
        result["passed"] = True
    except Exception as error:
        result.update(passed=False,error=f"{type(error).__name__}: {error}")
    finally:
        if session is not None:
            session.close()
    result["seconds"] = round(time.monotonic()-start,2)
    return result


def search_hits(session, page, query):
    """Match only visible links in a results region, not menus or footer links."""
    regions = {i for i,(_,_,attrs,_) in enumerate(session.tree.dom)
               if "results" in attrs.get("part","").split()}
    return [r for r in page["runs"] if r["kind"]=="text" and r["href"]
            and query in r["data"].casefold()
            and regions.intersection(session.tree.nodes[r["node"]]["path"])]


def open_hit(session, page, result, engine):
    from urllib.parse import urlsplit
    from transport import origin
    query = result["query"]
    items = search_hits(session,page,query)
    result["matches"] = len({r["href"] for r in items})
    result["opened"] = False
    for row in items:
        href = row["href"]
        if origin(href)!=origin(session.address) or urlsplit(href).query or query not in urlsplit(href).path.casefold():
            continue
        if row["target"]>=0 and session.click(row["target"]).get("follow")!=href:
            continue
        dest = Session(href,"compatible",engine)
        try:
            opened = dest.render()
            result["opened"] = (origin(dest.address)==origin(session.address) and
                query in opened["title"].casefold() and
                any(query in r["data"].casefold() for r in opened["runs"] if r["kind"]=="text"))
            return dest.address
        finally:
            dest.close()


def search_probe():
    """Reload the saved search URL as Back does, then submit a different search."""
    from urllib.parse import parse_qs, urlsplit
    url = "https://www.trelleborg.se/?s=bibliotek"
    result = dict(query="bibliotek",opened=False)
    s = None
    try:
        engine = Path(os.environ.get("HIVE_ENGINE",ROOT / ".build/hive-page"))
        s = Session(url,"compatible",engine)
        result.update(script=s.status,errors=(s.realm.errors if s.realm else 0)+s.listener_errors,
                      requests=s.fetch_count,sent=s.fetch_upload_bytes,received=s.fetch_bytes,
                      components=len(s.tree.component_states))
        page = s.render()
        first = open_hit(s,page,result,engine)
        if not result["opened"]:
            return result
        saved = page["address"]
        s.close()
        s = Session(saved,"compatible",engine)
        back = s.render()
        result["restored"] = any(row["href"]==first for row in search_hits(s,back,result["query"]))
        if not result["restored"]:
            return result
        field = next((k for k,c in back["controls"].items() if c["kind"]=="search" and
                      c["name"]=="s" and str(c["form"]) in back["submitTargets"]),None)
        if not field:
            result["error"]="MissingSearchControl"
            return result
        submit = back["submitTargets"][str(back["controls"][field]["form"])]
        second = result["second"] = dict(query="bygglov")
        new = s.click(submit,{field:second["query"]})
        second["address_updated"] = parse_qs(urlsplit(new["address"]).query).get("s")==[second["query"]]
        second["errors"] = new["scriptErrors"]
        other = open_hit(s,new,second,engine)
        second["distinct"] = bool(other and other!=first)
    except Exception as exc:
        import traceback
        frame=traceback.extract_tb(exc.__traceback__)[-1]
        result.update(error=type(exc).__name__,source=Path(frame.filename).name,line=frame.lineno)
    finally:
        if s: s.close()
    return result


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report",type=Path)
    args = parser.parse_args()
    with ThreadPoolExecutor(max_workers=3) as pool:
        results = list(pool.map(probe,[(s,m) for m in ("compatible","hybrid","strict") for s in SITES]))
    report = dict(utc=datetime.now(timezone.utc).isoformat(),results=results,municipal_search=search_probe())
    print("Municipal search",report["municipal_search"],flush=True)
    if args.report:
        args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    for row in results:
        print("PASS" if row["passed"] else "FAIL",row["mode"],row["name"],row.get("check",row.get("error")),
              row.get("security",""),f"({row['seconds']}s)")
    search = report["municipal_search"]
    if not (search["opened"] and search.get("restored") and
            all(search.get("second",{}).get(k) for k in ("address_updated","opened","distinct"))):
        print("::warning::Municipal search flow incomplete. Inspect the separate search result.")
    internal_error = search.get("error") in ("AttributeError","KeyError","IndexError","TypeError","UnboundLocalError","NameError")
    sys.exit(0 if not internal_error and all(r["passed"] for r in results if r["mode"]=="compatible") else 1)
