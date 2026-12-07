"""Navigate, render with Bee, and keep each interactive document's realm alive."""
import base64
import html
import json
from pathlib import Path
import subprocess
import sys
from urllib.parse import urljoin, urlsplit

from assets import IMAGES, assets
from document import Document
from script import Realm, scripts
from transport import fetch, validate

RESOURCES = Path(__file__).resolve().parents[1] / "resources"
LOCAL = {"hive:home":"home.html", "hive:keys":"keys.html", "hive:engine":"engine.html"}


class Session:
    def __init__(self, address, mode, engine, resources=RESOURCES, *, cafile=None):
        self.engine, self.mode, self.cafile = Path(engine), mode, cafile
        self.local = address in LOCAL
        self.realm = None
        self.sheets, self.pictures = {}, {}
        self.status = "none"
        if self.local:
            source = (resources / LOCAL[address]).read_text(encoding="utf-8")
            self.security, policy = "Lokal sida", False
        else:
            reply = fetch(address, mode, cafile=cafile)
            source, address = reply.body, reply.address
            if reply.media == "text/plain":
                source = "<pre>" + html.escape(source) + "</pre>"
            self.security = f"{reply.tls} · {reply.group} · {reply.cipher}"
            policy = reply.csp
        self.address = address
        self.tree = Document(address)
        self.tree.feed(source)
        self.tree.close()
        self.links = {}
        self.fields = set()
        self.listener_errors = 0
        if policy or self.tree.csp:
            self.status = "blocked-csp"
            return
        sources, handlers = scripts(self.tree, address, mode, cafile)
        if sources or handlers:
            try:
                self.realm = Realm(engine, address, self.tree, sources)
                self.update()
                self.status = "active"
            except (OSError, ValueError, RecursionError):
                self.close()
                self.status = "stopped"

    def update(self):
        snapshot = self.realm.command({"op":"snapshot"})
        self.tree = Document.from_snapshot(self.address, snapshot)
        n = snapshot.get("listenerErrors", 0)
        self.listener_errors = n if type(n) is int and n >= 0 else 0

    def close(self):
        if self.realm:
            self.realm.close()
            self.realm = None

    def resolve(self, href):
        if self.local and href in LOCAL:
            return href
        try:
            url = urljoin(self.tree.base, href)
            validate(url)
            return url
        except ValueError:
            return ""

    def resources(self, refs, cache, media, count, size):
        if self.local:
            return {}
        by_key = {key:urljoin(self.tree.base, ref) for key,ref in refs}
        needed = [(url,url) for url in dict.fromkeys(by_key.values()) if url not in cache]
        if needed and len(cache) < count:
            found = assets(needed, self.tree.base, self.address, self.mode, self.cafile,
                           media=media, count=count-len(cache), size=size)
            cache.update(found)
        return {key:cache[url] for key,url in by_key.items() if url in cache}

    def render(self):
        tree = self.tree
        sheets = self.resources(((v,v) for kind,v in tree.styles if kind=="url"), self.sheets, ("text/css",),4,48*1024)
        model = tree.finish(sheets)
        process = subprocess.run([self.engine],input=json.dumps(model,ensure_ascii=False),capture_output=True,
                                 text=True,encoding="utf-8",timeout=15)
        if process.returncode:
            raise ValueError("Bee kunde inte rendera dokumentet. " + process.stderr[:200])
        runs = json.loads(process.stdout)
        self.links = {}
        self.fields = set()
        for r in runs:
            if r["href"]:
                r["href"] = self.resolve(r["href"])
            if r["kind"] == "input":
                self.fields.add(str(r["target"]))
                continue
            if self.realm is None:
                r["target"] = -1
            if r["target"] >= 0:
                self.links[r["target"]] = r["href"]
        visible = {r["image"] for r in runs if r["kind"]=="image"}
        pictures = self.resources(((k,v) for k,v in tree.images.items() if k in visible),self.pictures,IMAGES,8,384*1024)
        images = {}
        for r in runs:
            if r["kind"]=="image":
                k = r["image"]
                url = tree.images.get(k,"")
                if k in pictures and url not in images:
                    images[url] = base64.b64encode(pictures[k]).decode("ascii")
                r["image"] = url if k in pictures else ""
        title = " ".join("".join(tree.titles).split())[:256]
        return dict(address=self.address,title=title or urlsplit(self.address).hostname or self.address,
                    security=self.security,runs=runs,images=images,interactive=self.realm is not None,
                    javascript=self.status,scriptErrors=(self.realm.errors if self.realm else 0) + self.listener_errors)

    def click(self, node, edits=None):
        anchor = None
        if self.links.get(node):
            target = next((e for e in self.tree.nodes if e["ref"] == node), None)
            if target:
                anchor = next((self.tree.nodes[i]["ref"] for i in reversed(target["path"])
                               if self.tree.nodes[i]["tag"] == "a" and self.tree.nodes[i]["href"]), None)
        allowed = False
        if self.realm and node in self.links:
            try:
                values = {k:v[:4096] for k,v in (edits or {}).items() if k in self.fields and isinstance(v,str)}
                allowed = self.realm.command({"op":"click","node":node,"edits":values}) is True
                self.update()
            except (OSError, ValueError, RecursionError):
                self.close()
                self.status = "stopped"
        page = self.render()
        if allowed and anchor is not None:
            href = next((e["href"] for e in self.tree.nodes if e["ref"] == anchor), "")
            if href and (address := self.resolve(href)):
                page["follow"] = address
        return page


def navigate(address, mode, engine, resources=RESOURCES, *, cafile=None):
    session = Session(address,mode,engine,resources,cafile=cafile)
    try:
        return session.render()
    finally:
        session.close()


def main():
    job = json.loads(sys.stdin.buffer.readline(64*1024))
    session = Session(job["address"],job["mode"],Path(sys.argv[1]).resolve())
    try:
        print(json.dumps(session.render()),flush=True)
        if job.get("live") and session.realm:
            for line in sys.stdin.buffer:
                event = json.loads(line)
                if event.get("op")!="click" or type(event.get("node")) is not int:
                    break
                print(json.dumps(session.click(event["node"], event.get("edits"))),flush=True)
                if not session.realm:
                    break
    finally:
        session.close()


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"error":str(error) or type(error).__name__}),flush=True)
        sys.exit(1)
