"""Bounded preprocessing for screen styles before Bee computes the cascade."""
from itertools import islice
import re
from css_declarations import declarations as _declarations
from sibling_spacing import SiblingSpacing

PROPERTIES = set("""display visibility clip-path position grid-template-columns grid-column grid-row gap row-gap column-gap grid-gap grid-column-gap
grid-row-gap flex-direction flex-wrap flex flex-grow font-family font-weight font-style font-size
white-space text-align text-decoration text-decoration-line list-style list-style-type color
background background-color padding margin margin-top width height aspect-ratio""".split())
GAPS = {"gap", "row-gap", "column-gap", "grid-gap", "grid-row-gap", "grid-column-gap"}
NUM = r"(?:\d{1,5}(?:\.\d{1,4})?|\.\d{1,4})"
LENGTH = re.compile(rf"({NUM})(px|rem|em)")
FONT_LENGTH = re.compile(rf"({NUM})(px|rem|vw)",re.ASCII)
LIST_TYPES = {"none","decimal","disc","circle","square","inherit","unset","initial"}
CUSTOM_NAME = re.compile(r"--[\w-]+")
VAR_TOKENS = re.compile(r"""\\.|['"()]|(?<![\w-])var\(""",re.S | re.I)
AUTO = re.compile(r"repeat\(auto-(fit|fill),minmax\((?:min\(100%,)?([\d.]+(?:px|rem|em))\)?,1fr\)\)")
# Keep a literal first character in every branch so Python's regex engine
# can skip directly to punctuation in long, minified stylesheets.
_CSS_STRING = r""""(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\\."""
_COMMENTS = re.compile(r"/\*.*?\*/|"+_CSS_STRING, re.S)
TOKEN = re.compile(_COMMENTS.pattern+r"|\{|\}|;", re.S)


def _without_comments(css):
    if "/*" not in css:
        return css
    return _COMMENTS.sub(lambda m: "" if m[0].startswith("/*") else m[0],css)


NAMED_COLORS = {
    "black":"000000", "silver":"c0c0c0", "gray":"808080", "grey":"808080", "white":"ffffff",
    "maroon":"800000", "red":"ff0000", "purple":"800080", "fuchsia":"ff00ff", "magenta":"ff00ff",
    "green":"008000", "lime":"00ff00", "olive":"808000", "yellow":"ffff00", "navy":"000080",
    "blue":"0000ff", "teal":"008080", "aqua":"00ffff", "cyan":"00ffff", "orange":"ffa500",
}
RGB_NUMBER = re.compile(r"(?:[0-9]{1,3}(?:\.[0-9]{1,6})?|\.[0-9]{1,6})%?")
CSS_SPACE = " \t\r\n\f"
IMPORTANT = re.compile(r"!\s*important\s*$",re.I | re.ASCII)


_FRACTION = rf"{NUM}(?:[ \t\r\n\f]*/[ \t\r\n\f]*{NUM})?"
_RATIO = re.compile(rf"initial|unset|auto|(?:auto[ \t\r\n\f]+)?{_FRACTION}|{_FRACTION}[ \t\r\n\f]+auto", re.I | re.ASCII)
_RATIO_DECL = re.compile(r"(^|;)[ \t\r\n\f]*aspect-ratio[ \t\r\n\f]*:([^;]*)", re.I | re.ASCII)


def _compact_ratios(style):
    """Fold CSS whitespace in plain proportions before bounding the layout copy."""
    if len(style)<=512 or any(c in style for c in ("(", "'", '"', "\\", "/*", "{", "}")):
        return style

    def fold(match):
        if len(match[2])<=512:
            return match[0]
        value = match[2].strip(CSS_SPACE)
        if not _RATIO.fullmatch(value):
            return match[0]
        return match[1]+"aspect-ratio:"+re.sub(r"[ \t\r\n\f]+"," ",value)

    return _RATIO_DECL.sub(fold,style)


def layout_style(style):
    style = _compact_ratios(style)
    limit = 4096
    if len(style)<=limit:
        return style
    # A truncated prefix can turn an invalid value into a valid override.
    return ";".join(_declarations(style[:limit+1])[:-1])


def _color(value):
    """Distinguish a valid transparent reset from unsupported partial opacity."""
    if len(value)>128 or not value.isascii():
        return ""
    value = value.strip(CSS_SPACE).lower()
    if value in NAMED_COLORS:
        return "#"+NAMED_COLORS[value]
    if value=="transparent":
        return value
    if re.fullmatch(r"#[a-f0-9]{6}",value):
        return value
    if re.fullmatch(r"#[a-f0-9]{3}",value):
        return "#"+"".join(ch*2 for ch in value[1:])
    match = re.fullmatch(r"rgba?\(([0-9.%/, \r\n\t\f]+)\)",value)
    if not match:
        return ""
    raw = match[1]
    alpha = "1"
    if "," in raw:
        parts = [v.strip(CSS_SPACE) for v in raw.split(",")]
        if len(parts)==4:
            alpha = parts.pop()
        if len({v.endswith("%") for v in parts})>1:
            return ""
    else:
        body, slash, tail = raw.partition("/")
        parts = body.split()
        if slash:
            alpha = tail.strip(CSS_SPACE)
    if len(parts)!=3 or not all(RGB_NUMBER.fullmatch(p) for p in (*parts,alpha)):
        return ""
    channels = [float(p[:-1])*255/100 if p.endswith("%") else float(p) for p in parts]
    if max(channels)>255:
        return ""
    opacity = float(alpha[:-1])/100 if alpha.endswith("%") else float(alpha)
    if opacity==0:
        return "transparent"
    if opacity!=1:
        return ""
    return "#"+"".join(f"{int(v+0.5):02x}" for v in channels)


def solid_color(value: str) -> str:
    """Return one opaque sRGB hex color or an empty string. Never resolve URLs."""
    color = _color(value)
    return color if color.startswith("#") else ""


def _background(key, value):
    if not value.isascii():
        return ""
    value = IMPORTANT.sub("",value).strip(CSS_SPACE).lower()
    if value=="inherit":
        return value
    if value in ("initial","unset","revert") or (key=="background" and value=="none"):
        return "transparent"
    return _color(value)


def inline_backgrounds(style: str) -> str:
    """Normalize solid declarations in place and preserve unrelated inline CSS."""
    if "background" not in style.lower():
        return style
    pairs = _declarations(style)
    for i, pair in enumerate(pairs):
        # Bee splits at every literal semicolon. Escape a false declaration
        # inside a CSS string/function only in this temporary layout copy.
        # The document and image loader still see the original URL.
        if ";" in pair:
            pairs[i] = re.sub(r";(?=\s*background-color\s*:)",r"\\3b ",pair,flags=re.I)
        key, _, val = pair.partition(":")
        key = key.strip().lower()
        if key not in ("background","background-color"):
            continue
        color = _background(key,val) if len(val)<=512 else ""
        if color:
            pairs[i] = "background-color:"+color
        elif key=="background-color":
            # Never let an invalid color replace a valid earlier declaration.
            pairs[i] = ""
    return ";".join(pairs)


def pixels(value):
    m = LENGTH.fullmatch(value)
    if m:
        return float(m[1]) * (1 if m[2]=="px" else 16)


def screen(query, width):
    for alternative in query.lower().split(","):
        valid = True
        # A closing parenthesis ends a CSS token by itself. The following
        # "and" still needs separation from "(" to avoid a function token.
        for part in re.split(r"(?<=[)\s])and\s+", alternative.strip()):
            part = part.strip()
            if part in ("", "screen", "all", "only screen"):
                continue
            term = part.strip(" ()")
            m = re.fullmatch(r"(min-width:|max-width:|width>=|width<=|width>|width<|width:)(.+)", "".join(term.split()))
            if not m or (limit := pixels(m[2])) is None:
                valid = False
                break
            if not {"min-width:":width>=limit, "max-width:":width<=limit, "width>=":width>=limit,
                    "width<=":width<=limit, "width>":width>limit,"width<":width<limit,"width:":width==limit}[m[1]]:
                valid = False
                break
        if valid:
            return True
    return False


def blocks(css, width):
    """Skip unsupported at-rules with their entire body, including keyframes."""
    stack = []
    # Utility sheets repeat the same media headers for many classes.
    # Cache only within this traversal, where the viewport is constant.
    media = {}
    start = 0
    for token in TOKEN.finditer(css):
        mark = token[0]
        if mark == ";" and (not stack or stack[-1][1]):
            start = token.end()
        if mark == "{":
            header = css[start:token.start()].strip()
            parent = not stack or stack[-1][1]
            group = parent and header.startswith("@layer")
            if parent and header.startswith("@media"):
                group = media.get(header)
                if group is None:
                    group = screen(header[6:],width)
                    if len(media)<128 and len(header)<=256:
                        media[header] = group
            stack.append((header if parent and not header.startswith("@") else "",group,token.end()))
            start = token.end()
        elif mark == "}" and stack:
            selector, _, pos = stack.pop()
            if selector and len(selector)<=4096:
                body = _compact_ratios(css[pos:token.start()])
                if len(body)<=16384:
                    yield selector, body.split("{",1)[0].rsplit("}",1)[-1]
            start = token.end()


def font_size(value, width):
    """Flat CSS math only. Keep fractional pixels until the native renderer."""
    val = value.lower().strip()
    op, _, args = val.partition("(")
    if op in ("min","max","clamp"):
        if not val.endswith(")"):
            return ""
        terms = args[:-1].split(",",16)
        if len(terms)>16 or (op=="clamp" and len(terms)!=3):
            return ""
    elif val.endswith("px"):
        # Native rendering already accepts high-precision pixel values.
        return val
    elif val.endswith(("vw","rem")):
        terms = [val]
        op = ""
    else:
        return value
    sizes = []
    for term in terms:
        match = FONT_LENGTH.fullmatch(term.strip())
        if not match:
            return ""
        number, unit = match.groups()
        factor = width/100 if unit=="vw" else 16 if unit=="rem" else 1
        sizes.append(float(number)*factor)
    if op=="clamp":
        size = max(sizes[0],min(sizes[1],sizes[2]))
    else:
        size = max(sizes) if op=="max" else min(sizes)
    return f"{size:.6f}".rstrip("0").rstrip(".")+"px"


def inline_font_sizes(style, width):
    """Update just the size, leaving inline layout fallbacks and other declarations intact."""
    if "font-size" not in style.lower():
        return style, False
    pairs = style.split(";")
    responsive = False
    for i, pair in enumerate(pairs):
        key, _, value = pair.partition(":")
        if key.strip().lower() != "font-size" or len(value)>512 or "var(" in value.lower():
            continue
        responsive |= re.search(r"[0-9][vV][wW]\b",value) is not None
        size = font_size(value.replace("!important","").strip(),width)
        pairs[i] = "font-size:"+size if size else ""
    return ";".join(pairs), responsive


def _var_calls(text):
    """Yield outer var() calls only. A fallback can contain further functions."""
    quote = None
    depth = 0
    for token in VAR_TOKENS.finditer(text):
        mark = token[0]
        if quote:
            if mark==quote:
                quote = None
        elif mark in ("'", '"'):
            quote = mark
        elif mark=="(" or mark.lower()=="var(":
            if depth:
                depth += 1
            elif mark!="(":
                start = token.start()
                depth = 1
        elif mark==")" and depth:
            depth -= 1
            if depth==0:
                name, comma, fallback = text[start+4:token.start()].partition(",")
                name = name.strip()
                if not CUSTOM_NAME.fullmatch(name):
                    raise ValueError
                yield start,token.end(),name,(fallback.strip() if comma else None)
    if depth:
        raise ValueError


def _resolve(text, variables):
    # Bound work per declaration, including repeated aliases and nested fallbacks.
    cache, active, cycles = {}, [], set()
    remaining = 64

    def lookup(name, depth):
        if name in active:
            cycles.update(active[active.index(name):])
            return None
        if name not in cache:
            raw = variables.get(name)
            if raw is None or raw.lower() in ("initial","unset","inherit","revert"):
                return None
            active.append(name)
            value = expand(raw,depth)
            active.pop()
            cache[name] = None if name in cycles else value
        return cache[name]

    def expand(source, depth):
        nonlocal remaining
        if depth>16:
            raise ValueError
        pos = 0
        result = ""
        valid = True
        for start,end,name,fallback in _var_calls(source):
            remaining -= 1
            if remaining<0:
                raise ValueError
            value = lookup(name,depth+1)
            # Only evaluate a fallback when needed. A reference in an unused
            # branch must not make a valid value cyclic.
            if value is None and fallback is not None:
                value = expand(fallback,depth+1)
            if value is None:
                valid = False
            result += source[pos:start] + (value or "")
            if len(result)>1024:
                raise ValueError
            pos = end
        result += source[pos:]
        return result if valid and len(result)<=1024 else None

    try:
        return expand(text,0) or ""
    except ValueError:
        return ""


def _track_lengths(value):
    return re.sub(rf"({NUM})rem\b",lambda m:str(round(float(m[1])*16))+"px",value)


def properties(text, variables, width, resolved=None, paint=None):
    result = {}
    for pair in _declarations(text):
        key, _, val = pair.partition(":")
        key = key.strip().lower()
        if key not in PROPERTIES or len(val)>512:
            continue
        if key=="text-decoration":
            key="text-decoration-line"
        background = key in ("background","background-color")
        margin_important = IMPORTANT.search(val) if key in ("margin", "margin-top") else None
        if not background:
            val = (val[:margin_important.start()] if margin_important else val.replace("!important","")).strip()
        expression = val
        if "var(" in val.lower():
            # A utility sheet often uses the same palette in many rules.
            # Cache only within this document and active media selection.
            if resolved is not None and val in resolved:
                val = resolved[val]
            else:
                value = _resolve(val, variables)
                if resolved is not None and len(resolved)<256:
                    resolved[val] = value
                val = value
        if background:
            val = _background(key,val)
            key = "background-color"
        if paint and (background or key=="color" or key in GAPS) and "var(" in expression.lower():
            val = paint(key,expression,val)
        if key in ("list-style","list-style-type"):
            val = val.strip().lower()
            if val not in LIST_TYPES:
                continue
            key = "list-style-type"
        if key=="position" and val.lower() not in ("absolute","fixed","static","relative","sticky","initial","inherit","unset"):
            continue
        if key=="clip-path":
            val = val.lower()
            if re.fullmatch(r"inset\(\s*50%\s*\)",val):
                val = "inset(50%)"
        if key=="visibility":
            val = val.strip().lower()
            if val not in ("visible","hidden","collapse","initial","inherit","unset"):
                continue
        if key=="aspect-ratio":
            val = val.lower()
            if not _RATIO.fullmatch(val):
                continue
        if key in ("width","height"):
            val = val.lower()
            if not re.fullmatch(rf"(?:initial|unset|auto|0|{NUM}(?:px|%))",val,re.ASCII):
                continue
        if key=="padding":
            values = val.lower().split()
            if not 1<=len(values)<=4 or not all(
                    v=="0" or re.fullmatch(rf"{NUM}(?:px|rem)",v,re.ASCII) for v in values):
                continue
            val = " ".join(values)
        if key in ("margin", "margin-top"):
            if not margin_important and result.get("margin-top","").endswith("!"):
                continue
            # Preserve one bounded block offset. Horizontal margins and
            # margin collapse remain outside this compact painter.
            raw = val.lower().split()[0] if key=="margin" and val.split() else val.lower()
            match = re.fullmatch(rf"([+-]?{NUM})(px|rem)",raw,re.ASCII)
            if raw=="0":
                number = 0.0
            elif match:
                number = float(match[1]) * (16 if match[2]=="rem" else 1)
            else:
                continue
            if not -2048 <= number <= 2048:
                continue
            key = "margin-top"
            val = f"{number:.4f}".rstrip("0").rstrip(".") + ("!" if margin_important else "")
        if key=="font-size":
            val = font_size(val,width)
        # Do not round a fractional rem before Bee multiplies it.
        if key=="grid-template-columns" or (key in ("gap","column-gap","row-gap") and "calc(" not in val.lower()):
            val = _track_lengths(val)
        if key=="grid-template-columns" and (m := AUTO.fullmatch("".join(val.split()))):
            size = pixels(m[2])
            if size:
                n = max(1,min(12,int(width/(size+16))))
                val = f"repeat({n},1fr)"
        if val and not any(ch in val for ch in "{};"):
            # Bee expands the shorthand in source order after admission.
            if key in GAPS:
                result.pop(key, None)
            result[key] = val
    return result


# Only escapes inside names are decoded. Escaped selector delimiters cannot be
# represented unambiguously by Bee's compact selector format, so reject them.
_CSS_ESCAPE = re.compile(r"\\(?:([0-9a-fA-F]{1,6})(?:\r\n|[ \t\r\n\f])?|([^\r\n\f0-9a-fA-F]))")
_CSS_SIMPLE = r"(?:\*|[.#]?[\w-]+)(?:[.#][\w-]+)*"
_CSS_PLAIN = re.compile(rf"{_CSS_SIMPLE}(?:(?:\s*>\s*|\s+){_CSS_SIMPLE})*")
_CSS_TOKENS = re.compile(r"([.#]?)(\*|[\w-]+)")


def _selector_name(source):
    """Match the grammar on placeholders. Read names from the decoded text."""
    if not source or len(source)>256:
        return None
    if "\\" not in source:
        if not _CSS_PLAIN.fullmatch(source):
            return None
        return source,_CSS_TOKENS.findall(source)

    # Each escape consumes one slot, including any hex terminator. Keep the
    # spans aligned without ever feeding decoded punctuation to the grammar.
    if source.count("\\")==source.count(r"\@"):
        syntax = source.replace(r"\@","_")
        decoded = source.replace(r"\@","@")
    else:
        syntax = _CSS_ESCAPE.sub("_",source)
        pieces = []
        start = 0
        for match in _CSS_ESCAPE.finditer(source):
            char = match[2]
            if match[1]:
                code = int(match[1],16)
                char = "\ufffd" if code==0 or 0xD800<=code<=0xDFFF or code>0x10FFFF else chr(code)
            if char in ".#>,{}*\\" or char.isspace() or ord(char)<32 or ord(char)==127:
                return None
            pieces.extend((source[start:match.start()],char))
            start = match.end()
        pieces.append(source[start:])
        decoded = "".join(pieces)
    if not _CSS_PLAIN.fullmatch(syntax):
        return None
    tokens = [(m[1],decoded[m.start(2):m.end(2)]) for m in _CSS_TOKENS.finditer(syntax)]
    return decoded,tokens


# A single class/id inside :is() has the same specificity as the
# unwrapped compound. Keep its original ancestor/child constraint.
IS_SIMPLE = re.compile(r"(?<![\\:]):is\(\s*([.#](?:\\[^\r\n\f]|[\w-])+)\s*\)", re.I)
_QUOTED_IS = re.compile(_CSS_STRING+"|"+IS_SIMPLE.pattern,re.I|re.S)


def selector_list(header):
    if ":is(" in header.lower():
        if "[" in header:
            header = _QUOTED_IS.sub(lambda m: m[1] or m[0],header)
        else:
            header = IS_SIMPLE.sub(r"\1",header)
    if "(" not in header and "[" not in header and r"\," not in header:
        yield from header.split(",")
        return
    # Never promote one argument of a complex selector to a global rule.
    start = depth = 0
    quote = None
    escaped = False
    for i, char in enumerate(header):
        if escaped:
            escaped = False
        elif char=="\\":
            escaped = True
        elif quote:
            if char==quote:
                quote = None
        elif char in "'\"":
            quote = char
        elif char in "([":
            depth += 1
        elif char in ")]":
            depth -= 1
        elif char=="," and depth==0:
            yield header[start:i]
            start = i+1
    yield header[start:]


_SELECTOR_TOKEN = re.compile(r"[.#]?[\w-]+")
ROOT_SELECTORS = {"html":1, ":root":10, "html:root":11}


# A constrained root compound followed by a descendant or child selector.
# Attribute values are compared verbatim and never become selector text.
_ROOT_DATA = re.compile(
    r""":root\[\s*(data-[\w-]+)\s*(?:([~|^$*]?=)\s*(?:"([^"\\\0\r\n\f]*)"|'([^'\\\0\r\n\f]*)'|([a-z_][\w-]*))\s*)?\]"""
    r"""(?:(?P<join>\s*>\s*|\s+)(?P<suffix>.+))?""", re.I|re.ASCII|re.S)


def _root_data_matches(condition, attrs):
    key,op = condition.group(1,2)
    value = attrs.get(key.lower())
    if value is None:
        return False
    if not op:
        return True
    expected = next(v for v in condition.group(3,4,5) if v is not None)
    if op=="=":
        return value==expected
    if op=="|=":
        return value==expected or value.startswith(expected+"-")
    if not expected:
        return False
    if op=="^=":
        return value.startswith(expected)
    if op=="$=":
        return value.endswith(expected)
    # Bound per-rule scans of long, opaque data attributes.
    if len(value)>4096:
        return False
    if op=="*=":
        return expected in value
    return expected in re.split(r"[ \t\r\n\f]+",value)


def _root_variables(rules, root=None):
    """Resolve the supported document-root selectors before expanding any uses."""
    values, priorities = {}, {}
    for header,body in rules:
        if "--" not in body:
            continue
        name = header.lower()
        if "html" not in name and ":root" not in name:
            continue
        specificity = 0
        for part in selector_list(header):
            sel = part.strip()
            specificity = max(specificity,ROOT_SELECTORS.get(sel.lower(),0))
            if root and len(sel)<=256 and sel.endswith("]"):
                condition = _ROOT_DATA.fullmatch(sel)
                if condition and not condition["suffix"] and _root_data_matches(condition,root[1]):
                    specificity = 20
                    break
        if not specificity:
            continue
        for item in _declarations(body):
            key, colon, raw = item.partition(":")
            key = key.strip()
            if not colon or len(raw)>128 or not CUSTOM_NAME.fullmatch(key):
                continue
            important = IMPORTANT.search(raw)
            rank = (bool(important),specificity)
            if key not in priorities or rank>=priorities[key]:
                priorities[key] = rank
                values[key] = (raw[:important.start()] if important else raw).strip()
    return values


# Keep the custom property cascade separate from the cascade of properties
# that use it. A descendant inherits an alias computed at its defining node.
_SCOPE = re.compile(r"([a-zA-Z][\w-]*)?([.#][\w-]+)?")
_SCOPED_USE = re.compile(r"(?:^|;)\s*(background(?:-color)?|color|(?:grid-)?(?:row-|column-)?gap)\s*:\s*([^;]{1,512})(?=;|$)",re.I)
_VARIABLE = re.compile(r"var\(\s*(--[\w-]+)",re.I)

_OFFSET_SCOPE = re.compile(r"(?:[a-zA-Z][\w-]*)?(?:[.#][\w-]+)*")


def _top_offsets(rules, nodes):
    """Resolve bounded top margins for simple compounds outside the Bee wire."""
    compiled = []
    for (order,selector),props in sorted(rules.items()):
        value = props.pop("margin-top",None)
        if value is None or not _OFFSET_SCOPE.fullmatch(selector) or not selector:
            continue
        important = value.endswith("!")
        try:
            offset = float(value.removesuffix("!"))
        except ValueError:
            continue
        tokens = _CSS_TOKENS.findall(selector)
        rank = sum(100 if prefix=="#" else 10 if prefix=="." else 1 for prefix,_ in tokens)
        compiled.append((bool(important),rank,order,tokens,offset))
    inline_nodes = {i for i,node in enumerate(nodes) if "margin" in node["style"].lower()}
    if not compiled and not inline_nodes:
        return {}
    winners = {}
    cost = 0
    for i,node in enumerate(nodes):
        names = set(node["classes"])
        for important,rank,order,tokens,offset in compiled:
            cost += len(tokens)
            if cost>32768:
                return {}
            if not all(name.lower()==node["tag"] if not prefix else
                       name==node["ident"] if prefix=="#" else name in names
                       for prefix,name in tokens):
                continue
            priority = important,rank,order
            if i not in winners or priority>=winners[i][0]:
                winners[i] = priority,offset
        inline = properties(node["style"],{},1280).get("margin-top") if i in inline_nodes else None
        if inline is not None:
            important = inline.endswith("!")
            offset = float(inline.removesuffix("!"))
            priority = important,1000,1 << 30
            if i not in winners or priority>=winners[i][0]:
                winners[i] = priority,offset
    return winners


def _scoped_gap(key,value):
    value = " ".join(value.lower().split())
    parts = _box_words(value)
    if not 1<=len(parts)<=(2 if key in ("gap","grid-gap") else 1):
        return "0"
    if not all(p in ("normal","0") or re.fullmatch(rf"{NUM}(?:px|rem)",p,re.ASCII)
               or (len(p)<=80 and ("*" in p or "/" in p) and _BOX_MATH.fullmatch(p)) for p in parts):
        return "0"
    return value if "calc(" in value else _track_lengths(value)


def _local_values(rules, nodes, root, palette, selectors):
    """Compile bounded, per-node colors and gaps for the Bee cascade."""
    dependencies = {}
    local_rules = []
    for order,(header,body) in enumerate(rules):
        if "--" not in body or not re.search(r"(?:^|;)\s*--",body):
            continue
        local = [s for s in selectors(header) if s.lower()!="html" and _SCOPE.fullmatch(s)]
        if not local:
            continue
        declarations = {}
        for item in _declarations(body):
            key, colon, val = item.partition(":")
            key = key.strip()
            if colon and len(val)<=128 and CUSTOM_NAME.fullmatch(key):
                important = IMPORTANT.search(val)
                if important or key not in declarations or not declarations[key][0]:
                    declarations[key] = (bool(important),(val[:important.start()] if important else val).strip())
                dependencies.setdefault(key,set()).update(_VARIABLE.findall(val))
        if declarations:
            local_rules.append((order,local,declarations))
    if not dependencies:
        return None
    # Missing utility classes and unrelated layout variables must not
    # consume the scope limit for a visible card. Follow aliases transitively.
    colors, gaps, uses = set(), set(), set()
    for header,body in rules:
        value = body.lower()
        if ("var(" not in value or ("color" not in value and "background" not in value and "gap" not in value)
                or not any(selectors(header))):
            continue
        for match in _SCOPED_USE.finditer(body):
            names = _VARIABLE.findall(match[2])
            target = gaps if match[1].lower() in GAPS else colors
            target.update(names)
            if len(uses)<=64 and any(name in dependencies for name in names):
                uses.add((match[1].lower(),match[2].strip()))
    # Avoid letting a large set of distinct gaps evict the palette.
    if len(uses)>64 and not colors.isdisjoint(dependencies):
        gaps.clear()
    return _compile_scopes(nodes,root,palette,local_rules,dependencies,colors,gaps,32768)


def _compile_scopes(nodes,root,palette,local_rules,dependencies,colors,gaps,budget):
    wanted = colors | gaps
    if wanted.isdisjoint(dependencies):
        return None
    pending = list(wanted)
    while pending:
        for name in dependencies.get(pending.pop(),()):
            if name not in wanted:
                pending.append(name)
                wanted.add(name)
    # Retain short, simple scopes. Never promote a partial selector match.
    by_selector = {}
    for order,local,all_decls in local_rules:
        declarations = {k:v for k,v in all_decls.items() if k in wanted}
        if not declarations:
            continue
        for sel in local:
            match = _SCOPE.fullmatch(sel)
            tag = (match[1] or "").lower()
            extra = match[2] or ""
            rank = int(bool(tag)) + (100 if extra.startswith("#") else 10 if extra else 0)
            by_selector.setdefault(tag+extra,[]).append((rank,order,declarations))
    if not by_selector:
        return None

    # Group equal scopes, cap both matching and expanded values. Fall back
    # to the root-only behavior if the document exceeds these bounds.
    scopes = []
    changed = set()
    members = {}
    computed = {}
    cost = 0
    for i,node in enumerate(nodes):
        parent = scopes[node["parent"]] if node["parent"]>=0 else 0
        tag = node["tag"]
        keys = ["."+c for c in node["classes"]]
        if node["ident"]:
            keys.append("#"+node["ident"])
        matches = {}
        for selector in (tag,*keys,*(tag+k for k in keys)):
            for rank,order,decls in by_selector.get(selector,()):
                cost += len(decls)
                if cost>budget:
                    return None
                for name,(important,value) in decls.items():
                    priority = (important,rank,order)
                    if name not in matches or priority>matches[name][0]:
                        matches[name] = priority,value
        scope = parent
        if matches:
            changed.update(matches)
            identity = (parent,tuple(sorted((k,v[1]) for k,v in matches.items())))
            if identity not in computed:
                if len(computed)>=128:
                    # Preserve existing colors using only the remaining match budget.
                    if colors and gaps:
                        return _compile_scopes(nodes,root,palette,local_rules,dependencies,colors,set(),budget-cost)
                    return None
                computed[identity] = len(computed)+1
            scope = computed[identity]
        scopes.append(scope)
        if scope:
            members[str(i)] = str(scope)
    if not members:
        return None
    # Resolve inherited names lazily, so a large root palette is never
    # duplicated across the document.
    class Values:
        def __init__(self,parent,local):
            self.local = local
            self.parent = parent
            self.cache = {}

        def get(self,name):
            if name in self.local:
                return self.local[name]
            if self.parent is not None:
                return self.parent.get(name)
            if name not in self.cache:
                self.cache[name] = _resolve("var("+name+")",root) or None
            return self.cache[name]

    environments = [Values(None,{})]
    for (parent,items) in computed:
        inherited = environments[parent]
        local = {k:v for k,v in items if v.lower() not in ("inherit","unset")}
        env = Values(inherited,local)
        values = {k:_resolve("var("+k+")",env) or None for k in local}
        environments.append(Values(inherited,values))

    # One node-to-scope table, then at most 64 x 128 computed values.
    compiled = {}

    def token(key,expression,base):
        if key in GAPS and not gaps:
            return base
        if (key,expression) in compiled:
            return compiled[key,expression]
        if (len(compiled)>=64 or
                not any(name in changed for name in _VARIABLE.findall(expression))):
            return base
        gap = key in GAPS
        values = {"base":_scoped_gap(key,base) if gap else base}
        for scope,environment in enumerate(environments[1:],1):
            value = _resolve(expression,environment)
            if gap:
                value = _scoped_gap(key,value)
            else:
                value = (_background(key,value) or "transparent") if key!="color" else (solid_color(value) or "inherit")
            if value!=values["base"]:
                values[str(scope)] = value
        result = base
        if len(values)>1:
            palette["scopes"] = members
            result = ("-qh-gap-" if gap else "-qh-paint-")+str(len(palette))
            palette[result] = values
        compiled[key,expression] = result
        return result
    return token


_PERCENT = r"([0-9]{0,3}\.[0-9]{1,12}|[0-9]{1,3})"
_EQUAL_BASIS = re.compile(r"0\s+0\s+" + _PERCENT + r"%")
_GAPPED_BASIS = re.compile(
    r"0\s+0\s+calc\(\s*" + _PERCENT + r"%\s+-\s+calc\(\s*var\(\s*(--[\w-]+)\s*\)"
    r"\s*\*\s*" + _PERCENT + r"\s*\)\s*\)")
_WRAP_SELECTOR = re.compile(r"[.#]?[\w@-]+(?:\s*>\s*\*)?")
_WRAP_KEYS = {"display","width","flex","flex-wrap","flex-direction","flex-flow","gap",
              "column-gap","flex-basis","flex-grow","flex-shrink"}


def _column_count(item, parent):
    """Recognize 1/n of a row minus (n-1)/n of the same column gap."""
    if "flex" not in item:
        return 1 if item.get("width")=="100%" else None
    gap = parent.get("gap","0")
    direct = _EQUAL_BASIS.fullmatch(item["flex"])
    if direct:
        if gap not in ("0","0px") and float(direct[1])!=100:
            return None
        percent, share = float(direct[1]), 0
    elif adjusted := _GAPPED_BASIS.fullmatch(item["flex"]):
        if gap!=f"var({adjusted[2]})" or not parent.get(adjusted[2]) or adjusted[2] in item:
            return None
        percent, share = float(adjusted[1]), float(adjusted[3])
    else:
        return None
    n = round(100/percent) if percent else 0
    # Allow rounded thirds, but do not turn an arbitrary percentage into a grid.
    if 1<=n<=12 and abs(n*percent-100)<.00001 and (direct or abs(n*share-(n-1))<.00001):
        return n
    return None


def _wrapping_rows(rules, nodes):
    # Keep these hints outside the painter's selector budget. Bee only uses a
    # column hint when display:flex and flex-wrap:wrap win the actual cascade.
    by_key, uncertain = {}, {}
    budget = 32768
    for order,(selectors,body) in enumerate(rules):
        for pair in _declarations(body):
            key,colon,val = pair.partition(":")
            key = key.strip()
            if not key.startswith("--"):
                key = key.lower()
            if not colon or (key not in _WRAP_KEYS and not key.startswith("--")):
                continue
            budget -= len(selectors)
            if budget<0:
                return {}
            important = IMPORTANT.search(val)
            value = val[:important.start()] if important else val
            value = value.strip() if len(value)<=512 else ""
            for sel in selectors:
                if not _WRAP_SELECTOR.fullmatch(sel):
                    # A compound sizing rule is ambiguous only for rows that
                    # could be in its scope. Keep independent rows intact.
                    if key in _WRAP_KEYS:
                        parts = sel.replace(">"," ").split()
                        target = _SELECTOR_TOKEN.findall(parts[-1]) if parts else []
                        if target:
                            ancestors = frozenset(_SELECTOR_TOKEN.findall(" ".join(parts[:-1])))
                            uncertain.setdefault(target[0],set()).add((frozenset(target),ancestors))
                    continue
                rank = 100 if sel.startswith("#") else 10 if sel.startswith(".") else 1
                entry = (rank+1000*bool(important),order,value)
                props = by_key.setdefault("".join(sel.split()),{})
                if key not in props or entry[:2]>=props[key][:2]:
                    props[key] = entry
    if not any("flex-wrap" in row for row in by_key.values()):
        return {}

    def keys(node):
        return [node["tag"],"#"+node["ident"],*("."+c for c in node["classes"])]

    def ambiguous(node,names):
        nonlocal budget
        scope = None
        for name in names:
            for target,ancestors in uncertain.get(name,()):
                budget -= len(names)+len(ancestors)
                if budget<0:
                    return True
                if not target.issubset(names):
                    continue
                if not ancestors:
                    return True
                if scope is None:
                    scope = set()
                    for i in node["path"][:-1]:
                        budget -= 2+len(nodes[i]["classes"])
                        if budget<0:
                            return True
                        scope.update(keys(nodes[i]))
                if ancestors.issubset(scope):
                    return True
        return False

    def values(names):
        nonlocal budget
        best = {}
        for name in names:
            props = by_key.get(name,{})
            budget -= 1+len(props)
            if budget<0:
                return {}
            for key,entry in props.items():
                if key not in best or entry[:2]>best[key][:2]:
                    best[key] = entry
        return {key:v[2] for key,v in best.items()}

    rows = {}
    for index,node in enumerate(nodes):
        if budget<0:
            return {}
        children = node.get("children",[])
        if len(children)<2 or node["style"]:
            continue
        names = keys(node)
        parent = values(names)
        if (parent.get("display")!="flex" or parent.get("flex-wrap")!="wrap" or
                parent.get("flex-direction","row")!="row" or "column-gap" in parent or "flex-flow" in parent or
                ambiguous(node,names)):
            continue
        defaults = [k+">*" for k in names]
        columns = None
        for i in children:
            child = nodes[i]
            if child["hidden"]:
                continue
            child_keys = keys(child)
            if child["style"] or ambiguous(child,child_keys):
                break
            item = values(defaults+child_keys)
            if any(k in item for k in ("flex-basis","flex-grow","flex-shrink")):
                break
            count = _column_count(item,parent)
            if not count or (columns and count!=columns):
                break
            columns = count
        else:
            if columns:
                rows[index] = columns
    return rows if budget>=0 else {}


def _later_tracks(nodes, merged, chosen, protected):
    # Equal-specificity class rules can share a slot only when they cover
    # exactly the same elements at this width. Keep the winner in source order.
    matches = {sel:[] for sel,(_,props) in merged.items()
               if "grid-template-columns" in props and len(props)==1 and sel not in protected
               and re.fullmatch(r"\.[\w@-]+",sel)
               and re.fullmatch(r"repeat\((?:[1-9]|[12][0-9]|3[0-2]),\s*1fr\)",props["grid-template-columns"])}
    if matches.keys() <= chosen:
        return
    for i,node in enumerate(nodes):
        for name in node["classes"]:
            group = matches.get("."+name)
            if group is not None and (not group or group[-1]!=i):
                group.append(i)
    latest = {tuple(ids):sel for sel,ids in matches.items()}
    for sel,ids in matches.items():
        winner = latest[tuple(ids)]
        if ids and sel in chosen and winner not in chosen and merged[sel][0]<merged[winner][0]:
            yield sel,winner


def prepare(css, nodes, width, palette=None, margins=None, columns=None, *, root=None, custom_css="", projection=None):
    css = _without_comments(css[:2_000_000])
    classes = {name for node in nodes for name in node["classes"]}
    tags = {node["tag"] for node in nodes}
    ids = {node["ident"] for node in nodes}
    variables, merged, backgrounds, padding = {}, {}, {}, {}
    media_widths, video_heights, video_ratios = {}, {}, {}
    has_media = bool(tags & {"img","video","audio"})
    positions = {}
    important_tracks = set()
    spacing = SiblingSpacing() if margins is not None else None
    responsive = ("@media" in css or "auto-fit" in css or "auto-fill" in css or
                  re.search(r"[0-9][vV][wW]\b",css) is not None)
    root_marker = None
    def selectors(header):
        nonlocal root_marker
        for part in selector_list(header):
            source = part.strip()
            condition = None
            if root and source.startswith(":") and len(source)<=256:
                condition = _ROOT_DATA.fullmatch(source)
            if condition:
                if not _root_data_matches(condition,root[1]):
                    continue
                source = condition["suffix"]
            parsed = _selector_name(source) if source is not None else ("",[])
            if not parsed:
                continue
            sel,tokens = parsed
            for prefix,name in tokens:
                if prefix==".":
                    if name not in classes:
                        break
                elif prefix=="#":
                    if name not in ids:
                        break
                elif name!="*" and name.lower() not in tags:
                    break
            else:
                if condition:
                    if root_marker is None:
                        # User CSS is appended after this selector filter.
                        reserved = set(re.findall(r"-qh-root-[0-9]+",custom_css))
                        index = 0
                        while f"-qh-root-{index}" in classes or f"-qh-root-{index}" in reserved:
                            index += 1
                        root_marker = f"-qh-root-{index}"
                    # Preserve both :root and [data-*] specificity. The
                    # marker is deliberately absent from author token checks.
                    join = (">" if ">" in condition["join"] else " ") if sel else ""
                    sel = f".{root_marker}.{root_marker}"+join+sel
                    if len(sel)>256:
                        continue
                yield sel

    paint = None
    clipping = "clip-path" in css.lower() or any("clip-path" in n.get("style","").lower() for n in nodes)
    rules = islice(blocks(css,width),24001)
    wrapping = [] if columns is not None and "flex-wrap" in css.lower() else None
    wrap_slots = 1024
    if "var(" in css.lower():
        rules = list(rules)
        variables = _root_variables(rules,root)
        if palette is not None:
            paint = _local_values(rules,nodes,variables,palette,selectors)
    resolved = {}
    source_rules = None
    if projection is not None:
        rules = list(rules)
        source_rules = len(rules)
    for index,(header,body) in enumerate(rules):
        if spacing is not None and (">" in header or "+" in header or "~" in header):
            spacing.add(header,body,variables,order=index)
        admitted = None
        lowered = body.lower() if wrapping is not None or paint else ""
        inspect_row = wrapping is not None and any(k in lowered for k in ("flex","width","gap","display","--"))
        if inspect_row or (paint and "var(" in lowered):
            admitted = list(selectors(header))
            if not admitted:
                continue
            if inspect_row:
                wrap_slots -= len(admitted)
                if wrap_slots<0:
                    wrapping = None
                else:
                    wrapping.append((admitted,body))
        props = properties(body,variables,width,resolved,paint)
        if not clipping:
            props.pop("position",None)
        if not props:
            continue
        background = props.pop("background-color","")
        inset = props.pop("padding","")
        media_width = props.pop("width","")
        height = props.pop("height","")
        ratio = props.pop("aspect-ratio","")
        protect_track = "grid-template-columns" in props and "!" in body
        for sel in admitted if admitted is not None else selectors(header):
            if protect_track:
                important_tracks.add(sel)
            # A background-only rule must not reorder a previous layout rule
            # with the same selector, or vice versa.
            if props:
                previous, old = merged.pop(sel,(None,{}))
                incoming = props
                if (old.get("margin-top","").endswith("!") and "margin-top" in props
                        and not props["margin-top"].endswith("!")):
                    incoming = {key:value for key,value in props.items() if key!="margin-top"}
                # Compact repeated selectors for admission, but preserve the
                # last source position of each surviving declaration.
                if old and previous != index:
                    if sel not in positions:
                        positions[sel] = dict.fromkeys(old,previous)
                    for key in incoming.keys() & GAPS:
                        old.pop(key, None)
                        positions[sel].pop(key, None)
                    positions[sel].update(dict.fromkeys(incoming,index))
                old.update(incoming)
                merged[sel] = index,old
            if background:
                backgrounds.pop(sel,None)
                backgrounds[sel] = index,background
            if media_width and has_media:
                media_widths.pop(sel,None)
                media_widths[sel] = index,media_width
            if height and "video" in tags:
                video_heights.pop(sel,None)
                video_heights[sel] = index,height
            if ratio and "video" in tags:
                video_ratios.pop(sel,None)
                video_ratios[sel] = index,ratio
            if inset:
                padding.pop(sel,None)
                padding[sel] = index,inset
    # Retain layout declarations when a large framework has many color rules.
    cap = min(512,max(24,120_000//max(1,len(nodes))))
    grid_placements = {sel for sel,(_,props) in merged.items()
                       if "grid-column" in props or "grid-row" in props}
    def inline_hint(props):
        # Clipping enables position across the sheet. Ordinary inline hints
        # must not gain priority just because a skip link uses clip-path.
        return (props.get("display") in ("inline-flex","inline-block")
                and props.keys() <= {"display","position"}
                and props.get("position","").lower() not in ("absolute","fixed"))

    def priority(selector):
        props = merged[selector][1]
        # Break ties in favour of standalone rules and state selectors
        # targeting them. Admission never changes their cascade order.
        return (not any(key in props for key in ("display","visibility","grid-template-columns",
                                                  "grid-column","grid-row","clip-path")),
                -1 if inline_hint(props) else -len(props),selector.rsplit(" ",1)[-1] not in merged)

    def encode(sel,props):
        return sel+"{"+";".join(k+":"+v for k,v in props.items())+"}"

    budget = 65536
    ranked = sorted(merged,key=priority)
    chosen = set(ranked[:cap])
    if len(chosen)==cap:
        # Never evict display:none or visibility. Only trade isolated
        # inline hints for surfaces, grid containers and their tracks.
        slots = [sel for sel in ranked[:cap] if inline_hint(merged[sel][1])
                 and sel not in positions and sel not in backgrounds]
        boxes = {sel.rsplit(" ",1)[-1] for sel in chosen
                 if merged[sel][1].get("display") in ("grid","flex")}
        surfaces = []
        for sel,(_,color) in backgrounds.items():
            if len(surfaces)==len(slots):
                break
            if sel not in merged and color.startswith("#") and sel.rsplit(" ",1)[-1] in boxes:
                surfaces.append(sel)
        if slots:
            room = budget - sum(len(encode(s,merged[s][1])) for s in chosen)
            grids = (s for s in ranked[cap:] if len(merged[s][1])==1 and s not in positions
                     and (merged[s][1].get("display")=="grid" or "grid-template-columns" in merged[s][1]))
            for sel in surfaces + list(islice(grids,len(slots)-len(surfaces))):
                if sel not in merged:
                    index,color = backgrounds.pop(sel)
                    merged[sel] = index,{"background-color":color}
                room -= len(encode(sel,merged[sel][1]))
                if room<0:
                    break
                chosen.remove(slots.pop())
                chosen.add(sel)
        if any("grid-template-columns" in merged[s][1] and s not in chosen for s in ranked[cap:]):
            protected = important_tracks.union(grid_placements,positions,backgrounds,padding,
                                               media_widths,video_heights,video_ratios)
            room = budget - sum(len(encode(s,merged[s][1])) for s in chosen)
            for old,new in _later_tracks(nodes,merged,chosen,protected):
                extra = len(encode(new,merged[new][1])) - len(encode(old,merged[old][1]))
                if extra<=room:
                    chosen.remove(old)
                    chosen.add(new)
                    room -= extra
    out = {}
    for sel,(index,props) in merged.items():
        if sel not in chosen:
            continue
        size = len(sel)+1+sum(len(k)+len(v)+2 for k,v in props.items())
        if size<=budget:
            out[index,sel] = props
            budget -= size
    # Reserve both selector slots and bytes for every previously admitted rule.
    # Combine declarations only when they occurred in the same source block.
    for key,extra in (("background-color",backgrounds),("padding",padding),("width",media_widths),
                      ("height",video_heights),("aspect-ratio",video_ratios)):
        for sel,(index,value) in extra.items():
            original = out.get((index,sel))
            if not original and len(out)>=cap:
                continue
            size = len(key)+1+len(value) + (1 if original else len(sel)+2)
            if size<=budget:
                out.setdefault((index,sel),{})[key] = value
                budget -= size
    # Split only after reserving layout, background and padding. Moving a
    # declaration into an existing block costs nothing. Each new block
    # replaces one separator with the selector and two braces.
    for sel,where in positions.items():
        end = merged[sel][0]
        group = out.get((end,sel))
        if group is not merged[sel][1]:
            # Only a background or padding may have fit at this position.
            continue
        extra = sum((index,sel) not in out for index in set(where.values()))
        cost = extra*(len(sel)+1)
        if len(out)+extra>cap or cost>budget:
            continue
        earlier = {}
        for key,index in where.items():
            if index!=end:
                earlier.setdefault(index,{})[key] = group.pop(key)
        for index,props in earlier.items():
            out[index,sel] = props | out.get((index,sel),{})
        budget -= cost
    offsets = _top_offsets(out,nodes) if margins is not None else {}
    if wrapping:
        columns.update(_wrapping_rows(wrapping,nodes))
    if spacing is not None:
        margins.update({i:value for i,(_,value) in offsets.items()})
        margins.update(spacing.resolve(nodes,offsets))
    if root_marker is not None:
        i = root[0]
        nodes[i] = dict(nodes[i],classes=[*nodes[i]["classes"],root_marker])
    if projection is not None:
        emitted = [props for props in out.values() if props]
        projection.update(source_rules=source_rules,emitted_rules=len(emitted),
                          emitted_declarations=sum(len(props) for props in emitted))
    return "".join(encode(sel,out[i,sel]) for i,sel in sorted(out,key=lambda item:item[0]) if out[i,sel]),responsive


# This is a separate allow-list from the painter. The isolated script process
# only needs numeric geometry and known layout keywords, never the source CSS.
_BOX_PROPERTY = re.compile(
    r"(?:(?:min-|max-)?(?:width|height)|box-sizing|display|line-height|font-size|"
    r"flex-direction|flex-wrap|flex-shrink|overflow(?:-x)?|(?:row-|column-)?gap|(?:margin|padding)(?:-(?:top|right|bottom|left))?|"
    r"border(?:-(?:top|right|bottom|left))?(?:-width|-style)?)")
_BOX_LENGTH = re.compile(rf"[+-]?(?:0|{NUM}(?:px|rem|em|%|vw|vh))",re.ASCII)
_BOX_MATH = re.compile(r"calc\((?:[0-9.()+*/ -]|px|rem|em|%|vw|vh)+\)",re.ASCII)
_BOX_STYLES = frozenset("solid double dashed dotted groove ridge inset outset none hidden".split())
_BOX_CHOICES = {
    "display":{"none","block","inline","inline-block","flex","grid"},
    "box-sizing":{"border-box","content-box"},
    "flex-direction":{"row","column","row-reverse","column-reverse"},
    "flex-shrink":{"0","1"},
    "flex-wrap":{"nowrap","wrap","wrap-reverse"},
    "overflow":{"visible","hidden","clip","scroll","auto"},
    "overflow-x":{"visible","hidden","clip","scroll","auto"},
}


def _box_words(value):
    """Keep a whole calc() as one length, including spaces around operators."""
    if "(" not in value:
        return value.split()
    words = []
    start = depth = 0
    for i,c in enumerate(value):
        if c=="(":
            depth += 1
        elif c==")":
            depth -= 1
            if depth<0:
                return []
        elif c==" " and depth==0:
            words.append(value[start:i])
            start = i+1
    return [] if depth else words+[value[start:]]


def _box_declarations(body, variables):
    for pair in _declarations(body):
        name, _, raw = pair.partition(":")
        name = name.strip().lower()
        if not _BOX_PROPERTY.fullmatch(name) or not raw.isascii() or len(raw)>144:
            continue
        important = IMPORTANT.search(raw)
        raw = raw[:important.start()] if important else raw
        if "var(" in raw.lower():
            # Keep custom-property substitution limited to measured lengths.
            # Resolve before case folding. Never send names or source values.
            if name in _BOX_CHOICES or name.startswith("border"):
                continue
            raw = _resolve(raw,variables)
        value = " ".join(raw.lower().split())
        if not value or len(value)>128 or not value.isascii():
            continue
        if name in _BOX_CHOICES:
            if value not in _BOX_CHOICES[name]:
                continue
        elif name.startswith("border"):
            # Never include a color (including a named color) in the payload.
            words = value.split()
            if not name.endswith(("-width","-style")):
                words = [w for w in words if w not in NAMED_COLORS and not re.fullmatch(r"#[\da-f]{3,8}",w)]
            if not 1<=len(words)<=4 or not all(w in _BOX_STYLES or _BOX_LENGTH.fullmatch(w) for w in words):
                continue
            value = " ".join(words)
        elif name=="line-height" and re.fullmatch(NUM,value):
            pass
        else:
            words = _box_words(value)
            limit = 4 if name in ("padding","margin") else 2 if name=="gap" else 1
            if not 1<=len(words)<=limit or not all(_BOX_LENGTH.fullmatch(w) or _BOX_MATH.fullmatch(w) or
                    (w=="auto" and (name.startswith("margin") or name in ("width","height"))) for w in words):
                continue
        yield name+":"+value+("!important" if important else "")


def selector_names(nodes):
    names = {node["tag"] for node in nodes}
    names.update("#"+node["ident"] for node in nodes if 0<len(node["ident"])<256)
    names.update("."+c for node in nodes for c in node["classes"] if len(c)<256)
    return names


def measurement_sheets(sheets, names, width, added=()):
    """Project already admitted external sheets, keyed by their DOM href."""
    # A root variable may be defined in a different sheet or after its use.
    # Bound the active input across sheets as well as the projected output.
    remaining, blocks_left = 2_000_000, 24001
    active = {}
    for href,text in sheets.items():
        if not remaining or not blocks_left or len(active)>=64:
            break
        if not text or len(href)>8192:
            continue
        css = _without_comments(text[:remaining])
        remaining -= min(remaining,len(text))
        active[href] = list(islice(blocks(css,width),blocks_left))
        blocks_left -= len(active[href])
    variables = _root_variables(rule for sheet in active.values() for rule in sheet)
    # Reserve the original projection. New DOM names can use the space
    # left over, without changing cascade order or displacing existing rules.
    selected, budget, slots = [], 65536, 512
    pending, room = [], budget
    order = 0
    for href, sheet in active.items():
        for header,body in sheet:
            if not slots or budget<=0:
                break
            matches = []
            for part in selector_list(header):
                if len(part)>256 or not part.isascii():
                    continue
                # The first CSS whitespace after a hex escape terminates that
                # escape; a second one is a real descendant combinator.
                sel = part.strip()
                parsed = _selector_name(sel)
                if not parsed:
                    continue
                new = False
                for prefix,name in parsed[1]:
                    key = prefix+name if prefix else name.lower()
                    if key=="*" or key in names:
                        continue
                    if key not in added or not room or len(pending)>=512:
                        break
                    new = True
                else:
                    # Preserve CSS escapes for the isolated realm's parser.
                    matches.append((sel,new))
            if not matches:
                continue
            props = ";".join(_box_declarations(body,variables))
            if not props:
                continue
            for sel,new in matches:
                if not slots or not budget:
                    break
                order += 1
                rule = sel+"{"+props+"}"
                if new:
                    if len(pending)<512 and len(rule)<=room:
                        pending.append((order,href,rule))
                        room -= len(rule)
                elif len(rule)<=budget:
                    selected.append((order,href,rule))
                    slots -= 1
                    budget -= len(rule)
    for entry in pending:
        if not slots or not budget:
            break
        if len(entry[2])<=budget:
            selected.append(entry)
            slots -= 1
            budget -= len(entry[2])
    by_href = {}
    for _,href,rule in sorted(selected):
        by_href.setdefault(href,[]).append(rule)
    return [[href,"".join(rules)] for href,rules in by_href.items()]
