"""Turn HTML tokens into a bounded element tree and ordered events for Bee."""
from html.parser import HTMLParser
import re
from urllib.parse import urljoin

VOID = frozenset("area base br col embed hr img input link meta param source track wbr".split())
P_END = frozenset("address article aside blockquote div dl fieldset footer form h1 h2 h3 h4 h5 h6 header hr main nav ol p pre section table ul".split())


class PageTooLarge(ValueError):
    pass


class Document(HTMLParser):
    def __init__(self, address):
        super().__init__(convert_charrefs=True)
        self.base = address
        self.has_base = False
        self.nodes = []
        self.atoms = []
        self.stack = []
        self.styles = []
        self.images = {}
        self.titles = []
        self.cost = 0
        self.counters = {}
        self.start("document", {})

    def start(self, tag, attrs):
        if len(self.nodes) >= 5000 or len(self.stack) >= 64:
            raise PageTooLarge("Document exceeds the element or nesting limit.")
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
        self.stack.append(len(self.nodes))
        self.nodes.append(dict(tag=tag, ident=attrs.get("id", ""), classes=attrs.get("class", "").split()[:64],
                               style=attrs.get("style", "")[:4096], href=attrs.get("href", ""),
                               hidden="hidden" in attrs, ordinal=number))
        if tag == "img" and attrs.get("src"):
            self.images[str(self.stack[-1])] = attrs["src"]
        self.atom("open", attrs.get("alt", "") if tag == "img" else "")

    @staticmethod
    def integer(value, default):
        try:
            return int(value) if value and len(value) <= 9 else default
        except ValueError:
            return default

    def atom(self, kind, data=""):
        self.cost += len(self.stack)
        if self.cost > 100_000 or len(self.atoms) >= 16000:
            raise PageTooLarge("Document exceeds the rendering budget.")
        self.atoms.append(dict(kind=kind, data=data, path=self.stack.copy()))

    def pop(self):
        self.atom("close")
        self.stack.pop()

    def close_nearest(self, tags, stops):
        for pos in range(len(self.stack) - 1, 0, -1):
            tag = self.nodes[self.stack[pos]]["tag"]
            if tag in stops:
                return
            if tag in tags:
                while len(self.stack) > pos:
                    self.pop()
                return

    def handle_starttag(self, tag, pairs):
        attrs = {k: v or "" for k, v in reversed(pairs)}
        if tag in P_END:
            self.close_nearest({"p"}, {"table", "body"})
        if tag == "li":
            self.close_nearest({"li"}, {"ol", "ul"})
        if tag == "body":
            self.close_nearest({"head"}, {"html"})
        if tag == "link" and "stylesheet" in attrs.get("rel", "").lower().split() and attrs.get("href"):
            if attrs.get("media", "").strip().lower() in ("", "all", "screen"):
                self.styles.append(("url", attrs["href"]))
        if tag == "base" and attrs.get("href") and not self.has_base:
            self.base = urljoin(self.base, attrs["href"])
            self.has_base = True
        self.start(tag, attrs)
        if tag in VOID:
            self.pop()

    def handle_startendtag(self, tag, attrs):
        self.handle_starttag(tag, attrs)
        if tag not in VOID:
            self.handle_endtag(tag)

    def handle_endtag(self, tag):
        if tag != "document":
            self.close_nearest({tag}, set())

    def handle_data(self, data):
        tags = [self.nodes[i]["tag"] for i in self.stack]
        if "style" in tags:
            self.styles.append(("text", data))
        elif "title" in tags:
            self.titles.append(data)
        elif not any(t in tags for t in ("script", "template", "head")):
            self.atom("text", data)

    def finish(self, sheets=None):
        self.close()
        while len(self.stack) > 1:
            self.pop()
        sheets = sheets or {}
        parts = [v if kind == "text" else sheets.get(v, "") for kind, v in self.styles]
        css = re.sub(r"/\*.*?\*/", "", "\n".join(parts), flags=re.S)
        # Complete rules up to the style budget. A large sheet can still yield a readable document.
        max_rules = min(512, 60_000 // max(1, len(self.nodes)))
        css = "}".join(css[:65536].split("}")[:-1][:max_rules])
        if css:
            css += "}"
        return dict(nodes=self.nodes, atoms=self.atoms, css=css)
