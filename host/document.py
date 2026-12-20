"""Turn HTML tokens into a bounded element tree and ordered events for Bee."""
from html.parser import HTMLParser
import re
from styles import (prepare, properties, inline_backgrounds, inline_font_sizes,
                    layout_style, solid_color, AUTO)
from urllib.parse import urljoin

VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
P_END = frozenset(("address article aside blockquote center dd details dialog dir div dl dt fieldset "
                   "figcaption figure footer form h1 h2 h3 h4 h5 h6 header hgroup hr li listing main "
                   "menu nav ol p pre search section summary table ul").split())
# HTML button scope plus the isolated subtrees of this parser. Paragraph
# recovery must never move scripts out of an inert or foreign ancestor.
P_SCOPE = frozenset(("applet body button caption html marquee object table td template th "
                     "iframe math noscript svg").split())
INERT_STYLE_TAGS = frozenset(("iframe","noscript","svg","math","object","template"))


BREAKPOINTS = {"":0, "sm":640, "md":768, "lg":1024, "xl":1280, "2xl":1536}
GRID_UTILITY = re.compile(r"(?:(sm|md|lg|xl|2xl):)?grid-cols-([1-9]|1[0-2])")


# Only the display variants of these utility classes are interpreted. No
# selector, declaration or class name is interpolated from script state.
STATE_DISPLAY = re.compile(r"(group-\[|\[&)(:[^\[\]]+)\]:(block|inline|inline-block|grid|flex|hidden)")
STATE_NAME = re.compile(r"[A-Za-z_-][A-Za-z0-9_-]{0,63}")
STATE_FN = re.compile(r":(state|where|is|not)\(")


def matches_state(source, states):
    """Match a conjunction of :state() and bounded selector lists, or reject it whole."""
    pos = 0

    def chain(depth):
        nonlocal pos
        if depth > 5:
            raise ValueError
        start = pos
        result = True
        while fn := STATE_FN.match(source,pos):
            pos = fn.end()
            if fn[1] == "state":
                name = STATE_NAME.match(source,pos)
                if not name:
                    raise ValueError
                pos = name.end()
                match = name[0] in states
            else:
                match = chain(depth+1)
                while source.startswith(",",pos):
                    pos += 1
                    match = chain(depth+1) or match
                if fn[1] == "not":
                    match = not match
            if not source.startswith(")",pos):
                raise ValueError
            pos += 1
            result = result and match
        if pos == start:
            raise ValueError
        return result

    try:
        matched = chain(0)
        return matched if pos == len(source) else None
    except ValueError:
        return None


def state_displays(nodes, by_ref, css):
    # Synthetic classes exist only on copies in the layout model. A matched
    # state variant outranks .hidden, but IDs and inline declarations still win.
    markers = {}
    occupied = {name for n in nodes for name in n["classes"]}
    for i,node in enumerate(nodes):
        if node["hidden"]:
            continue
        variant = None
        scoped = False
        for token in node["classes"]:
            if len(token)>256 or ":state(" not in token:
                continue
            rule = STATE_DISPLAY.fullmatch(token)
            if not rule:
                continue
            owner = node if rule[1]=="[&" else next(
                (nodes[j] for j in reversed(node["path"][:-1]) if "group" in nodes[j]["classes"]),None)
            if not owner or owner["ref"] not in by_ref:
                continue
            active = matches_state(rule[2], by_ref[owner["ref"]])
            if active is not None:
                scoped = True
                if active:
                    variant = "none" if rule[3]=="hidden" else rule[3]
        if variant:
            if variant not in markers:
                name = "-qh-state-" + variant
                while name in occupied:
                    name += "-"
                markers[variant] = name
                css += f".{name}.{name}{{display:{variant}}}"
            nodes[i] = dict(node,classes=[*node["classes"],markers[variant]])
        elif scoped and "hidden" in node["classes"]:
            # When the framework CSS isn't available, retain the default utility.
            nodes[i] = dict(node, style="-qh-display:none;"+node["style"])
    return css


class PageTooLarge(ValueError):
    pass


class Document(HTMLParser):
    def __init__(self, address):
        super().__init__(convert_charrefs=True)
        self.base = address
        self.has_base = False
        self.html_doctype = False
        self.nodes = []
        self.dom = []
        self.csp = False
        self.ineligible_nonces = set()
        self.atoms = []
        self.stack = []
        self.styles = []
        # Preserve the parser-time element contract separately from the broad
        # legacy style list.  The host uses this only to decide whether an
        # external sheet may enter its credentialless CORS path.
        self.cors_style_links = []
        self.images = {}
        # Keep template descendants for the JS parser without activating resources or controls.
        self.template_content = set()
        # Native hit testing is separate from successful form controls. A field
        # in an inert panel can still contribute its value to an active form.
        self.inactive = set()
        self.component_states = {}
        self.form_values = {}
        self.video_muted = {}
        self.ids = {}
        self.toggles = {}
        self.mixed_inputs = set()
        self.titles = []
        self.cost = 0
        self.counters = {}
        self.style_projection = None
        self.start("document", {})

    def start(self, tag, attrs, ref=None, listener=False, value=None, *, popover_open=False):
        if len(self.nodes) >= 10_000 or len(self.stack) >= 64:
            raise PageTooLarge("Document exceeds the element or nesting limit.")
        self.cost += len(self.stack) + 1
        if self.cost > 100_000:
            raise PageTooLarge("Document exceeds the ancestry budget.")
        number = 0
        if tag in ("ol","ul"):
            self.counters[len(self.nodes)] = self.integer(attrs.get("start"), 1) if tag=="ol" else 1
        elif tag == "li":
            for parent in reversed(self.stack):
                if parent in self.counters:
                    number = self.counters[parent]
                    if self.nodes[parent]["tag"] == "ol":
                        number = self.integer(attrs.get("value"), number)
                    self.counters[parent] = number + 1
                    break
        index = len(self.nodes)
        parent = self.stack[-1] if self.stack else -1
        closed = tag=="dialog" and "open" not in attrs
        if closed or "inert" in attrs or parent in self.inactive:
            self.inactive.add(index)
        ref = index if ref is None else ref
        row = [ref, tag, attrs, []]
        if parent >= 0:
            if parent in self.template_content or self.dom[parent][1]=="template":
                self.template_content.add(index)
            self.dom[parent][3].append(row)
            self.nodes[parent]["children"].append(index)
        self.dom.append(row)
        self.stack.append(index)
        editable = False
        if index not in self.template_content:
            if attrs.get("id"):
                self.ids.setdefault(attrs["id"],index)
            if tag=="input":
                kind = attrs.get("type","text").lower()
                if kind in ("checkbox","radio"):
                    self.toggles[index] = kind
                elif kind in ("text","search","email","password","url","tel"):
                    editable = "disabled" not in attrs and "readonly" not in attrs
        self.nodes.append(dict(editable=editable, tag=tag, ident=attrs.get("id", ""), classes=attrs.get("class", "").split()[:64],
                               style=layout_style(attrs.get("style", "")), href=attrs.get("href", ""),
                               hidden=closed or "hidden" in attrs or ("popover" in attrs and not popover_open),
                               ordinal=number, ref=ref, listener=listener or (
                                   tag=="button" and "popovertarget" in attrs),
                               parent=parent, children=[], path=self.stack.copy()))
        if tag == "input" and value is not None:
            self.form_values[ref] = value
        if tag in ("audio", "video") and value is not None:
            if value not in ("muted", "audible"):
                raise ValueError("Invalid live media state.")
            self.video_muted[index] = value=="muted"
        if tag == "img" and attrs.get("src") and index not in self.template_content:
            self.images[str(self.stack[-1])] = attrs["src"]
        content = (attrs.get("value", "") if value is None else value) if editable else ""
        self.atom("open", attrs.get("alt", "") if tag == "img" else content)
        if tag=="input" and attrs.get("type","").lower()=="submit":
            self.atom("text",attrs.get("value","Skicka"))

    @staticmethod
    def integer(value, default):
        try:
            return int(value) if value and len(value) <= 9 else default
        except ValueError:
            return default

    def atom(self, kind, data=""):
        if len(self.atoms) >= 36_000:
            raise PageTooLarge("Document exceeds the rendering budget.")
        self.atoms.append(dict(kind=kind, data=data, node=self.stack[-1]))

    def pop(self):
        self.atom("close")
        self.stack.pop()

    def close_nearest(self, tags, stops):
        for pos in range(len(self.stack) - 1, 0, -1):
            tag = self.nodes[self.stack[pos]]["tag"]
            if tag in stops or (tag == "template" and tag not in tags):
                return False
            if tag in tags:
                while len(self.stack) > pos:
                    self.pop()
                return True
        return False

    def handle_decl(self, decl):
        # Distinguish the usual HTML doctype from a missing doctype for
        # table starts. This does not classify historical public identifiers.
        if len(self.nodes)==1 and re.match(r"doctype\s+html(?:\s|$)",decl,re.I):
            self.html_doctype = True

    def handle_starttag(self, tag, pairs):
        # Keep the first occurrence of a duplicate without reversing DOM order.
        attrs = {}
        for key, value in pairs:
            attrs.setdefault(key, value or "")
        if tag in P_END and (tag!="table" or self.html_doctype):
            self.close_nearest({"p"}, P_SCOPE)
        if tag == "li":
            self.close_nearest({"li"}, {"ol", "ul"})
        # Optional end tags must not turn adjacent cells or definitions into nested trees.
        if tag in ("dt","dd"):
            self.close_nearest({"dt","dd"}, {"dl"})
        elif tag in ("td","th"):
            self.close_nearest({"td","th"}, {"tr","table"})
        elif tag == "tr":
            self.close_nearest({"tr"}, {"table","thead","tbody","tfoot"})
        elif tag in ("thead","tbody","tfoot"):
            self.close_nearest({"thead","tbody","tfoot"}, {"table"})
        elif tag in ("option","optgroup"):
            self.close_nearest({"option"}, {"select","datalist","optgroup"})
            if tag == "optgroup":
                self.close_nearest({"optgroup"}, {"select"})
        if tag == "body":
            self.close_nearest({"head"}, {"html"})
        if tag=="script" and ("nonce" in attrs or "integrity" in attrs or "src" not in attrs):
            # Check the raw attribute list, before duplicate names disappear.
            if len(attrs)!=len(pairs) or any(
                    re.search(r"<(?:script|style|link)", part, re.I)
                    for key,value in pairs for part in (key,value or "")):
                self.ineligible_nonces.add(len(self.dom))
        self.note(tag, attrs)
        self.start(tag, attrs)
        if tag in VOID:
            self.pop()

    def note(self, tag, attrs):
        if self.stack[-1] in self.template_content or self.dom[self.stack[-1]][1]=="template":
            return
        if tag == "meta" and attrs.get("http-equiv", "").strip().lower() == "content-security-policy":
            self.csp = True
        if tag == "link" and "stylesheet" in attrs.get("rel", "").lower().split() and attrs.get("href"):
            if attrs.get("media", "").strip().lower() in ("", "all", "screen"):
                self.styles.append(("url", attrs["href"]))
                active = not any(self.nodes[parent]["tag"] in INERT_STYLE_TAGS
                                 for parent in self.stack)
                if active:
                    rel = attrs.get("rel","").lower().split()
                    kind = attrs.get("type","")
                    credentials = attrs.get("crossorigin","").strip().lower()
                    safe = ("disabled" not in attrs and "alternate" not in rel and
                            "integrity" not in attrs and
                            ("crossorigin" not in attrs or credentials in ("","anonymous")) and
                            (not kind or kind.isascii() and
                             kind.strip(" \t\r\n\f").lower()=="text/css") and
                            len(attrs["href"])<=8192)
                    self.cors_style_links.append((attrs["href"],safe))
        if tag == "base" and "href" in attrs and not self.has_base:
            self.has_base = True
            try:
                self.base = urljoin(self.base, attrs["href"])
            except ValueError:
                # An unusable first base still precludes any later base.
                pass

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag=="p":
            # An unmatched </p> in body inserts and immediately closes an
            # empty paragraph. Do this only for tokens, never DOM snapshots.
            if not self.close_nearest({"p"}, P_SCOPE) and self.dom[self.stack[-1]][1] not in (
                    "template","head","iframe","noscript","svg","math","select","option","optgroup"):
                self.start("p", {})
                self.pop()
        elif tag != "document":
            self.close_nearest({tag}, set())

    def handle_data(self, data):
        self.dom[self.stack[-1]][3].append(data)
        tags = [self.nodes[i]["tag"] for i in self.stack]
        if "template" in tags:
            return
        if "style" in tags:
            self.styles.append(("text", data))
        elif "title" in tags:
            self.titles.append(data)
        elif not any(t in tags for t in ("script", "head")):
            self.atom("text", data)

    @classmethod
    def from_snapshot(cls, address, snapshot):
        if not isinstance(snapshot, dict) or not isinstance(snapshot.get("tree"), list):
            raise ValueError("Invalid DOM snapshot.")
        doc = cls(address)
        seen = set()
        showing = snapshot.get("openPopovers",[])
        if (not isinstance(showing,list) or len(showing)>10000 or
                not all(type(ref) is int and 0<ref<=2**31 for ref in showing)):
            raise ValueError("Invalid popover state.")
        if len(set(showing))!=len(showing):
            raise ValueError("Duplicate popover state.")
        showing = set(showing)

        def add(row):
            if isinstance(row, str):
                doc.handle_data(row)
                return
            if not isinstance(row, list) or len(row) != 6:
                raise ValueError("Invalid DOM node.")
            ref, tag, attrs, kids, listener, value = row
            if (type(ref) is not int or not 0 < ref <= 2**31 or ref in seen or
                not isinstance(tag, str) or not re.fullmatch(r"[a-zA-Z][\w:.-]*", tag) or
                not isinstance(attrs, dict) or not all(isinstance(v, str) for v in attrs.values()) or
                not isinstance(kids, list) or type(listener) is not bool or not (value is None or isinstance(value, str))):
                raise ValueError("Invalid DOM node data.")
            seen.add(ref)
            doc.note(tag, attrs)
            doc.start(tag, attrs, ref, listener, value, popover_open=ref in showing)
            if ref in showing and "popover" in attrs:
                showing.remove(ref)
            if tag == "noscript":
                doc.nodes[-1]["hidden"] = True
            for child in kids:
                add(child)
            doc.pop()

        doc.nodes[0]["listener"] = snapshot.get("rootClick") is True
        for row in snapshot["tree"]:
            add(row)
        if showing:
            raise ValueError("Unknown open popover.")
        mixed = snapshot.get("mixedInputs",[])
        if (not isinstance(mixed,list) or len(mixed)>len(seen) or
                any(type(ref) is not int or ref not in seen for ref in mixed)):
            raise ValueError("Invalid indeterminate controls.")
        doc.mixed_inputs = set(mixed)
        states = snapshot.get("states",{})
        if not isinstance(states,dict) or len(states)>10000:
            raise ValueError("Invalid element states.")
        for ref in seen:
            if str(ref) not in states:
                continue
            values = states[str(ref)]
            if not isinstance(values,list) or len(values)>128 or not all(isinstance(v,str) for v in values):
                raise ValueError("Invalid element state list.")
            doc.component_states[ref] = {v for v in values if STATE_NAME.fullmatch(v)}
        return doc

    def finish(self, sheets=None, width=1280, *, custom_css="", style_entries=None,
               allow_style_attributes=True, style_probe=False):
        self.close()
        while len(self.stack) > 1:
            self.pop()
        sheets = sheets or {}
        entries = self.styles if style_entries is None else style_entries
        parts = [v if kind == "text" else sheets.get(v, "") for kind, v in entries]
        palette = {}
        background_hints = {}
        self.top_margins = {}
        wrapping = {}
        nodes = self.nodes.copy()
        if not allow_style_attributes:
            # CSP must apply before CSS preparation: blanking declarations
            # after prepare() would still let forbidden geometry influence
            # wrapping, visibility and the page's observable layout.
            nodes = [dict(node,style="") for node in nodes]
        root = next(((i,self.dom[i][2]) for i in nodes[0]["children"] if nodes[i]["tag"]=="html"),None)
        projection = {} if style_probe else None
        css, self.responsive = prepare("\n".join(parts),nodes,width,palette,self.top_margins,wrapping,
                                       root=root,custom_css=custom_css,projection=projection)
        self.style_projection = projection
        for i,node in enumerate(nodes):
            attrs = self.dom[i][2]
            # Reuse Bee's input geometry and CSS visibility. Do not copy the
            # control's submission value into a text field or an atom.
            if i in self.toggles:
                nodes[i] = dict(node,editable=True)
            # Provide readable fallback tracks for navigation lists and utility grids
            # when framework sheets are absent or exceed the document budget.
            columns = ""
            if "grid" in node["classes"]:
                priority = -1
                for token in node["classes"]:
                    utility = GRID_UTILITY.fullmatch(token)
                    if utility:
                        threshold = BREAKPOINTS[utility[1] or ""]
                        self.responsive |= threshold > 0
                        if priority <= threshold <= width:
                            priority = threshold
                            columns = f"repeat({utility[2]},1fr)"
                        continue
                    spec = token.removeprefix("grid-cols-[").removesuffix("]")
                    if priority <= 0 and AUTO.fullmatch(spec):
                        columns = properties("grid-template-columns:"+spec,{},max(240,width-80))["grid-template-columns"]
                        priority = 0
            if node["tag"] == "ul" and len(node["children"])>1 and (
                    attrs.get("role") in ("menu","menubar") or
                    any(self.nodes[n]["tag"] in ("nav","header","footer") for n in node["path"])):
                count = min(8,len(node["children"]),max(1,width//180))
                columns = columns or f"repeat({count},1fr)"
            if columns and "display" not in node["style"] and "grid-template-columns" not in node["style"]:
                self.responsive = True
                nodes[i] = dict(nodes[i],style=f"-qh-display:grid;-qh-columns:{columns};-qh-gap:12px;"+node["style"])
                for child in node["children"]:
                    item = nodes[child]
                    if item["tag"]=="li" and "display" not in item["style"]:
                        nodes[child] = dict(item,style="-qh-display:inline;"+item["style"])
            elif i in wrapping and not columns:
                nodes[i] = dict(nodes[i],style=f"-qh-columns:repeat({wrapping[i]},1fr);"+node["style"])
            # Legacy HTML colors are presentational hints, below author CSS.
            # Keep their provenance outside the author-controlled style text,
            # and accept only the elements and opaque colors defined by HTML.
            if (node["tag"] in ("body","table","tr","td","th") and
                    "bgcolor" in attrs and (color := solid_color(attrs["bgcolor"]))):
                background_hints[str(i)] = color
            if node["tag"] in ("img","video"):
                # HTML dimensions are presentational hints, below author CSS.
                video = node["tag"]=="video"
                for dimension in (("width","height") if video else ("width",)):
                    hint = attrs.get(dimension,"").strip()
                    if re.fullmatch(r"[0-9]{1,5}",hint) and (0 if video else 1) <= int(hint) <= 16384:
                        nodes[i] = dict(nodes[i],style=f"-qh-media-{dimension}:{int(hint)}px;"+nodes[i]["style"])
            if node["tag"] in ("td","th"):
                # Bee owns table layout; the host only preserves bounded HTML-only hints.
                if "colspan" in attrs or "rowspan" in attrs:
                    nodes[i] = dict(nodes[i],style="-qh-table-span:1;"+nodes[i]["style"])
                hint = attrs.get("width","").strip()
                if re.fullmatch(r"[0-9]{1,5}",hint) and 1 <= int(hint) <= 16384:
                    nodes[i] = dict(nodes[i],style=f"-qh-cell-width:{int(hint)}px;"+nodes[i]["style"])
                elif re.fullmatch(r"[0-9]{1,3}%",hint) and 1 <= int(hint[:-1]) <= 100:
                    nodes[i] = dict(nodes[i],style=f"-qh-cell-width:{int(hint[:-1])}%;"+nodes[i]["style"])
            if nodes[i]["style"]:
                style, fluid = inline_font_sizes(nodes[i]["style"],width)
                self.responsive |= fluid
                style = inline_backgrounds(style)
                if style != nodes[i]["style"]:
                    nodes[i] = dict(nodes[i],style=style)
        if self.component_states:
            css = state_displays(nodes,self.component_states,css)
        if background_hints:
            palette["html-backgrounds"] = background_hints
        return dict(nodes=nodes, atoms=self.atoms, css=css, palette=palette)
