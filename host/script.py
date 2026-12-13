"""A document's private QuickJS process. Its input and output are bounded page data."""
import base64
import hashlib
import json
from pathlib import Path
import subprocess
from urllib.parse import urlsplit

from assets import assets

MAX_WIRE = 4 * 1024 * 1024
JS_MEDIA = ("text/javascript", "application/javascript", "text/ecmascript", "application/ecmascript",
            "application/x-javascript")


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


def scripts(tree, address, mode, cafile, jar=None, *, policy=None):
    planned = []
    integrity = {}
    handlers = False
    for i, (ref, tag, attrs, kids) in enumerate(tree.dom):
        if any(tree.nodes[p]["tag"] in ("iframe", "template", "noscript", "svg", "math", "object")
               for p in tree.nodes[i]["path"][:-1]):
            continue
        if policy is not None:
            if tag!="script" or ref in tree.ineligible_nonces or not policy.grants(attrs.get("nonce")):
                continue
        else:
            handlers |= "onclick" in attrs or "onload" in attrs
        if tag != "script" or "nomodule" in attrs:
            continue
        kind = attrs.get("type", "").lower().strip()
        if kind not in ("", "module", *JS_MEDIA):
            continue
        if "integrity" in attrs:
            check = _integrity(attrs["integrity"])
            if not check or not attrs.get("src","").strip():
                continue
            integrity[ref] = check
        planned.append((ref, "m" if kind == "module" else "s", attrs, kids))
        if len(planned) == 24:
            break
    refs = [(ref, attrs["src"]) for ref, _, attrs, _ in planned if attrs.get("src")]
    fetched = assets(refs, tree.base, address, mode, cafile, media=JS_MEDIA, count=8, size=384*1024,
                     jar=jar, raw_keys=integrity.keys()) if refs else {}
    immediate, deferred = [], []
    size = 0
    for ref, kind, attrs, kids in planned:
        source = fetched.get(ref, "") if "src" in attrs else "".join(x for x in kids if isinstance(x,str))
        if ref in integrity:
            algorithm, accepted = integrity[ref]
            if not isinstance(source,bytes) or hashlib.new(algorithm, source).digest() not in accepted:
                continue
            try:
                source = source.decode("utf-8-sig")
            except UnicodeDecodeError:
                continue
        size += len(source.encode("utf-8"))
        if size > 1024*1024:
            break
        if source.strip():
            # Classic inline scripts ignore defer. Modules and deferred external classics
            # run after the ordinary scripts and before DOMContentLoaded.
            late = kind == "m" or ("defer" in attrs and "src" in attrs)
            (deferred if late and "async" not in attrs else immediate).append((kind, source))
    return immediate + deferred, handlers


class Realm:
    def __init__(self, engine, address, tree, sources, width=1280, *, restricted=False):
        command = [Path(engine).with_name("crownboard-js")]
        if restricted:
            command.append("--restrict-codegen")
        self.process = subprocess.Popen(command, stdin=subprocess.PIPE,
                                        stdout=subprocess.PIPE, stderr=subprocess.DEVNULL, env={})
        self.errors = 0
        self.failed_sources = []
        self.last_snapshot = None
        parts = urlsplit(address)
        try:
            if restricted:
                if self.command({"op":"codegenLocked"}) is not True:
                    raise ValueError("Script process cannot enforce the document policy.")
                for _,_,attrs,_ in tree.dom:
                    attrs.pop("nonce",None)
            self.command({"op":"init","width":width,"restricted":restricted, "tree":tree.dom[0][3], "base":tree.base,
                          "location":{"href":address, "protocol":parts.scheme + ":", "host":parts.netloc,
                                      "hostname":parts.hostname or "", "pathname":parts.path or "/",
                                      "search":"?"+parts.query if parts.query else "",
                                      "hash":"#"+parts.fragment if parts.fragment else "",
                                      "port":str(parts.port) if parts.port and parts.port != 443 else "",
                                      "origin":parts.scheme + "://" + parts.netloc if parts.netloc else "null"}})
            # Numeric positions in execution order only. Exception strings, source
            # text and request URLs may contain private document data.
            for index, (kind, source) in enumerate(sources, start=1):
                reply = self.command(source, kind)
                if isinstance(reply, dict) and "error" in reply:
                    self.errors += 1
                    self.failed_sources.append(index)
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
        self.last_snapshot = digest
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
