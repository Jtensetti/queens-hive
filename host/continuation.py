"""Offer an explicit link for an otherwise blank, immediate redirect document."""
import re
from urllib.parse import urldefrag, urljoin
from transport import validate

REFRESH=re.compile(r"""0+(?:\.0+)?\s*;\s*url\s*=\s*(.+)""",re.I)


def refresh(tree, scripts_disabled):
    candidates=[]
    for i,(_,tag,attrs,_) in enumerate(tree.dom):
        if tag!="meta" or i in tree.template_content or attrs.get("http-equiv","").strip().lower()!="refresh":
            continue
        ancestors={tree.dom[k][1] for k in tree.nodes[i]["path"]}
        if ancestors & {"iframe","object","svg","math"} or ("noscript" in ancestors and not scripts_disabled):
            continue
        match=REFRESH.fullmatch(attrs.get("content","").strip())
        if not match:
            return None
        ref=match[1].strip()
        if len(ref)>1 and ref[0] in ("'",'"') and ref[0]==ref[-1]:
            ref=ref[1:-1]
        candidates.append(ref)
    return candidates[0] if len(candidates)==1 else None


def offer(tree, address, runs, replacement, scripts_disabled):
    # A page with visible content (including a challenge) stays as authored.
    if any(r["kind"] in ("input","image") or r["data"].strip() for r in runs):
        return None
    ref=replacement if replacement is not None else refresh(tree,scripts_disabled)
    if not isinstance(ref,str) or not ref or len(ref)>8192 or any(c.isspace() or ord(c)<32 for c in ref):
        return None
    try:
        target=urljoin(tree.base,ref)
        parts=validate(target)
        if urldefrag(target).url==urldefrag(address).url or not re.fullmatch(r"[a-zA-Z0-9._:\[\]-]+",parts.netloc):
            return None
    except ValueError:
        return None
    # A real link, never an automatic fetch or a synthetic script event.
    runs.append(dict(node=0,kind="text",data="Fortsätt till "+parts.netloc,href=target,target=-1,
                     color="",size="17px",bold=False,italic=False,mono=False,pre=False,
                     anchor="",indent=0,align="start",family="",image="",tracks=[]))
    return target
