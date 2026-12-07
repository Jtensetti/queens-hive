"""Host-only HTTPS session cookies. The native profile owns the jar between navigations."""
from email.utils import parsedate_to_datetime
from http.cookies import SimpleCookie, CookieError
from time import time
from threading import RLock
from urllib.parse import urlsplit


def site_key(url):
    p = urlsplit(url)
    if p.scheme != "https" or not p.hostname:
        return url if url.startswith("hive:") else ""
    host = p.hostname.lower()
    if ":" in host:
        host = "[" + host + "]"
    return "https://" + host + (f":{p.port}" if p.port and p.port != 443 else "")


class Cookies:
    def __init__(self, rows=(), initiator=""):
        self.rows = {(r["site"],r["path"],r["name"]): r for r in rows}
        self.changes = {}
        self.lock = RLock()
        self.initiator = initiator

    def header(self, url, method):
        with self.lock:
            return self._header(url, method)

    def _header(self, url, method):
        key = site_key(url)
        path = urlsplit(url).path or "/"
        matches = [r for (site, prefix, _), r in self.rows.items()
                   if site == key and (path == prefix or path.startswith(prefix.rstrip("/")+"/"))
                   and (not r["expires"] or r["expires"] > time())
                   and (not self.initiator or self.initiator == key or
                        (r["same"] != "strict" and method == "GET"))]
        return "; ".join(r["name"]+"="+r["value"] for r in sorted(matches,key=lambda r:-len(r["path"])))

    def accept(self, url, headers):
        with self.lock:
            self._accept(url, headers)

    def _accept(self, url, headers):
        p = urlsplit(url)
        for raw in headers.get_all("Set-Cookie", []):
            if len(raw) > 4096:
                continue
            try:
                line = SimpleCookie()
                line.load(raw)
                for name, m in line.items():
                    domain = m["domain"].lower().lstrip(".")
                    if domain and domain != p.hostname.lower():
                        continue
                    if name.startswith(("__Host-","__Secure-")) and not m["secure"]:
                        continue
                    if name.startswith("__Host-") and (m["domain"] or m["path"] != "/"):
                        continue
                    path = m["path"] if m["path"].startswith("/") else (p.path.rpartition("/")[0] or "/")
                    expires = 0
                    if m["max-age"]:
                        expires = time()+int(m["max-age"])
                    elif m["expires"]:
                        expires = parsedate_to_datetime(m["expires"]).timestamp()
                    key = (site_key(url),path,name)
                    deleted = bool((m["max-age"] or m["expires"]) and expires <= time())
                    row = dict(site=key[0],path=path,name=name,value=m.coded_value,
                               same=m["samesite"].lower(),expires=expires,deleted=deleted)
                    if deleted:
                        self.rows.pop(key,None)
                    elif key in self.rows or sum(k[0]==key[0] for k in self.rows)<64:
                        self.rows[key] = row
                    else:
                        continue
                    self.changes[key] = row
            except (ValueError,TypeError,OverflowError,CookieError):
                continue

    def replace_site(self, url, rows):
        key = site_key(url)
        with self.lock:
            self.rows = {k:v for k,v in self.rows.items() if k[0]!=key}
            for r in rows:
                if r["site"]==key:
                    self.rows[(key,r["path"],r["name"])] = r

    def drain(self):
        changes = list(self.changes.values())
        self.changes.clear()
        return changes
