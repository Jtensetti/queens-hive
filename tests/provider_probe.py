"""Opt-in first-query HTML navigation. No script, subresource, cookie or arbitrary redirect."""
import argparse
from contextlib import closing
from datetime import datetime, timezone
import hashlib
from http.client import HTTPException
import json
import os
from pathlib import Path
import re
from unittest.mock import patch
from urllib.parse import quote, unquote, urlsplit

from real_sites import ROOT, Session, stage
import transport

PROVIDERS = {
    "Mojeek": "https://www.mojeek.com/search?q=",
    "Qwant": "https://www.qwant.com/?q=",
    "DuckDuckGo": "https://html.duckduckgo.com/html/?q=",
    "Google": "https://www.google.com/search?q=",
}
DIGEST = "e22b78c74c5ff2b02d4117d55819d8529a42378f352ed1ed2b0e8d91392a02f0"
ARTICLE = "https://www.trelleborg.se/uppleva-gora/bibliotek/"
WRAPPER = re.compile(r"https://(?:html\.)?duckduckgo\.com/l/\?uddg=([a-zA-Z0-9._%~-]+)(?:&rut=[a-fA-F0-9]{64})?")


def search_url(provider):
    data = Path(__file__).with_name("search-queries.sv.json").read_bytes()
    if hashlib.sha256(data).hexdigest() != DIGEST:
        raise RuntimeError("Locked query set changed")
    return PROVIDERS[provider] + quote(json.loads(data)["queries"][0], safe="")


class Stop(Exception):
    """Fixed outcome labels only. Never record addresses, body text or exception details."""


def document(address, report, name):
    # Admit a single wire request, including in the presence of HTTP redirects.
    # An HTML continuation requires a separate approved action in the caller.
    report["httpStatus"] = 0  # No response yet for this step.
    expected = urlsplit(address)
    exchange = transport._exchange
    sent = False

    def once(key, pool, target, method, body, *args):
        nonlocal sent
        if sent:
            raise Stop("redirect_not_followed")
        if (key[2:4] != (expected.hostname, None) or method != "GET" or body is not None
                or target != expected.path + ("?" + expected.query if expected.query else "")):
            raise Stop("outside_scope")
        sent = True
        reply = exchange(key, pool, target, method, body, *args)
        report["httpStatus"] = reply[1].status
        return reply

    engine = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
    with stage(report,name), patch.object(transport,"_exchange",once), patch.object(Session,"resources",return_value={}):
        with closing(Session(address,"compatible",engine,block_js=True)) as session:
            page = session.render()
            if page["address"] != address:
                raise Stop("unexpected_address")
            text = [r for r in page["runs"] if r["kind"]=="text" and r["data"].strip()]
            visible = " ".join([page["title"], *(r["data"] for r in text)]).casefold()
            # Inline markup can split a word. Keep the existing conservative
            # test too, even if the two text runs have no separating space.
            inline = "".join(r["data"] if r["kind"]=="text" else " " for r in page["runs"])
            notices = (" ".join(visible.split()), " ".join(inline.casefold().split()))
            if name in ("search","back"):
                report[name+"_links"] = len({r["href"] for r in text if r["href"].startswith("https://")})
            if any(word in notice for notice in notices for word in ("captcha","verify you are human","unusual traffic",
                    "verify that you are","automated queries","complete the following challenge",
                    "verifiera att du","bekräfta att du är")):
                raise Stop("verification_or_automation_block")
            if page["httpStatus"] != 200:
                raise Stop("http_error")
            return page, session.tree, text


def content_tags(tree, row):
    """Exclude navigation, search suggestions and hidden labels from evidence."""
    tags = set()
    for i in tree.nodes[row["node"]]["path"]:
        _, tag, attrs, _ = tree.dom[i]
        roles = attrs.get("role","").casefold().split()
        if (tag in ("nav","footer","form","button","menu","datalist") or
                attrs.get("aria-hidden","").strip().casefold()=="true" or
                any(role in ("navigation","contentinfo","menu","menubar","menuitem",
                             "listbox","option","combobox","button","search") for role in roles)):
            return set()
        tags.add(tag)
    return tags


def library_result(provider, tree, text):
    for row in text:
        if row["target"] != -1 or "bibliotek" not in row["data"].casefold():
            continue
        tags = content_tags(tree,row)
        if not (tags & {"h2","h3"}) or "a" not in tags or "header" in tags:
            continue
        href = row["href"]
        if href == ARTICLE:
            return href
        match = WRAPPER.fullmatch(href)
        if provider == "DuckDuckGo" and match and unquote(match[1]) == ARTICLE:
            return href
    raise Stop("no_verified_result")


def probe(provider):
    address = search_url(provider)
    report = dict(passed=False,stages_ms={})
    try:
        _, tree, text = document(address,report,"search")
        link = library_result(provider,tree,text)
        if link != ARTICLE:
            page, _, text = document(link,report,"intermediate")
            if page.get("continuation") != ARTICLE or not any(r["href"] == ARTICLE and r["target"] == -1 for r in text):
                raise Stop("no_verified_continuation")
        page, tree, text = document(ARTICLE,report,"article")
        article = [r for r in text if content_tags(tree,r)]
        heading = any(r["data"].strip().casefold()=="bibliotek" and
                      "h1" in content_tags(tree,r) for r in article)
        body = " ".join(r["data"] for r in article).casefold()
        if (not heading or "bibliotek" not in page["title"].casefold()
                or "anderslöv" not in body or "bokbuss" not in body):
            raise Stop("wrong_content")
        _, tree, text = document(address,report,"back")
        library_result(provider,tree,text)  # The same public target, even if a link token changed.
        report.update(passed=True,outcome="opened_and_returned")
    except Stop as exc:
        report["outcome"] = str(exc)
    except (OSError,ValueError,HTTPException) as exc:
        report["outcome"] = "http_error" if report.get("httpStatus",0)>=400 else type(exc).__name__
    if not report["passed"]:
        report["failed_stage"] = next(reversed(report["stages_ms"]))
    return report


if __name__=="__main__":
    parser = argparse.ArgumentParser(description=__doc__,allow_abbrev=False)
    parser.add_argument("--live",action="store_true",required=True)
    parser.add_argument("--report",type=Path,required=True)
    args = parser.parse_args()
    results = dict(utc=datetime.now(timezone.utc).isoformat(),queryIndex=0,querySetSHA256=DIGEST,
                   mode="compatible",scripts=False,subresources=False,providers={})
    for provider in PROVIDERS:
        row = results["providers"][provider] = probe(provider)
        print("Provider",provider,row,flush=True)
        args.report.write_text(json.dumps(results,indent=2)+"\n")
