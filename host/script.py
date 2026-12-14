"""A document's private QuickJS process. Its input and output are bounded page data."""
import base64
import hashlib
import json
from pathlib import Path
import re
import subprocess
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


class ScriptPlan(list):
    """Keep (kind, source) execution order and the matching external module IDs."""
    def __init__(self):
        super().__init__()
        self.module_paths = {}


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


def scripts(tree, address, mode, cafile, jar=None, *, policy=None, observations=None, startup=None):
    planned = []
    integrity = {}
    handlers = False
    # CSP alternatives apply per element. A nonce can admit inline code while
    # an explicit origin admits a different external element in the same page.
    pinned_refs = set()
    anonymous_refs = set()
    source_refs = set()
    for i, (ref, tag, attrs, kids) in enumerate(tree.dom):
        if any(tree.nodes[p]["tag"] in ("iframe", "template", "noscript", "svg", "math", "object")
               for p in tree.nodes[i]["path"][:-1]):
            continue
        source_allowed = False
        source_cross_origin = False
        if policy is not None:
            if tag!="script" or ref in tree.ineligible_nonces:
                continue
            if attrs.get("src") and attrs["src"].strip()==attrs["src"]:
                try:
                    resolved = urljoin(tree.base,attrs["src"])
                    source_allowed = policy.permits_script_url(address,resolved)
                    source_cross_origin = origin(resolved) != origin(address)
                except ValueError:
                    pass
            if not source_allowed and not policy.grants(attrs.get("nonce")):
                continue
        else:
            handlers |= "onclick" in attrs or "onload" in attrs
        if tag != "script" or "nomodule" in attrs:
            continue
        kind = attrs.get("type", "").lower().strip()
        if kind not in ("", "module", *JS_MEDIA):
            continue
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
        planned.append((ref, "m" if kind == "module" else "s", attrs, kids))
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
    expanded_keys = (external_refs - pinned_refs) | module_keys
    key_ceilings = {ref:(SCRIPT_FILE_BYTES if ref in module_keys else
                         SCRIPT_SHARE_BYTES if ref in pinned_refs else
                         SCRIPT_VERIFIED_BYTES if ref in integrity else SCRIPT_FILE_BYTES)
                    for ref in external_refs}
    addresses = {}
    options = {"module_keys":module_keys, "module_ceiling":SCRIPT_FILE_BYTES,
               "expanded_keys":expanded_keys, "expanded_ceiling":SCRIPT_FILE_BYTES,
               "key_ceilings":key_ceilings}
    if anonymous_refs:
        options["anonymous_keys"] = anonymous_refs
    if source_refs:
        options.update(source_keys=source_refs,
                       url_policy=lambda url: policy.permits_script_url(address,url))
    if (any(kind=="m" and attrs.get("src") for _,kind,attrs,_ in planned)
            and not any(tag=="script" and attrs.get("type","").strip().lower()=="importmap"
                        for _,tag,attrs,_ in tree.dom)):
        options["module_addresses"] = addresses
    fetched = assets(refs, tree.base, address, mode, cafile, media=JS_MEDIA,
                     count=MAX_EXTERNAL_SCRIPTS, size=SCRIPT_SHARE_BYTES,
                     jar=jar, raw_keys=integrity.keys(), observations=observations, startup=startup, **options) if refs else {}
    immediate, deferred = [], []
    source_bytes = 0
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
        source_bytes += len(source.encode("utf-8"))
        if source_bytes > MAX_SCRIPT_BYTES:
            break
        if source.strip():
            # Classic inline scripts ignore defer. Modules and deferred external classics
            # run after the ordinary scripts and before DOMContentLoaded.
            late = kind == "m" or ("defer" in attrs and "src" in attrs)
            (deferred if late and "async" not in attrs else immediate).append((kind, source, ref))
    plan = ScriptPlan()
    bindings = {}
    for kind,source,ref in immediate + deferred:
        path = _module_path(addresses[ref]) if kind=="m" and ref in addresses else None
        if path is not None and path not in bindings and len(bindings) == MAX_MODULE_PATHS:
            # Do not let a 25th identity abort the realm or block a later
            # classic script. It was fetched within the same bounded batch.
            continue
        plan.append((kind,source))
        if path is not None:
            plan.module_paths[len(plan)] = path
            if bindings.setdefault(path,source) != source:
                # Two URL spellings returned different bodies for one identity.
                bindings[path] = None
        if len(plan) == MAX_SCRIPT_COMMANDS:
            break
    plan.module_paths = {i:path for i,path in plan.module_paths.items() if bindings[path] is not None}
    return plan, handlers


class Realm:
    def __init__(self, engine, address, tree, sources, width=1280, *, restricted=False,
                 storage=None, height=800, defer_ready=False):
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
            initial = {}
            if parts.scheme=="https" and parts.hostname and storage is not False:
                initial["webStorage"] = storage or {"local":[], "session":[]}
            self.command({**initial,"op":"init","width":width,"height":height,"restricted":restricted, "tree":tree.dom[0][3], "base":tree.base,
                          "location":{"href":address, "protocol":parts.scheme + ":", "host":parts.netloc,
                                      "hostname":parts.hostname or "", "pathname":parts.path or "/",
                                      "search":"?"+parts.query if parts.query else "",
                                      "hash":"#"+parts.fragment if parts.fragment else "",
                                      "port":str(parts.port) if parts.port and parts.port != 443 else "",
                                      "origin":parts.scheme + "://" + parts.netloc if parts.netloc else "null"}})
            # Register only modules that passed all tag, policy, integrity and
            # size checks. Register before executing so either tag order works.
            paths = getattr(sources,"module_paths",{})
            registered = set()
            for index,path in paths.items():
                if path not in registered:
                    if self.command({"path":path,"source":sources[index-1][1]},"r") is not True:
                        raise ValueError("Script process rejected a document module.")
                    registered.add(path)
            # Numeric positions in execution order only. Exception strings, source
            # text and request URLs may contain private document data.
            for index, (kind, source) in enumerate(sources, start=1):
                reply = self.command(paths[index],"x") if index in paths else self.command(source,kind)
                if isinstance(reply, dict) and "error" in reply:
                    self.errors += 1
                    self.failed_sources.append(index)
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
