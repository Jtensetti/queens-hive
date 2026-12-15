"""Conservative admission for nonce scripts and explicit HTTPS sources.

A grant is per element, never a document-wide permission to run arbitrary JS.
Only the host sees the original token. An explicit host/path may admit a
credentialless cross-origin classic; modules and CORS modes remain blocked.
"""
import re
from urllib.parse import unquote_to_bytes, urlsplit

_NONCE = re.compile(r"[A-Za-z0-9+/_-]+={0,2}")
_KNOWN = frozenset("""
    default-src script-src script-src-elem script-src-attr connect-src img-src
    style-src style-src-elem style-src-attr base-uri form-action font-src
    frame-src child-src object-src worker-src media-src manifest-src frame-ancestors
    upgrade-insecure-requests block-all-mixed-content report-to report-uri
""".split())
def split_policies(headers):
    return [p.strip(" \t") for header in headers for p in header.split(",")]


def document_policies(headers, tree):
    """Keep enforced headers and each active meta policy as separate constraints."""
    return split_policies(headers) + [
        attrs.get("content","") for i,(_,tag,attrs,_) in enumerate(tree.dom)
        if i not in tree.template_content and tag=="meta" and
        attrs.get("http-equiv","").strip().lower()=="content-security-policy"]


def _parse(policy, *, locked_sinks=False):
    if not policy or not policy.isascii() or re.search(r"[^\t -~]",policy):
        return None
    directives = {}
    for part in policy.split(";"):
        words = part.split()
        if not words:
            continue
        name = words[0].lower()
        # Only the top-level, locked DOM process can enforce this exact group.
        required = locked_sinks and name=="require-trusted-types-for" and words[1:]==["'script'"]
        if (name not in _KNOWN and not required) or name in directives:
            return None
        directives[name] = words[1:]
    return directives


def allows_link_offer(policies):
    # A user-clicked HTTPS link is neither a subresource nor a form action.
    # Unknown directives (including sandbox and navigate-to) fail closed.
    return bool(policies) and all(_parse(raw) for raw in policies)


def _sources(policy, *names):
    return next((policy[n] for n in names if n in policy), None)


def _url_parts(address):
    """Return the canonical HTTPS origin and serialized path, or fail closed."""
    if (not isinstance(address,str) or len(address)>8192 or "\\" in address or
            any(ord(c)<32 or ord(c)==127 for c in address)):
        return None
    try:
        parsed = urlsplit(address)
        specified_port = parsed.port
    except (ValueError,UnicodeError):
        return None
    if (parsed.scheme.lower()!="https" or not parsed.hostname or parsed.username is not None
            or parsed.password is not None or specified_port==0 or parsed.netloc.endswith(":")):
        return None
    try:
        host = parsed.hostname.encode("idna").decode("ascii").lower()
    except UnicodeError:
        return None
    path = parsed.path or "/"
    if any(unquote_to_bytes(piece) in (b".",b"..") for piece in path.split("/")):
        return None
    return host,specified_port if specified_port is not None else 443,path


def _source_parts(token):
    """Parse the deliberately narrow, exact-host subset of CSP host-source."""
    if not token or not token.isascii() or "\\" in token:
        return None
    match = re.fullmatch(
        r"(?:(?:https)://)?([a-z0-9.-]+)(?::([0-9]+))?(/[^?#]*)?",
        token,re.I|re.ASCII)
    if not match:
        return None
    host,raw_port,path = match.groups()
    port = int(raw_port) if raw_port is not None else 443
    path = path or ""
    if (not 0<port<=65535 or ".." in host or not host.split(".")[-1].isalpha() or
            any(unquote_to_bytes(piece) in (b".",b"..") for piece in path.split("/"))):
        return None
    return host.lower(),port,path


def _path_matches(source, target):
    """CSP path matching splits before percent-decoding and keeps case."""
    if not source:
        return True
    exact = not source.endswith("/")
    left, right = source.split("/"), target.split("/")
    if len(left)>len(right) or (exact and len(left)!=len(right)):
        return False
    if not exact:
        left.pop()
    return all(unquote_to_bytes(a)==unquote_to_bytes(b) for a,b in zip(left,right))


def _matches_source(token, document, target):
    lowered = token.lower()
    if lowered=="'self'":
        return document[:2]==target[:2]
    source = _source_parts(token)
    return bool(source and source[:2]==target[:2] and _path_matches(source[2],target[2]))


class NoncePolicy:
    def __init__(self, policies):
        self.policies = policies
        self.locked_sinks = any("require-trusted-types-for" in p for p in policies)
        self.upgrade_images = any(p.get("upgrade-insecure-requests")==[] for p in policies)

    def image_reference(self, ref):
        """Upgrade before checking img-src. Never retry a failed request over HTTP."""
        if not self.upgrade_images or ref[:7].lower()!="http://":
            return ref
        if len(ref)>8192 or "\\" in ref or any(ord(c)<32 or ord(c)==127 for c in ref):
            return ""
        try:
            parts=urlsplit(ref)
            authority=parts.netloc
            # HTTP's default port becomes the HTTPS default. Explicit
            # non-standard ports must still pass the ordinary origin check.
            if parts.port==80:
                authority=authority.rpartition(":")[0]
            upgraded=parts._replace(scheme="https",netloc=authority).geturl()
        except ValueError:
            return ""
        return upgraded if _url_parts(upgraded) else ""

    @classmethod
    def from_headers(cls, headers, tree, *, require_inline_styles=True, locked_sinks=False):
        if not headers:
            return None
        policies = []
        for raw in headers:
            policy = _parse(raw,locked_sinks=locked_sinks)
            if not policy:
                return None
            if tree.has_base and "base-uri" in policy:
                return None
            if require_inline_styles:
                # The ordinary painter still applies style text and attributes
                # as one surface. Callers with independently gated style
                # channels may opt out and use StylePolicy below instead.
                for directive in ("style-src-elem","style-src-attr"):
                    sources = _sources(policy,directive,"style-src","default-src")
                    if sources is not None and ("'unsafe-inline'" not in sources or
                            any(t.lower().startswith(("'nonce-","'sha")) for t in sources)):
                        return None
            policies.append(policy)
        # A valid CSP can restrict images, forms or connections without
        # restricting scripts. Keep that policy so the other directives are
        # still enforced, but don't invent a script-src 'none' fallback.
        if any("require-trusted-types-for" in p for p in policies):
            if not any(_sources(p,"script-src-elem","script-src","default-src") is not None
                       for p in policies):
                return None
        return cls(policies)

    def grants(self, nonce):
        for policy in self.policies:
            sources = _sources(policy,"script-src-elem","script-src","default-src")
            if sources is None:
                continue
            if not nonce or not _NONCE.fullmatch(nonce):
                return False
            if not sources or "'nonce-" + nonce + "'" not in sources:
                return False
        # No effective script directive means that CSP places no restriction
        # on inline script. The realm remains restricted because a CSP exists.
        return True

    def permits_inline_data(self):
        """Only for static data. Never use this to admit a URL or page code."""
        effective = False
        for policy in self.policies:
            sources = _sources(policy,"script-src-elem","script-src","default-src")
            if sources is None:
                continue
            effective = True
            values = {s.lower() for s in sources}
            if ("'unsafe-inline'" not in values or {"'none'","'strict-dynamic'"} & values or
                    any(s.startswith(("'nonce-","'sha")) for s in values)):
                return False
        return effective

    def permits_script_url(self, document_url, target_url):
        """Require an exact URL source in every effective script list.

        Nonces and hashes remain independent per-element alternatives.
        Broad schemes, wildcards, IP literals and parser-inserted
        ``strict-dynamic`` source-only elements deliberately fail closed.
        """
        document, target = _url_parts(document_url), _url_parts(target_url)
        if not document or not target:
            return False
        effective = 0
        for policy in self.policies:
            sources = _sources(policy,"script-src-elem","script-src","default-src")
            if sources is None:
                continue
            effective += 1
            if (not sources or any(t.lower() in ("'none'","'strict-dynamic'") for t in sources)
                    or not any(_matches_source(token,document,target) for token in sources)):
                return False
        # A parsed policy without script-src, script-src-elem or default-src
        # does not expand Crownboard's ordinary script boundary. Same-origin
        # remains available; cross-origin still requires an explicit source in
        # every effective script policy.
        return effective > 0 or document[:2] == target[:2]

    def permits_url(self, directive, document_url, target_url):
        """Match one HTTPS connection target against every effective policy.

        Crownboard deliberately implements a narrow CSP source subset. A
        policy may grant the document origin, an exact HTTPS host/port/path,
        or all HTTPS targets with ``https:``/``*``. Unsupported host
        wildcards and malformed sources fail closed instead of turning a
        boolean ``connect-src`` grant into access to an arbitrary host.
        """
        names = {
            "connect-src": ("connect-src","default-src"),
            "img-src": ("img-src","default-src"),
            "style-src-elem": ("style-src-elem","style-src","default-src"),
            "frame-src": ("frame-src","child-src","default-src"),
        }.get(directive)
        if names is None:
            return False
        document, target = _url_parts(document_url), _url_parts(target_url)
        if not document or not target:
            return False
        for policy in self.policies:
            sources = _sources(policy,*names)
            # A policy without an effective directive does not restrict this
            # resource type; every other policy still has to admit it.
            if sources is None:
                continue
            if (not sources or any(t.lower()=="'none'" for t in sources) or
                    not any(t.lower() in ("https:","*") or
                            _matches_source(t,document,target) for t in sources)):
                return False
        return bool(self.policies)

    def allows(self, directive, *, same_origin=True):
        names = (directive, "style-src", "default-src") if directive=="style-src-elem" else (directive,"default-src")
        for policy in self.policies:
            sources = _sources(policy,*names)
            if sources is None:
                continue
            if "https:" in sources or "*" in sources or (same_origin and "'self'" in sources):
                continue
            return False
        return True


class StylePolicy:
    """Independent, intersected CSP decisions for the three style channels.

    Crownboard does not yet attest style nonces or hashes against immutable
    parser nodes. Such tokens therefore never grant inline authority. A policy
    without an effective style directive does not restrict that channel, while
    every effective policy must independently admit it.
    """
    def __init__(self, policies):
        self.policies = policies

    @classmethod
    def from_headers(cls, headers, tree):
        policies = []
        for raw in headers:
            policy = _parse(raw)
            if not policy or (tree.has_base and "base-uri" in policy):
                return None
            policies.append(policy)
        return cls(policies)

    @staticmethod
    def _inline_sources(policy, channel):
        if channel == "element":
            return _sources(policy,"style-src-elem","style-src","default-src")
        if channel == "attribute":
            return _sources(policy,"style-src-attr","style-src","default-src")
        return ()

    def permits_inline(self, channel):
        if channel not in ("element","attribute"):
            return False
        for policy in self.policies:
            sources = self._inline_sources(policy,channel)
            if sources is None:
                continue
            lowered = {token.lower() for token in sources}
            if ("'unsafe-inline'" not in lowered or "'none'" in lowered or
                    any(token.startswith(("'nonce-","'sha")) for token in lowered)):
                return False
        return True

    def permits_url(self, document_url, target_url):
        document, target = _url_parts(document_url), _url_parts(target_url)
        if not document or not target:
            return False
        for policy in self.policies:
            sources = _sources(policy,"style-src-elem","style-src","default-src")
            if sources is None:
                continue
            if (not sources or any(token.lower()=="'none'" for token in sources) or
                    not any(token.lower() in ("https:","*") or
                            _matches_source(token,document,target) for token in sources)):
                return False
        return bool(self.policies)


def allows_embedding(headers, child_url, parent_url, frame_options=()):
    """Apply response-side frame restrictions to one immediate HTTPS parent.

    Crownboard does not create nested browsing contexts yet, so the complete
    ancestor chain currently consists of this one parent.  Unsupported or
    malformed frame restrictions fail closed.  X-Frame-Options is intersected
    with CSP instead of weakening either response header.
    """
    child, parent = _url_parts(child_url), _url_parts(parent_url)
    if not child or not parent:
        return False
    if not isinstance(frame_options,(tuple,list)) or len(frame_options)>4:
        return False
    for raw in frame_options:
        if not isinstance(raw,str) or not raw.isascii() or len(raw)>128:
            return False
        values = [value.strip().lower() for value in raw.split(",")]
        if not values or any(value not in ("deny","sameorigin") for value in values):
            return False
        if "deny" in values or ("sameorigin" in values and child[:2] != parent[:2]):
            return False

    for raw in split_policies(headers):
        if not isinstance(raw,str) or not raw.isascii() or re.search(r"[^\t -~]",raw):
            return False
        found = []
        for part in raw.split(";"):
            words = part.split()
            if words and words[0].lower()=="frame-ancestors":
                found.append(words[1:])
        if not found:
            continue
        if len(found)!=1:
            return False
        sources = found[0]
        if (not sources or any(token.lower()=="'none'" for token in sources) or
                not any(token.lower() in ("https:","*") or
                        _matches_source(token,child,parent) for token in sources)):
            return False
    return True
