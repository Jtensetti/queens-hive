"""Diagnose the first public search hit without serializing DOM text, IDs or URLs."""
from itertools import islice
import re

from styles import blocks, selector_list, solid_color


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
        for match in re.finditer(r"(?:^|;)\s*(background(?:-color)?|--[a-zA-Z-]{1,60})\s*:\s*"
                                 r"(#[a-fA-F0-9]{3,6}|var\(\s*--[a-zA-Z-]{1,60}\s*\))\s*(?=;|$)",body):
            declarations.append((order,*match.groups()))
    names = {"background","background-color"}
    for _ in range(4):
        names.update(value[4:-1].strip() for _,name,value in declarations
                     if name in names and value.startswith("var("))
    report["palette_candidates"] = [d for d in declarations if d[1] in names][:48]
    return report
