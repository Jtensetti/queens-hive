"""Turn HTML tokens into a bounded element tree and ordered events for Bee."""
from html.parser import HTMLParser
import re
from styles import prepare, properties, AUTO
from urllib.parse import urljoin

VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
P_END = frozenset("address article aside blockquote div dl fieldset footer form h1 h2 h3 h4 h5 h6 header hr main nav ol p pre section table ul".split())


BREAKPOINTS = {"":0, "sm":640, "md":768, "lg":1024, "xl":1280, "2xl":1536}
GRID_UTILITY = re.compile(r"(?:(sm|md|lg|xl|2xl):)?grid-cols-([1-9]|1[0-2])")


class PageTooLarge(ValueError):
    pass


class Document(HTMLParser):
    def __init__(self, address):
        super().__init__(convert_charrefs=True)
        self.base = address
        self.has_base = False
        self.nodes = []
        self.dom = []
        self.csp = False
        self.atoms = []
        self.stack = []
        self.styles = []
        self.images = {}
        # Keep template descendants for the JS parser without activating resources or controls.
        self.template_content = set()
        self.form_values = {}
        self.titles = []
        self.cost = 0
        self.counters = {}
        self.start("document", {})

    def start(self, tag, attrs, ref=None, listener=False, value=None):
        if len(self.nodes) >= 10_000 or len(self.stack) >= 64:
            raise PageTooLarge("Document exceeds the element or nesting limit.")
        self.cost += len(self.stack) + 1
        if self.cost > 100_000:
            raise PageTooLarge("Document exceeds the ancestry budget.")
        number = 0
        if tag == "ol":
            self.counters[len(self.nodes)] = self.integer(attrs.get("start"), 1)
        elif tag == "li":
            for parent in reversed(self.stack):
                if self.nodes[parent]["tag"] == "ul":
                    break
                if parent in self.counters:
                    number = self.integer(attrs.get("value"), self.counters[parent])
                    self.counters[parent] = number + 1
                    break
        index = len(self.nodes)
        parent = self.stack[-1] if self.stack else -1
        ref = index if ref is None else ref
        row = [ref, tag, attrs, []]
        if parent >= 0:
            if parent in self.template_content or self.dom[parent][1]=="template":
                self.template_content.add(index)
            self.dom[parent][3].append(row)
            self.nodes[parent]["children"].append(index)
        self.dom.append(row)
        self.stack.append(index)
        editable = index not in self.template_content and tag == "input" and attrs.get("type","text").lower() in ("text","search","email","password","url","tel") and "disabled" not in attrs and "readonly" not in attrs
        self.nodes.append(dict(editable=editable, tag=tag, ident=attrs.get("id", ""), classes=attrs.get("class", "").split()[:64],
                               style=attrs.get("style", "")[:4096], href=attrs.get("href", ""),
                               hidden="hidden" in attrs, ordinal=number, ref=ref, listener=listener,
                               parent=parent, children=[], path=self.stack.copy()))
        if tag == "input" and value is not None:
            self.form_values[ref] = value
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
                return
            if tag in tags:
                while len(self.stack) > pos:
                    self.pop()
                return

    def handle_starttag(self, tag, pairs):
        # Keep the first occurrence of a duplicate without reversing DOM order.
        attrs = {}
        for key, value in pairs:
            attrs.setdefault(key, value or "")
        if tag in P_END:
            self.close_nearest({"p"}, {"table", "body"})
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
        self.note(tag, attrs)
        self.start(tag, attrs)
        if tag in VOID:
            self.pop()

    def note(self, tag, attrs):
        if tag == "meta" and attrs.get("http-equiv", "").strip().lower() == "content-security-policy":
            self.csp = True
        if self.stack[-1] in self.template_content or self.dom[self.stack[-1]][1]=="template":
            return
        if tag == "link" and "stylesheet" in attrs.get("rel", "").lower().split() and attrs.get("href"):
            if attrs.get("media", "").strip().lower() in ("", "all", "screen"):
                self.styles.append(("url", attrs["href"]))
        if tag == "base" and attrs.get("href") and not self.has_base:
            self.base = urljoin(self.base, attrs["href"])
            self.has_base = True

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag != "document":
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
            doc.start(tag, attrs, ref, listener, value)
            if tag == "noscript":
                doc.nodes[-1]["hidden"] = True
            for child in kids:
                add(child)
            doc.pop()

        doc.nodes[0]["listener"] = snapshot.get("rootClick") is True
        for row in snapshot["tree"]:
            add(row)
        return doc

    def finish(self, sheets=None, width=1280):
        self.close()
        while len(self.stack) > 1:
            self.pop()
        sheets = sheets or {}
        parts = [v if kind == "text" else sheets.get(v, "") for kind, v in self.styles]
        css, self.responsive = prepare("\n".join(parts),self.nodes,width)
        nodes = self.nodes.copy()
        for i,node in enumerate(self.nodes):
            attrs = self.dom[i][2]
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
                nodes[i] = dict(node,style=f"-qh-display:grid;-qh-columns:{columns};-qh-gap:12px;"+node["style"])
                for child in node["children"]:
                    item = nodes[child]
                    if item["tag"]=="li" and "display" not in item["style"]:
                        nodes[child] = dict(item,style="-qh-display:inline;"+item["style"])
        return dict(nodes=nodes, atoms=self.atoms, css=css)
