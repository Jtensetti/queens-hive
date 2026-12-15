"""One advertised, same-origin HTML search for an empty document."""
import json
import re
import subprocess
from http.client import HTTPException
from time import monotonic
from urllib.parse import urljoin
from xml.etree import ElementTree

import transport

MIME = "application/opensearchdescription+xml"
NS = "{http://a9.com/-/spec/opensearch/1.1/}"
LIMIT = 32768


def advertised(tree, address):
    if tree.has_base:
        return
    for i,(_,tag,attrs,_) in enumerate(tree.dom):
        if tag!="link" or "search" not in attrs.get("rel","").lower().split():
            continue
        if attrs.get("type","").lower().strip()!=MIME or "integrity" in attrs:
            continue
        if [tree.nodes[j]["tag"] for j in tree.nodes[i]["path"][1:-1]] not in (["html","head"],["head"]):
            continue
        href = attrs.get("href","")
        if not href or len(href)>2048 or any(ord(c)<=32 for c in href) or "#" in href:
            continue
        try:
            url = urljoin(tree.base,href)
            if transport.origin(url)==transport.origin(address) and url!=address:
                return url
        except ValueError:
            continue


def _template(data, address, engine):
    text = data.decode("utf-8-sig")
    if len(data)>LIMIT or "<!" in text or "\0" in text or text.count("<")>256:
        return
    root = ElementTree.fromstring(text)
    if (root.tag!=NS+"OpenSearchDescription" or
            any((e.text or "").strip().lower()!="utf-8" for e in root.findall(NS+"InputEncoding"))):
        return
    for node in root.findall(NS+"Url"):
        if (node.get("type","").lower()!="text/html" or node.get("method","GET").upper()!="GET"
                or "results" not in node.get("rel","results").split() or len(node)):
            continue
        target = node.get("template","")
        base,_,query = target.partition("?")
        if (len(target)>2048 or not re.fullmatch(r"https://[A-Za-z0-9.-]+(?::[0-9]+)?/[A-Za-z0-9._~/-]*",base)
                or transport.origin(base)!=transport.origin(address)):
            continue
        params = query.split("&")
        if len(params)>16 or any(not re.fullmatch(r"[a-zA-Z0-9_.~-]+=[a-zA-Z0-9_.~%+{}?-]*",p) for p in params):
            continue
        pairs = [dict(key=k,value=v) for k,v in (p.split("=",1) for p in params)]
        answer = subprocess.run([engine.with_name("hive-commands")],input=json.dumps(pairs).encode(),
                                capture_output=True,check=True,timeout=1,env={})
        selected = json.loads(answer.stdout)
        if (isinstance(selected,str) and selected.count("{searchTerms}")==1 and
                not re.search(r"%(?![0-9a-f]{2})|%(?:0[0-9a-f]|1[0-9a-f]|7f)",selected,re.I)):
            return base+"?"+selected
        return


def discover(session, page):
    url = session.search_description
    if (not url or not page["scriptSizeLimit"] or page["httpStatus"]!=200 or session.block_js
            or not session.forms_allowed or session.address!=session.document_url or page["frames"]
            or session._frame_policy_blocked or session.tree.csp
            or any(p not in session.base_policies for p in session._frame_policies)
            or re.search("captcha|verify you are human|verifiera att du är|bekräfta att du är",page["title"],re.I)):
        return
    if session.has_csp and (not session.nonce_policy or
                            not session.nonce_policy.permits_url("connect-src",session.address,url)):
        return
    if any(r["kind"] in ("input","toggle") or r["kind"]=="image" and r["image"]
           or r["kind"] in ("image","text") and r["data"].strip() for r in page["runs"]):
        return
    if session.search_stage=="advertised":
        session.search_stage = "unavailable"
        try:
            reply = transport.fetch(url,session.mode,session.cafile,within=transport.origin(session.address),
                                    deadline=monotonic()+2,media_types=(MIME,),max_bytes=LIMIT,
                                    allow_redirects=False,raw_body=True)
            if reply.status==200 and reply.address==url and reply.media==MIME and isinstance(reply.body,bytes):
                session.search_stage = "unsupported"
                session.search_template = _template(reply.body,session.address,session.engine)
                if session.search_template:
                    session.search_stage = "ready"
        except (OSError,ValueError,HTTPException,ElementTree.ParseError,subprocess.SubprocessError):
            pass
    if session.search_template:
        page["siteSearchTemplate"] = session.search_template
