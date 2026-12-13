"""Diagnose the first public search hit without serializing DOM text, IDs or URLs."""
from itertools import islice
import re

from styles import _declarations, blocks, selector_list, solid_color


def hit_colors(session,page,hit):
    """Report actual ancestor fills and candidate CSS palette references separately.

    Candidate rules are limited to simple selectors on the ancestor path. A
    selector may lose in the cascade. The fills come from the layout runs.
    """
    tree = session.tree
    path = tree.nodes[hit["node"]]["path"]
    selectors = {":root","html:root"}
    for index in path:
        node = tree.nodes[index]
        selectors.add(node["tag"])
        for name in node["classes"]:
            selectors.update(("."+name,node["tag"]+"."+name))
    fills = [r["background"] for r in page["runs"] if r["node"] in path and r.get("background")]
    report = dict(fills=fills, foreground=solid_color(hit["color"]))
    # Record only flat color tokens and palette dependency names, never the
    # full stylesheet or the matching selector. Scope is an ordinal.
    css = "\n".join(v if kind=="text" else session.sheets.get(v,"") for kind,v in tree.styles)
    rules = blocks(re.sub(r"/\*.*?\*/","",css[:2_000_000],flags=re.S),session.width)
    declarations = []
    for order,(header,body) in enumerate(islice(rules,24001)):
        if not any(s.strip() in selectors for s in selector_list(header)):
            continue
        for part in _declarations(body):
            key,_,value = part.partition(":")
            key = key.strip()
            if key not in ("background","background-color","color") and not re.fullmatch(r"--[a-zA-Z-]{1,60}",key):
                continue
            if len(value)>256:
                continue
            # Include references in nested fallbacks without copying arbitrary
            # property values, URL arguments or fallback strings.
            refs = re.findall(r"var\(\s*(--[a-zA-Z-]{1,60})\s*[,)]",value)
            if refs or solid_color(value):
                declarations.append((order,key,refs or [solid_color(value)]))
    names = {"background","background-color","color"}
    for _ in range(4):
        names.update(ref for _,name,refs in declarations if name in names for ref in refs)
    report["palette_candidates"] = [d for d in declarations if d[1] in names][:48]
    return report
