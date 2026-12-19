"""A document's private QuickJS process. Its input and output are bounded page data."""
import base64
import hashlib
import json
import os
from pathlib import Path
import re
import subprocess
import sys
from time import monotonic, monotonic_ns
from urllib.parse import urljoin, urlsplit

from transport import origin

from assets import JS_MEDIA, assets

MAX_WIRE = 4 * 1024 * 1024
MAX_SCRIPT_CANDIDATES = 128
MAX_SCRIPT_COMMANDS = 64
MAX_EXTERNAL_SCRIPTS = 24
MAX_MODULE_PATHS = 24
MAX_SCRIPT_BYTES = 1024 * 1024
SCRIPT_SHARE_BYTES = 128 * 1024
SCRIPT_VERIFIED_BYTES = 384 * 1024
SCRIPT_FILE_BYTES = MAX_SCRIPT_BYTES
# Only ECMAScript whitespace and line terminators already ignored by str.strip().
# Python also strips U+001C–001F and U+0085, which are not JS whitespace.
_SPACE = r"\t-\r \u00a0\u1680\u2000-\u200a\u2028\u2029\u202f\u205f\u3000"
_BLANK_CLASSIC = re.compile(rf"[{_SPACE}]*")
# Stop at the first closing delimiter. Backtracking past it could hide real code.
_INERT_INLINE = re.compile(
    rf"(?:[{_SPACE}\ufeff;]++|//[^\r\n\u2028\u2029\0]*+|(?>/\*[^\0]*?\*/))*+")


class ScriptPlan(list):
    """Keep (kind, source) execution order and the matching external module IDs."""
    def __init__(self):
        super().__init__()
        self.module_paths = {}
        self.module_sources = []
        self.data = {}
        self.nodes = {}
        self.source_limit = None
        self.initializer_bytes_saved = 0
        self.map_comment_bytes_saved = 0
        self.largest_initializer_attempt = None
        self.blocked_external_initializer_attempt = None
        self.execution = {}
        self.resource_events = {}
        self.inert_inline = 0
        self.omitted_resources = []


_DATA_VAR = re.compile(r"[ \t\r\n]*var[ \t\r\n]+([a-zA-Z_$][a-zA-Z0-9_$]{0,127})[ \t\r\n]*=[ \t\r\n]*")
_DATA_GLOBAL = re.compile(
    r'[ \t\r\n]*(?:window|globalThis)[ \t\r\n]*\[[ \t\r\n]*"'
    r'([a-zA-Z_$][a-zA-Z0-9_$]{0,127})"[ \t\r\n]*\][ \t\r\n]*=[ \t\r\n]*')
_IDENTIFIER = r"[a-zA-Z_$][a-zA-Z0-9_$]{0,127}"
_DATA_CALL = re.compile(
    r"[ \t\r\n]*" + _IDENTIFIER +
    r"(?:[ \t\r\n]*\.[ \t\r\n]*" + _IDENTIFIER + r"){0,3}[ \t\r\n]*\([ \t\r\n]*(?=[{\[])")
_DATA_WRAPPED = re.compile(r"[ \t\r\n]*\([ \t\r\n]*(?=[{\[])")
_INITIALIZER_PREFIX_FORMS = (
    ("leading-comment", re.compile(r"[ \t\r\n]*(?://|/\*)")),
    ("let-const", re.compile(r"[ \t\r\n]*(?:let|const)\b")),
    ("global-dot", re.compile(r"[ \t\r\n]*(?:window|globalThis)[ \t\r\n]*\.")),
    ("bare-assignment", re.compile(r"[ \t\r\n]*" + _IDENTIFIER + r"[ \t\r\n]*=")),
    ("computed-call", re.compile(r"[ \t\r\n]*" + _IDENTIFIER +
        r"(?:[ \t\r\n]*\.[ \t\r\n]*" + _IDENTIFIER +
        r"){0,3}[ \t\r\n]*\[[^\]\r\n]{1,256}\][ \t\r\n]*\(")),
    ("parenthesized-function", re.compile(
        r"[ \t\r\n]*\([ \t\r\n]*(?:async[ \t\r\n]+)?function\b")),
    ("parenthesized-json", re.compile(r"[ \t\r\n]*\([ \t\r\n]*[\[{]")),
    ("parenthesized-other", re.compile(r"[ \t\r\n]*\(")),
    ("direct-array", re.compile(r"[ \t\r\n]*\[")),
    ("direct-object", re.compile(r"[ \t\r\n]*\{")),
)
_RESERVED = frozenset("""
    arguments await break case catch class const continue debugger default delete do else enum
    eval export extends false finally for function if implements import in instanceof interface
    let new null package private protected public return static super switch this throw true try
    typeof var void while with yield __proto__ constructor prototype
""".split())


def _literal_objects(kids):
    """Accept an entire block of bounded JSON declarations or none of it."""
    source = "".join(k for k in kids if isinstance(k,str))
    if len(source)>65536 or len(source.encode("utf-8"))>65536:
        return None
    def unique(pairs):
        obj = dict(pairs)
        if len(obj)!=len(pairs) or "__proto__" in obj:
            raise ValueError("Ambiguous configuration")
        return obj

    decoder = json.JSONDecoder(object_pairs_hook=unique)
    source = source.rstrip(" \t\r\n")
    values = {}
    offset = 0
    while offset<len(source):
        match = _DATA_VAR.match(source,offset)
        if not match or match[1] in _RESERVED or match[1] in values or len(values)>=8:
            return None
        try:
            value,offset = decoder.raw_decode(source,match.end())
        except (ValueError,RecursionError):
            return None
        if not isinstance(value,dict):
            return None
        values[match[1]] = value
        while offset<len(source) and source[offset] in " \t\r\n":
            offset += 1
        if offset<len(source):
            if source[offset]!=";":
                return None
            offset += 1
    if not values:
        return None
    stack = [(values,0)]
    count = 0
    while stack:
        item,depth = stack.pop()
        if depth>32 or (isinstance(item,(int,float)) and not -(2**53)<item<2**53):
            return None
        if isinstance(item,(list,dict)):
            count += len(item)
            if count>2048:
                return None
            children = item.values() if isinstance(item,dict) else item
            stack.extend((child,depth+1) for child in children)
    return {"op":"data","bindings":list(values.items())}


def _module_path(url):
    # Same origin was checked by assets. Do not invent a mapping for
    # fragments, percent escapes, ambiguous paths or empty queries.
    parts = urlsplit(url)
    path = parts.path + ("?" + parts.query if parts.query else "")
    if ("#" not in url and not url.endswith("?") and len(path)<=2048
            and re.fullmatch(r"/(?:[A-Za-z0-9._~-]+/)*[A-Za-z0-9._~-]+(?:\?[A-Za-z0-9._~=&-]+)?",path)
            and not {".",".."}.intersection(parts.path.split("/"))):
        return path
    return None


def _scanner_path(engine=None):
    # A browser session must use the scanner packaged beside its selected
    # renderer. Environment fallback exists only for direct loader tests.
    if engine is not None:
        return Path(engine).resolve().with_name("crownboard-js")
    configured = os.environ.get("HIVE_ENGINE")
    candidates = []
    if configured:
        candidates.append(Path(configured).resolve().with_name("crownboard-js"))
    if len(sys.argv)>1 and not sys.argv[1].startswith("-"):
        candidates.append(Path(sys.argv[1]).resolve().with_name("crownboard-js"))
    candidates.append(Path(__file__).resolve().parents[1]/".build"/"crownboard-js")
    return next((path for path in candidates if path.is_file()),candidates[-1])


def _scan_imports(source, deadline, engine=None):
    """Ask the parse-only helper for direct static imports, fail closed."""
    remaining = deadline-monotonic()
    if remaining<=0:
        return None
    try:
        result = subprocess.run([_scanner_path(engine),"--scan-imports"],input=source.encode("utf-8"),
                                stdout=subprocess.PIPE,stderr=subprocess.DEVNULL,
                                timeout=remaining,env={})
    except (OSError,subprocess.TimeoutExpired,UnicodeError):
        return None
    if result.returncode or len(result.stdout)>65536:
        return None
    try:
        found = json.loads(result.stdout)
    except (UnicodeDecodeError,json.JSONDecodeError):
        return None
    try:
        invalid = (not isinstance(found,list) or len(found)>24 or
                   any(not isinstance(value,str) or not value or
                       len(value.encode("utf-8"))>2048 for value in found) or
                   len(set(found))!=len(found))
    except UnicodeEncodeError:
        return None
    if invalid:
        return None
    return found


def _module_dependency(parent, specifier, document):
    """Resolve the deliberately narrow static-import URL subset."""
    if (not isinstance(specifier,str) or not specifier.startswith(("./","../")) or
            any(ord(character)<0x20 or ord(character)==0x7f for character in specifier) or
            "%" in specifier or "\\" in specifier or "#" in specifier or
            specifier.endswith("?")):
        return None
    try:
        relative = urlsplit(specifier)
        base = urlsplit(parent)
        if (relative.scheme or relative.netloc or relative.fragment or not relative.path or
                base.scheme.lower()!="https" or base.username is not None or base.password is not None):
            return None
        depth = len([piece for piece in base.path.split("/")[:-1] if piece])
        pieces = relative.path.split("/")
        position = 0
        while position<len(pieces) and pieces[position] in (".",".."):
            piece = pieces[position]
            if piece=="..":
                depth -= 1
                if depth<0:
                    return None
            position += 1
        # Match the runtime resolver: dot segments and empty segments are
        # allowed only in the leading ./ or ../ chain.
        if position==len(pieces) or any(piece in ("",".","..") for piece in pieces[position:]):
            return None
        target = urljoin(parent,specifier)
        parts = urlsplit(target)
        path = _module_path(target)
        if (not path or parts.scheme.lower()!="https" or parts.username is not None or
                parts.password is not None or parts.fragment or "%" in target or "\\" in target or
                origin(target)!=origin(parent) or origin(target)!=origin(document)):
            return None
        return target,path
    except (ValueError,UnicodeError):
        return None


def _integrity(value):
    """Bounded, canonical SHA metadata only. Never fall back to a weaker hash."""
    if len(value)>4096 or not value.isascii() or any(
            c.isspace() and c not in " \t\n\r\f" for c in value):
        return None
    strongest = 0
    accepted = set()
    for token in value.split():
        name, _, encoded = token.partition("-")
        size = {"sha256":32,"sha384":48,"sha512":64}.get(name)
        if not size:
            return None
        try:
            digest = base64.b64decode(encoded,validate=True)
        except ValueError:
            return None
        if len(digest)!=size or base64.b64encode(digest).decode()!=encoded:
            return None
        if size>strongest:
            strongest = size
            accepted.clear()
        if size==strongest:
            accepted.add(digest)
    return (f"sha{strongest*8}", accepted) if accepted else None


def _decoded_source(ref, value, integrity):
    if ref in integrity:
        algorithm, accepted = integrity[ref]
        if not isinstance(value,bytes) or hashlib.new(algorithm,value).digest() not in accepted:
            return None
        try:
            return value.decode("utf-8-sig")
        except UnicodeDecodeError:
            return None
    return value if isinstance(value,str) else None


def _classic_input(source):
    """Omit a whole leading comment line only from the compiler input."""
    if not source.startswith("/*") or source.startswith(("/*#", "/*@")):
        return source
    end = source.find("*/", 2)
    if end < 0 or not source.startswith(("\n", "\r\n"), end+2):
        return source
    header = source[:end+2]
    if "\0" in header or "\u2028" in header or "\u2029" in header or header.count("\r") != header.count("\r\n"):
        return source
    # Keep line and column numbers, and never move a hashbang to byte zero.
    tail = source[end+2:]
    if not tail.strip():
        return source
    return "\n"*header.count("\n") + tail


_MAP_LINE = re.compile(r"//# sourceMappingURL=[A-Za-z0-9._~:/?&=+%@,-]{1,2048}")


def _without_map_line(source):
    """QuickJS ignores source maps. Only omit a dedicated, terminal ASCII directive."""
    end = len(source)
    if source.endswith("\n"):
        end -= 2 if source.endswith("\r\n") else 1
    start = source.rfind("\n", max(0,end-2080), end) + 1
    # No quotes, backticks, escapes or comment terminators can follow the
    # marker. Never rewrite a function body, string, or sourceURL directive.
    if not start or not _MAP_LINE.fullmatch(source,start,end) or not source[:start].strip():
        return source
    return source[:start] + source[end:]


_ASCII_ESCAPE = re.compile(r"(?<!\\)\\u00([2-6][0-9a-fA-F]|7[0-9a-eA-E])")


def _initializer_input(source):
    """Shorten literal escapes in a complete JSON declaration, never in function source."""
    call = False
    wrapped = False
    match = _DATA_VAR.match(source)
    if match is None:
        match = _DATA_GLOBAL.match(source)
    if match is None:
        match = _DATA_CALL.match(source)
        call = match is not None
    if match is None:
        match = _DATA_WRAPPED.match(source)
        wrapped = match is not None
    binding = not call and not wrapped
    if not match or (binding and (match[1] in _RESERVED or
            match[1] in {"__proto__","constructor","prototype"})):
        return source,"not-var"
    if not source.startswith(("{","["), match.end()):
        return source,"expression"
    escapes = source.count(r"\u00")
    if not escapes:
        return source,"no-u00"
    if escapes > 32768 or source.count(",") > 32768:
        return source,"scan-limit"

    def values(pairs):
        keys = {key for key,_ in pairs}
        if "__proto__" in keys or len(keys) != len(pairs):
            raise ValueError("Ambiguous object")
        return [v for _,v in pairs]

    def reject(_):
        raise ValueError("Non-JSON constant")

    try:
        decoder = json.JSONDecoder(object_pairs_hook=values,parse_constant=reject)
        value,end = decoder.raw_decode(source,match.end())
    except (ValueError,RecursionError):
        return source,"non-json"
    raw_tail = source[end:]
    tail = raw_tail.strip(" \r\t\n")
    if wrapped:
        complete = re.fullmatch(r"[ \t\r\n]*\)[ \t\r\n]*;?[ \t\r\n]*",raw_tail) is not None
    else:
        complete = tail in ((")",");") if call else ("",";"))
    if not complete:
        return source,"trailing-code"
    stack = [(value,0)]
    while stack:
        item,depth = stack.pop()
        if depth>32:
            return source,"depth"
        if isinstance(item,list):
            stack.extend((v,depth+1) for v in item if isinstance(v,list))

    # Keep syntax, line endings, numeric spellings and escaped backslashes.
    # Only the compiler receives this copy. The script node keeps its text.
    def literal(m):
        char = chr(int(m[1],16))
        return m[0] if char in '"\\<>' else char
    result = source[:match.end()] + _ASCII_ESCAPE.sub(literal,source[match.end():end]) + source[end:]
    return result,"shortened" if result != source else "no-safe-escape"


def _initializer_prefix_form(source):
    """Classify an unsupported prefix without retaining any page text."""
    return next((name for name,pattern in _INITIALIZER_PREFIX_FORMS if pattern.match(source)),"other")


_IIFE_SIMPLE_LITERAL = (
    r'(?:true|false|null|-?(?:0|[1-9][0-9]{0,15})(?:\.[0-9]+)?(?:[eE][+-]?[0-9]+)?|'
    r'"(?:\\[^\r\n]|[^"\\\r\n])*"|\'(?:\\[^\r\n]|[^\'\\\r\n])*\')')
_IIFE_SIMPLE_IDENTIFIER = (
    _IDENTIFIER + r"(?:[ \t\r\n]*\.[ \t\r\n]*" + _IDENTIFIER + r"){0,3}")
_IIFE_SIMPLE = rf"(?:{_IIFE_SIMPLE_LITERAL}|{_IIFE_SIMPLE_IDENTIFIER})"
_IIFE_PREFIXES = tuple(re.compile(pattern) for pattern in (
    r"\)[ \t\r\n]*\([ \t\r\n]*(?=[{\[])",
    rf"\)[ \t\r\n]*\([ \t\r\n]*{_IIFE_SIMPLE}[ \t\r\n]*,[ \t\r\n]*(?=[{{\[])",
    rf"\)[ \t\r\n]*\([ \t\r\n]*{_IIFE_SIMPLE}[ \t\r\n]*,[ \t\r\n]*"
    rf"{_IIFE_SIMPLE}[ \t\r\n]*,[ \t\r\n]*(?=[{{\[])",
))
_IIFE_SUFFIXES = tuple(re.compile(pattern) for pattern in (
    r"[ \t\r\n]*\)[ \t\r\n]*;?[ \t\r\n]*",
    rf"[ \t\r\n]*,[ \t\r\n]*(?P<a>{_IIFE_SIMPLE})[ \t\r\n]*"
    r"\)[ \t\r\n]*;?[ \t\r\n]*",
    rf"[ \t\r\n]*,[ \t\r\n]*(?P<a>{_IIFE_SIMPLE})[ \t\r\n]*,[ \t\r\n]*"
    rf"(?P<b>{_IIFE_SIMPLE})[ \t\r\n]*\)[ \t\r\n]*;?[ \t\r\n]*",
))
_IIFE_LITERAL = re.compile(_IIFE_SIMPLE_LITERAL)
_IIFE_ANONYMOUS_FUNCTION = re.compile(
    r"[ \t\r\n]*(?:async[ \t]+)?function(?:[ \t\r\n]*\*)?[ \t\r\n]*(?=\()")
_IIFE_NAMED_FUNCTION = re.compile(
    r"[ \t\r\n]*(?:async[ \t]+)?function(?:"
    r"[ \t\r\n]*\*[ \t\r\n]*" + _IDENTIFIER + r"|[ \t\r\n]+" + _IDENTIFIER +
    r")[ \t\r\n]*(?=\()")


def _iife_json_argument_probe(source, engine=None):
    """Describe one strict-JSON IIFE argument without retaining page text."""
    # The final four integers expose only which bounded proof gate was
    # reached. They never retain source text, names, values or locations.
    empty = ("none",0,0,0,"none",0,0,0,0,0)
    if _initializer_prefix_form(source)!="parenthesized-function":
        return empty
    if (len(source)>MAX_SCRIPT_BYTES or source.count(r"\u00")>32768
            or source.count(",")>32768):
        return ("scan-limit",0,0,0,"none",0,0,0,0,0)

    def values(pairs):
        keys = {key for key,_ in pairs}
        if "__proto__" in keys or len(keys)!=len(pairs):
            raise ValueError("Ambiguous object")
        return [value for _,value in pairs]

    def reject(_):
        raise ValueError("Non-JSON constant")

    decoder = json.JSONDecoder(object_pairs_hook=values,parse_constant=reject)
    found = []
    attempts = 0
    json_decodes = 0
    suffix_matches = 0
    for position,prefix in enumerate(_IIFE_PREFIXES,1):
        for match in prefix.finditer(source):
            attempts += 1
            if attempts>64:
                return ("scan-limit",64,0,0,"none",0,64,
                        min(json_decodes,64),min(suffix_matches,64),0)
            try:
                value,end = decoder.raw_decode(source,match.end())
            except (ValueError,RecursionError):
                continue
            json_decodes += 1
            suffix_count = next((index for index,pattern in enumerate(_IIFE_SUFFIXES)
                                 if pattern.fullmatch(source,end)),None)
            if suffix_count is None:
                continue
            suffix_matches += 1
            suffix_match = _IIFE_SUFFIXES[suffix_count].fullmatch(source,end)
            stack = [(value,0)]
            invalid = False
            while stack:
                item,depth = stack.pop()
                if depth>32 or (isinstance(item,(int,float)) and
                        not -(2**53)<item<2**53):
                    invalid = True
                    break
                if isinstance(item,list):
                    stack.extend((child,depth+1) for child in item)
            if invalid:
                continue
            kinds = ["literal" if _IIFE_LITERAL.fullmatch(suffix_match[name]) else "identifier"
                     for name in ("a","b") if suffix_match.groupdict().get(name) is not None]
            kind = "none" if not kinds else kinds[0] if len(set(kinds))==1 else "mixed"
            safe = sum(chr(int(escape[1],16)) not in '"\\<>'
                       for escape in _ASCII_ESCAPE.finditer(source,match.end(),end))
            found.append((match.start(),match.end(),end,position,suffix_count,kind,safe))
    if not found:
        return empty[:6]+(attempts,min(json_decodes,64),min(suffix_matches,64),0)
    if len(found)!=1:
        return ("ambiguous",min(len(found),64),0,0,"none",0,
                attempts,min(json_decodes,64),min(suffix_matches,64),0)
    call_close,_,_,position,suffix_count,kind,safe = found[0]
    head = len(source)-len(source.lstrip(" \t\r\n"))
    checked = source[head+1:call_close]
    anonymous = _IIFE_ANONYMOUS_FUNCTION.match(checked)
    if anonymous is not None:
        checked = checked[:anonymous.end()]+" __qhIIFEProbe"+checked[anonymous.end():]
    elif _IIFE_NAMED_FUNCTION.match(checked) is None:
        return ("parse-failed",1,position,suffix_count,"other",0,
                attempts,min(json_decodes,64),min(suffix_matches,64),0)
    # A standalone declaration proves that call_close immediately closes the
    # prefix-classified function, not a comma, operator or later expression.
    try:
        oversized = len(checked.encode("utf-8"))>len(source.encode("utf-8"))
    except UnicodeEncodeError:
        return ("parse-failed",1,position,suffix_count,"other",0,
                attempts,min(json_decodes,64),min(suffix_matches,64),0)
    if oversized:
        return ("scan-limit",1,0,0,"none",0,
                attempts,min(json_decodes,64),min(suffix_matches,64),0)
    if _scan_imports(checked,monotonic()+1.0,engine)!=[]:
        return ("parse-failed",1,position,suffix_count,"other",0,
                attempts,min(json_decodes,64),min(suffix_matches,64),0)
    return ("eligible",1,position,suffix_count,kind,min(safe,32768),
            attempts,min(json_decodes,64),min(suffix_matches,64),1)


def _direct_classic(tree, address, attrs):
    # Avoid base-dependent resolution in the locked realm. No credentials,
    # redirects, modules or cross-origin loads, even with a matching nonce.
    src = attrs["src"]
    if (tree.has_base or not src.startswith(("/", "https://")) or src.startswith("//")
            or src != src.strip() or any(ord(c)<32 or ord(c)==127 for c in src)
            or attrs.get("crossorigin","").lower() not in ("","anonymous")):
        return False
    try:
        return origin(urljoin(tree.base,src)) == origin(address)
    except ValueError:
        return False


_HTML_SPACE = " \t\r\n\f"
_CLASSIC_LANGUAGES = frozenset((
    "javascript", "ecmascript", "x-javascript", "x-ecmascript", "jscript", "livescript",
    "javascript1.0", "javascript1.1", "javascript1.2", "javascript1.3", "javascript1.4", "javascript1.5",
))
# HTML accepts legacy JavaScript type strings independently of the
# stricter MIME allowlist applied to downloaded responses.
_CLASSIC_TYPES = frozenset("text/"+value for value in _CLASSIC_LANGUAGES) | {
    "application/javascript", "application/ecmascript", "application/x-javascript", "application/x-ecmascript",
}


def _script_kind(attrs):
    # HTML consults language only when type is absent. Neither legacy
    # attribute changes the permitted response MIME types or CSP grants.
    if "type" in attrs:
        kind = attrs["type"].strip(_HTML_SPACE).lower() if attrs["type"] else "text/javascript"
        if kind == "module":
            return kind
        if kind not in _CLASSIC_TYPES:
            return None
    elif attrs.get("language") and attrs["language"].lower() not in _CLASSIC_LANGUAGES:
        return None
    if "nomodule" in attrs:
        return None
    if "for" in attrs and "event" in attrs:
        if (attrs["for"].strip(_HTML_SPACE).lower() != "window" or
                attrs["event"].strip(_HTML_SPACE).lower() not in ("onload","onload()")):
            return None
    return "classic"


def scripts(tree, address, mode, cafile, jar=None, *, policy=None, observations=None, startup=None,
            engine=None, allow_external=True):
    planned = []
    integrity = {}
    handlers = False
    # CSP alternatives apply per element. A nonce can admit inline code while
    # an explicit origin admits a different external element in the same page.
    pinned_refs = set()
    anonymous_refs = set()
    source_refs = set()
    data = {}
    allow_data = policy is not None and policy.permits_inline_data()
    for i, (ref, tag, attrs, kids) in enumerate(tree.dom):
        if any(tree.nodes[p]["tag"] in ("iframe", "template", "noscript", "svg", "math", "object")
               for p in tree.nodes[i]["path"][:-1]):
            continue
        if policy is None:
            handlers |= "onclick" in attrs or "onload" in attrs
        if tag != "script" or (attrs.get("src") and not allow_external):
            continue
        kind = _script_kind(attrs)
        if kind is None:
            continue
        source_allowed = False
        source_cross_origin = False
        if policy is not None:
            if ref in tree.ineligible_nonces:
                continue
            if policy.locked_sinks and (not policy.grants(attrs.get("nonce"))
                    or kind != "classic"
                    or ("src" in attrs and not _direct_classic(tree,address,attrs))):
                continue
            if attrs.get("src") and attrs["src"].strip()==attrs["src"]:
                try:
                    resolved = urljoin(tree.base,attrs["src"])
                    source_allowed = policy.permits_script_url(address,resolved)
                    source_cross_origin = origin(resolved) != origin(address)
                except ValueError:
                    pass
            if not source_allowed and not policy.grants(attrs.get("nonce")):
                if not allow_data or attrs.keys()-{"id","type"} or kind != "classic":
                    continue
                config = _literal_objects(kids)
                if config is None:
                    continue
                data[ref] = config
        # Cross-origin modules, CORS-settings and SRI require response CORS
        # validation which is not yet exposed by the transport. Ordinary
        # classics are loaded credentiallessly: third-party cookies never
        # leave the profile and every redirect remains CSP-constrained.
        if (source_allowed and source_cross_origin and
                (kind=="module" or "crossorigin" in attrs or "integrity" in attrs)):
            continue
        if source_allowed and source_cross_origin:
            anonymous_refs.add(ref)
        if source_allowed:
            source_refs.add(ref)
        if "integrity" in attrs:
            check = _integrity(attrs["integrity"])
            if not check or not attrs.get("src","").strip():
                continue
            integrity[ref] = check
            if source_allowed and "nonce" not in attrs:
                pinned_refs.add(ref)
        planned.append((ref, "j" if ref in data else "m" if kind == "module" else "s", attrs, kids))
        if len(planned) == MAX_SCRIPT_CANDIDATES:
            break
    refs = [(ref, attrs["src"]) for ref, _, attrs, _ in planned if attrs.get("src")]
    # One four-second batch may attempt 24 unique URLs. Every URL keeps a
    # 128 KiB share of the fixed 3 MiB accepted-representation total. Eligible
    # scripts may reuse only earlier unused shares, in document order, up to
    # 1 MiB per file. An unframed oversize check may consume one validation
    # byte per response, but never returns or executes it. Pinned classic
    # scripts remain fixed at 128 KiB.
    external_refs = {ref for ref,_,attrs,_ in planned if attrs.get("src")}
    module_keys = {ref for ref,kind,attrs,_ in planned if kind=="m" and attrs.get("src")}
    root_module_keys = [ref for ref,kind,attrs,_ in planned if kind=="m" and attrs.get("src")]
    expanded_keys = (external_refs - pinned_refs) | module_keys
    key_ceilings = {ref:(SCRIPT_FILE_BYTES if ref in module_keys else
                         SCRIPT_SHARE_BYTES if ref in pinned_refs else
                         SCRIPT_VERIFIED_BYTES if ref in integrity else SCRIPT_FILE_BYTES)
                    for ref in external_refs}
    addresses = {}
    options = {"module_keys":module_keys, "module_ceiling":SCRIPT_FILE_BYTES,
               "expanded_keys":expanded_keys, "expanded_ceiling":SCRIPT_FILE_BYTES,
               "key_ceilings":key_ceilings}
    if policy is not None and policy.locked_sinks:
        options["direct_anonymous"] = True
    if anonymous_refs:
        options["anonymous_keys"] = anonymous_refs
    if source_refs:
        options["source_keys"] = source_refs
    has_importmap = any(tag=="script" and attrs.get("type","").strip().lower()=="importmap"
                        for _,tag,attrs,_ in tree.dom)
    closure_enabled = bool(root_module_keys) and not has_importmap
    closure_records = {}
    closure_order = []
    closure_edges = {}
    invalid_paths = set()
    known_paths = set()
    dependency_keys = set()
    first_round = True
    closure_roots = []
    unresolved = set()

    def prioritize(discovered,slots):
        # Only the last, overflowing BFS frontier can change. A root needs
        # every known branch, including imports shared with another root.
        # Unknown descendants and response sizes cannot be predicted here.
        if not 0 < slots < len(discovered):
            return discovered
        paths = [key[1] for key,_ in discovered]
        pending = set(paths)
        groups = []
        for root in closure_roots:
            missing = set()
            seen = {root}
            parents = [root]
            for path in parents:
                if path in unresolved or path in invalid_paths or path not in closure_edges:
                    break
                for child in closure_edges[path]:
                    if child in pending:
                        missing.add(child)
                    elif child not in seen:
                        seen.add(child)
                        parents.append(child)
            else:
                if 0 < len(missing) <= slots:
                    # Bytes borrowed from the shared pool that are wasted
                    # when the root cannot run. Never displace more roots
                    # just to save a single large bundle.
                    borrowed = max(0,len(closure_records[root][1].encode("utf-8"))-SCRIPT_SHARE_BYTES)
                    groups.append((missing,borrowed))
        # Try the fewest outstanding imports first. On equal coverage,
        # avoid wasting borrowed bytes, then keep the original BFS order.
        prefix = set(paths[:slots])
        def candidate(order):
            selected = set()
            while len(selected)<slots:
                extra = min((group-selected for group,_ in order if not group <= selected),
                            key=len,default=None)
                if not extra or len(selected)+len(extra)>slots:
                    break
                selected.update(extra)
            for path in paths:
                if len(selected)==slots:
                    break
                selected.add(path)
            return selected
        def coverage(selected):
            saved = [borrowed for group,borrowed in groups if group <= selected]
            return len(saved),sum(saved)
        choices = [prefix,candidate(groups)]
        if any(borrowed for _,borrowed in groups):
            choices.append(candidate(sorted(groups,key=lambda pair:-pair[1])))
        selected = max(choices,key=coverage)
        if selected == prefix:
            return discovered
        return sorted(discovered,key=lambda item:item[0][1] not in selected)

    def expand_modules(batch,deadline,attempted,slots):
        nonlocal first_round
        keys = root_module_keys if first_round else [key for key in batch if key in dependency_keys]
        level = []
        for key in keys:
            source = _decoded_source(key,batch.get(key),integrity)
            url = addresses.get(key)
            path = _module_path(url) if url else None
            if source is None or path is None:
                continue
            previous = closure_records.get(path)
            if previous is not None:
                if previous[1] != source:
                    invalid_paths.add(path)
                    closure_records.pop(path,None)
                continue
            if path in invalid_paths:
                continue
            closure_records[path] = (url,source)
            closure_order.append(path)
            known_paths.add(path)
            level.append(path)
        if first_round:
            closure_roots.extend(level)
            first_round = False
        discovered = []
        for path in level:
            if path in invalid_paths:
                continue
            url, source = closure_records[path]
            specifiers = _scan_imports(source,deadline,engine)
            if specifiers is None:
                continue
            edges = closure_edges.setdefault(path,[])
            for specifier in specifiers:
                resolved = _module_dependency(url,specifier,address)
                if resolved is None:
                    unresolved.add(path)
                    continue
                target, target_path = resolved
                edges.append(target_path)
                if target_path in known_paths or target_path in invalid_paths:
                    continue
                if policy is not None and policy.permits_script_url(address,target) is not True:
                    unresolved.add(path)
                    continue
                known_paths.add(target_path)
                if target in attempted:
                    # Preserve path deduplication even for a rejected URL.
                    continue
                key = ("module",target_path)
                dependency_keys.add(key)
                discovered.append((key,target))
        return prioritize(discovered,slots)

    if policy is not None and (source_refs or closure_enabled):
        options["url_policy"] = lambda url: policy.permits_script_url(address,url)
    if closure_enabled:
        options["module_addresses"] = addresses
        options.update(expand=expand_modules,dependency_keys=dependency_keys)
    fetched = assets(refs, tree.base, address, mode, cafile, media=JS_MEDIA,
                     count=MAX_EXTERNAL_SCRIPTS, size=SCRIPT_SHARE_BYTES,
                     jar=jar, raw_keys=integrity.keys(), observations=observations, startup=startup, **options) if refs else {}
    immediate, deferred = [], []
    plan = ScriptPlan()
    plan.locked_sinks = policy is not None and policy.locked_sinks
    # Parser-blocking/async classics use a transient pool; deferred classics
    # and all modules use a retained pool. Bound them independently. Classic
    # sources are evaluated one command at a time by the isolated runtime,
    # while modules and their dependencies remain registered. Scheduling is
    # kept separate below so async modules preserve their existing order.
    # Reserve only the other phase's actual valid demand, up to its original
    # 1 MiB guarantee. When both phases participate, retained classics can
    # borrow the unused part without raising the hard 2 MiB aggregate ceiling.
    # A single-phase page keeps the old 1 MiB ceiling. Decode once so an
    # integrity check cannot disagree between reservation and admission.
    decoded = []
    decoded_integrity = {}
    classics = {}
    map_savings = {}
    empty_responses = set()
    execution_metadata = {}
    transient_demand = 0
    for position,(ref,kind,attrs,kids) in enumerate(planned,1):
        retained = kind == "m" or ("defer" in attrs and "src" in attrs and "async" not in attrs)
        execution_metadata[ref] = {
            "candidate":position,
            "external":"src" in attrs,
            "phase":"retained" if retained else "transient",
        }
        value = fetched.get(ref, "") if "src" in attrs else "".join(x for x in kids if isinstance(x,str))
        cache_key = None
        if ref in integrity and isinstance(value,bytes):
            algorithm,accepted = integrity[ref]
            cache_key = (id(value),algorithm,frozenset(accepted))
        if cache_key is not None and cache_key in decoded_integrity:
            source = decoded_integrity[cache_key]
        else:
            source = _decoded_source(ref,value,integrity)
            if cache_key is not None:
                decoded_integrity[cache_key] = source
        try:
            size = len(source.encode("utf-8")) if source is not None else None
        except UnicodeEncodeError:
            source = size = None
        # Check the full response and its integrity before reducing compiler
        # traffic. Repeated tags still pay for each execution, but share text.
        if kind=="s" and "src" in attrs and size is not None and size<=MAX_SCRIPT_BYTES:
            key = id(source)
            if key not in classics:
                body = _classic_input(source)
                compiled = _without_map_line(body)
                length = size if compiled is source else len(compiled.encode("utf-8"))
                classics[key] = (compiled, length, len(body)-len(compiled))
            source, size, saved = classics[key]
            if saved:
                map_savings[ref] = saved
        # A skipped classic neither spends execution bytes nor unlocks deferred
        # borrowing. Keep the candidate position and oversized-file diagnostics.
        if kind=="s" and size is not None and size<=MAX_SCRIPT_BYTES and _BLANK_CLASSIC.fullmatch(source):
            if ref in fetched:
                empty_responses.add(ref)
            source = size = None
        decoded.append((ref,kind,attrs,source,size,retained))
        # A single source never borrows past the unchanged per-file/source
        # ceiling, so an oversized candidate creates no executable demand.
        if not retained and size is not None and size <= MAX_SCRIPT_BYTES:
            transient_demand = min(MAX_SCRIPT_BYTES,transient_demand+size)
    # Transient classics retain their original 1 MiB ceiling. Retained code
    # may use only the part of the 2 MiB aggregate that valid transient code
    # does not need. This is deliberately one-way: an ordinary page cannot
    # gain additional immediate execution authority merely by omitting defer.
    # Borrowing is continuous: one transient byte can unlock at most one
    # retained byte, and admitted bytes can still never cross the aggregate.
    shared = min(transient_demand,MAX_SCRIPT_BYTES-transient_demand)
    phase_limit = {False:MAX_SCRIPT_BYTES, True:MAX_SCRIPT_BYTES+shared}
    source_bytes = {False:0, True:0}
    module_bytes = 0
    limited = {False:False, True:False}
    reserved = 0
    admitted_modules = {}
    freeze_aliases = False
    initializers = []
    largest_initializer_source = None

    def reconsider(node, text, length):
        nonlocal largest_initializer_source
        compiled, attempt = inspect_initializer(
            text, execution_metadata[node]["candidate"], length)
        largest = plan.largest_initializer_attempt
        if largest is None or length > largest["bytes"]:
            plan.largest_initializer_attempt = attempt
            largest_initializer_source = (text if attempt.get("outcome")=="not-var"
                and attempt.get("prefix_form")=="parenthesized-function"
                and attempt.get("u00",0) else None)
        return compiled

    def inspect_initializer(text, candidate, length):
        compiled, outcome = _initializer_input(text)
        attempt = dict(candidate=candidate, bytes=length, outcome=outcome,
                       u00=text.count(r"\u00"), commas=text.count(","))
        if outcome=="not-var":
            attempt["prefix_form"] = _initializer_prefix_form(text)
        return compiled, attempt

    for position,(ref,kind,attrs,source,size,retained) in enumerate(decoded,1):
        phase_remaining = phase_limit[retained]-source_bytes[retained]-(reserved if retained else 0)
        module_remaining = MAX_SCRIPT_BYTES-module_bytes-reserved if kind=="m" else phase_remaining
        remaining = min(phase_remaining,module_remaining)
        # Recovery in either pool must not reorder a later source ahead of an
        # already admitted command and thereby evict it at the global command
        # ceiling. Before a source miss, final selection still follows normal
        # execution order (immediate commands before deferred commands).
        if any(limited.values()) and len(immediate)+len(deferred)>=MAX_SCRIPT_COMMANDS:
            continue
        if limited[retained]:
            if remaining<=0 and (retained or not initializers):
                continue
            # Only recover classic scripts. A retained module can invalidate an
            # admitted path through an alias, even when its bytes fit.
            if kind!="s":
                continue
        if source is None:
            continue
        inline = kind=="s" and "src" not in attrs
        if not retained and remaining < size <= MAX_SCRIPT_BYTES:
            # A miss on the original input still seals module identities.
            freeze_aliases = True
            # The next classic may need space even when its configuration
            # fitted. Revisit each earlier inline declaration at most once.
            while initializers and size > remaining:
                slot, original_size = initializers.pop()
                _, original, node = immediate[slot]
                compact = reconsider(node,original,original_size)
                if compact is not original:
                    saved = original_size - len(compact.encode("utf-8"))
                    immediate[slot] = ("s",compact,node)
                    plan.initializer_bytes_saved += saved
                    source_bytes[False] -= saved
                    remaining += saved
            if inline and 0 < remaining < size:
                compact = reconsider(ref,source,size)
                if compact is not source and (length := len(compact.encode("utf-8"))) <= remaining:
                    plan.initializer_bytes_saved += size - length
                    source, size = compact, length
                    inline = False
        # A skipped script uses no execution bytes. Later, smaller scripts
        # still have to fit in the original remainder, in document order.
        if limited[retained] and (size > MAX_SCRIPT_BYTES or size>remaining):
            continue
        if size > MAX_SCRIPT_BYTES or size > remaining:
            limited[retained] = True
            freeze_aliases = True
            if plan.source_limit is None:
                # Only the first miss. Never retain URLs, nonces or code.
                module_limited = kind=="m" and module_remaining<=phase_remaining
                plan.source_limit = dict(candidate=position,kind=kind,external="src" in attrs,
                                         phase="retained" if retained else "transient",
                                         used_bytes=(module_bytes if module_limited else source_bytes[retained]),
                                         needed_bytes=size,
                                         max_bytes=(MAX_SCRIPT_BYTES if size>MAX_SCRIPT_BYTES
                                                    or module_limited else phase_limit[retained]))
                # The earlier aggregate describes only inline recovery candidates.
                # Classify one blocked external classic separately so a later
                # resource can be ruled in or out without retaining its URL,
                # identifier or source. This never changes the compiler input.
                if kind=="s" and "src" in attrs and size<=MAX_SCRIPT_BYTES:
                    _, plan.blocked_external_initializer_attempt = inspect_initializer(
                        source, position, size)
            # Import bodies are charged below, after entry points have been
            # selected. Do not spend their retained-pool space on another
            # script. This must also happen when an earlier immediate miss is
            # the privacy-safe first report.
            if retained:
                reserved = sum(len(closure_records[path][1].encode("utf-8"))
                               for _,path in dependency_keys if path in closure_records)
            continue
        module_path = _module_path(addresses[ref]) if kind=="m" and ref in addresses else None
        crosses_phase_boundary = sum(source_bytes.values())+size > MAX_SCRIPT_BYTES
        # Crossing the former combined boundary closes conflicting aliases
        # permanently, even when the candidate that crossed it is itself
        # rejected. Otherwise a smaller third spelling could retry the same
        # identity after the boundary-crossing alias was skipped.
        freeze_aliases = freeze_aliases or crosses_phase_boundary
        if freeze_aliases and module_path is not None and \
                module_path in admitted_modules and admitted_modules[module_path] != source:
            # Separate phase budgets must not let a later URL spelling change
            # an already admitted module identity after their combined source
            # passes the old single-phase boundary. Independent module paths
            # remain eligible in their own phase.
            continue
        source_bytes[retained] += size
        # Comments and empty statements still cost source bytes, but need no VM command.
        if inline and _INERT_INLINE.fullmatch(source):
            plan.inert_inline += 1
            continue
        if kind=="m":
            module_bytes += size
        if module_path is not None:
            admitted_modules.setdefault(module_path,source)
        if source.strip():
            # Classic inline scripts ignore defer. Modules and deferred external classics
            # run after the ordinary scripts and before DOMContentLoaded.
            defer_run = retained and "async" not in attrs
            if inline and not retained:
                initializers.append((len(immediate),size))
            (deferred if defer_run else immediate).append((kind, source, ref))
    attempt = plan.largest_initializer_attempt
    probe_source = largest_initializer_source
    largest_initializer_source = None
    if probe_source is not None and attempt is not None:
        (outcome,candidates,position,suffixes,kind,safe,prefix_hits,json_decodes,
         suffix_matches,parser_verified) = _iife_json_argument_probe(probe_source,engine)
        attempt.update(iife_json_outcome=outcome,iife_json_candidates=candidates,
                       iife_json_position=position,iife_json_suffixes=suffixes,
                       iife_json_suffix_kind=kind,iife_json_safe_escapes=safe,
                       iife_json_prefix_hits=prefix_hits,
                       iife_json_decodes=json_decodes,
                       iife_json_suffix_matches=suffix_matches,
                       iife_json_parser_verified=parser_verified)
    probe_source = None
    bindings = {}
    retained_bytes = 0
    registered_bytes = 0
    immediate_count = len(immediate)
    for execution_position,(kind,source,ref) in enumerate(immediate + deferred):
        path = _module_path(addresses[ref]) if kind=="m" and ref in addresses else None
        if path is not None and path not in bindings and len(bindings) == MAX_MODULE_PATHS:
            # Do not let a 25th identity abort the realm or block a later
            # classic script. It was fetched within the same bounded batch.
            continue
        plan.append((kind,source))
        plan.map_comment_bytes_saved += map_savings.get(ref,0)
        plan.execution[len(plan)] = dict(execution_metadata[ref],kind=kind)
        if kind=="s":
            plan.nodes[len(plan)] = ref
        # Charge only commands that survived the global command and module
        # identity ceilings. A fetched deferred source beyond that ceiling is
        # never registered or evaluated and must not starve a dependency of
        # an earlier admitted module.
        if execution_position >= immediate_count or kind=="m":
            retained_bytes += len(source.encode("utf-8"))
        if kind=="m":
            registered_bytes += len(source.encode("utf-8"))
        if kind=="j":
            plan.data[len(plan)] = data[ref]
        if path is not None:
            plan.module_paths[len(plan)] = path
            if bindings.setdefault(path,source) != source:
                # Two URL spellings returned different bodies for one identity.
                bindings[path] = None
        if len(plan) == MAX_SCRIPT_COMMANDS:
            break
    # Load/error belongs to the parser element, not the URL. A failed
    # script gets no executable identity. Retain the actual execution order
    # even when an intervening script was not admitted.
    if allow_external:
        executed = {meta["candidate"]:i for i,meta in plan.execution.items()}
        slots = min(MAX_EXTERNAL_SCRIPTS, MAX_SCRIPT_COMMANDS-len(plan))
        boundary = 0
        for defer in (False,True):
            for candidate,(ref,kind,attrs,_,_,retained) in enumerate(decoded,1):
                if (retained and "async" not in attrs) != defer:
                    continue
                boundary = executed.get(candidate,boundary)
                if kind=="s" and "src" in attrs:
                    loaded = candidate in executed or ref in empty_responses
                    if not slots:
                        plan.omitted_resources.append((ref,loaded))
                        continue
                    # Empty src queues an error without a fetch or parser pause.
                    when = boundary if attrs["src"] else len(plan)
                    plan.resource_events.setdefault(when,[]).append((ref,loaded))
                    slots -= 1
    plan.module_paths = {i:path for i,path in plan.module_paths.items() if bindings[path] is not None}
    root_sources = {}
    for index,path in plan.module_paths.items():
        root_sources.setdefault(path,plan[index-1][1])
    roots = list(root_sources)
    reachable = set(roots)
    queue = list(roots)
    for path in queue:
        for dependency in closure_edges.get(path,()):
            if dependency not in reachable:
                reachable.add(dependency)
                queue.append(dependency)
    plan.module_sources = [(path,root_sources[path]) for path in roots]
    # Module roots and dependencies retain their original private 1 MiB
    # registry. They also count against the aggregate retained phase. Deferred
    # classics may borrow unused transient capacity but never module authority.
    for path in closure_order:
        if path in root_sources or path not in reachable or path in invalid_paths:
            continue
        record = closure_records.get(path)
        if record is None:
            continue
        source = record[1]
        retained_bytes += len(source.encode("utf-8"))
        registered_bytes += len(source.encode("utf-8"))
        if (retained_bytes>phase_limit[True] or registered_bytes>MAX_SCRIPT_BYTES or
                len(plan.module_sources)==MAX_MODULE_PATHS):
            break
        plan.module_sources.append((path,source))
    return plan, handlers


def receiver_operation(reply):
    if (reply.get("cause") in ("null-receiver","undefined-receiver") and
            reply.get("access") in ("read","write") and reply.get("operation") in (
                "other","index","events","media","query","tree","presentation","text",
                "sequence","storage","async","navigation","geometry","attribute","time","length")):
        return dict(access=reply["access"],operation=reply["operation"])
    return {}


class Realm:
    def __init__(self, engine, address, tree, sources, width=1280, *, restricted=False,
                 storage=None, height=800, defer_ready=False, navigation_start=None,
                 framed=False, style_elements=True, style_attributes=True,
                 response_ages=(0,0)):
        command = [Path(engine).with_name("crownboard-js")]
        if restricted:
            command.append("--restrict-codegen")
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={})
        self.errors = 0
        self.source_count = len(sources)
        self.resource_events = {"load":0,"error":0}
        self.nonce_count = sum(bool(a.get("nonce")) for _,tag,a,_ in tree.dom if tag=="script")
        self.failed_sources = []
        self.failed_source_details = []
        self.last_snapshot = None
        parts = urlsplit(address)
        try:
            locked_sinks = getattr(sources,"locked_sinks",False)
            if locked_sinks and (not restricted or framed):
                raise ValueError("Trusted Types requires a restricted top-level realm.")
            if restricted:
                if self.command({"op":"codegenLocked"}) is not True:
                    raise ValueError("Script process cannot enforce the document policy.")
                for _,_,attrs,_ in tree.dom:
                    attrs.pop("nonce",None)
            initial = {}
            if parts.scheme=="https" and parts.hostname and storage is not False:
                initial["webStorage"] = storage or {"local":[], "session":[]}
            events = getattr(sources,"resource_events",{})
            ready = self.command({**initial,"op":"init","width":width,"height":height,"restricted":restricted,
                          "lockSinks":locked_sinks,
                          "framed":framed is True,
                          "styleElements":style_elements is True,
                          "styleAttributes":style_attributes is True,
                          "resourceNodes":[node for group in events.values() for node,_ in group],
                          "scriptNodes":list(dict.fromkeys(getattr(sources,"nodes",{}).values())),
                          "tree":tree.dom[0][3], "base":tree.base,
                          "location":{"href":address, "protocol":parts.scheme + ":", "host":parts.netloc,
                                      "hostname":parts.hostname or "", "pathname":parts.path or "/",
                                      "search":"?"+parts.query if parts.query else "",
                                      "hash":"#"+parts.fragment if parts.fragment else "",
                                      "port":str(parts.port) if parts.port and parts.port != 443 else "",
                                      "origin":parts.scheme + "://" + parts.netloc if parts.netloc else "null"}})
            if locked_sinks and ready!="locked-sinks-v1":
                raise ValueError("The DOM process cannot enforce Trusted Types.")
            if not locked_sinks and ready is not True:
                raise ValueError("Script process rejected the document initialization.")
            if navigation_start is not None:
                # Sample after DOM transfer and before the first script. Only
                # share an epoch and a coarse age, never the host clock value.
                epoch, start = navigation_start
                response_start,response_end=response_ages
                self.command({"op":"timing", "epoch":epoch, "age":(monotonic_ns()-start)//1_000_000,
                              "responseStart":response_start,"responseEnd":response_end})
            # Register only modules that passed all tag, policy, integrity and
            # size checks. Register before executing so either tag order works.
            paths = getattr(sources,"module_paths",{})
            registered = set()
            module_sources = getattr(sources,"module_sources",())
            if not module_sources:
                module_sources = ((path,sources[index-1][1]) for index,path in paths.items())
            for path,source in module_sources:
                if path not in registered:
                    if self.command({"path":path,"source":source},"r") is not True:
                        raise ValueError("Script process rejected a document module.")
                    registered.add(path)
            def notify(boundary):
                for node,loaded in events.get(boundary,()):
                    if self.command({"op":"scriptEvent","node":node,"loaded":loaded},"e") is True:
                        self.resource_events["load" if loaded else "error"] += 1

            notify(0)
            # Numeric positions in execution order only. Exception strings, source
            # text and request URLs may contain private document data.
            for index, (kind, source) in enumerate(sources, start=1):
                if kind=="j":
                    reply = self.command(sources.data[index],"j")
                elif kind=="s" and index in getattr(sources,"nodes",{}):
                    reply = self.command({"node":sources.nodes[index],"source":source},"c")
                else:
                    reply = self.command(paths[index],"x") if index in paths else self.command(source,kind)
                if isinstance(reply, dict) and "error" in reply:
                    self.errors += 1
                    self.failed_sources.append(index)
                    # The runtime uses fixed host strings. Never retain an
                    # exception message, source text, URL, nonce or raw reply.
                    failure = {"JavaScript exception":"exception",
                               "JavaScript budget":"budget"}.get(reply.get("error"),"runtime")
                    detail = {"source":index,"kind":kind,"failure":failure}
                    if reply.get("category") in ("TypeError","ReferenceError","SyntaxError",
                                                  "RangeError","EvalError","URIError"):
                        detail["category"] = reply["category"][:-5].lower()
                    if reply.get("category")=="TypeError" and reply.get("cause") in (
                            "not-callable","not-constructor","null-receiver","undefined-receiver","read-only"):
                        detail["cause"] = reply["cause"]
                        detail.update(receiver_operation(reply))
                    metadata = getattr(sources,"execution",{}).get(index,{})
                    detail.update({key:metadata[key] for key in
                                   ("candidate","external","phase") if key in metadata})
                    self.failed_source_details.append(detail)
                notify(index)
            if not defer_ready:
                self.command({"op":"ready"})
        except BaseException:
            self.close()
            raise

    def snapshot_if_changed(self):
        raw = self.exchange({"op":"snapshot"},"d")
        digest = hashlib.sha256(raw).digest()
        if digest == self.last_snapshot:
            return None
        snapshot = json.loads(raw)
        if not isinstance(snapshot,dict) or "tree" not in snapshot:
            raise ValueError("Invalid document snapshot.")
        # Scroll instructions are one-shot events, even when two consecutive
        # commands target the same place after the user has scrolled away.
        self.last_snapshot = None if "scrollY" in snapshot or "scrollToNode" in snapshot else digest
        return snapshot

    def exchange(self, value, kind):
        msg = (kind + json.dumps(value, separators=(",",":")) + "\n").encode()
        if len(msg) > MAX_WIRE:
            raise ValueError("Document script input exceeds budget.")
        self.process.stdin.write(msg)
        self.process.stdin.flush()
        raw = self.process.stdout.readline(MAX_WIRE+2)
        if not raw.endswith(b"\n") or len(raw)>MAX_WIRE+1:
            raise ValueError("Document script stopped or exceeded budget.")
        return raw

    def command(self, value, kind="d"):
        reply = json.loads(self.exchange(value,kind))
        if kind == "d" and isinstance(reply,dict) and "error" in reply:
            raise ValueError("Document script could not return a DOM.")
        return reply

    def close(self):
        if self.process.poll() is None:
            self.process.kill()
        self.process.wait()
        self.process.stdin.close()
        self.process.stdout.close()
