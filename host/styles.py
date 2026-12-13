"""Bounded preprocessing for screen styles before Bee computes the cascade."""
import re

PROPERTIES = set("""display grid-template-columns gap row-gap column-gap grid-gap grid-column-gap
grid-row-gap flex-direction flex-wrap flex flex-grow font-family font-weight font-style font-size
white-space text-align text-decoration text-decoration-line list-style list-style-type color""".split())
NUM = r"(?:\d{1,5}(?:\.\d{1,4})?|\.\d{1,4})"
LENGTH = re.compile(rf"({NUM})(px|rem|em)")
FONT_LENGTH = re.compile(rf"({NUM})(px|rem|vw)",re.ASCII)
LIST_TYPES = {"none","decimal","disc","circle","square","inherit","unset","initial"}
VAR = re.compile(r"var\(\s*(--[\w-]+)\s*(?:,\s*([^()]*))?\)")
AUTO = re.compile(r"repeat\(auto-(fit|fill),minmax\((?:min\(100%,)?([\d.]+(?:px|rem|em))\)?,1fr\)\)")
TOKEN = re.compile(r"""(?:/\*.*?\*/|"(?:[^"\\]|\\.)*"|'(?:[^'\\]|\\.)*'|\\.|[{};])""", re.S)


def pixels(value):
    m = LENGTH.fullmatch(value)
    if m:
        return float(m[1]) * (1 if m[2]=="px" else 16)


def screen(query, width):
    for alternative in query.lower().split(","):
        valid = True
        for part in re.split(r"\s+and\s+", alternative.strip()):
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
    start = 0
    for token in TOKEN.finditer(css):
        mark = token[0]
        if mark == ";" and (not stack or stack[-1][1]):
            start = token.end()
        if mark == "{":
            header = css[start:token.start()].strip()
            parent = not stack or stack[-1][1]
            group = parent and (header.startswith("@layer") or
                    (header.startswith("@media") and screen(header[6:],width)))
            stack.append((header if parent and not header.startswith("@") else "",group,token.end()))
            start = token.end()
        elif mark == "}" and stack:
            selector, _, pos = stack.pop()
            if selector and len(selector)<=4096 and token.start()-pos<=16384:
                yield selector, css[pos:token.start()].split("{",1)[0].rsplit("}",1)[-1]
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


def properties(text, variables, width):
    result = {}
    for pair in text.split(";"):
        key, _, val = pair.partition(":")
        key = key.strip().lower()
        if key not in PROPERTIES or len(val)>512:
            continue
        if key=="text-decoration":
            key="text-decoration-line"
        val = val.replace("!important","").strip()
        for _ in range(3):
            if "var(" not in val:
                break
            val = VAR.sub(lambda m:variables.get(m[1],m[2] or ""),val)
            if len(val)>1024:
                val = ""
                break
        if key in ("list-style","list-style-type"):
            val = val.strip().lower()
            if val not in LIST_TYPES:
                continue
            key = "list-style-type"
        if key=="font-size":
            val = font_size(val,width)
        if key in ("gap","column-gap","row-gap","grid-template-columns"):
            val = re.sub(rf"({NUM})rem\b",lambda m:str(round(float(m[1])*16))+"px",val)
        if key=="grid-template-columns" and (m := AUTO.fullmatch("".join(val.split()))):
            size = pixels(m[2])
            if size:
                n = max(1,min(12,int(width/(size+16))))
                val = f"repeat({n},1fr)"
        if val and not any(ch in val for ch in "{};"):
            result[key] = val
    return result


# A single class/id inside :is() has the same specificity as the
# unwrapped compound. Keep its original ancestor/child constraint.
IS_SIMPLE = re.compile(r"(?<![\\:]):is\(\s*([.#][\w-]+)\s*\)", re.I)


def selector_list(header):
    if ":is(" in header.lower():
        header = IS_SIMPLE.sub(r"\1",header)
    if "(" not in header and "[" not in header:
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


def prepare(css, nodes, width):
    css = css[:2_000_000]
    css = re.sub(r"/\*.*?\*/","",css,flags=re.S)
    classes = {name for node in nodes for name in node["classes"]}
    tags = {node["tag"] for node in nodes}
    ids = {node["ident"] for node in nodes}
    variables, merged = {}, {}
    responsive = ("@media" in css or "auto-fit" in css or "auto-fill" in css or
                  re.search(r"[0-9][vV][wW]\b",css) is not None)
    for index,(header,body) in enumerate(blocks(css,width)):
        if index>24000:
            break
        if ":root" in header or header=="html":
            for item in body.split(";"):
                k,_,v = item.partition(":")
                if k.strip().startswith("--") and len(v)<=128:
                    variables[k.strip()] = v.strip()
        props = properties(body,variables,width)
        if not props:
            continue
        for part in selector_list(header):
            sel = part.strip().replace(r"\:",":").replace(r"\/", "/")
            if len(sel)>256 or not sel:
                continue
            if sel.startswith(".") and sel[1:] in classes:
                pass
            elif any(x in sel for x in "[]:~+&()\\") or not re.fullmatch(r"[\w #.*>\-]+",sel):
                continue
            else:
                tokens = re.findall(r"[.#]?[\w-]+",sel)
                if any(t[1:] not in classes if t.startswith(".") else
                       t[1:] not in ids if t.startswith("#") else t.lower() not in tags for t in tokens):
                    continue
            # Reinsert to preserve order when a later breakpoint overrides a utility.
            old = merged.pop(sel,{})
            old.update(props)
            merged[sel] = old
    # Retain layout declarations when a large framework has many color rules.
    cap = min(512,max(24,120_000//max(1,len(nodes))))
    chosen = sorted(merged,key=lambda k:("display" not in merged[k] and "grid-template-columns" not in merged[k],-len(merged[k])))[:cap]
    chosen = set(chosen)
    out = []
    budget = 65536
    for sel,props in merged.items():
        if sel not in chosen:
            continue
        rule = sel+"{"+";".join(k+":"+v for k,v in props.items())+"}"
        if len(rule)<=budget:
            out.append(rule)
            budget -= len(rule)
    return "".join(out),responsive
