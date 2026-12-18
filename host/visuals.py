"""Presentation hints for native painting of semantic HTML and inline CSS."""
import re
from styles import screen
import xml.etree.ElementTree as ET

URL = re.compile(r"""(?:^|;)\s*(background-image|mask-image)\s*:\s*url\(\s*['"]?([^'"()\s]+)['"]?\s*\)""",re.I)
COLOR = re.compile(r"(--[\w-]+)\s*:\s*(#[\da-fA-F]{6})\b")
SRCSET_WIDTH = re.compile(r"([^\s,]+)[ \t\r\n\f]+([1-9][0-9]{0,4})w")


def width_srcset(value):
    """Parse the bounded, unambiguous width-descriptor subset of srcset."""
    if not value or len(value)>16384 or value.lower().startswith("data:"):
        return None
    out = []
    for part in value.split(","):
        match = SRCSET_WIDTH.fullmatch(part.strip())
        if not match or len(match[1])>2048 or match[1].lower().startswith("data:"):
            return None
        out.append((int(match[2]),match[1]))
        if len(out)>32:
            return None
    return out if len({width for width,_ in out})==len(out) else None


_SLOT = re.compile(r"(?:(\((?:min|max)-width\s*:\s*[0-9.]+(?:px|em|rem)\))\s+)?([0-9]{1,5}(?:\.[0-9]{1,3})?)(px|vw)",re.I|re.ASCII)


def _width_candidate(attrs, width, cached):
    """Select an ordinary width candidate at 1x. Unsupported sizes default to 100vw."""
    variants = width_srcset(attrs["srcset"])
    if not variants:
        return None
    size = attrs.get("sizes","")
    slot = width
    if len(size)<=2048 and size.count(",")<32:
        for part in size.split(","):
            m = _SLOT.fullmatch(part.strip())
            if not m or (m[1] and not screen(m[1],width)):
                continue
            value = float(m[2]) * (width if m[3].lower()=="vw" else 100) / 100
            if 0 < value <= 16384:
                slot = value
                break
    # Once the document has no more image slots, keep an available
    # resolution of this source. Never switch art direction or try src.
    if cached is not None:
        variants = [item for item in variants if cached(item[1])] or variants
    candidates = sorted(variants)
    url = next((url for pixels,url in candidates if pixels>=slot),candidates[-1][1])
    return url,slot


_DENSITY = re.compile(r"([^\s,]{1,2048})(?:[ \t\r\n\f]+([0-9]{1,3}(?:\.[0-9]{1,3})?)x)?")


def responsive_source(attrs, width, *, image=True, cached=None):
    value = attrs.get("srcset","")
    if not value or len(value)>16384 or value.count(",")>=32:
        return None
    if value.rstrip().endswith("w"):
        return _width_candidate(attrs,width,cached)
    densities = {}
    for part in value.split(","):
        match = _DENSITY.fullmatch(part.strip())
        if not match or match[1].lower().startswith("data:"):
            return None
        scale = float(match[2] or 1)
        if not scale or scale in densities:
            return None
        densities[scale] = match[1]
    if image and (fallback := attrs.get("src","").strip()):
        densities.setdefault(1,fallback)
    chosen = min((d for d in densities if d>=1),default=max(densities))
    return densities[chosen],None


def picture_sources(tree, parent, width, supported, *, cached=None):
    """Keep the first matching source preceding each direct img, at 1x."""
    selected = None
    for i in tree.nodes[parent]["children"]:
        _,tag,attrs,_ = tree.dom[i]
        if tag=="img" and selected:
            yield i,selected
        if tag!="source" or selected:
            continue
        kind = attrs.get("type","").strip().lower()
        media = attrs.get("media","").strip()
        if (kind and kind not in supported) or len(media)>2048 or (media and not screen(media,width)):
            continue
        candidate = responsive_source(attrs,width,image=False,cached=cached)
        if candidate:
            selected = (candidate,attrs.get("width","").strip())


def svg_paths(data):
    """Only hand self-contained geometry to AppKit. No links, scripts, fonts or external resources."""
    if len(data)>262144 or b"<!" in data or b"\x00" in data:
        return None
    try:
        root = ET.fromstring(data.decode("utf8"))
        box = list(map(float,root.get("viewBox","").replace(","," ").split()))
        if root.tag.split("}")[-1]!="svg" or len(box)!=4 or not all(abs(n)<100000 for n in box) or min(box[2:])<=0:
            return None
    except (ValueError,ET.ParseError,LookupError):
        return None
    out = ET.Element("svg",xmlns="http://www.w3.org/2000/svg",viewBox=" ".join(map(str,box)),
                     width=str(round(600*box[2]/max(box[2:]))),height=str(round(600*box[3]/max(box[2:]))))
    fills = {}
    for el in root.iter():
        if el.tag.split("}")[-1]=="style":
            fills.update(re.findall(r"\.([\w-]+)\s*\{\s*fill:\s*(#[\da-fA-F]{3,8})",el.text or ""))
        kind = el.tag.split("}")[-1]
        keys = {"path":["d"], "rect":["x","y","width","height","rx","ry"],
                "polygon":["points"],"circle":["cx","cy","r"]}.get(kind)
        if not keys:
            continue
        shape = {k:el.get(k) for k in keys if k in el.attrib}
        if not shape or not all(re.fullmatch(r"[aAcChHlLmMqQsStTvVzZeE0-9.,+\s-]+",v) for v in shape.values()):
            continue
        fill = el.get("fill",fills.get(el.get("class"),"#000"))
        if not re.fullmatch(r"#[\da-fA-F]{3,8}",fill):
            continue
        ET.SubElement(out,kind,fill=fill,**shape)
    return ET.tostring(out) if len(out) else None


LABEL_PART = re.compile(r"[ \t\r\n\f]+|[^ \t\r\n\f]{1,120}")


def menu_text(children):
    for child in children:
        if isinstance(child,str):
            yield child
            continue
        _,tag,attrs,kids = child
        if ("hidden" in attrs or "inert" in attrs or (tag=="dialog" and "open" not in attrs) or
                attrs.get("aria-hidden","").lower()=="true" or
                tag in ("template","script","style","svg","iframe","object","canvas")):
            continue
        block = tag in ("div","p","li","section","h1","h2","h3","h4","h5","h6")
        if block or tag=="br":
            yield " "
        if tag=="img":
            yield attrs.get("alt","")
        yield from menu_text(kids)
        if block:
            yield " "


def menu_label(row):
    """Collapse source whitespace across inline markup without splitting words."""
    name = row[2].get("aria-label","").strip()
    if name:
        return name[:120]
    label = ""
    space = False
    for text in menu_text(row[3]):
        for match in LABEL_PART.finditer(text):
            if text[match.start()] in " \t\r\n\f":
                space = bool(label)
                continue
            label += (" " if space else "") + match[0]
            if len(label)>=120:
                return label[:120].rstrip()
            space = False
    return label.strip()


def canvas_background(nodes,runs):
    """Propagate a solid HTML root or first body fill to the whole viewport."""
    def child(parent,tag):
        return next((i for i in nodes[parent]["children"] if nodes[i]["tag"]==tag),None)

    root = child(0,"html")
    body = child(root or 0,"body")
    if root is None and body is None:
        return
    # The parser also accepts HTML without an explicit <html> tag. Never
    # promote a nested body, a hidden element or a second body to the canvas.
    colors = {r["node"]:r for r in runs if r.get("background") and r["node"] in (root,body)}
    source = root if root in colors else body
    if source not in colors:
        return
    if source==body and root is not None:
        style = nodes[root]["style"]
        if any(m[1].lower()=="background-image" for m in URL.finditer(style)):
            return
    opening = colors[source]
    opening["canvasColor"] = opening.pop("background")
    for run in runs:
        if run["node"]==source and run.get("backgroundEnd"):
            del run["backgroundEnd"]
            break


def decorate(session,runs):
    tree = session.tree
    nodes = tree.nodes
    canvas_background(nodes,runs)
    if not any(n["tag"]=="header" or "-image" in n["style"] for n in nodes):
        return {}
    colors = dict(COLOR.findall(" ".join(v for kind,v in tree.styles if kind=="text")[:400000]))
    primary = colors.get("--color-primary","#184d76")
    link = colors.get("--color-link","#125c9c")
    refs, masks, backgrounds, grids = {}, {}, {}, set()
    for i,n in enumerate(nodes):
        if "grid" in n["classes"] and any(c.startswith("grid-cols-") for c in n["classes"]):
            grids.add(i)
        match = URL.search(n["style"])
        if not match:
            continue
        if match[1].lower()=="background-image":
            backgrounds[i] = match[2]
        else:
            li = next((j for j in reversed(n["path"]) if nodes[j]["tag"]=="li"),None)
            if li is not None and nodes[li]["parent"] in grids:
                masks[li] = match[2]
    # Some responsive hero components keep a tiny background placeholder and
    # put one responsive image directly inside the same otherwise-empty
    # element. Painting both the placeholder container and its children makes
    # the photograph appear twice and separates the following controls from
    # their cover. Compact only this unambiguous shape: no direct text/content,
    # image container, an admitted fallback URL and either one entirely valid
    # width-descriptor srcset or explicit same-aspect responsive variants.
    # Other image siblings may be a gallery or layered artwork and are left
    # untouched.
    cover_children = {}
    covered_images = set()
    visible_images = {r["node"] for r in runs if r["kind"]=="image"}
    for parent in backgrounds:
        direct_children = nodes[parent]["children"]
        content = tree.dom[parent][3]
        if (not direct_children or len(direct_children)>32 or
                any(nodes[i]["tag"]!="img" for i in direct_children) or
                any(isinstance(row,str) and row.strip() for row in content)):
            continue
        children = [i for i in direct_children if i in visible_images]
        if not children:
            continue
        attrs = [tree.dom[i][2] for i in children]
        if len({a.get("alt","") for a in attrs})!=1 or any(not tree.images.get(str(i)) for i in children):
            continue
        candidates = []
        if len(direct_children)==1:
            variants = width_srcset(attrs[0].get("srcset",""))
            if variants is None:
                continue
            candidates.extend((width,0,variant,children[0]) for width,variant in variants)
        else:
            # A number of responsive components emit one img per container
            # width instead of srcset. Treat them as variants only when their
            # explicit geometry and accessible name prove they are the same
            # image, rather than a gallery or layered composition.
            if not attrs[0].get("alt","") or any(a.get("srcset","") for a in attrs):
                continue
            semantics = [{k:v for k,v in a.items()
                          if k=="role" or k=="title" or k.startswith("aria-")} for a in attrs]
            if any(row!=semantics[0] for row in semantics[1:]):
                continue
            dimensions = []
            for a in attrs:
                if not (re.fullmatch(r"[1-9][0-9]{0,4}",a.get("width","")) and
                        re.fullmatch(r"[1-9][0-9]{0,4}",a.get("height",""))):
                    break
                dimensions.append((int(a["width"]),int(a["height"])))
            if (len(dimensions)!=len(children) or len({w for w,_ in dimensions})!=len(children) or
                    len({tree.images[str(i)] for i in children})!=len(children)):
                continue
            ratio = dimensions[0][0]/dimensions[0][1]
            if any(abs(w/h-ratio)>0.01 for w,h in dimensions[1:]):
                continue
            candidates.extend((w,order,tree.images[str(i)],i)
                              for order,(i,(w,_)) in enumerate(zip(children,dimensions)))
        large = [row for row in candidates if row[0]>=session.width]
        chosen = min(large,key=lambda row:(row[0],row[1])) if large else \
                 max(candidates,key=lambda row:(row[0],-row[1]))
        cover_children[parent] = chosen[3],chosen[2]
        covered_images.update(children)
    # Only compact a site banner when it has a linked logo and navigation.
    headers = set()
    for i,n in enumerate(nodes):
        if n["tag"]=="img":
            for j in n["path"]:
                if nodes[j]["tag"]=="header" and any(nodes[k]["tag"]=="a" for k in n["path"]):
                    headers.add(j)
    forms = {nodes[j]["ref"] for j,n in enumerate(nodes) if n["tag"]=="input" and tree.dom[j][2].get("type")=="search"}
    used = set()
    groups = {}
    labels = {}
    for j,n in enumerate(nodes):
        if len(groups)>=12:
            break
        if n["tag"]!="button" or j in tree.inactive or not headers.intersection(n["path"]):
            continue
        attrs = tree.dom[j][2]
        target = attrs.get("aria-controls")
        parent = next((k for k,e in enumerate(nodes) if target and e["ident"]==target),None)
        if parent is None and attrs.get("aria-pressed")=="false":
            siblings = nodes[n["parent"]]["children"]
            at = siblings.index(j)
            if at+1<len(siblings):
                parent = siblings[at+1]
        if parent is not None and parent not in n["path"]:
            links = []
            for k,e in enumerate(nodes):
                if (parent not in e["path"] or e["tag"]!="a" or not e["href"] or e["hidden"] or
                        k in tree.template_content or k in tree.inactive):
                    continue
                if k not in labels:
                    labels[k] = menu_label(tree.dom[k])
                label = labels[k]
                href = session.resolve(e["href"])
                if label and href and len(href)<=2048:
                    links.append(dict(label=label,url=href))
                if len(links)>=48:
                    break
            if links:
                groups[j] = links
    for r in runs:
        # Scrolling and link hit testing still need the DOM mapping after decoration.
        i = r["node"]
        path = nodes[i]["path"]
        if r["kind"]=="image" and i in covered_images:
            # The selected real variant is painted by the parent's cover run;
            # every direct child must be suppressed to avoid duplicate paint.
            r.update(kind="skip",image="",target=-1,href="")
        if r["kind"]=="image":
            refs[str(i)] = tree.images.get(str(i),"")
        if i in backgrounds and i not in used and r["kind"]=="block":
            selected = cover_children.get(i)
            refs[str(i)] = selected[1] if selected is not None else backgrounds[i]
            alt = tree.dom[selected[0]][2].get("alt","") if selected is not None else r.get("data","")
            r.update(kind="image",image=str(i),visual="cover",data=alt)
            used.add(i)
        if r["kind"]=="input" and r["target"] in forms:
            r.update(visual="search",accent=primary)
        banner = next((j for j in path if j in headers),None)
        if banner is not None:
            r["banner"] = banner
            r["accent"] = primary
            if any(nodes[j]["tag"]=="nav" and nodes[j]["ident"] for j in path):
                r["visual"]="drawer"
            elif i not in tree.inactive and (button:=next((j for j in path if j in groups),None)) is not None:
                r["visual"]="toggle"
                if r["kind"]=="text" and r["data"].strip():
                    r["menu"]=groups[button]
        if r["kind"]!="text" or not r["href"] or not r["data"].strip():
            continue
        li = next((j for j in reversed(path) if j in masks),None)
        if li is None:
            continue
        if li not in used:
            used.add(li)
            refs[str(li)] = masks[li]
            r.update(visual="tile",image=str(li),accent=next(iter(dict(COLOR.findall(nodes[li]["style"])).values()),primary),
                     size="23px",color=link,indent=0)
        else:
            r.update(visual="description",color="#161616",indent=0)
    return refs

def inactive_search(tree,model):
    """Replace mutually exclusive script-only placeholder states with one factual notice."""
    candidates = set()
    for i,n in enumerate(tree.nodes):
        if n["tag"]=="input" and tree.dom[i][2].get("type")=="search":
            candidates.update(j for j in n["path"] if "-" in tree.nodes[j]["tag"])
    if not candidates:
        return
    results = {j for n in tree.nodes if n["tag"]=="template" for j in n["path"]
               if "results" in tree.dom[j][2].get("part","").split() and candidates.intersection(n["path"])}
    states = [i for i,n in enumerate(tree.nodes) if n["parent"] in results and "hidden" in n["classes"]
              and any(":state(" in cls for cls in n["classes"])]
    if not states:
        return
    for i in states:
        model["nodes"][i] = dict(model["nodes"][i],hidden=True)
    parents = {tree.nodes[i]["parent"] for i in states}
    atoms = []
    for atom in model["atoms"]:
        atoms.append(atom)
        if atom["kind"]=="open" and atom["node"] in parents:
            atoms.append(dict(kind="text",node=atom["node"],data="Sökresultaten kräver JavaScript som Queen’s Hive inte kan köra på den här sidan."))
    model["atoms"] = atoms
