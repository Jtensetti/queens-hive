"""Navigate public sites through the shipping host and Bee engine. Record each observable check."""
import argparse
from collections import Counter
from concurrent.futures import ThreadPoolExecutor
from contextlib import contextmanager
from datetime import datetime, timezone
from functools import partial
import json
import os
import re
from pathlib import Path
from urllib.parse import parse_qs, quote, urljoin, urlsplit
import sys
import time
import traceback

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "host"))
from browser import Session
import media
from script import _script_kind
from result_colors import hit_colors
from forms import action as form_action, request as form_request
from network_phase import network_phase
from session_cookies import Cookies
from transport import RedirectError, origin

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


class HTTPFailure(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__(f"HTTP {status}")


def checked(page):
    """An error document can contain valid navigation or even search hits."""
    if page.get("httpStatus", 200) >= 400:
        raise HTTPFailure(page["httpStatus"])
    return page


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
        added = checked(session.click(add,{str(field["target"]):item}))
        assert any(r["data"]==item for r in added["runs"]), "New list item missing"
        delete = next(r["target"] for r in added["runs"] if r["data"]=="Delete")
        removed = checked(session.click(delete))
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


def record_fetches(result, session, start=0, *, new_document=True):
    """Snapshot only diagnostic fields, never request URLs or response data."""
    keys = ("id", "ms", "status", "error", "network_phase", "pair", "method",
            "origin_relation", "request_headers", "has_body", "response_type",
            "response_size", "redirected")
    result["fetch_observations"] = [
        {key: row[key] for key in keys if key in row}
        for row in session.fetch_observations[start:]
    ]
    if new_document and session.script_source_limit:
        result["script_source_limit"] = {
            key: session.script_source_limit[key]
            for key in ("candidate","kind","external","phase","used_bytes","needed_bytes","max_bytes")
        }
    if new_document:
        result["style_resources"] = session.style_resources
        if session.tree.style_projection is not None:
            result["style_projection"] = session.tree.style_projection
    if new_document and session.script_loads:
        result["style_socket_handoffs"] = session.style_handoffs
        result["script_loads"] = [
            {key: row[key] for key in (*keys,"queued_ms") if key in row}
            for row in session.script_loads
        ]


def probe(job):
    (name,url,test), mode = job
    result = dict(name=name,url=url,mode=mode)
    session = None
    start = time.monotonic()
    try:
        engine = Path(os.environ.get("HIVE_ENGINE",ROOT / ".build/hive-page"))
        session = Session(url,mode,engine,style_probe=True)
        result["security"] = session.security
        page = checked(session.render())
        result.update(finalAddress=page["address"],title=page["title"],javascript=page["javascript"],
                      scriptErrors=page["scriptErrors"],runs=len(page["runs"]),
                      links=len({r["href"] for r in page["runs"] if r["href"]}))
        result["check"] = check_document(page,test,session)
        result["passed"] = True
    except TimeoutError as error:
        result["passed"] = False
        record_error(result,error)
    except Exception as error:
        result.update(passed=False,error=f"{type(error).__name__}: {error}")
    finally:
        if session is not None:
            record_fetches(result, session)
            session.close()
    result["seconds"] = round(time.monotonic()-start,2)
    return result


def search_hits(session, page, query):
    """Match only visible links in a results region, not menus or footer links."""
    def region(tag, attrs):
        if "results" in attrs.get("part","").split():
            return True
        return tag in ("ol","ul") and any(
            token.removesuffix("s") == "search-result" or token.removesuffix("s").endswith("-search-result")
            for token in attrs.get("class","").casefold().split())
    regions = {i for i,(_,tag,attrs,_) in enumerate(session.tree.dom) if region(tag,attrs)}
    return [r for r in page["runs"] if r["kind"]=="text" and r["href"]
            and query in r["data"].casefold()
            and regions.intersection(session.tree.nodes[r["node"]]["path"])]


def _result_context(parent, tag, attrs):
    """Classify a result region, then require an article or a list and item within it."""
    role = attrs.get("role", "").strip().casefold()
    if (parent == "excluded" or tag in ("nav", "menu", "footer", "datalist") or
            role in ("navigation", "menu", "menubar", "menuitem", "contentinfo", "listbox", "option", "combobox")):
        return "excluded"
    names = (attrs.get("class", "") + " " + attrs.get("id", "")).casefold().split()
    group = False
    for name in names:
        parts = re.split("[-_]+", name)
        if any(part in ("menu", "footer", "suggest", "suggestion", "suggestions",
                        "autocomplete", "autosuggest", "typeahead") for part in parts):
            return "excluded"
        # Accept site-search-results-list and search-panel__hits, but keep
        # unrelated regions such as research-results or search-no-results out.
        if "search" in parts and re.search(
                r"(?:(?:^|[-_])search[-_]+|__)(?:results|hits)(?:[-_]+list)?$", name):
            group = True
    if parent == "list" and (tag == "li" or role == "listitem"):
        return "item"
    if parent in ("group", "list") and tag == "article":
        return "item"
    if group or parent == "group":
        return "list" if tag in ("ul", "ol") or role == "list" else "group"
    return parent


def extra_rows(session, page, query, primary):
    """Find visible result items missed by the original observer, excluding navigation."""
    known = {row["href"] for row in primary}
    contexts = {}
    for run in page["runs"]:
        if (run["kind"] != "text" or not run["href"] or run["href"] in known
                or query not in run["data"].casefold()):
            continue
        state = ""
        for index in session.tree.nodes[run["node"]]["path"]:
            if index not in contexts:
                _, tag, attrs, _ = session.tree.dom[index]
                contexts[index] = _result_context(state, tag, attrs)
            state = contexts[index]
        if state == "item":
            yield run


def additional_matches(session, page, query, primary):
    return len({r["href"] for r in extra_rows(session, page, query, primary)})


def scripted_search(session, page, word):
    """Return one safely reusable field that echoes an unambiguous URL value."""
    fields = {r["target"] for r in page["runs"] if r["kind"] == "input" and
              r["data"] == word and (r["target"] in session.standalone_searches or
              page["controls"].get(str(r["target"]), {}).get("kind") == "search")}
    names = {name for params in address_query_parameters(page["address"])
             for name, values in params.items() if name and values == [word]}
    if len(fields) != 1 or len(names) != 1:
        return None
    target, url_name = fields.pop(), names.pop()
    if target in session.standalone_searches:
        return target, url_name, None
    control = page["controls"].get(str(target), {})
    form, field_name = control.get("form", -1), control.get("name", "")
    submit = page["submitTargets"].get(str(form))
    button = session.form_buttons.get(submit)
    if form < 0 or not field_name or submit is None or button is None:
        return None
    try:
        address, body = form_request(session.tree, form, button, session.document_url,
                                     {str(target): word})
    except ValueError:
        return None
    if (body is not None or origin(address) != origin(page["address"]) or
            not address_has_query(address, field_name, word)):
        return None
    return target, url_name, field_name


def observed_hits(session, page, query, stage, *, observer):
    items = search_hits(session, page, query)
    stage["matches"] = len({r["href"] for r in items})
    if observer == "original" or items:
        stage["additional_matches"] = additional_matches(session, page, query, items)
        # Never switch observers halfway through a multi-step search.
        return [] if observer == "headings" else items
    extra = list(extra_rows(session, page, query, items))
    stage["additional_matches"] = len({r["href"] for r in extra})
    # Separate evidence for dynamic lists. A heading must be clickable, the
    # query visible in the field and URL, and this action must have fetched data.
    responses = stage.get("fetch_observations", [])
    if (not responses or any(r.get("status") != 200 or r.get("error") for r in responses)
            or not scripted_search(session, page, query)):
        return []
    headings = []
    for row in extra:
        link = urlsplit(row["href"])
        if (row["target"] < 0 or session.links.get(row["target"]) != row["href"]
                or origin(row["href"]) != origin(session.address) or link.query or link.fragment):
            continue
        path = session.tree.nodes[row["node"]]["path"]
        if any(session.tree.dom[i][1] in ("h1","h2","h3","h4","h5","h6") for i in path):
            headings.append(row)
    stage["heading_matches"] = len({r["href"] for r in headings})
    return headings


def open_hit(session, page, result, engine, *, observer="original"):
    query = result["query"]
    items = observed_hits(session, page, query, result, observer=observer)
    if items:
        result["first_hit_colors"] = hit_colors(session,page,items[0])
    result["opened"] = False
    for row in items:
        href = row["href"]
        if (origin(href)!=origin(session.address) or urlsplit(href).query or
                (not result.get("heading_matches") and query not in urlsplit(href).path.casefold())):
            continue
        if row["target"]>=0 and checked(session.click(row["target"])).get("follow")!=href:
            if result.get("heading_matches"):
                return
            continue
        dest = Session(href,"compatible",engine,block_js=session.block_js,jar=session.jar,
                       style_probe=True)
        try:
            opened = checked(dest.render())
            result["opened"] = (origin(dest.address)==origin(session.address) and
                (not result.get("heading_matches") or dest.address == href) and
                query in opened["title"].casefold() and
                any(query in r["data"].casefold() for r in opened["runs"] if r["kind"]=="text"))
            return dest.address
        finally:
            dest.close()


def expand_search(session, page, result):
    """Use one visible, labelled, non-submitting control, never change the DOM ourselves."""
    if any(c["kind"]=="search" for c in page["controls"].values()):
        return page
    tree = session.tree
    for run in page["runs"]:
        if (run["kind"]!="text" or run["target"]<0 or run["href"] or
                run["target"] in session.form_buttons or run["data"].strip().casefold() not in ("search","sök")):
            continue
        path = tree.nodes[run["node"]]["path"]
        button = next((i for i in reversed(path) if tree.dom[i][1]=="button"),None)
        if button is None:
            continue
        attrs = tree.dom[button][2]
        if (attrs.get("type","").lower()!="button" or "disabled" in attrs or
                attrs.get("aria-expanded")!="false" or not tree.nodes[button]["listener"]):
            continue
        form = tree.ids.get(attrs.get("aria-controls",""))
        if form is None or tree.dom[form][1]!="form" or tree.dom[form][2].get("role")!="search":
            continue
        try:
            if form_action(tree,form,session.document_url)[0]!="get":
                continue
        except ValueError:
            continue
        result["panel_clicked"] = True
        form_ref = tree.dom[form][0]
        address = page["address"]
        opened = checked(session.click(run["target"]))
        if opened.get("follow") or opened.get("navigated") or opened["address"]!=address:
            raise ValueError("Unexpected search panel navigation")
        result["panel_opened"] = any(
            c["kind"]=="search" and c["form"]>=0 and session.tree.dom[c["form"]][0]==form_ref
            for c in opened["controls"].values())
        result["panel_errors"] = opened["scriptErrors"]
        return opened if result["panel_opened"] else page
    return page


def address_query_parameters(url):
    """Return decoded parameters from the query and an optional '#?' state."""
    parts = urlsplit(url)
    parameter_sets = [parse_qs(parts.query, keep_blank_values=True)]
    if parts.fragment.startswith("?"):
        parameter_sets.append(parse_qs(parts.fragment[1:], keep_blank_values=True))
    return parameter_sets


def address_has_query(url, name, value, *, allow_rewritten_name=False):
    """Match one exact decoded search value in a query or query-like fragment."""
    parameter_sets = address_query_parameters(url)
    if any(params.get(name) == [value] for params in parameter_sets):
        return True
    return allow_rewritten_name and any(
        values == [value]
        for params in parameter_sets for values in params.values()
    )


def submit_query(session, page, result, *, name=None, field=None):
    """Submit a visible GET search with its button or Return. Never guess an endpoint."""
    for key,control in page["controls"].items():
        if (control["kind"]!="search" or not control["name"] or
                (name and name!=control["name"]) or
                (field is not None and str(field) != str(key))):
            continue
        form = control["form"]
        target = page["submitTargets"].get(str(form))
        implicit = control.get("implicitSearch") and session.implicit_searches.get(int(key))
        if target is None and not implicit:
            continue
        edits = {key:result["query"]}
        try:
            if implicit:
                address,body = implicit.request(result["query"]),None
            else:
                address,body = form_request(session.tree,form,session.form_buttons[target],
                                            session.document_url,edits)
        except ValueError:
            continue
        if body is not None or not address_has_query(address, control["name"], result["query"]):
            continue
        # A script can handle submission in the current document. Exclude
        # fetches from its initial load or Back. Navigation starts a new list.
        previous = session.fetch_observations
        start = len(previous)
        try:
            if implicit:
                result["implicit_search"] = True
                new = checked(session.commit_search(int(key),result["query"]))
            else:
                new = checked(session.click(target,edits))
        finally:
            changed = previous is not session.fetch_observations
            record_fetches(result, session, 0 if changed else start, new_document=changed)
        result["address_updated"] = (new["address"] != page["address"]
                                     and address_has_query(new["address"], control["name"],
                                                           result["query"],
                                                           allow_rewritten_name=True)
                                     and origin(new["address"]) == origin(address))
        return new
    result["error"]="MissingSearchControl"
    return None


def record_error(result, exc):
    if isinstance(exc, HTTPFailure):
        result["httpStatus"] = exc.status
    if isinstance(exc, RedirectError):
        result.update(redirect_reason=exc.reason,redirect_count=exc.count)
    phase = network_phase(exc)
    if phase != "unknown":
        result["network_phase"] = phase
    frame = traceback.extract_tb(exc.__traceback__, limit=-1)[0]
    result.update(error=type(exc).__name__,source=Path(frame.filename).name,line=frame.lineno)


@contextmanager
def stage(result, name):
    """Time the observable action, including failed attempts and rendering."""
    start = time.monotonic()
    try:
        yield
    except Exception:
        result["failed_stage"] = name
        raise
    finally:
        result["stages_ms"][name] = round((time.monotonic() - start) * 1000, 1)


def change_scripted_query(session, page, previous, result):
    field = scripted_search(session, page, previous)
    if not field:
        result["error"] = "MissingSearchControl"
        return None
    target, name, form_name = field
    if form_name is not None:
        return submit_query(session, page, result, name=form_name, field=target)
    start = len(session.fetch_observations)
    try:
        updated = checked(session.commit_search(target, result["query"]))
    finally:
        record_fetches(result, session, start, new_document=False)
    result["address_updated"] = (updated["address"] != page["address"]
                                 and origin(updated["address"]) == origin(page["address"])
                                 and address_has_query(updated["address"], name, result["query"],
                                                       allow_rewritten_name=True))
    return updated


def search_probe(home=None, *, block_js=False, tab=False, structured=False):
    """Reload the saved search URL as Back does, then submit a different search."""
    url = home or "https://www.trelleborg.se/?s=bibliotek"
    result = dict(query="bibliotek",opened=False,stages_ms={})
    # One fresh in-memory jar per flow, never a browser profile or a shared
    # pool. The original, stateless compatibility case stays independently runnable.
    jar = Cookies() if tab else None
    s = None
    try:
        engine = Path(os.environ.get("HIVE_ENGINE",ROOT / ".build/hive-page"))
        with stage(result, "home" if home else "first_results"):
            s = Session(url,"compatible",engine,block_js=block_js,jar=jar,style_probe=True)
            page = checked(s.render())
        if home:
            record_fetches(result.setdefault("initial",{}), s)
            result["initial"].update(script=s.status, errors=page["scriptErrors"],
                                     failed_source_details=(s.realm.failed_source_details
                                                            if s.realm else []),
                                     search_fields=sum(c["kind"]=="search" for c in page["controls"].values()))
            if not result["initial"]["search_fields"] and s.status=="active":
                with stage(result,"expand_search"):
                    page = expand_search(s,page,result["initial"])
            with stage(result, "first_results"):
                page = submit_query(s,page,result)
            if page is None or not result["address_updated"]:
                return result
        else:
            record_fetches(result, s)
        result.update(script=s.status,errors=page["scriptErrors"],listener_errors=s.listener_errors,
                      failed_sources=s.realm.failed_sources if s.realm else [],
                      failed_source_details=s.realm.failed_source_details if s.realm else [],
                      requests=s.fetch_count,sent=s.fetch_upload_bytes,received=s.fetch_bytes,
                      components=len(s.tree.component_states))
        with stage(result, "first_article"):
            first = open_hit(s,page,result,engine,observer="auto" if structured else "original")
        if not result["opened"]:
            return result
        saved = page["address"]
        with stage(result, "back"):
            s.close()
            s = Session(saved,"compatible",engine,block_js=block_js,jar=jar,style_probe=True)
            back = checked(s.render())
            record_fetches(result.setdefault("back",{}), s)
        result["restored_errors"] = back["scriptErrors"]
        scripted = bool(result.get("heading_matches"))
        observer = "headings" if scripted else "original"
        restored = observed_hits(s, back, result["query"], result["back"], observer=observer)
        result["restored"] = any(row["href"]==first for row in restored)
        if not result["restored"]:
            return result
        second = result["second"] = dict(query="bygglov")
        with stage(result, "second_results"):
            if scripted:
                new = change_scripted_query(s,back,result["query"],second)
            else:
                new = submit_query(s,back,second,name=None if home else "s")
        if new is None:
            result["error"]=second["error"]
            return result
        if scripted and not second["address_updated"]:
            return result
        second.update(errors=new["scriptErrors"],listener_errors=s.listener_errors,
                      failed_sources=s.realm.failed_sources if s.realm else [],
                      failed_source_details=s.realm.failed_source_details if s.realm else [],
                      navigated=new.get("navigated",False))
        with stage(result, "second_article"):
            other = open_hit(s,new,second,engine,observer=observer)
        second["distinct"] = bool(other and other!=first)
    except Exception as exc:
        record_error(result, exc)
    finally:
        if s: s.close()
    return result


def complete_search(flow):
    return bool(flow.get("opened") and flow.get("restored") and
                all(flow.get("second",{}).get(k) for k in ("address_updated","opened","distinct")))


def tab_probe(job, *, structured=False):
    home, prior = job
    # Never follow an HTTP refusal or re-submit a failed or unanswered query.
    # Include startup redirect failures, before a search could have been sent.
    if not (complete_search(prior) or
            (prior.get("failed_stage")=="home" and prior.get("redirect_reason")=="limit")):
        return dict(opened=False,skipped="previous_flow_incomplete")
    return search_probe(home,tab=True,structured=structured)


def policy_obstacles(session):
    """Fixed labels only. Never copy directive names, tokens or endpoints."""
    if not session.has_csp or session.nonce_policy is not None:
        return []
    from csp import NoncePolicy, _KNOWN, _parse
    reasons = set()
    for raw in session.base_policies:
        names = [words[0].lower() for part in raw.split(";") if (words := part.split())]
        if len(set(names)) < len(names):
            reasons.add("duplicate")
        for name in set(names) - _KNOWN:
            reasons.add(name if name in {"sandbox","trusted-types","require-trusted-types-for"} else "unknown")
        policy = _parse(raw)
        if policy:
            if "base-uri" in policy and session.tree.has_base:
                reasons.add("base")
            elif NoncePolicy.from_headers([raw],session.tree) is None:
                reasons.add("inline-style")
    return sorted(reasons or {"invalid"})


def source_counts(session, nodes, attribute="src"):
    counts = dict(missing=0, same_origin=0, cross_origin=0, data=0, invalid=0)
    for attrs in nodes:
        src = attrs.get(attribute,"").strip()
        if not src:
            counts["missing"] += 1
        elif src[:5].lower()=="data:":
            counts["data"] += 1
        else:
            try:
                same = origin(urljoin(session.tree.base,src))==origin(session.document_url)
            except (ValueError,UnicodeError):
                counts["invalid"] += 1
            else:
                counts["same_origin" if same else "cross_origin"] += 1
    return counts


def cross_origin_script_capabilities(session):
    """Count CORS/SRI declarations without retaining sources or attribute values."""
    tree=session.tree
    counts=dict(classic_cross_origin=0,anonymous=0,sri=0,anonymous_and_sri=0)
    ignored={"iframe","template","noscript","svg","math","object"}
    document_origin=origin(session.document_url)
    for i,(_,tag,attrs,_) in enumerate(tree.dom):
        if (tag!="script" or not attrs.get("src") or _script_kind(attrs)!="classic"
                or any(tree.nodes[p]["tag"] in ignored for p in tree.nodes[i]["path"][:-1])):
            continue
        try:
            cross_origin=origin(urljoin(tree.base,attrs["src"]))!=document_origin
        except (ValueError,UnicodeError):
            continue
        if not cross_origin:
            continue
        anonymous=("crossorigin" in attrs and
                   attrs["crossorigin"].strip(" \t\r\n\f").lower() in ("","anonymous"))
        integrity="integrity" in attrs
        counts["classic_cross_origin"]+=1
        counts["anonymous"]+=anonymous
        counts["sri"]+=integrity
        counts["anonymous_and_sri"]+=anonymous and integrity
    return counts


def cross_origin_style_capabilities(session):
    """Count declared external-style capabilities without retaining sources."""
    tree=session.tree
    counts=dict(cross_origin=0,anonymous=0,sri=0,anonymous_and_sri=0)
    document_origin=origin(session.document_url)
    for _,tag,attrs,_ in tree.dom:
        if (tag!="link" or not attrs.get("href") or attrs.get("disabled") is not None or
                "stylesheet" not in attrs.get("rel","").lower().split() or
                attrs.get("media","").strip().lower() not in ("", "all", "screen")):
            continue
        try:
            cross_origin=origin(urljoin(tree.base,attrs["href"]))!=document_origin
        except (ValueError,UnicodeError):
            continue
        if not cross_origin:
            continue
        anonymous=("crossorigin" in attrs and
                   attrs["crossorigin"].strip(" \t\r\n\f").lower() in ("","anonymous"))
        integrity="integrity" in attrs
        counts["cross_origin"]+=1
        counts["anonymous"]+=anonymous
        counts["sri"]+=integrity
        counts["anonymous_and_sri"]+=anonymous and integrity
    return counts


def video_sources(session):
    """Classify the final DOM without retaining addresses, attributes or media."""
    tree=session.tree
    def kind(attrs):
        if "src" not in attrs:
            return "absent"
        src=attrs["src"].strip()
        if not src:
            return "empty"
        if src[:5].lower() in ("blob:","data:"):
            return src[:4].lower()
        try:
            url=urljoin(tree.base,src)
            relation="same" if origin(url)==origin(session.address) else "cross"
            path=urlsplit(url).path.lower()
        except ValueError:
            return "invalid"
        mime=attrs.get("type","").split(";")[0].strip().lower()
        if mime=="video/mp4" or (not mime and path.endswith(".mp4")):
            return relation+"-mp4"
        if path.endswith((".m3u8",".mpd")) or mime in ("application/vnd.apple.mpegurl",
                "application/x-mpegurl","application/dash+xml"):
            return relation+"-stream"
        return relation+"-other"
    direct,children=Counter(),Counter()
    for i,(_,tag,attrs,_) in enumerate(tree.dom):
        if tag!="video":
            continue
        direct[kind(attrs)]+=1
        for j in tree.nodes[i]["children"]:
            if tree.dom[j][1]=="source":
                children[kind(tree.dom[j][2])]+=1
    meta=[a.get("content","") for _,tag,a,_ in tree.dom if tag=="meta" and
          a.get("http-equiv","").strip().lower()=="content-security-policy"]
    videos=media.candidates(tree,session.address,session.media_policies+meta,session.width,session.engine) if (
        direct and not session.local and session.http_status<400) else {}
    return dict(direct=dict(direct),children=dict(children),eligible=len(videos.keys()-tree.inactive),
                click_listeners=sum(tree.nodes[i]["listener"] for i,(_,tag,_,_) in enumerate(tree.dom)
                                    if tag=="video" and i not in tree.inactive and i not in tree.template_content))


def audio_sources(session):
    """Count audio source placement without retaining addresses or media."""
    tree=session.tree
    direct=[attrs for _,tag,attrs,_ in tree.dom if tag=="audio"]
    children=[tree.dom[j][2] for i,(_,tag,_,_) in enumerate(tree.dom) if tag=="audio"
              for j in tree.nodes[i]["children"] if tree.dom[j][1]=="source"]
    return dict(direct=source_counts(session,direct),children=source_counts(session,children),
                click_listeners=sum(tree.nodes[i]["listener"] for i,(_,tag,_,_) in enumerate(tree.dom)
                                    if tag=="audio" and i not in tree.inactive and i not in tree.template_content))


def first_card_probe(page, row):
    # Independent engine diagnostic. Only the Mac test exercises the actual hit.
    home="https://www.pornhub.com/"
    if row["http"]!=200 or row["redirected"] or page["address"]!=home:
        return {"stop":"access"}
    text=" ".join([page["title"],*(r["data"] for r in page["runs"] if r["kind"]=="text")])
    words=" ".join(text.casefold().split())
    if any(prompt in words for prompt in (
            "verify your age", "confirm your age", "age verification required", "age restricted",
            "i am 18", "i am over 18", "verifiera din ålder", "bekräfta din ålder",
            "sign in to continue", "log in to continue", "verify you are human", "captcha")):
        return {"stop":"access"}
    prefix=home+"view_video.php?"
    link=next((r["href"] for r in page["runs"] if r.get("href","").startswith(prefix)),"")
    if not re.fullmatch(re.escape(prefix)+r"viewkey=[A-Za-z0-9_-]{1,80}",link):
        return {"stop":"ineligible"}
    result=media_entry(link)
    return {k:result[k] for k in ("http","redirected","videos","video_sources","posters","controls","javascript",
            "errors","failures","first_callback_error","empty_source_errors","script_requests","script_sources","script_commands","resource_events",
            "inert_inline","omitted_script_events","omitted_with_listener_at_ready",
            "csp","policy_supported","cross_origin_script_capabilities",
            "first_script_limit","playback_verified")
            if k in result} if "error" not in result else {"stop":"navigation"}


def media_entry(url, *, sample=None, first_card=False):
    """Count only. Never persist URLs, titles, DOM, media bytes or account data."""
    session = None
    try:
        engine = Path(os.environ.get("HIVE_ENGINE",ROOT / ".build/hive-page"))
        session = Session(url,"compatible",engine,width=1280,height=800,observe_omitted=True,
                          style_probe=True)
        # Match the Mac window's progressive load. Discard provisional frames.
        requests = []
        page = session.render(preview=lambda _: None,image_observations=requests)
        failures = Counter("timeout" if r["error"]=="TimeoutError" else r["network_phase"]
                           for r in requests if "error" in r)
        denied = Counter(str(r["status"]) for r in requests
                         if r.get("network_phase")=="status" and "status" in r)
        dom = session.tree.dom
        scripts = [a for _,tag,a,_ in dom if tag=="script"]
        styles = [a for _,tag,a,_ in dom if tag=="link" and a.get("href") and
                  "stylesheet" in a.get("rel","").lower().split() and
                  a.get("media","").strip().lower() in ("", "all", "screen")]
        nodes = [a for _,tag,a,_ in dom if tag=="img"]
        images = [r for r in page["runs"] if r["kind"]=="image" and r["image"] in page["images"]]
        views = {urljoin(session.tree.base,ref) for ref in page["images"]}
        row = dict(http=session.http_status, redirected=session.document_url!=url,
                    site_search=session.search_stage, site_action=bool(page.get("siteSearchTemplate")),
                    csp=session.has_csp, policy_supported=session.nonce_policy is not None,
                    policy_obstacles=policy_obstacles(session), script_sources=source_counts(session,scripts),
                    locked_sinks=bool(session.nonce_policy and session.nonce_policy.locked_sinks),
                    script_commands=session.realm.source_count if session.realm else 0,
                    resource_events=session.realm.resource_events if session.realm else {},
                    inert_inline=session.inert_inline, omitted_script_events=session.omitted_script_events,
                    omitted_with_listener_at_ready=session.observed_at_ready,
                    parser_nonce_scripts=session.realm.nonce_count if session.realm else None,
                    failed_commands=session.realm.failed_sources if session.realm else [],
                    failures=session.realm.failed_source_details if session.realm else [],
                    first_callback_error=session.first_callback_error,
                    empty_source_errors=session.empty_source_errors,
                    script_ok=sum(r.get("status")==200 for r in session.script_loads),
                    script_misses=[{k:r[k] for k in ("id","status","error","network_phase","limit") if k in r}
                                   for r in session.script_loads if r.get("status")!=200],
                    first_script_limit=session.script_source_limit,
                    largest_initializer_attempt=session.largest_initializer_attempt,
                    blocked_external_initializer_attempt=session.blocked_external_initializer_attempt,
                    initializer_bytes_saved=session.initializer_bytes_saved,
                    map_comment_bytes_saved=session.map_comment_bytes_saved,
                    style_resources=session.style_resources,
                    style_sources=source_counts(session,styles,"href"),
                    cross_origin_style_capabilities=cross_origin_style_capabilities(session),
                    style_projection=page["styleProjection"],
                    javascript=page["javascript"], errors=page["scriptErrors"],
                    scripts=len(scripts), nonce_scripts=sum(bool(a.get("nonce")) for a in scripts),
                    cross_origin_script_capabilities=cross_origin_script_capabilities(session),
                    script_requests=len(session.script_loads), script_limit=bool(session.script_source_limit),
                    titles_or_text=any(r["kind"]=="text" and r["data"].strip() for r in page["runs"]),
                    search_inputs=sum(c["kind"]=="search" for c in page["controls"].values()),
                    image_nodes=len(nodes), image_sources=source_counts(session,nodes),
                    image_fetch=dict(progressive=True,requests=len(requests),
                                     http_200=sum(r.get("status")==200 for r in requests),
                                     failures=dict(failures),denied_statuses=dict(denied)),
                    srcsets=sum(bool(a.get("srcset")) for a in nodes),
                    image_runs=sum(r["kind"]=="image" for r in page["runs"]),
                    cached_images=len(session.pictures), loaded_images=len(images),
                    loaded_fragment_aliases=len(views)-len({v.partition("#")[0] for v in views}),
                    linked_images=sum(bool(r.get("href")) for r in images),
                    distinct_linked_sources=len({r["image"] for r in images if r.get("href")}),
                    distinct_loaded_destinations=len({r["href"] for r in images if r.get("href")}),
                    missing_linked_images=sum(r["kind"]=="image" and bool(r["href"])
                                              and r["image"] not in page["images"] for r in page["runs"]),
                    videos=sum(t=="video" for _,t,_,_ in dom),video_sources=video_sources(session),
                    audios=sum(t=="audio" for _,t,_,_ in dom),audio_sources=audio_sources(session),
                    audio_controls=sum(bool(r.get("audioURL")) for r in page["runs"]),
                    posters=sum(t=="video" and bool(a.get("poster")) for _,t,a,_ in dom),
                    controls=sum(bool(r.get("videoURL")) for r in page["runs"]),
                    playback_verified=False)
        if first_card:
            row["first_card"]=first_card_probe(page,row)
        if sample and row["site_action"] and not row["redirected"]:
            target=page["siteSearchTemplate"].replace("{searchTerms}",quote(sample,safe=""))
            if origin(target)==origin(url):
                session.close()
                session=None
                row["site_results"]=media_entry(target)
        return row
    except RedirectError as exc:
        return dict(error="RedirectError",redirect_reason=exc.reason,redirect_count=exc.count,
                    playback_verified=False)
    except Exception as exc:
        return dict(error=type(exc).__name__,playback_verified=False)
    finally:
        if session is not None:
            session.close()


def media_probes(*, first_card=False):
    entry = media_entry("https://www.youtube.com/",sample="Big Buck Bunny Blender Foundation")
    results = entry.get("site_results",{})
    # An independent fixed control, never evidence of a click in the results.
    if all(r.get("http")==200 and r.get("redirected") is False and r.get("site_action")
           for r in (entry,results)):
        entry["watch_control"] = media_entry("https://www.youtube.com/watch?v=aqz-KE-bpKQ")
    private=media_entry("https://www.pornhub.com/",first_card=first_card)
    spotify=media_entry("https://open.spotify.com/")
    return {"youtube":entry,"pornhub":private,"spotify":spotify}


def probe_sites(sites):
    """Preserve the case list and report order without racing one HTTPS origin."""
    by_origin = {}
    jobs = [(s,m) for m in ("compatible","hybrid","strict") for s in sites]
    for i,job in enumerate(jobs):
        by_origin.setdefault(origin(job[0][1]),[]).append((i,job))

    def ordered(bucket):
        return [(i,probe(job)) for i,job in bucket]

    with ThreadPoolExecutor(max_workers=3) as pool:
        rows = [pair for group in pool.map(ordered,by_origin.values()) for pair in group]
    return [row for _,row in sorted(rows)]


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--report",type=Path)
    parser.add_argument("--tab-flows",action="store_true",
                        help="Also verify scripted heading links and test from home with a fresh cookie jar per town")
    parser.add_argument("--media-entry",action="store_true",help="Check media service entry pages without clicking")
    args = parser.parse_args()
    results = probe_sites(SITES)
    observe = partial(search_probe, structured=args.tab_flows)
    report = dict(utc=datetime.now(timezone.utc).isoformat(),results=results,municipal_search=observe(),
                  result_observer="original+scripted-headings" if args.tab_flows else "original")
    print("Municipal search",report["municipal_search"],flush=True)
    # Keep the original eight sites and direct result URL as separate measurements.
    towns = ["https://malmo.se/", "https://lund.se/", "https://helsingborg.se/", "https://ystad.se/"]
    with ThreadPoolExecutor(max_workers=2) as pool:
        report["municipal_forms"] = dict(zip(towns,pool.map(observe,towns)))
    for home, flow in report["municipal_forms"].items():
        print("Municipal form",home,flow,flush=True)
    search = report["municipal_search"]
    if args.tab_flows:
        inputs = {"https://www.trelleborg.se/":search, **report["municipal_forms"]}
        with ThreadPoolExecutor(max_workers=2) as pool:
            report["municipal_tabs"] = tabs = dict(zip(inputs,pool.map(partial(tab_probe,structured=True),inputs.items())))
        print("Homepage, search, article, Back, second search and distinct article:",
              sum(map(complete_search,tabs.values())), "of", len(tabs))
    event = os.environ.get("GITHUB_EVENT_PATH") if os.environ.get("GITHUB_EVENT_NAME")=="push" else None
    message=(json.loads(Path(event).read_text()).get("head_commit") or {}).get("message","") if event else ""
    if args.media_entry or "[media-probe]" in message:
        report["media_entry"] = media_probes(first_card="[media-probe]" in message and "[media-first]" in message)
        print("Media entry counts",report["media_entry"],flush=True)
    if args.report:
        args.report.write_text(json.dumps(report,indent=2,ensure_ascii=False)+"\n")
    for row in results:
        print("PASS" if row["passed"] else "FAIL",row["mode"],row["name"],row.get("check",row.get("error")),
              row.get("security",""),f"({row['seconds']}s)",row.get("fetch_observations") or "")
    if not complete_search(search):
        print("::warning::Municipal search flow incomplete. Inspect the separate search result.")
    internal_error = any(flow.get("error") in ("AttributeError","KeyError","IndexError","TypeError","UnboundLocalError","NameError")
                         for flow in [search, *report["municipal_forms"].values(), *report.get("municipal_tabs",{}).values()])
    sys.exit(0 if not internal_error and all(r["passed"] for r in results if r["mode"]=="compatible") else 1)
