"""Host-only HTTPS session cookies. The native profile owns the jar between navigations."""
from datetime import timezone
from email.utils import parsedate_to_datetime
import re
from time import time
from threading import RLock
from urllib.parse import urlsplit


TOKEN = re.compile(r"[!#$%&'*+.^_`|~0-9A-Za-z-]+")
OCTETS = re.compile(r"[\x21\x23-\x2b\x2d-\x3a\x3c-\x5b\x5d-\x7e]*")
MAX_AGE = 400 * 86400


def site_key(url):
    p = urlsplit(url)
    if p.scheme != "https" or not p.hostname:
        return url if url.startswith("hive:") else ""
    host = p.hostname.lower()
    if ":" in host:
        host = "[" + host + "]"
    return "https://" + host + (f":{p.port}" if p.port and p.port != 443 else "")


def _expiry(attrs, now):
    """None means session-only. An invalid Max-Age does not override Expires."""
    age = attrs.get("max-age", "")
    if re.fullmatch(r"-?[0-9]+", age):
        if age.startswith("-"):
            return now
        digits = age.lstrip("0") or "0"
        return now + (MAX_AGE if len(digits) > len(str(MAX_AGE)) else min(MAX_AGE, int(digits)))
    if "expires" in attrs:
        try:
            date = parsedate_to_datetime(attrs["expires"])
            if date.tzinfo is None:
                date = date.replace(tzinfo=timezone.utc)
            return min(now + MAX_AGE, date.timestamp())
        except (ValueError, TypeError, OverflowError, OSError):
            pass
    return None


def _parse(raw, p, site, now):
    # A Set-Cookie field sets exactly one cookie. Extension attributes such as
    # Priority must never become cookies or steal the following security flags.
    if len(raw) > 4096 or re.search(r"[\x00-\x08\x0a-\x1f\x7f]", raw):
        return None
    pair, *attributes = raw.split(";")
    name, separator, value = pair.partition("=")
    name, value = name.strip(" \t"), value.strip(" \t")
    quoted = len(value) >= 2 and value[0] == value[-1] == '"'
    if not separator or not TOKEN.fullmatch(name) or not OCTETS.fullmatch(value[1:-1] if quoted else value):
        return None
    attrs = {}
    for part in attributes:
        key, _, content = part.partition("=")
        attrs[key.strip(" \t").lower()] = content.strip(" \t")
    # We have no partition key. Never silently store partitioned data globally.
    if "partitioned" in attrs:
        return None
    if "domain" in attrs and attrs["domain"].lower().removeprefix(".") != p.hostname:
        return None
    prefix = name.lower()
    same = attrs.get("samesite", "").lower()
    if "secure" not in attrs and (same == "none" or prefix.startswith(("__host-", "__secure-", "__http-"))):
        return None
    if prefix.startswith("__host-") and ("domain" in attrs or attrs.get("path") != "/"):
        return None
    if prefix.startswith(("__http-", "__host-http-")) and "httponly" not in attrs:
        return None
    path = attrs.get("path", "")
    if not path.startswith("/"):
        path = p.path.rpartition("/")[0] or "/"
    expires = _expiry(attrs, now)
    return dict(site=site, path=path, name=name, value=value,
                same=same if same in ("strict", "none") else "lax",
                expires=expires or 0, deleted=expires is not None and expires <= now)


class Cookies:
    def __init__(self, rows=(), initiator=""):
        self.rows = {(r["site"],r["path"],r["name"]): r for r in rows if not r.get("deleted")}
        self.changes = {}
        self.lock = RLock()
        self.initiator = initiator

    def header(self, url, method):
        with self.lock:
            return self._header(url, method)

    def _header(self, url, method):
        key = site_key(url)
        if not key.startswith("https://"):
            return ""
        path = urlsplit(url).path or "/"
        now = time()
        matches = [r for (site, prefix, _), r in self.rows.items()
                   if site == key and (path == prefix or path.startswith(prefix if prefix.endswith("/") else prefix+"/"))
                   and (not r["expires"] or r["expires"] > now)
                   and (not self.initiator or self.initiator == key or
                        (r["same"] != "strict" and method == "GET"))]
        return "; ".join(r["name"]+"="+r["value"] for r in sorted(matches,key=lambda r:-len(r["path"])))

    def accept(self, url, headers):
        with self.lock:
            self._accept(url, headers)

    def _accept(self, url, headers):
        p = urlsplit(url)
        if p.scheme != "https" or not p.hostname:
            return
        site = site_key(url)
        fields = headers.get_all("Set-Cookie", [])
        if not fields:
            return
        now = time()
        for key, row in list(self.rows.items()):
            if row["expires"] and row["expires"] <= now:
                del self.rows[key]
        for raw in fields:
            row = _parse(raw, p, site, now)
            if row is None:
                continue
            key = (site, row["path"], row["name"])
            if row["deleted"]:
                self.rows.pop(key, None)
            elif key in self.rows or sum(k[0] == site for k in self.rows) < 64:
                self.rows[key] = row
            else:
                continue
            self.changes[key] = row

    def replace_site(self, url, rows):
        key = site_key(url)
        with self.lock:
            self.rows = {k:v for k,v in self.rows.items() if k[0]!=key}
            for r in rows:
                if r["site"]==key and not r.get("deleted"):
                    self.rows[(key,r["path"],r["name"])] = r

    def drain(self):
        with self.lock:
            changes = list(self.changes.values())
            self.changes.clear()
            return changes
