"""Conservative admission for nonce scripts and same-origin external files.

A grant is per element, never a document-wide permission to run arbitrary JS.
Only the host sees the original token. Apart from HTTPS images the network
boundary continues to be the document origin, even for more permissive CSPs.
"""
import re

_NONCE = re.compile(r"[A-Za-z0-9+/_-]+={0,2}")
_KNOWN = frozenset("""
    default-src script-src script-src-elem script-src-attr connect-src img-src
    style-src style-src-elem style-src-attr base-uri form-action font-src
    frame-src child-src object-src worker-src media-src manifest-src frame-ancestors
    upgrade-insecure-requests block-all-mixed-content report-to report-uri
""".split())


def split_policies(headers):
    return [p.strip(" \t") for header in headers for p in header.split(",")]


def _parse(policy):
    if not policy or not policy.isascii() or re.search(r"[^\t -~]",policy):
        return None
    directives = {}
    for part in policy.split(";"):
        words = part.split()
        if not words:
            continue
        name = words[0].lower()
        # Sandbox, Trusted Types and any other unsupported restriction keep
        # the previous deny-all script behaviour. Reject ambiguous duplicates.
        if name not in _KNOWN or name in directives:
            return None
        directives[name] = words[1:]
    return directives


def allows_link_offer(policies):
    # A user-clicked HTTPS link is neither a subresource nor a form action.
    # Unknown directives (including sandbox and navigate-to) fail closed.
    return bool(policies) and all(_parse(raw) for raw in policies)


def _sources(policy, *names):
    return next((policy[n] for n in names if n in policy), None)


class NoncePolicy:
    def __init__(self, policies):
        self.policies = policies

    @classmethod
    def from_headers(cls, headers, tree):
        if not headers or tree.csp:
            return None
        policies = []
        for raw in headers:
            policy = _parse(raw)
            if not policy:
                return None
            if tree.has_base and "base-uri" in policy:
                return None
            # The current painter applies style text and attributes. Don't
            # enable scripts if doing so could introduce forbidden inline CSS.
            for directive in ("style-src-elem","style-src-attr"):
                sources = _sources(policy,directive,"style-src","default-src")
                if sources is not None and ("'unsafe-inline'" not in sources or
                        any(t.lower().startswith(("'nonce-","'sha")) for t in sources)):
                    return None
            policies.append(policy)
        return cls(policies)

    def grants(self, nonce):
        if not nonce or not _NONCE.fullmatch(nonce):
            return False
        for policy in self.policies:
            sources = _sources(policy,"script-src-elem","script-src","default-src")
            if not sources or "'nonce-" + nonce + "'" not in sources:
                return False
        return True

    def permits_script_origin(self, site):
        """Require an explicit source in every effective script list.

        Nonces and hashes are independent alternatives, not origin grants.
        The caller checks an external HTTPS URL, same origin at every hop and
        any supplied integrity metadata. Host sources here have no wildcard
        or path.
        """
        host, port = site
        accepted = {"'self'"}
        if (len(host)<=253 and re.fullmatch(r"[a-z0-9.-]+",host,re.ASCII)
                and host.split(".")[-1].isalpha() and ".." not in host):
            for prefix in ("", "https://"):
                accepted.add(f"{prefix}{host}:{port}")
                if port==443:
                    accepted.add(prefix+host)
        for policy in self.policies:
            sources = _sources(policy,"script-src-elem","script-src","default-src")
            if not sources:
                return False
            tokens = {t.lower() for t in sources}
            # A nonce or hash does not cancel an explicit origin source.
            # strict-dynamic deliberately keeps source-only elements blocked.
            if (not accepted.intersection(tokens)
                    or {"'none'","'strict-dynamic'"}.intersection(tokens)):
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
