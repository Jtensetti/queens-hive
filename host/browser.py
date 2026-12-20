"""Navigate, render with Bee, and keep each interactive document's realm alive."""
from collections import namedtuple
from concurrent.futures import ThreadPoolExecutor
from contextlib import closing
import base64
from hashlib import sha256
from math import isfinite
import re
import html
from http.client import HTTPException
from time import monotonic, monotonic_ns, sleep, time_ns
import json
import os
from pathlib import Path
import subprocess
import sys
from urllib.parse import urldefrag, urljoin, urlsplit

from forms import (checked_controls, enabled, form_index, implicit_searches, submit_label, submitter, toggle,
                   action as form_action, request as form_request)
from session_cookies import Cookies, site_key
from web_storage import WebStorage
from assets import IMAGES, AssetPool, assets
import media
import continuation
import site_search
from visuals import decorate, inactive_search, menu_label, picture_sources, responsive_source
from document import Document
from styles import measurement_sheets, selector_names
from csp import (NoncePolicy, StylePolicy, allows_embedding, document_policies,
                 split_policies, allows_link_offer)
from script import Realm, receiver_operation, scripts
from transport import fetch, origin, validate, validated_author_headers, InitialConnection
from network_phase import network_phase

IMAGE_LIMIT = 20
RESOURCES = Path(__file__).resolve().parents[1] / "resources"
LOCAL = {"hive:home":"home.html", "hive:keys":"keys.html", "hive:engine":"engine.html"}


def _image_request(url):
    # Share transport bytes only. Keep the fragment on the DOM and paint keys.
    if "#" in url:
        validate(url)
        return url.partition("#")[0]
    return url


def filter_labels(tree):
    """Match explicit labels by ID and implicit ones to the first labelable child."""
    associations = {}
    for i,(_,tag,attrs,_) in enumerate(tree.dom):
        if i in tree.template_content:
            continue
        if tag=="label" and "for" in attrs:
            associations[i] = tree.ids.get(attrs["for"])
        elif tag in ("input","button","meter","output","progress","select","textarea"):
            if tag=="input" and attrs.get("type","").lower()=="hidden":
                continue
            for j in reversed(tree.nodes[i]["path"][:-1]):
                if tree.nodes[j]["tag"]=="label":
                    associations.setdefault(j,i)
                    break
    names, targets = {}, {}
    for j,i in associations.items():
        if i in tree.toggles and "hidden" not in tree.dom[j][2] and j not in tree.inactive:
            targets[j] = tree.dom[i][0]
            if not names.get(i):
                names[i] = menu_label(tree.dom[j])
    for i in tree.toggles:
        attrs = tree.dom[i][2]
        name = attrs.get("aria-label","").strip() or names.get(i) or attrs.get("name","")
        names[i] = " ".join(name.split())[:120]
    return names, targets


def filter_target(tree, index, targets):
    for j in reversed(tree.nodes[index]["path"]):
        tag = tree.dom[j][1]
        if tag in ("a","button","input","select","textarea","summary","video","audio"):
            return None
        if tag=="label":
            return targets.get(j)
    return None


_FetchPlan = namedtuple("_FetchPlan", "ref url options observation shape")
_FETCH_LIMIT = 256 * 1024
_DOCUMENT_LIMIT = 1024 * 1024
_SEARCH_WAIT_MS = 350
_MIME_TOKEN = r"[!#$%&'*+.^_`|~0-9a-z-]+"
_STYLE_URLS = 64
_STYLE_SHARE = 128 * 1024
_STYLE_FILE = 1024 * 1024
_STYLE_TOTAL = 10 * 1024 * 1024
_FRAME_FILE = 256 * 1024
_FRAME_TOTAL = 1024 * 1024
_FRAME_REQUESTS = 16
_FRAME_SECONDS = 2
_FRAME_WIDTH = 300
_FRAME_HEIGHT = 150
_FRAME_POLICY_COUNT = 32
_FRAME_POLICY_BYTES = 64 * 1024
_FRAME_PAINT_WIRE = 1024 * 1024
_FRAME_PAINT_RUNS = 36_000
_FRAME_INERT_STYLE_TAGS = frozenset(("iframe","noscript","svg","math","object"))
_LAYOUT_SECONDS = 15
_LAYOUT_INPUT_PRIME_SECONDS = .01


def _normalize_engine_runs(rows):
    """Consume engine-only run markers before any host or native consumer."""
    if not isinstance(rows,list):
        return rows
    for row in rows:
        if not isinstance(row,dict) or row.get("linkBox")!="inline-image":
            continue
        if row.get("kind")!="image":
            raise ValueError("Invalid inline image marker.")
        row.pop("linkBox")
        row["inlineImage"] = True
    return rows


def _validated_meta_csp_activations(value, previous=()):
    """Validate one append-only runtime policy log and its retained prefix."""
    if (type(value) is not dict or set(value)!={"policies","overflow"} or
            type(value["overflow"]) is not bool or type(value["policies"]) is not list or
            len(value["policies"])>_FRAME_POLICY_COUNT):
        raise ValueError("Invalid meta CSP activation log.")
    policies = value["policies"]
    try:
        used = sum(len(policy.encode("utf-8")) for policy in policies
                   if type(policy) is str)
    except UnicodeError as exc:
        raise ValueError("Invalid meta CSP activation log.") from exc
    if (any(type(policy) is not str for policy in policies) or
            len(set(policies))!=len(policies) or used>_FRAME_POLICY_BYTES):
        raise ValueError("Invalid meta CSP activation log.")
    current = tuple(policies)
    if len(current)<len(previous) or current[:len(previous)]!=tuple(previous):
        raise ValueError("Meta CSP activation log moved backwards.")
    return current,value["overflow"]


def _initial_meta_csp_activations(tree):
    """Mirror the runtime's direct-head insertion rule for the parser tree."""
    policies = []
    seen = set()
    size = 0
    overflow = False
    for index,(_,tag,attrs,_) in enumerate(tree.dom):
        path = tree.nodes[index]["path"]
        if (index in tree.template_content or tag!="meta" or len(path)<2 or
                tree.nodes[path[-2]]["tag"]!="head" or
                attrs.get("http-equiv","").strip(" \t\r\n\f").lower()!=
                "content-security-policy"):
            continue
        policy = attrs.get("content","")
        if not policy or policy in seen:
            continue
        try:
            used = len(policy.encode("utf-8"))
        except UnicodeError:
            overflow = True
            break
        if len(policies)==_FRAME_POLICY_COUNT or used>_FRAME_POLICY_BYTES-size:
            overflow = True
            break
        policies.append(policy)
        seen.add(policy)
        size += used
    return tuple(policies),overflow


def _frame_style_inactive(tree,index):
    return (index in tree.template_content or any(
        tree.nodes[parent]["tag"] in _FRAME_INERT_STYLE_TAGS
        for parent in tree.nodes[index]["path"][:-1]))


def _frame_document_policies(headers,tree):
    """Keep response policies and only active child meta policies."""
    return split_policies(headers) + [
        attrs.get("content","") for index,(_,tag,attrs,_) in enumerate(tree.dom)
        if not _frame_style_inactive(tree,index) and tag=="meta" and
        attrs.get("http-equiv","").strip().lower()=="content-security-policy"]


def _prime_renderer_input(process,payload,deadline):
    """Feed what fits without letting an unresponsive renderer block the host."""
    data = memoryview(payload.encode("utf-8"))
    descriptor = process.stdin.fileno()
    os.set_blocking(descriptor,False)
    prime_deadline = min(deadline,monotonic()+_LAYOUT_INPUT_PRIME_SECONDS)
    while data and monotonic()<prime_deadline:
        try:
            written = os.write(descriptor,data)
        except BlockingIOError:
            break
        except BrokenPipeError:
            process.stdin.close()
            process.stdin = None
            return None
        if written<=0:
            break
        data = data[written:]
    if not data:
        process.stdin.close()
        process.stdin = None
        return None
    return data.tobytes()


class FrameContext:
    """One depth-1 child document, isolated from the parent process."""
    def __init__(self,node,generation,source_url,address,tree,realm=None,*,status="static",
                 script_loads=None,script_source_limit=None,width=_FRAME_WIDTH,height=_FRAME_HEIGHT,
                 paint_styles=True,style_base=None,style_links=None,style_sheets=None,
                 style_loads=None,policy_headers=(),style_policy_image=(),
                 external_styles=None,element_styles=None,attribute_styles=None):
        self.node = node
        self.generation = generation
        self.source_url = source_url
        self.address = address
        self.tree = tree
        self.realm = realm
        self.status = status
        self.script_loads = [] if script_loads is None else script_loads
        self.script_source_limit = script_source_limit
        self.width = width
        self.height = height
        self.external_styles = paint_styles if external_styles is None else external_styles
        self.element_styles = paint_styles if element_styles is None else element_styles
        self.attribute_styles = paint_styles if attribute_styles is None else attribute_styles
        self.paint_styles = bool(
            self.external_styles or self.element_styles or self.attribute_styles)
        # Child assets never share the parent's cookie-bearing cache. Retain
        # only parser-approved link identities and their credentialless
        # same-origin representations so a later DOM snapshot cannot turn a
        # newly inserted or rewritten link into a host request or cache hit.
        self.style_base = tree.base if style_base is None else style_base
        self.style_links = {} if style_links is None else style_links
        self.style_sheets = {} if style_sheets is None else style_sheets
        self.style_loads = [] if style_loads is None else style_loads
        self.policy_headers = tuple(policy_headers)
        self.style_policy_image = tuple(style_policy_image)
        self.meta_csp_activations,self.meta_csp_overflow = _initial_meta_csp_activations(tree)
        self.paint_surface = None
        self.hidden_paint_key = None
        if self.meta_csp_overflow:
            self.disable_styles()

    def disable_styles(self):
        """Permanently remove every child style capability and cached surface."""
        self.paint_styles = False
        self.external_styles = False
        self.element_styles = False
        self.attribute_styles = False
        self.style_links.clear()
        self.style_sheets.clear()
        self.paint_surface = None
        self.hidden_paint_key = None

    def observe_style_policies(self, tree):
        """Permanently close styling if a child snapshot changes meta CSP.

        Retaining and intersecting arbitrary dynamic style policies requires
        separate inline, element and attribute cascades. Until those exist,
        any difference from the response-time policy image removes both
        external and inline style authority. A later removal or rewrite can
        therefore never re-enable a style capability.
        """
        current = tuple(_frame_document_policies(self.policy_headers,tree))
        if current!=self.style_policy_image:
            self.disable_styles()

    def observe_csp_activations(self, snapshot):
        """Accept only a monotonic log; new child policy closes all styles."""
        try:
            current,overflow = _validated_meta_csp_activations(
                snapshot.get("metaCSPActivations"),self.meta_csp_activations)
        except (UnicodeError,ValueError):
            self.disable_styles()
            return
        if overflow or current!=self.meta_csp_activations:
            self.disable_styles()
        self.meta_csp_activations = current
        self.meta_csp_overflow = self.meta_csp_overflow or overflow

    def close(self):
        self.paint_surface = None
        self.style_links.clear()
        self.style_sheets.clear()
        realm, self.realm = self.realm, None
        if realm is not None:
            realm.close()


def _response_content_type(value):
    """Return only the bounded canonical MIME value admitted to a page realm."""
    if not isinstance(value,str) or len(value)>127:
        return ""
    value = value.lower()
    return value if re.fullmatch(_MIME_TOKEN+r"/"+_MIME_TOKEN,value) else ""


def _diagnostic_request_headers(headers):
    """Return fixed categories, never a site-chosen API header name."""
    return sorted({name if name in ("accept","authorization","content-type") else "api-key"
                   for name in headers})


def _diagnostic_response_size(size):
    """Keep response content private while locating a broad budget boundary."""
    for ceiling,label in ((0,"0"),(1024,"1-1024"),(16*1024,"1025-16384"),
                          (64*1024,"16385-65536"),(256*1024,"65537-262144")):
        if size <= ceiling:
            return label
    return "over-limit"


def _viewport_height(value):
    return max(1,min(8192,value)) if type(value) is int else 800


def _scroll_position(value):
    # Keep zero distinct from "no request". Reject booleans and non-finite
    # numbers before sending any coordinates across the process boundary.
    return type(value) in (int,float) and 0 <= value <= 16_777_216


class Session:
    def __init__(self, address, mode, engine, resources=RESOURCES, *, cafile=None, jar=None, body=None, custom=None, block_js=False, width=1280, height=800, storage=None, form_origin=None, observe_omitted=False, style_probe=False):
        self.observe_omitted = observe_omitted
        self.style_probe = style_probe is True
        self.navigation_start = (time_ns()//1_000_000, monotonic_ns())
        self.height = _viewport_height(height)
        self.storage = storage
        self.submitted_storage = None
        with closing(InitialConnection()) as initial, closing(AssetPool()) as startup:
            self._open(address,mode,engine,resources,cafile,jar,body,custom,block_js,width,initial,startup,form_origin)
            self.style_handoffs = startup.handoffs

    def _open(self,address,mode,engine,resources,cafile,jar,body,custom,block_js,width,initial,startup,form_origin):
        self.width = max(240,min(8192,int(width)))
        self.block_js = block_js
        self.jar = jar
        self.layout_cache = None
        self.document_history = {}
        self.fetch_count = 0
        self.fetch_observations = []
        self.script_loads = []
        self.style_loads = []
        self._initial_styles = self._ready_styles = 0
        self.script_source_limit = None
        self.inert_inline = self.omitted_script_events = 0
        self.observed_at_ready = None
        self.initializer_bytes_saved = 0
        self.map_comment_bytes_saved = 0
        self.largest_initializer_attempt = None
        self.blocked_external_initializer_attempt = None
        self.fetch_bytes = 0
        self.fetch_upload_bytes = 0
        self.frame_loads = []
        self._frame_seen = set()
        self._frame_request_count = 0
        self._frame_bytes = 0
        self._frame_deadline = None
        self.child_frame = None
        self.custom = custom or {}
        self.options = (mode,engine,resources)
        self.engine, self.mode, self.cafile = Path(engine), mode, cafile
        self.local = address in LOCAL
        self.realm = None
        self.sheets, self.pictures = {}, {}
        self._image_view = ()
        self.sheet_costs = {}
        self._early_failures = set()
        self._layout_sources = {}
        self._layout_base = None
        self._layout_key = None
        self._layout_sent = []
        self.pending_media = None
        self.active_media = None
        self.media_source = None
        self.status = "none"
        self.http_status = 200
        self.response_start_age = self.response_end_age = 0
        if self.local:
            source = (resources / LOCAL[address]).read_text(encoding="utf-8")
            self.security, policy = "Lokal sida", False
        else:
            options = {"jar":jar,"body":body} if jar is not None or body is not None else {}
            if form_origin is not None:
                options["form_origin"] = form_origin
            reply = fetch(address, mode, cafile=cafile, navigation=True, _initial=initial, **options)
            response_end = monotonic_ns()
            response_start = reply.response_start_ns or response_end
            nav_start = self.navigation_start[1]
            self.response_start_age = max(0,(response_start-nav_start)//1_000_000)
            self.response_end_age = max(self.response_start_age,(response_end-nav_start)//1_000_000)
            self.http_status = reply.status
            source, address = reply.body, reply.address
            if reply.media == "text/plain":
                source = "<pre>" + html.escape(source) + "</pre>"
            self.security = f"{reply.tls} · {reply.group} · {reply.cipher}"
            policy = reply.csp
        # Keep the verified transport address immutable, even when the current
        # entry is replaced by a single-page application.
        self.address = self.document_url = address
        # A redirect may end on another host or port. Never supply the
        # requested site's seed there or export its replacement as that site.
        if self.storage and (self.http_status != 200 or not self.storage.accepts(address)):
            self.storage = None
        self.tree = Document(address)
        self.tree.feed(source)
        self.tree.close()
        self.custom = self.custom if self.custom.get("site")==site_key(address) else {}
        policies = document_policies([] if self.local else reply.policies,self.tree)
        self.base_policies = policies.copy()
        if policy and not reply.policies:
            self.base_policies.append("base-uri 'none'")
        # A meta-delivered CSP remains active after its element is removed or
        # changed. Retain every frame policy observed for this document so a
        # later navigation can never regain authority by deleting the meta.
        self._frame_policies = []
        self._frame_policy_bytes = 0
        self._frame_meta_activations,initial_meta_overflow = _initial_meta_csp_activations(self.tree)
        self._frame_policy_blocked = initial_meta_overflow
        self._observe_frame_policies(self.tree,self.base_policies)
        self.apply_base(self.tree)
        # Live DOM snapshots may revoke but never create anonymous stylesheet
        # authority that was absent from the parser-owned document.
        self._cors_style_capability = self._cors_style_urls(self.tree)
        self._initial_styles = self._style_count(ref for kind,ref in self.tree.styles if kind=="url")
        self.search_description = None if self.local or body is not None else site_search.advertised(self.tree,address)
        self.search_stage = "advertised" if self.search_description else "absent"
        self.search_template = None
        self.media_policies = policies if policies or not (policy or self.tree.csp) else ["media-src 'none'"]
        self.allow_search_alias = not any(re.search(r"(?:^|;)\s*form-action\b",policy,re.I) for policy in policies)
        self.forms_allowed = all(self.permits_forms(p) for p in policies) and (not policy or bool(policies))
        self.has_csp = bool(policy or policies or self.tree.csp)
        self.offer_allowed = not self.has_csp or (bool(policies) and allows_link_offer(policies)
                              and not (policy and not reply.policies))
        self.nonce_policy = NoncePolicy.from_headers(policies,self.tree) if self.has_csp else None
        locked_policy = None
        if (self.has_csp and self.nonce_policy is None and not block_js and self.http_status==200
                and not self.local and reply.policies and not self.tree.csp):
            locked_policy = NoncePolicy.from_headers(policies,self.tree,locked_sinks=True)
        self.blocked = (self.has_csp and self.nonce_policy is None) or (block_js and not self.local)
        self.links = {}
        self.fields = set()
        self.standalone_searches = set()
        self.implicit_searches = {}
        self.toggle_targets = {}
        self.popover_buttons = {}
        self.text_edits = {}
        self.listener_errors = 0
        self.first_callback_error = None
        self.empty_source_errors = 0
        self.scroll_ref = None
        self.scroll_y = None
        self.replacement = None
        if self.http_status >= 400:
            # Show only the site's explanation and explicit HTTPS links. No
            # active verification attempts, background resources or forms.
            self.blocked = True
            self.offer_allowed = self.forms_allowed = False
            self.status = "blocked-http"
            return
        if self.blocked and locked_policy is None:
            self.status = "blocked-profile" if block_js and not self.local else "blocked-csp"
            return
        sources, handlers = scripts(self.tree, address, mode, cafile, jar=jar, policy=locked_policy or self.nonce_policy,
                                    observations=self.script_loads,startup=startup,engine=engine)
        self.script_source_limit = sources.source_limit
        self.inert_inline = sources.inert_inline
        self.omitted_script_events = len(sources.omitted_resources)
        self.initializer_bytes_saved = sources.initializer_bytes_saved
        self.map_comment_bytes_saved = sources.map_comment_bytes_saved
        self.largest_initializer_attempt = sources.largest_initializer_attempt
        self.blocked_external_initializer_attempt = sources.blocked_external_initializer_attempt
        if self.has_csp and not sources:
            self.blocked = True
            self.status = "blocked-csp"
            return
        if sources or handlers or self.custom.get("js"):
            try:
                self.realm = Realm(engine, address, self.tree, sources,self.width,restricted=self.has_csp,
                                   height=self.height,storage=self.storage_seed(),defer_ready=True,
                                   navigation_start=self.navigation_start,
                                   response_ages=(self.response_start_age,self.response_end_age))
                if locked_policy:
                    self.nonce_policy = locked_policy
                    self.blocked = False
                self._prepare_ready_styles(startup)
                startup.close()
                # DOMContentLoaded may create frames, while the top-level load
                # event must wait until every admitted initial frame has
                # completed and dispatched its own load event.
                interactive = {"op":"interactive"}
                if self.observe_omitted:
                    interactive["omittedResources"] = sources.omitted_resources
                count = self.realm.command(interactive)
                if type(count) is int and 0 <= count <= self.omitted_script_events:
                    self.observed_at_ready = count
                self._refresh_document()
                self._settle_frame_turn(self.realm.command({"op":"frameRequests"}))
                self.realm.command({"op":"complete"})
                if not self.has_csp and self.custom.get("js"):
                    self.evaluate(self.custom["js"])
                # Drain fetches, callbacks and work queued by load/custom code
                # once, preserving the existing animation-frame cadence. A
                # frame created by window load cannot delay that event.
                self.update(initial)
                self.status = "active"
            except (OSError, ValueError, RecursionError):
                self.close()
                self.status = "stopped"
        else:
            # Parser-created frames navigate even when the parent has no
            # scripts and therefore needs no Realm process of its own.
            self.settle_frames(self._initial_frame_requests())

    def storage_seed(self):
        if self.local or self.blocked or self.http_status != 200:
            return False
        return self.storage.areas if self.storage else None

    def apply_base(self, tree):
        # Resolve against the verified response URL, including after a DOM snapshot.
        # The reader understands 'self'. Other source expressions grant no access.
        if tree.has_base and not self.local:
            try:
                same = origin(tree.base)==origin(self.address)
                for policy in self.base_policies:
                    for directive in re.split("[;,]",policy):
                        tokens = directive.lower().split()
                        if tokens[:1]==["base-uri"] and not (same and "'self'" in tokens[1:]):
                            tree.base = self.document_url
                            return
                return
            except ValueError:
                pass
        tree.base = self.document_url

    @staticmethod
    def permits_forms(policy):
        for directive in policy.lower().split(";"):
            tokens = directive.split()
            if tokens[:1]==["sandbox"] and "allow-forms" not in tokens:
                return False
            if tokens[:1]==["form-action"] and not {"'self'", "*", "https:"}.intersection(tokens[1:]):
                return False
        return True

    def sync_scroll(self, y):
        if self.realm and _scroll_position(y):
            self.realm.command({"op":"viewport","scrollY":y})

    def evaluate(self, source, scroll_y=None):
        if self.status=="blocked-http":
            raise ValueError("Skript är avstängda på felsidor.")
        if self.blocked or self.has_csp:
            raise ValueError("Profilen blockerar skript." if self.status == "blocked-profile" else "Sidans innehållspolicy begränsar skript.")
        if len(source.encode())>64*1024:
            raise ValueError("Skriptet är för stort.")
        if self.realm is None:
            self.realm = Realm(self.engine,self.address,self.tree,[],self.width,height=self.height,
                               storage=self.storage_seed(),navigation_start=self.navigation_start,
                               response_ages=(self.response_start_age,self.response_end_age))
        try:
            self._sync_layout_styles()
            self.sync_scroll(scroll_y)
            result = self.realm.command(source,"s")
        except (ValueError,OSError) as exc:
            self.close()
            self.status = "stopped"
            raise ValueError("Skriptprocessen avslutades.") from exc
        failed = isinstance(result,dict) and "error" in result
        self.realm.errors += int(failed)
        self.status = "active"
        return not failed

    def fetch_request(self, request):
        """Rebuild the bounded request from untrusted realm data."""
        if (set(request) != {"id","url","method","credentials","mode","headers","body"} or
                request["credentials"] not in ("omit","same-origin","include") or
                request["mode"] not in ("cors","same-origin")):
            raise ValueError("Invalid document request.")
        rows = request["headers"]
        if not isinstance(rows,list) or len(rows)>3:
            raise ValueError("Invalid document request headers.")
        headers = {}
        for row in rows:
            if (not isinstance(row,list) or len(row)!=2 or
                    not all(isinstance(value,str) for value in row)):
                raise ValueError("Invalid document request header.")
            name,value = row
            if name in headers:
                raise ValueError("Duplicate document request header.")
            headers[name] = value
        headers = validated_author_headers(headers)
        body = request["body"]
        if request["method"] == "GET" and body is None:
            return None,headers
        content_type = headers.get("content-type","")
        if request["method"]!="POST" or (body is not None and not isinstance(body,str)):
            raise ValueError("Invalid or oversized form body.")
        if body is None:
            return None,headers
        encoded = body.encode("utf-8")
        if (not content_type or len(encoded)>65536 or
                self.fetch_upload_bytes+len(encoded)>256*1024 or
                (content_type.lower().startswith("application/x-www-form-urlencoded") and
                 (not body.isascii() or re.search(r"[^a-zA-Z0-9*_.%+&=-]|%(?![0-9a-fA-F]{2})",body)))):
            raise ValueError("Invalid or oversized request body.")
        self.fetch_upload_bytes += len(encoded)
        return encoded,headers

    def _plan_fetch(self, request, deadline, limit, initial):
        """Check each untrusted request and charge uploads on the document thread."""
        if not isinstance(request,dict) or type(request.get("id")) is not int or not isinstance(request.get("url"),str):
            raise ValueError("Invalid script resource request.")
        self.fetch_count += 1
        observation = {"id":self.fetch_count}
        shape = None
        try:
            site = origin(self.address)
            target = origin(request["url"])
            cross_origin = target != site
            if (self.blocked or limit<=0 or monotonic()>=deadline or
                    (cross_origin and (request.get("mode")!="cors" or request.get("credentials")=="include"))):
                raise ValueError("Resource outside document fetch policy.")
            if self.nonce_policy and not self.nonce_policy.permits_url(
                    "connect-src",self.address,request["url"]):
                raise ValueError("Document disallows connections.")
            body,headers = self.fetch_request(request)
            omit = cross_origin or request["credentials"]=="omit"
            # Keep enough non-content telemetry to distinguish a configuration
            # request from a result request. Values, URLs, response data and
            # credentials remain private to the document and transport.
            shape = {
                "method":request["method"],
                "origin_relation":"cross-origin" if cross_origin else "same-origin",
                "request_headers":_diagnostic_request_headers(headers),
                "has_body":body is not None,
            }
            def admitted(url):
                try:
                    return (origin(url)==target and (not self.nonce_policy or
                            self.nonce_policy.permits_url("connect-src",self.address,url)))
                except ValueError:
                    return False
            options = dict(within=target,deadline=deadline,media_types=("*/*",),
                           max_bytes=limit,fetch_api=True,raw_body=True,body=body,
                           request_method=request["method"],request_headers=headers,
                           document_origin=self.address,url_policy=admitted,
                           _initial=None if omit or request["method"]!="GET" else initial,
                           jar=None if omit else self.jar)
        except (ValueError,OSError,HTTPException) as exc:
            observation.update(error=type(exc).__name__,network_phase=network_phase(exc))
            options = None
        return _FetchPlan(request["id"],request["url"],options,observation,shape)

    def _read_fetch(self, plan):
        ref, url, options, observation, shape = plan
        reply = {"op":"response","id":ref,"error":True}
        start = monotonic()
        used = 0
        if options is not None:
            try:
                result = fetch(url,self.mode,self.cafile,**options)
                raw = result.body
                text = raw.decode("utf-8-sig","replace") if isinstance(raw,bytes) else raw
                encoded = text.encode("utf-8")
                # Invalid UTF-8 can triple the size of binary media. If only
                # the bytes fit, withhold the text view from the realm.
                if isinstance(raw,bytes) and len(encoded)>options["max_bytes"]:
                    text = None
                size = max(len(raw),len(encoded) if text is not None else 0,result.resource_bytes)
                if size > options["max_bytes"]:
                    raise ValueError("Decoded fetch response exceeds budget.")
                used = size
                # Only a BOM or invalid UTF-8 needs a second representation.
                if isinstance(raw,bytes) and raw != encoded:
                    reply["body64"] = base64.b64encode(raw).decode("ascii")
                reply.update(error=False, body=text, status=result.status,
                             url=result.address, redirected=result.address!=url)
                content_type = _response_content_type(result.media)
                if content_type:
                    reply["contentType"] = content_type
                observation["status"] = result.status
                media = (content_type or "").lower()
                response_type = ("json" if media=="application/json" or media.endswith("+json")
                                 else "text" if media.startswith("text/") else "other")
                observation.update(shape or {},response_type=response_type,
                                   response_size=_diagnostic_response_size(used),
                                   redirected=result.address!=url)
            except (ValueError,OSError,HTTPException) as exc:
                observation.update(error=type(exc).__name__,network_phase=network_phase(exc))
        observation["ms"] = round((monotonic()-start)*1000,1)
        return reply,observation,used

    def settle_fetches(self,initial=None,*,wait_search=False):
        start = monotonic()
        deadline = start + 8
        # A scripted search may debounce its input before issuing a fetch.
        # Wait only for short timers in this turn, with no new JS snapshot or
        # network deadline. Bound even zero-delay hints from an untrusted realm.
        wait_until = start + _SEARCH_WAIT_MS/1000
        wakeups = 4 if wait_search else 0
        frames = []
        while True:
            batch = self.realm.command({"op":"requestBatch"})
            if (not isinstance(batch,dict) or set(batch)!={"requests","frames"} or
                    not isinstance(batch["frames"],list)):
                raise ValueError("Invalid document request batch.")
            requests = batch["requests"]
            if len(frames)<_FRAME_REQUESTS:
                frames.extend(batch["frames"][:_FRAME_REQUESTS-len(frames)])
            if not requests:
                if not wakeups or monotonic()>=wait_until:
                    return frames
                delay = self.realm.command({"op":"searchDelay"})
                if type(delay) is not int or not 0<=delay<=_SEARCH_WAIT_MS or monotonic()+delay/1000>wait_until:
                    return frames
                wakeups -= 1
                if delay:
                    sleep(delay/1000)
                continue
            if not isinstance(requests,list) or len(requests)>16 or self.fetch_count+len(requests)>16:
                raise ValueError("Invalid document fetch queue.")
            # Only overlap calls already issued by the page. A continuation
            # after await is drained on a later turn, with the original deadline.
            pos = 0
            while pos < len(requests):
                left = _DOCUMENT_LIMIT-self.fetch_bytes
                limit = min(_FETCH_LIMIT,left)
                first = self._plan_fetch(requests[pos],deadline,limit,initial)
                pos += 1
                # Reserve both full response limits or stay serial. Only the
                # first task ever owns the navigation's idle GET connection.
                if pos < len(requests) and left >= 2*_FETCH_LIMIT and first.options is not None:
                    second = self._plan_fetch(requests[pos],deadline,limit,None)
                    pos += 1
                    if second.options is not None:
                        with ThreadPoolExecutor(max_workers=1) as pool:
                            pending = pool.submit(self._read_fetch,first)
                            other = self._read_fetch(second)
                            completed = (pending.result(),other)
                        for _,observation,_ in completed:
                            observation["pair"] = first.observation["id"]
                    else:
                        completed = (self._read_fetch(first),self._read_fetch(second))
                else:
                    completed = (self._read_fetch(first),)
                # Deliver in issue order. Only this thread can update the
                # resource counters, drive the JS process or enqueue more work.
                for reply,observation,used in completed:
                    self.fetch_bytes += used
                    self.fetch_observations.append(observation)
                    self.realm.command(reply)

    def update(self,initial=None,*,wait_search=False):
        frames = self.settle_fetches(initial,wait_search=wait_search)
        # Storage can change during an event without a DOM mutation.
        if self.storage:
            self.storage.capture(self.realm)
        self._refresh_document()
        self._settle_frame_turn(frames)

    def _settle_frame_turn(self, frames):
        """Admit frame generations before top-level load, without running callbacks."""
        first = True
        while first or frames:
            first = False
            loaded = self.settle_frames(frames)
            if not loaded:
                return
            # The iframe load handler runs only after every proposal in the
            # batch has passed host policy. Reflect its synchronous DOM
            # changes and admit subsequent generations through the same hard
            # request, byte and deadline budgets until none remain.
            self._refresh_document()
            self._prune_child_frame(self._frame_elements())
            frames = self.realm.command({"op":"frameRequests"})

    def _initial_frame_requests(self):
        requests = []
        for index,(ref,tag,attrs,_) in enumerate(self.tree.dom):
            if (len(requests)>=_FRAME_REQUESTS or tag!="iframe" or
                    index in self.tree.template_content or "srcdoc" in attrs or not attrs.get("src")):
                continue
            try:
                target = urljoin(self.tree.base,attrs["src"])
            except ValueError:
                # Keep malformed parser input inside the bounded host queue.
                # settle_frames records the rejected proposal without letting
                # one frame abort construction of the complete document.
                target = attrs["src"]
            if len(target)>8192:
                # The proposal URL is only bounded trigger data. Preserve the
                # complete current attribute in the host DOM so settle_frames
                # can reject and record it inside the per-frame boundary.
                target = ""
            requests.append({"node":ref,"generation":1,
                             "url":target})
        return requests

    def _frame_elements(self):
        return {ref:(index,attrs) for index,(ref,tag,attrs,_) in enumerate(self.tree.dom)
                if tag=="iframe" and index not in self.tree.template_content}

    def _observe_frame_policies(self, tree, policies=None):
        """Retain active meta CSP for the document lifetime within a hard cap."""
        if self._frame_policy_blocked:
            return
        for policy in document_policies([],tree) if policies is None else policies:
            if policy in self._frame_policies:
                continue
            size = len(policy.encode("utf-8"))
            if (len(self._frame_policies)>=_FRAME_POLICY_COUNT or
                    self._frame_policy_bytes+size>_FRAME_POLICY_BYTES):
                self._frame_policy_blocked = True
                return
            self._frame_policies.append(policy)
            self._frame_policy_bytes += size

    def _observe_meta_csp_activations(self, snapshot):
        """Intersect transient meta policies before any proposed frame request."""
        if self._frame_policy_blocked:
            return
        try:
            current,overflow = _validated_meta_csp_activations(
                snapshot.get("metaCSPActivations"),self._frame_meta_activations)
        except (UnicodeError,ValueError):
            self._frame_policy_blocked = True
            return
        additions = current[len(self._frame_meta_activations):]
        self._frame_meta_activations = current
        self._observe_frame_policies(self.tree,additions)
        if overflow:
            self._frame_policy_blocked = True

    def _prune_child_frame(self, frames):
        child = self.child_frame
        if child is None:
            return
        current = frames.get(child.node)
        keep = current is not None and "srcdoc" not in current[1] and "sandbox" not in current[1]
        if keep:
            try:
                keep = urldefrag(urljoin(self.tree.base,current[1].get("src","")))[0] == child.source_url
            except ValueError:
                keep = False
        if keep:
            width,height = self._frame_viewport(current[1])
            if (width,height)!=(child.width,child.height):
                try:
                    if child.realm is not None:
                        if child.realm.command({"op":"resize","width":width,"height":height}) is not True:
                            raise ValueError("Child resize was rejected.")
                        snapshot = child.realm.snapshot_if_changed()
                        if snapshot is not None:
                            child.observe_csp_activations(snapshot)
                            tree = Document.from_snapshot(child.address,snapshot)
                            child.observe_style_policies(tree)
                            child.tree = tree
                except (OSError,ValueError,RecursionError) as exc:
                    child.close()
                    self.child_frame = None
                    for observation in reversed(self.frame_loads):
                        if observation.get("node")==child.node and observation.get("generation")==child.generation:
                            observation["resize_error"] = type(exc).__name__
                            break
                    return
                child.width,child.height = width,height
                child.paint_surface = None
        if not keep:
            child.close()
            self.child_frame = None

    @staticmethod
    def _frame_viewport(attrs):
        def dimension(name,default):
            raw = attrs.get(name,"").strip()
            return max(1,min(8192,int(raw))) if re.fullmatch(r"[0-9]{1,5}",raw) else default
        return dimension("width",_FRAME_WIDTH),dimension("height",_FRAME_HEIGHT)

    @staticmethod
    def _frame_base(tree,address):
        """Resolve the first active child base without granting inert markup authority."""
        for index,(_,tag,attrs,_) in enumerate(tree.dom):
            if tag!="base" or "href" not in attrs or _frame_style_inactive(tree,index):
                continue
            try:
                return urljoin(address,attrs["href"]),True
            except (ValueError,UnicodeError):
                return address,True
        return address,False

    @staticmethod
    def _frame_style_nodes(tree):
        """Use the same eligibility checks at fetch and paint time."""
        for index,(ref,tag,attrs,kids) in enumerate(tree.dom):
            if tag not in ("style","link") or _frame_style_inactive(tree,index):
                continue
            if "disabled" in attrs or attrs.get("media","").strip().lower() not in ("","all","screen"):
                continue
            value = attrs.get("type","")
            if value and not (value.isascii() and value.strip(" \t\r\n\f").lower()=="text/css"):
                continue
            if tag=="link":
                rel = attrs.get("rel","").lower().split()
                if ("stylesheet" not in rel or "alternate" in rel or "integrity" in attrs or
                        not 0 < len(attrs.get("href","")) <= 8192):
                    continue
            yield ref,tag,attrs,kids

    @classmethod
    def _frame_styles(cls,child):
        """Rebuild the cascade in DOM order, keyed by the exact parser-approved node."""
        sheets, entries = {}, []
        if not child.paint_styles:
            return sheets, entries
        def texts(children):
            for item in children:
                if isinstance(item,str):
                    yield item
                elif isinstance(item,list) and len(item)==4:
                    yield from texts(item[3])
        external = child.external_styles and child.tree.base==child.style_base
        for ref,tag,attrs,kids in cls._frame_style_nodes(child.tree):
            if tag=="style":
                if child.element_styles:
                    entries.extend(("text",value) for value in texts(kids))
                continue
            if not external or ref not in child.style_links:
                continue
            href,target = child.style_links[ref]
            if attrs["href"]!=href or target not in child.style_sheets:
                continue
            try:
                current_target = urldefrag(urljoin(child.style_base,href))[0]
            except (ValueError,UnicodeError):
                continue
            if current_target==target:
                sheets[ref] = child.style_sheets[target]
                entries.append(("url",ref))
        return sheets, entries

    def _load_frame_styles(self, child, policy):
        """Fetch initial child CSS through the frame's existing hard budget.

        The initial DOM is the sole source of request authority. Integrity is
        rejected until stylesheet SRI can be checked over raw representation
        bytes. Dynamic, rewritten and disconnected links can never inherit an
        admitted response merely by spelling the same URL later.
        """
        if not child.external_styles or self._frame_deadline is None:
            return
        child_origin = origin(child.address)
        candidates = {}
        for ref,tag,attrs,_ in self._frame_style_nodes(child.tree):
            if tag!="link":
                continue
            href = attrs["href"]
            try:
                target = urldefrag(urljoin(child.style_base,href))[0]
                validate(target)
                if origin(target)!=child_origin or (policy is not None and
                        not policy.permits_url(child.address,target)):
                    continue
            except (ValueError,UnicodeError):
                continue
            candidates.setdefault(target,[]).append((ref,href))

        def admitted(url):
            try:
                return (origin(url)==child_origin and (policy is None or
                        policy.permits_url(child.address,url)))
            except (ValueError,UnicodeError):
                return False

        for target,links in candidates.items():
            if self._frame_request_count>=_FRAME_REQUESTS:
                break
            remaining = _FRAME_TOTAL-self._frame_bytes
            if remaining<=0 or monotonic()>=self._frame_deadline:
                break
            limit = min(_FRAME_FILE,remaining)
            self._frame_request_count += 1
            row = {"id":len(child.style_loads)+1}
            child.style_loads.append(row)
            try:
                reply = fetch(target,self.mode,self.cafile,within=child_origin,
                              media_types=("text/css",),jar=None,max_bytes=limit,
                              deadline=self._frame_deadline,url_policy=admitted,
                              allow_redirects=False)
                if (reply.status!=200 or reply.address!=target or reply.media!="text/css" or
                        not isinstance(reply.body,str) or not admitted(reply.address)):
                    raise ValueError("Invalid child stylesheet response.")
                used = max(len(reply.body.encode("utf-8")),reply.resource_bytes)
                if used>limit:
                    raise ValueError("Child stylesheet exceeds shared budget.")
            except (HTTPException,OSError,UnicodeError,ValueError) as exc:
                # The transport cannot reliably expose a partial read. Keep
                # the complete allowance spent so repeated failures cannot
                # evade the parent-owned frame budget.
                self._frame_bytes += limit
                row.update(error=type(exc).__name__,network_phase=network_phase(exc))
                continue
            self._frame_bytes += used
            row.update(status=reply.status,bytes=used)
            child.style_sheets[target] = reply.body
            child.style_links.update((ref,(href,target)) for ref,href in links)

    def _frame_paint(self,store=True):
        """Lay out the current child separately and expose only inert paint data.

        A speculative parallel layout stays private until the parent painter has
        confirmed that the frame is visible. This prevents a hidden frame from
        caching a surface or being destroyed by an error it never exposes.
        """
        child = self.child_frame
        if child is None:
            return None
        if child.paint_surface is not None:
            return child.paint_surface
        sheets, entries = self._frame_styles(child)
        model = child.tree.finish(sheets,child.width,style_entries=entries,
                                  allow_style_attributes=child.attribute_styles)
        for index,node in enumerate(model["nodes"]):
            if (_frame_style_inactive(child.tree,index) or
                    child.tree.nodes[index]["tag"] in (*_FRAME_INERT_STYLE_TAGS,"template")):
                # The shared parser retains these nodes for bounded DOM
                # snapshots. They must not carry inline style authority into a
                # child paint even when fallback text remains readable.
                model["nodes"][index] = dict(node,style="")
        if not child.paint_styles:
            # An unsupported or restrictive child CSP must not become a paint
            # bypass. Preserve readable structure, hidden state and text, but
            # discard style elements, palettes and inline declarations.
            model["css"] = ""
            model["palette"] = {}
            model["nodes"] = [dict(node,style="") for node in model["nodes"]]
        process = subprocess.run([self.engine],input=json.dumps(model,ensure_ascii=False),
                                 capture_output=True,text=True,encoding="utf-8",timeout=15)
        if process.returncode:
            raise ValueError("Bee could not render the child document.")
        wire = process.stdout
        if len(wire.encode("utf-8"))>_FRAME_PAINT_WIRE:
            raise ValueError("Child paint output exceeds its wire budget.")
        rows = _normalize_engine_runs(json.loads(wire))
        if not isinstance(rows,list) or len(rows)>_FRAME_PAINT_RUNS:
            raise ValueError("Invalid child paint output.")
        painted = []
        for source in rows:
            if not isinstance(source,dict) or type(source.get("node")) is not int:
                raise ValueError("Invalid child paint run.")
            row = source.copy()
            node = row["node"]
            if not 0<=node<len(child.tree.dom):
                raise ValueError("Invalid child paint node.")
            # The first visual slice is deliberately inert. Child and parent
            # refs overlap, so no child action may enter the parent's click,
            # edit, cookie or Keychain channel until a generation-bound event
            # namespace exists.
            row.update(target=-1,href="")
            for key in ("linkBox","submitTarget","videoURL","audioURL","audioMuted","menu","controlLabel"):
                row.pop(key,None)
            if row.get("kind") in ("input","toggle"):
                attrs = child.tree.dom[node][2]
                secret = attrs.get("type","").lower()=="password"
                row.update(kind="text",data="" if secret else attrs.get("placeholder","") or row.get("data",""))
            if row.get("kind")=="image":
                # External child resources are not admitted yet. Retain alt
                # text but never borrow the parent's origin, CSP or image jar.
                row["image"] = ""
            painted.append(row)
        surface = dict(width=child.width,height=child.height,runs=painted,images={})
        if store:
            child.paint_surface = surface
        return surface

    def _drop_failed_child_paint(self, child, exc):
        """Remove a failed child surface without exposing its previous generation."""
        child.close()
        if self.child_frame is child:
            self.child_frame = None
        for observation in reversed(self.frame_loads):
            if observation.get("node")==child.node and observation.get("generation")==child.generation:
                observation["paint_error"] = type(exc).__name__
                break

    def _child_context(self, request, expected, reply, attrs):
        """Build one child from the already admitted response; never fetch it twice."""
        if (reply.status!=200 or origin(reply.address)!=origin(self.address) or
                "sandbox" in attrs or not isinstance(reply.body,str)):
            return None
        source = reply.body
        if reply.media=="text/plain":
            source = "<pre>" + html.escape(source) + "</pre>"
        tree = Document(reply.address)
        tree.feed(source)
        tree.close()
        tree.base,tree.has_base = self._frame_base(tree,reply.address)
        policies = _frame_document_policies(reply.policies,tree)
        has_csp = bool(reply.csp or policies)
        script_policy = (NoncePolicy.from_headers(
            policies,tree,require_inline_styles=False) if has_csp else None)
        style_policy = StylePolicy.from_headers(policies,tree) if has_csp else None
        policy_valid = not has_csp or (script_policy is not None and style_policy is not None)
        element_styles = not has_csp or (style_policy is not None and
                                         style_policy.permits_inline("element"))
        attribute_styles = not has_csp or (style_policy is not None and
                                           style_policy.permits_inline("attribute"))
        loads = []
        width,height = self._frame_viewport(attrs)
        context = FrameContext(request["node"],request["generation"],expected,
                               reply.address,tree,status="blocked-csp" if not policy_valid else "static",
                               script_loads=loads,width=width,height=height,
                               paint_styles=policy_valid,
                               external_styles=policy_valid,
                               element_styles=policy_valid and element_styles,
                               attribute_styles=policy_valid and attribute_styles,
                               policy_headers=reply.policies,style_policy_image=policies)
        if not policy_valid:
            return context
        # Child external scripts need a network budget shared with the frame
        # document. Until that budget exists, admit inline code only rather
        # than silently granting another four seconds and three MiB.
        sources,handlers = scripts(tree,reply.address,self.mode,self.cafile,jar=None,
                                   policy=script_policy,observations=loads,engine=self.engine,
                                   allow_external=False)
        context.script_source_limit = sources.source_limit
        if not (sources or handlers):
            self._load_frame_styles(context,style_policy)
            return context
        # The runtime now reports transient meta activation monotonically, but
        # scripted-frame CSS remains closed until every later event turn can
        # reconcile that log before resource loading and paint. This candidate
        # removes CSS from runtime geometry as well as the final surface.
        context.disable_styles()
        realm = None
        try:
            realm = Realm(self.engine,reply.address,tree,sources,width,restricted=has_csp,
                          storage=False,height=height,defer_ready=True,framed=True,
                          style_elements=False,style_attributes=False)
            realm.command({"op":"ready"})
            snapshot = realm.snapshot_if_changed()
            if snapshot is not None:
                context.observe_csp_activations(snapshot)
                tree = Document.from_snapshot(reply.address,snapshot)
                context.observe_style_policies(tree)
            context.tree = tree
            context.realm = realm
            context.status = "active"
            return context
        except BaseException:
            if realm is not None:
                realm.close()
            raise

    def settle_frames(self, requests):
        """Validate frame navigation and retain one isolated same-origin child.

        The script process proposes navigation after DOM changes.  The host
        checks the final connected iframe, its current URL, both CSP sides and
        strict per-document budgets. The first eligible depth-1 response may
        become a separate credentialless child process. Cross-origin, srcdoc,
        sandboxed and additional children stay unexposed.
        """
        if not isinstance(requests,list) or len(requests)>_FRAME_REQUESTS:
            raise ValueError("Invalid frame navigation queue.")
        frames = self._frame_elements()
        self._prune_child_frame(frames)
        # A meta policy inserted by page code starts restricting subsequent
        # navigations. Keep every policy already observed and intersect it
        # with the current live snapshot; removal never relaxes an old policy.
        self._observe_frame_policies(self.tree)
        if not requests:
            return False
        frame_policies = self._frame_policies
        frame_policy = (NoncePolicy.from_headers(
            frame_policies,self.tree,require_inline_styles=False) if frame_policies else None)
        if self._frame_deadline is None:
            self._frame_deadline = monotonic()+_FRAME_SECONDS
        deadline = self._frame_deadline
        batch = set()
        ready = None
        for request in requests:
            if (not isinstance(request,dict) or set(request)!={"node","url","generation"} or
                    type(request["node"]) is not int or type(request["generation"]) is not int or
                    not isinstance(request["url"],str) or len(request["url"])>8192 or
                    not 0<request["node"]<=2**31 or
                    not 0<request["generation"]<=2**31):
                raise ValueError("Invalid frame navigation request.")
            key = request["node"],request["generation"]
            if key in batch:
                raise ValueError("Duplicate frame navigation request.")
            batch.add(key)
            if key in self._frame_seen or self._frame_request_count>=_FRAME_REQUESTS:
                continue
            self._frame_seen.add(key)
            self._frame_request_count += 1
            row = {"node":request["node"],"generation":request["generation"]}
            current = frames.get(request["node"])
            try:
                if current is None or "srcdoc" in current[1]:
                    raise ValueError("Frame is not connected to this document.")
                raw = current[1].get("src","")
                expected = urldefrag(urljoin(self.tree.base,raw))[0]
                validate(expected)
                # The final host snapshot is the sole network authority. The
                # realm uses WHATWG URL serialization for deduplication, which
                # is not text-identical to urllib for spaces, IDNs, host case
                # or default ports. No page callback can run between the
                # drained request batch and this snapshot.
                if self._frame_policy_blocked or (frame_policies and frame_policy is None):
                    raise PermissionError("Unsupported document policy blocks the frame.")
                if frame_policy and not frame_policy.permits_url(
                        "frame-src",self.address,expected):
                    raise PermissionError("Document policy blocks the frame.")
                remaining = _FRAME_TOTAL-self._frame_bytes
                if remaining<=0 or monotonic()>=deadline:
                    raise TimeoutError("Frame navigation budget exhausted.")
                def admitted(url):
                    try:
                        return (not frame_policy or frame_policy.permits_url(
                                "frame-src",self.address,url))
                    except ValueError:
                        return False
                limit = min(_FRAME_FILE,remaining)
                def response_admitted(url,policies,frame_options):
                    return allows_embedding(policies,url,self.document_url,frame_options)
                try:
                    reply = fetch(expected,self.mode,self.cafile,navigation=True,jar=None,
                                  max_bytes=limit,deadline=deadline,url_policy=admitted,
                                  response_policy=response_admitted)
                except PermissionError:
                    # The final response was rejected from headers before its
                    # representation was read, so it consumes no byte budget.
                    raise
                except (HTTPException,OSError,ValueError):
                    # Transport cannot always report partial bytes on failure.
                    # Reserve the complete per-response allowance so repeated
                    # failures cannot evade the document's shared read cap.
                    self._frame_bytes += limit
                    raise
                body = reply.body.encode("utf-8") if isinstance(reply.body,str) else reply.body
                used = max(len(body),reply.resource_bytes)
                if used>remaining:
                    raise ValueError("Frame document exceeds shared budget.")
                self._frame_bytes += used
                row.update(status=reply.status,bytes=used,admitted=reply.status==200)
                if reply.status==200:
                    reason = None
                    if origin(reply.address)!=origin(self.address):
                        reason = "cross-origin"
                    elif "sandbox" in current[1]:
                        reason = "sandbox"
                    elif self.child_frame is not None and self.child_frame.node!=request["node"]:
                        reason = "capacity"
                    if reason is None:
                        try:
                            child = self._child_context(request,expected,reply,current[1])
                        except (HTTPException,OSError,ValueError,RecursionError) as exc:
                            row.update(child_error=type(exc).__name__,document=False)
                            child = None
                        if child is not None:
                            if self.child_frame is not None:
                                old = self.child_frame
                                try:
                                    old.close()
                                except BaseException:
                                    child.close()
                                    raise
                            self.child_frame = child
                            row.update(document=True,realm=child.realm is not None,
                                       child_status=child.status)
                            ready = child,row
                        elif "document" not in row:
                            row.update(document=False)
                    else:
                        row.update(document=False,activation=reason)
            except (HTTPException,OSError,ValueError) as exc:
                row.update(error=type(exc).__name__,network_phase=network_phase(exc),admitted=False)
            self.frame_loads.append(row)
        loaded = False
        if ready is not None and self.realm is not None:
            child,row = ready
            if self.child_frame is child:
                loaded = self.realm.command({"op":"frameLoaded","node":child.node,
                                             "generation":child.generation}) is True
                row["load"] = loaded
                if not loaded:
                    child.close()
                    self.child_frame = None
        return loaded

    def _refresh_document(self):
        snapshot = self.realm.snapshot_if_changed()
        if snapshot is None:
            return
        self.layout_cache = None
        self._observe_meta_csp_activations(snapshot)
        tree = Document.from_snapshot(self.address, snapshot)
        self.replacement = snapshot.get("replaceLocation")
        replacement = snapshot.get("historyURL")
        fields = ("documentIndex","documentLength","documentRevision")
        history = {k:snapshot[k] for k in fields if k in snapshot}
        if history:
            index,length,revision = (history.get(k) for k in fields)
            if (replacement is None or any(type(v) is not int for v in (index,length,revision))
                    or not 0<=index<length or not 2<=length<=32 or not length-1<=revision<=0x7fffffff):
                raise ValueError("Invalid document history.")
        if replacement is not None:
            # Treat the renderer as untrusted. Never accept its idea of the
            # origin, credentials or navigation type, including on hive: pages.
            if (self.local or not isinstance(replacement,str) or not replacement.startswith("https://")
                    or origin(replacement) != origin(self.address)):
                raise ValueError("Invalid history replacement.")
            self.document_url = replacement
        self.document_history = history
        self.apply_base(tree)
        self._observe_frame_policies(tree)
        self.tree = tree
        # A child frame, local page or restricted realm cannot supply a player.
        if (self.local or self.http_status!=200 or self.has_csp or tree.csp or
                self._frame_policy_blocked or self._frame_meta_activations):
            self.media_source = None
        else:
            self.media_source = media.completed_source(self.address,snapshot.get("mediaSource"),self.media_source)
        target = snapshot.get("scrollToNode")
        if type(target) is int and target > 0:
            self.scroll_ref, self.scroll_y = target, None
        elif _scroll_position(snapshot.get("scrollY")):
            self.scroll_ref, self.scroll_y = None, snapshot["scrollY"]
        n = snapshot.get("listenerErrors", 0)
        self.listener_errors = n if type(n) is int and n >= 0 else 0
        count = snapshot.get("emptySourceErrors",0)
        self.empty_source_errors = count if type(count) is int and 0 <= count <= 0x7fffffff else 0
        detail = snapshot.get("firstCallbackError")
        if (self.listener_errors and self.first_callback_error is None and isinstance(detail,dict)
                and detail.get("phase") in ("dom-ready","ready-state","load","resource-error","click","event",
                    "custom","upgrade","resize","mutation-limit","mutation","queue-limit","xhr","frame","task","timer")
                and detail.get("cause") in ("TypeError","ReferenceError","SyntaxError","RangeError","EvalError",
                    "URIError","not-callable","not-constructor","null-receiver","undefined-receiver","read-only","other")):
            self.first_callback_error = dict(phase=detail["phase"],cause=detail["cause"],
                                             **receiver_operation(detail))
            if (detail["cause"]=="null-receiver" and
                    detail.get("lastLookup") in ("id-hit","id-miss","selector-hit","selector-miss")):
                self.first_callback_error["last_lookup"] = detail["lastLookup"]
                if (detail["lastLookup"]=="id-miss" and
                        detail.get("idHistory") in ("parser","script","unseen")):
                    self.first_callback_error["id_history"] = detail["idHistory"]

    def close(self):
        self.pending_media = None
        self.active_media = None
        self.media_source = None
        child, self.child_frame = self.child_frame, None
        try:
            if child is not None:
                child.close()
        finally:
            if self.realm:
                self.realm.close()
                self.realm = None
                self._layout_sent = []
                self._layout_key = None

    def resolve(self, href):
        if self.address == "hive:home" and href in {"hive:open", "hive:new", "hive:tabs", "hive:profiles", "hive:style"}:
            return href
        if self.local and href in LOCAL:
            return href
        try:
            url = urljoin(self.tree.base, href)
            validate(url)
            return url
        except ValueError:
            return ""

    def resources(self, refs, cache, media, count, size, preview=None, *, startup=None, **asset_options):
        if self.local or self.http_status >= 400 or (self.has_csp and self.nonce_policy is None):
            return {}
        if self.nonce_policy:
            directive = "img-src" if media == IMAGES else "style-src-elem"
            def admitted(url):
                try:
                    return self.nonce_policy.permits_url(directive,self.address,url)
                except ValueError:
                    return False
        by_key = {}
        for key,ref in refs:
            try:
                url = urljoin(self.tree.base,ref)
                if not self.nonce_policy or admitted(url):
                    by_key[key] = _image_request(url) if media == IMAGES else url
            except (ValueError,UnicodeError):
                continue
        def keyed(available):
            return {key:available[url] for key,url in by_key.items() if url in available}
        needed = [(url,url) for url in dict.fromkeys(by_key.values()) if url not in cache]
        if needed and len(cache) < count:
            if self.nonce_policy:
                # The initial source check also applies to every redirect.
                asset_options.update(source_keys=by_key.values(),url_policy=admitted)
            found = assets(needed, self.tree.base, self.address, self.mode, self.cafile,
                           media=media, count=count-len(cache), size=size, jar=self.jar, startup=startup,
                           preview=(lambda ready: preview(keyed(cache | ready))) if preview else None,
                           **asset_options)
            cache.update(found)
        return keyed(cache)

    def _style_count(self, refs):
        resolved = set()
        for ref in refs:
            try:
                resolved.add(urljoin(self.tree.base,ref))
            except (ValueError,UnicodeError):
                continue
        return len(resolved)

    @staticmethod
    def _cors_style_urls(tree, live=None):
        allowed, denied = set(), set()
        live = None if live is None else set(live)
        for ref,safe in tree.cors_style_links:
            try:
                target = urljoin(tree.base,ref)
                (allowed if safe and (live is None or ref in live) else denied).add(target)
            except (ValueError,UnicodeError):
                continue
        return allowed-denied

    @property
    def style_resources(self):
        # The public diagnostic is counts only; request identities stay inside
        # the document process.
        admitted, loaded = len(self.style_loads), len(self.sheets)
        return dict(initial=self._initial_styles,ready=self._ready_styles,
                    admitted=admitted,loaded=loaded,failed=max(0,admitted-loaded))

    def _prepare_ready_styles(self, startup):
        # A listener may read geometry before first paint. The document process
        # can only narrow the original set of links, never supply new requests.
        if self.local or self.tree.has_base or not any(k=="url" for k,_ in self.tree.styles):
            return
        hints = self.realm.command({"op":"readyStyleLinks"})
        if not isinstance(hints,dict):
            return
        live = hints.get("refs")
        if (not isinstance(live,list) or not 1<=len(live)<=_STYLE_URLS or
                not all(isinstance(v,str) and 0<len(v)<=8192 for v in live)):
            return
        retained = set(live)
        cors_live = hints.get("corsRefs")
        if (not isinstance(cors_live,list) or len(cors_live)>_STYLE_URLS or
                not all(isinstance(v,str) and 0<len(v)<=8192 for v in cors_live)):
            cors_live = ()
        self._ready_styles = self._style_count(
            ref for kind,ref in self.tree.styles if kind=="url" and ref in retained)
        urls = {}
        for kind,ref in self.tree.styles:
            if kind!="url" or ref not in retained or ref in urls:
                continue
            try:
                url = urljoin(self.tree.base,ref)
                urls[ref] = url
            except ValueError:
                continue
        if not urls:
            return
        sheets = self._load_styles(urls,startup=startup,cors_refs=frozenset(cors_live))
        self._early_failures = set(urls.values()).difference(self.sheets)
        if sheets:
            # Hints can only select declarations within an approved sheet.
            # Never interpret a renderer-provided name as a URL or CSS text.
            extra = hints.get("names")
            if (not isinstance(extra,list) or len(extra)>512 or
                    not all(isinstance(s,str) and 2<=len(s)<=256 and s[0] in ".#" for s in extra)
                    or sum(map(len,extra))>16384+512):
                extra = ()
            self._sync_layout_styles(extra)

    def _load_styles(self, refs, *, startup=None, cors_refs=None):
        # A failed early URL still occupies a slot for this first render. A
        # different spelling of the same absolute URL cannot cause a retry.
        failed, self._early_failures = self._early_failures, set()
        links, expanded = [], set()
        for ref in refs:
            try:
                target = urljoin(self.tree.base,ref)
            except (ValueError,UnicodeError):
                continue
            if not failed or target not in failed:
                links.append((ref,ref))
                expanded.add(target)
        expanded = frozenset(expanded)
        live = {key for key,_ in links} if cors_refs is None else set(cors_refs)
        # All active elements sharing an absolute URL must fit the narrow
        # anonymous profile.  This prevents a safe duplicate from lending its
        # downloaded bytes to an integrity- or credential-bearing element.
        permitted = self._cors_style_capability.intersection(
            self._cors_style_urls(self.tree,live))
        cors = set()
        for url in expanded.intersection(permitted):
            try:
                if origin(url)!=origin(self.address):
                    cors.add(url)
            except (ValueError,UnicodeError):
                continue
        cors = frozenset(cors)
        remaining = max(0,_STYLE_TOTAL-sum(self.sheet_costs.values()))
        count = min(_STYLE_URLS-len(failed),len(self.sheets)+remaining//_STYLE_SHARE)
        sheets = self.resources(links,self.sheets,("text/css",),count,_STYLE_SHARE,
                                expanded_keys=expanded,expanded_ceiling=_STYLE_FILE,
                                cors_keys=cors,
                                aggregate_size=remaining,accepted_costs=self.sheet_costs,
                                observations=self.style_loads,
                                **({"startup":startup} if startup else {}))
        if sheets!=self._layout_sources or self.tree.base!=self._layout_base:
            self._layout_sources = sheets
            self._layout_base = self.tree.base
            self._layout_key = None
        return sheets

    def _sync_layout_styles(self, extra_names=()):
        # Only reuse sheets the host has already loaded and admitted.
        # A click can mutate the base or remove a link before a submit event.
        if not self.realm or not (self._layout_sources or self._layout_sent):
            return
        approved = {}
        if self._layout_base==self.tree.base:
            for kind,ref in self.tree.styles:
                if kind=="url" and ref in self._layout_sources and ref not in approved:
                    try:
                        urljoin(self.tree.base,ref)
                        approved[ref] = self._layout_sources[ref]
                    except (ValueError,UnicodeError):
                        continue
                if len(approved)==_STYLE_URLS:
                    break
        # Editing text and values does not affect the set of selectors that
        # can apply. The realm resolves the full selectors against its live DOM.
        names = selector_names(self.tree.nodes) if approved else set()
        added = set(extra_names).difference(names)
        key = self.width,tuple(approved),names,added
        if key==self._layout_key:
            return
        payload = measurement_sheets(approved,names,self.width,added) if approved else []
        if payload!=self._layout_sent:
            self.realm.command({"op":"layoutStyles","sheets":payload})
            self._layout_sent = payload
        self._layout_key = key

    def resize(self, width, height=None):
        self.width = max(240,min(8192,int(width)))
        if height is not None:
            self.height = _viewport_height(height)
        self.layout_cache = None
        if self.realm:
            self._sync_layout_styles()
            self.realm.command({"op":"resize","width":self.width,"height":self.height})
            self.update()
        return self.render()

    def render(self, preview=None, *, image_observations=None, image_focus=None):
        tree = self.tree
        sheets = self._load_styles(v for kind,v in tree.styles if kind=="url")
        labels = {}
        sources = {}
        has_picture = False
        cached = None
        if len(self.pictures) >= IMAGE_LIMIT:
            def cached(ref):
                if self.nonce_policy:
                    ref = self.nonce_policy.image_reference(ref)
                try:
                    return bool(ref) and _image_request(urljoin(tree.base,ref)) in self.pictures
                except ValueError:
                    return False
        for i,(_,tag,attrs,kids) in enumerate(tree.dom):
            if tag=="picture":
                has_picture = True
                sources.update(picture_sources(tree,i,self.width,IMAGES,cached=cached))
            if submitter(tag,attrs) and form_index(tree,i) is not None:
                tree.nodes[i]["listener"] = True
                if tag == "button" and (label := submit_label(attrs,kids)):
                    labels[i] = label
        custom_css = self.custom.get("css","")[:32768]
        model = tree.finish(sheets,self.width,custom_css=custom_css,style_probe=self.style_probe)
        tree.responsive |= has_picture
        for i,(_,hint) in sources.items():
            if re.fullmatch(r"[0-9]{1,5}",hint) and 0 < int(hint) <= 16384:
                node = model["nodes"][i]
                model["nodes"][i] = dict(node,style=f"-qh-source-width:{int(hint)}px;"+node["style"])
        # Keep clipped children in the live DOM. Only the paint input changes,
        # so a later translation can reveal the same controls and links.
        refs = []
        if self.realm and any("translatex(" in n["style"].lower() for n in model["nodes"]):
            try:
                self._sync_layout_styles()
                refs = self.realm.command({"op":"clippedItems"})
            except (ValueError,OSError):
                # Optional measurement may exceed the script budget. Keep
                # the last admitted snapshot usable without retrying the realm.
                self.close()
                self.status = "stopped"
            if (not isinstance(refs,list) or len(refs)>len(tree.nodes) or
                    any(type(ref) is not int or ref<=0 or ref>2**31 for ref in refs)):
                raise ValueError("Invalid layout references.")
            if refs:
                clipped = set(refs)
                model["nodes"] = [dict(n,hidden=True) if n["ref"] in clipped else n for n in model["nodes"]]
        if labels:
            # Give Bee a normal text run inside the control. Keep the DOM, form
            # values and original atom list unchanged across repeated layouts.
            atoms = []
            for atom in model["atoms"]:
                atoms.append(atom)
                i = atom["node"]
                if atom["kind"] == "open" and i in labels:
                    atoms.append(dict(kind="text",node=i,data=labels[i]))
            model["atoms"] = atoms
        meta = [attrs.get("content","") for _,tag,attrs,_ in tree.dom
                if tag=="meta" and attrs.get("http-equiv","").strip().lower()=="content-security-policy"]
        videos = {} if self.local or self.http_status >= 400 else media.candidates(
            tree,self.address,self.media_policies+meta,self.width,self.engine,self.media_source)
        audios = {} if self.local or self.http_status >= 400 else media.audio_candidates(
            tree,self.address,self.media_policies+meta,self.width,self.engine,16-len(videos))
        for i in tree.inactive:
            videos.pop(i,None)
            audios.pop(i,None)
        media.insert_controls(tree,model,videos,audios)
        posters = media.pending_posters(tree,model,videos,self.nonce_policy) if not self.local and self.http_status<400 else {}
        if self.realm is None:
            inactive_search(tree,model)
        model["css"] += custom_css
        style_key = (model["css"],model["palette"],tuple(refs))
        cache_hit = (self.realm is not None and self.layout_cache is not None and
                     self.layout_cache[0] == style_key)
        child = self.child_frame
        child_index = None if child is None else next(
            (i for i,node in enumerate(tree.nodes) if node["ref"]==child.node),None)
        prepared_surface = None
        prepared_error = None
        # Parent and child layout use immutable, separate models and separate
        # hive-page processes. Overlap only a pair of cold cache misses; Realm,
        # CSP, node namespaces and failure handling remain isolated.
        parallel_candidate = (not cache_hit and child is not None and
                              child.paint_surface is None and child_index is not None and
                              not model["nodes"][child_index].get("hidden",False))
        payload = json.dumps(model,ensure_ascii=False) if parallel_candidate else None
        paint_key = sha256(payload.encode("utf-8")).digest() if payload is not None else None
        parallel_child = parallel_candidate and child.hidden_paint_key != paint_key
        if cache_hit:
            wire = self.layout_cache[1]
        elif parallel_child:
            # Start the parent renderer directly and finish its bounded input
            # before rendering the isolated child on the main thread. This
            # keeps page data in a pipe and avoids a temporary executor thread.
            # Keep the one-shot processes separate: their models, node
            # namespaces and failure domains must never merge.
            deadline = monotonic()+_LAYOUT_SECONDS
            pending = subprocess.Popen([self.engine],stdin=subprocess.PIPE,stdout=subprocess.PIPE,
                                       stderr=subprocess.PIPE)
            try:
                remaining_input = _prime_renderer_input(pending,payload,deadline)
            except BaseException:
                pending.kill()
                pending.communicate()
                raise
            try:
                prepared_surface = self._frame_paint(store=False)
            except (OSError,ValueError,RecursionError,subprocess.TimeoutExpired) as exc:
                prepared_error = exc
            remaining = max(.001,deadline-monotonic())
            try:
                stdout,stderr = pending.communicate(input=remaining_input,timeout=remaining)
            except subprocess.TimeoutExpired:
                pending.kill()
                pending.communicate()
                raise
            stdout = stdout.decode("utf-8","replace")
            stderr = stderr.decode("utf-8","replace")
            process = subprocess.CompletedProcess(
                pending.args,pending.returncode,stdout,stderr)
            if process.returncode:
                raise ValueError("Bee kunde inte rendera dokumentet. " + process.stderr[:200])
            wire = process.stdout
            self.layout_cache = (style_key,wire) if self.realm is not None and len(wire)<=1024*1024 else None
        else:
            process = subprocess.run([self.engine],input=payload or json.dumps(model,ensure_ascii=False),capture_output=True,
                                     text=True,encoding="utf-8",timeout=_LAYOUT_SECONDS)
            if process.returncode:
                raise ValueError("Bee kunde inte rendera dokumentet. " + process.stderr[:200])
            wire = process.stdout
            self.layout_cache = (style_key,wire) if self.realm is not None and len(wire)<=1024*1024 else None
        # Native href, image and form annotations are rebuilt for each response.
        runs = _normalize_engine_runs(json.loads(wire))
        frame_surfaces = {}
        frame_key = None
        child = self.child_frame
        if child is not None:
            if child_index is None:
                child_index = next((i for i,node in enumerate(tree.nodes) if node["ref"]==child.node),None)
            frame_visible = child_index is not None and any(
                r.get("kind")=="frame" and r.get("node")==child_index for r in runs)
            if frame_visible:
                child.hidden_paint_key = None
                if prepared_error is not None:
                    self._drop_failed_child_paint(child,prepared_error)
                else:
                    try:
                        surface = prepared_surface if prepared_surface is not None else self._frame_paint()
                    except (OSError,ValueError,RecursionError,subprocess.TimeoutExpired) as exc:
                        self._drop_failed_child_paint(child,exc)
                    else:
                        if surface is not None:
                            if prepared_surface is not None:
                                child.paint_surface = prepared_surface
                            frame_key = f"{child.node}:{child.generation}"
                            frame_surfaces[frame_key] = surface
            elif parallel_child and self.child_frame is child:
                # The renderer, not the pre-layout model, has the final CSS
                # visibility verdict. Avoid repeating a hidden speculative
                # paint (or its timeout) until the exact parent input changes.
                child.hidden_paint_key = paint_key
        framed_runs = []
        for r in runs:
            if r.get("kind")!="frame":
                framed_runs.append(r)
            elif frame_key is not None and r.get("node")==child_index:
                r.update(frame=frame_key,target=-1,href="")
                r.pop("linkBox",None)
                framed_runs.append(r)
        runs = framed_runs
        if self.http_status >= 400:
            runs = [r for r in runs if r["kind"] not in ("input","image")]
        self.links = {}
        self.fields = set()
        self.password_fields = set()
        self.form_buttons = {}
        self.standalone_searches.clear()
        submit_nodes = {}
        self.toggle_targets = {}
        self.popover_buttons.clear()
        filters = []
        controls = {}
        indices = {n["ref"]:i for i,n in enumerate(tree.nodes)}
        # Keep the original text/image targets when extending a link would
        # swallow an inactive descendant, nested link or separate control.
        partial_links = set()
        static_panels = {}
        for i,node in enumerate(tree.nodes):
            if i in tree.inactive or node["tag"] in ("a","input","button","select","textarea","video","audio"):
                partial_links.update(j for j in node["path"][:-1] if tree.nodes[j]["tag"]=="a")
            if (self.realm is None and not self.local and self.http_status<400 and node["tag"]=="button"
                    and i not in tree.inactive):
                attrs = tree.dom[i][2]
                panel = tree.ids.get(attrs.get("popovertarget"))
                if (panel is not None and "popover" in tree.dom[panel][2] and
                        "hidden" not in tree.dom[panel][2] and enabled(tree,i)
                        and (attrs.get("type","").lower()=="button" or form_index(tree,i) is None)):
                    static_panels[i] = panel,attrs.get("popovertargetaction","").lower()
        margins = tree.top_margins.copy()
        for r in runs:
            if margins and r["kind"] in ("item","block") and r["node"] in margins:
                r["marginTop"] = margins.pop(r["node"])
            # Only send active boundaries to the UI. The common text and
            # transparent runs keep their original, compact frame format.
            if r.get("mediaWidth","") in ("","auto"):
                r.pop("mediaWidth",None)
            if not r.get("inlineImage"):
                r.pop("inlineImage",None)
            if not r.get("background"):
                r.pop("background",None)
            if not r.get("backgroundEnd"):
                r.pop("backgroundEnd",None)
            inactive = r["node"] in tree.inactive
            if not r.get("linkBox") or inactive or r["node"] in partial_links or self.local:
                r.pop("linkBox",None)
            if r["node"] in tree.toggles:
                i = r["node"]
                r.update(href="",target=-1)
                if r["kind"]=="input":
                    filters.append(r)
                    if not inactive and enabled(tree,i):
                        ref = tree.dom[i][0]
                        r["target"] = ref
                        self.toggle_targets[ref] = i
                        self.links[ref] = ""
                continue
            if inactive:
                # Preserve visible content, but never send an editable field,
                # an inherited action or a password to the native canvas.
                r.update(href="",target=-1)
                if r["kind"]=="input":
                    attrs = tree.dom[r["node"]][2]
                    value = "" if attrs.get("type","").lower()=="password" else r["data"]
                    r.update(kind="text",data=value or attrs.get("placeholder",""))
                continue
            if r["node"] in videos and r["kind"]=="video":
                box = json.loads(r["data"])
                r.update(kind="text",data=media.LABEL+box["name"],videoURL=videos[r["node"]],target=-1,href="")
                if box["muted"]:
                    r["videoMuted"] = True
                if box["height"]:
                    r["mediaHeight"] = box["height"]
                if box["aspect"]:
                    r["mediaAspect"] = box["aspect"]
                continue
            if r["node"] in audios and r["kind"]=="audio":
                box = json.loads(r["data"])
                r.update(kind="text",data=media.AUDIO_LABEL+box["name"],audioURL=audios[r["node"]],
                         target=-1,href="")
                if box["muted"]:
                    r["audioMuted"] = True
                continue
            if r["href"]:
                r["href"] = self.resolve(r["href"])
                if not r["href"]:
                    r.pop("linkBox",None)
            i = indices.get(r["target"])
            if r["kind"] == "input" and i is not None:
                attrs = tree.dom[i][2]
                form = form_index(tree,i)
                secure = False
                if form is not None and not self.local and self.forms_allowed:
                    try:
                        secure = form_action(tree,form,self.document_url)[0]=="post"
                    except ValueError:
                        pass
                kind = attrs.get("type","text").lower()
                controls[str(r["target"])] = dict(kind=kind,form=form if form is not None else -1,login=secure,
                    autocomplete=attrs.get("autocomplete","").lower(),name=attrs.get("name",""),placeholder=attrs.get("placeholder",""))
                if kind=="password":
                    self.password_fields.add(str(r["target"]))
                    r["data"] = ""
                elif self.realm is None:
                    r["data"] = self.text_edits.get(str(r["target"]),r["data"])
                if (kind=="search" and form is None and "form" not in attrs and enabled(tree,i)
                        and self.realm and not self.local and self.status=="active"):
                    self.standalone_searches.add(r["target"])
                self.fields.add(str(r["target"]))
                continue
            button = next((j for j in reversed(tree.nodes[i]["path"]) if submitter(tree.dom[j][1],tree.dom[j][2])),None) if i is not None else None
            if button is not None and self.forms_allowed and not self.local and form_index(tree,button) is not None:
                self.form_buttons[r["target"]] = button
                # A nested span can receive clicks, while Enter activates
                # the first target of its button. Keep both identities.
                submit = submit_nodes.setdefault(button,r["target"])
                if r["kind"]=="text" and r["target"]!=submit:
                    r["submitTarget"] = submit
            elif self.realm is None:
                # Declarative buttons can still toggle an existing panel with
                # page scripting off. No handler or navigation is executed.
                r["target"] = -1
                if static_panels and not r["href"] and r["kind"] in ("text","image"):
                    for j in reversed(tree.nodes[r["node"]]["path"]):
                        if j in static_panels:
                            r["target"] = tree.nodes[j]["ref"]
                            self.popover_buttons[r["target"]] = static_panels[j]
                            break
                        if tree.nodes[j]["tag"] in ("a","button","input","select","textarea","video","audio"):
                            break
            if r["target"] >= 0:
                self.links[r["target"]] = r["href"]
        refs = decorate(self,runs) if not self.local and self.http_status < 400 else {}
        if filters:
            checked = checked_controls(tree)
            names, targets = filter_labels(tree)
            for r in runs:
                if r["kind"]!="text" or r["href"] or not r["data"].strip() or r["node"] in tree.inactive:
                    continue
                target = filter_target(tree,r["node"],targets)
                if target not in self.toggle_targets:
                    continue
                # Scripted labels must receive the original event, which may
                # cancel activation. Without a realm the label acts directly.
                ref = tree.dom[r["node"]][0] if self.realm else target
                r.update(target=ref,visual="filter-label")
                self.links[ref] = ""
            for r in filters:
                i = r["node"]
                kind = tree.toggles[i]
                mixed = kind=="checkbox" and tree.dom[i][0] in tree.mixed_inputs
                r.update(kind="toggle",visual=kind,data="mixed" if mixed else "1" if i in checked else "0")
                if names[i]:
                    r["controlLabel"] = names[i]
        visible = {r["image"] for r in runs if r["kind"]=="image"}
        refs.update({k:v for k,v in tree.images.items() if k in visible})
        refs.update({k:v for k,v in posters.items() if k in visible})
        # Only send visible selections through CSP and transport. A refusal
        # must not trigger another request for the fallback src.
        for r in runs:
            if r["kind"] != "image" or r.get("visual")=="cover":
                continue
            i = r["node"]
            _,tag,attrs,_ = tree.dom[i]
            if tag!="img":
                continue
            chosen = sources[i][0] if i in sources else None
            if not chosen and attrs.get("srcset"):
                chosen = responsive_source(attrs,self.width,cached=cached)
            if chosen:
                tree.responsive = True
                url, slot = chosen
                refs[r["image"]] = url
                if slot and not r.get("mediaWidth"):
                    r["mediaWidth"] = f"{slot:g}px"
        if self.nonce_policy and self.nonce_policy.upgrade_images:
            # Keep the DOM spelling intact. Cache, paint and fetch agree
            # on the upgraded URL even when both spellings occur together.
            refs = {k:self.nonce_policy.image_reference(v) for k,v in refs.items()}
        if videos:
            media.insert_posters(tree,runs,refs,videos,self.nonce_policy)
        # Revalidate the card after reflow. A run index alone may now refer
        # to a different link, and a cached image can still lose its frame slot.
        def card(r):
            key = r.get("image")
            if (r["kind"]=="image" and not r.get("visual") and key in refs
                    and r.get("href","").startswith("https://")):
                return (tree.dom[r["node"]][0],r["href"],refs[key])
        if image_focus is not None:
            self._image_view = ()
            if (isinstance(image_focus,list) and 1 <= len(image_focus) <= IMAGE_LIMIT
                    and all(type(i) is int and 0 <= i < len(runs) for i in image_focus)
                    and len(set(image_focus)) == len(image_focus)):
                self._image_view = tuple(c for i in image_focus if (c := card(runs[i])))
        focus = ()
        if self._image_view:
            cards = {c:r["image"] for r in runs if (c := card(r))}
            self._image_view = tuple(c for c in self._image_view if c in cards)
            focus = tuple(cards[c] for c in self._image_view)
        refs = media.image_order(tree,runs,refs,self.engine,focus) if refs else {}
        title = " ".join("".join(tree.titles).split())[:256]
        submit_targets = {}
        for node, button in self.form_buttons.items():
            submit_targets.setdefault(str(form_index(tree,button)),node)
        # A field can accept Return without a button. It is not a click
        # target, and only fields actually painted in this frame qualify.
        self.implicit_searches = {}
        if any(c["kind"]=="search" and c["form"]>=0 and str(c["form"]) not in submit_targets
               for c in controls.values()):
            for ref,target in self._implicit_targets().items():
                if str(ref) in controls:
                    controls[str(ref)]["implicitSearch"] = True
                    self.implicit_searches[ref] = target

        scroll_index = None
        if self.scroll_ref is not None:
            idx = indices.get(self.scroll_ref)
            if idx is not None:
                scroll_index = next((i for i,run in enumerate(runs)
                                     if idx in tree.nodes[run["node"]]["path"]),None)
            self.scroll_ref = None

        destination = None
        if not filters and not self.local and self.offer_allowed and not tree.csp:
            destination = continuation.offer(tree,self.document_url,runs,self.replacement,self.blocked)

        limits = {r.get("network_phase") for r in self.script_loads}
        if limit := self.script_source_limit:
            limits.add("file-limit" if limit["needed_bytes"] > limit["max_bytes"] else "shared-limit")
        file_limit, total_limit = "file-limit" in limits, "shared-limit" in limits
        size_limit = ("both" if file_limit and total_limit else "file" if file_limit
                      else "total" if total_limit else None)

        def frame(pictures, provisional=False):
            # Image keys are replaced during encoding. Preserve them for the final
            # render and drain the cookie jar only after all workers have finished.
            painted = [r.copy() for r in runs] if provisional else runs
            images = {}
            budget = 10*1024*1024
            for k,url in refs.items():
                if k in pictures and url not in images and len(pictures[k])<=budget:
                    images[url] = base64.b64encode(pictures[k]).decode("ascii")
                    budget -= len(pictures[k])
            for r in painted:
                # A player's position in the layout can change while its DOM element survives.
                if (videos or audios) and ("videoURL" in r or "audioURL" in r or r.get("visual")=="poster"):
                    r["node"] = tree.dom[r["node"]][0]
                if r["kind"]=="image" or r.get("visual")=="tile":
                    url = refs.get(r["image"],"")
                    r["image"] = url if url in images else ""
            page = dict(httpStatus=self.http_status,continuation=destination,scrollIndex=None if provisional else scroll_index,
                        responsive=tree.responsive or self.realm is not None,submitTargets=submit_targets,address=self.document_url,title=title or urlsplit(self.address).hostname or self.address,
                        security=self.security,runs=painted,images=images,frames=frame_surfaces,interactive=self.realm is not None or bool(self.form_buttons or self.toggle_targets or self.popover_buttons or self.implicit_searches), controls=controls,
                        cookies=self.jar.drain() if self.jar and not provisional else [],
                        styleResources=self.style_resources,
                        scriptSizeLimit=size_limit,
                        javascript=self.status,scriptErrors=(self.realm.errors if self.realm else 0) + self.listener_errors)
            if tree.style_projection is not None:
                page["styleProjection"] = tree.style_projection
            return page

        def publish(ready):
            page = frame(ready, provisional=True)
            page["provisional"] = True
            # A user can submit a simple search while waiting. Never defer
            # arbitrary script handlers, credentials or state-changing forms.
            page["pendingSearchTargets"] = []
            if not self.realm and not any(c["kind"]=="password" for c in controls.values()):
                searches = {c["form"] for c in controls.values() if c["kind"]=="search"}
                for node, button in self.form_buttons.items():
                    form = form_index(tree,button)
                    if form not in searches:
                        continue
                    try:
                        method, _ = form_action(tree,form,self.document_url,tree.dom[button][2],
                                                allow_search_alias=self.allow_search_alias)
                    except ValueError:
                        continue
                    if method == "get":
                        page["pendingSearchTargets"].append(node)
            preview(page)

        pictures = self.resources(refs.items(),self.pictures,IMAGES,IMAGE_LIMIT,2*1024*1024,
                                  preview=publish if preview else None,observations=image_observations)
        page = frame(pictures)
        site_search.discover(self,page)
        if self.realm and self.status=="active" and not self.local and self.http_status<400:
            page.update(self.document_history)
            source = self.media_source
            if source and any(r.get("node")==source["node"] and r.get("videoURL")==source["videoURL"]
                              for r in page["runs"]):
                page["mediaSource"] = source
        if self.scroll_y is not None:
            page["scrollY"] = self.scroll_y
            self.scroll_y = None
        return page

    def _implicit_targets(self):
        if self.local or not self.forms_allowed or self.status=="stopped":
            return {}
        # The original policy remains binding. A new meta restriction
        # installed by a listener must not grant an additional action.
        if self.tree.csp and any(not self.permits_forms(policy)
                for _,tag,attrs,_ in self.tree.dom
                if tag=="meta" and attrs.get("http-equiv","").strip().lower()=="content-security-policy"
                for policy in split_policies([attrs.get("content","")])):
            return {}
        return implicit_searches(self.tree,self.document_url)

    def commit_search(self, node, value):
        if self.pending_media is not None:
            return self.render()
        target = self.implicit_searches.get(node)
        if not isinstance(value,str) or len(value)>4096 or (target and not value.strip()):
            return self.render()
        allowed = target is not None and not self.realm
        if self.realm and (target or node in self.standalone_searches):
            try:
                self._sync_layout_styles()
                # Standalone search only receives its own edit. A form also
                # receives a cancelable submit, without a synthetic click.
                if self.realm.command({"op":"commitSearch","node":node,"value":value,
                                       "form":target.form if target else None}) is True:
                    wait_search = target is None
                    if target:
                        self._refresh_document()
                        if self._implicit_targets().get(node)==target:
                            self._sync_layout_styles()
                            submitted = self.realm.command({"op":"submit","node":target.form,"button":None})
                            allowed = submitted is True
                            wait_search = submitted is False
                    self.update(wait_search=wait_search)
                    if allowed:
                        value = self.tree.form_values.get(node,"")
            except (OSError, ValueError, RecursionError):
                allowed = False
                self.close()
                self.status = "stopped"
        if allowed and value.strip() and len(value)<=4096 and self._implicit_targets().get(node)==target:
            return self._navigate_form(target.request(value),None,restrict=True)
        return self.render()

    def _submit_target(self, ref):
        # A listener can detach, disable, retarget or repurpose the button.
        i = next((i for i,e in enumerate(self.tree.nodes) if e["ref"]==ref),None)
        if i is None or not self.forms_allowed or not submitter(*self.tree.dom[i][1:3]):
            return None,None
        return i,form_index(self.tree,i)

    def traverse(self, delta):
        if self.pending_media is not None:
            return self.render()
        # Only the active realm can restore its own entries. A failed
        # traversal must never turn into an automatic document reload.
        if (type(delta) is int and delta in (-1,1) and self.realm and self.status=="active"
                and self.document_history and not self.local and self.http_status<400):
            target = self.document_history["documentIndex"]+delta
            if 0<=target<self.document_history["documentLength"]:
                if self.realm.command({"op":"traverse","delta":delta}) is True:
                    self.update()
        return self.render()

    def click(self, node, edits=None, *, pointer=False):
        if self.pending_media is not None:
            return self.render()
        anchor = None
        if self.links.get(node):
            target = next((e for e in self.tree.nodes if e["ref"] == node), None)
            if target:
                anchor = next((self.tree.nodes[i]["ref"] for i in reversed(target["path"])
                               if self.tree.nodes[i]["tag"] == "a" and self.tree.nodes[i]["href"]), None)
        values = {k:v[:4096] for k,v in (edits or {}).items() if k in self.fields and isinstance(v,str)}
        if self.realm is None:
            if node in self.popover_buttons:
                panel,action = self.popover_buttons[node]
                tree = self.tree
                show = action=="show" or (action!="hide" and tree.nodes[panel]["hidden"])
                if show and tree.dom[panel][2]["popover"].lower() in ("","auto","hint"):
                    for j,(_,_,attrs,_) in enumerate(tree.dom):
                        if attrs.get("popover","manual").lower() in ("","auto","hint") and j not in tree.nodes[panel]["path"]:
                            tree.nodes[j]["hidden"] = True
                tree.nodes[panel]["hidden"] = not show
                self.text_edits.update((key,value) for key,value in values.items() if key not in self.password_fields)
                return self.render()
            if node in self.toggle_targets:
                # The native view sends pending edits with every activation.
                # Preserve text locally, never passwords or synthetic toggle values.
                self.text_edits.update((key,value) for key,value in values.items() if key not in self.password_fields)
                toggle(self.tree,self.toggle_targets[node])
                return self.render()
            values = self.text_edits | values
        button = self.form_buttons.get(node)
        button_ref = self.tree.dom[button][0] if button is not None else None
        allowed = button is not None
        navigation = None
        media_activation = False
        if self.realm and node in self.links:
            try:
                self._sync_layout_styles()
                allowed = self.realm.command({"op":"click","node":node,"edits":values,
                                              "pointer":pointer is True}) is True
                media_activation = True
                proposal = self.realm.command({"op":"takeClickNavigation"})
                if proposal is not None:
                    if not isinstance(proposal,str):
                        raise ValueError("Invalid script navigation proposal.")
                    navigation = self.resolve(proposal) or None
                if allowed and navigation is None and button_ref is not None:
                    # Check the live owner before default activation, without
                    # running timers, animation frames or fetch responses
                    # between click and submit. Even cancellation settles once.
                    self._refresh_document()
                    _,form = self._submit_target(button_ref)
                    allowed = form is not None
                    if allowed:
                        self._sync_layout_styles()
                        allowed = self.realm.command({"op":"submit","node":self.tree.dom[form][0],
                                                      "button":button_ref}) is True
                self.update()
            except (OSError, ValueError, RecursionError):
                allowed = False
                navigation = None
                self.close()
                self.status = "stopped"
        if navigation is not None:
            return self._navigate_form(navigation,None,restrict=False)
        if allowed and button_ref is not None:
            i,form = self._submit_target(button_ref)
            if form is not None:
                if self.realm:
                    values = {str(ref):v for ref,v in self.tree.form_values.items()}
                url, body = form_request(self.tree,form,i,self.document_url,values,allow_search_alias=self.allow_search_alias)
                return self._navigate_form(url,body,restrict=not self.allow_search_alias)
        page = self.render()
        if self.realm and media_activation and navigation is None:
            page = self._take_media_action(page)
        if allowed and anchor is not None:
            href = next((e["href"] for e in self.tree.nodes if e["ref"] == anchor), "")
            if href and (address := self.resolve(href)):
                page["follow"] = address
        return page

    def _reject_media_action(self, action):
        """Reject one consumed proposal without granting native media authority."""
        accepted = self.realm.command({"op":"mediaAck","id":action["id"],"ok":False,
                                       "active":False,"paused":True,"currentTime":0})
        if accepted is not True:
            self.close()
            self.status = "stopped"
            raise ValueError("Invalid media acknowledgement state.")
        self.update()
        return self.render()

    def _take_media_action(self, page):
        """Bind a private realm proposal to the exact live painted media control."""
        action = self.realm.command({"op":"takeMediaAction"})
        if action is None:
            return page
        if (type(action) is dict and set(action)=={"id"} and
                type(action["id"]) is int and 1<=action["id"]<=64):
            return self._reject_media_action(action)
        key = "videoURL" if type(action) is dict and "videoURL" in action else "audioURL"
        if type(action) is not dict or set(action) not in (
                {"id","node","operation",key},
                {"id","node","operation",key,"currentTime"}):
            self.close()
            self.status = "stopped"
            raise ValueError("Invalid media action.")
        ident,ref = action["id"],action["node"]
        operation,url = action["operation"],action[key]
        if (type(ident) is not int or not 1<=ident<=64 or type(ref) is not int or ref<=0 or
                type(operation) is not str or operation not in ("play","pause","seek") or
                type(url) is not str or not url or len(url)>8192 or
                (operation=="seek") != ("currentTime" in action)):
            self.close()
            self.status = "stopped"
            raise ValueError("Invalid media action.")
        seconds = action.get("currentTime")
        if operation=="seek" and (type(seconds) not in (int,float) or not isfinite(seconds)
                or not 0<=seconds<=86_400):
            self.close()
            self.status = "stopped"
            raise ValueError("Invalid media action.")
        index = next((i for i,(node,_,_,_) in enumerate(self.tree.dom) if node==ref),None)
        if url.startswith("blob:"):
            source = self.media_source
            same_origin = (source is not None and page.get("mediaSource") is source and
                           key=="videoURL" and source["node"]==ref and source["videoURL"]==url)
        else:
            try:
                same_origin = origin(url)==origin(self.document_url)
            except ValueError:
                same_origin = False
        # A visible video is already painted as Queen's Hive's own player,
        # even when the page uses a separate custom play button. Audio stays
        # opt-in through its explicit controls attribute.
        live = (index is not None and index>0 and same_origin and
                (key=="videoURL" or "controls" in self.tree.dom[index][2]) and
                any(run.get("node")==ref and run.get(key)==url
                    for run in page["runs"]))
        if not live:
            return self._reject_media_action(action)
        native = {"id":ident,"node":ref,"operation":operation,key:url}
        if operation=="seek":
            native["currentTime"] = seconds
        self.pending_media = {"id":ident,"operation":operation,"currentTime":seconds,
                              "binding":{"node":ref,"key":key,"url":url}}
        page["mediaAction"] = native
        return page

    def media_ack(self, event):
        """Apply native playback state only to its still-current private request."""
        if type(event) is not dict or set(event)!={"op","id","ok","active","paused","currentTime"}:
            raise ValueError("Invalid media acknowledgement.")
        ident = event["id"]
        if (type(ident) is not int or type(event["ok"]) is not bool or
                type(event["active"]) is not bool or type(event["paused"]) is not bool or
                (not event["active"] and not event["paused"])):
            raise ValueError("Invalid media acknowledgement.")
        seconds = event["currentTime"]
        if type(seconds) not in (int,float) or not isfinite(seconds) or not 0<=seconds<=86_400:
            raise ValueError("Invalid media acknowledgement.")
        pending = self.pending_media
        if pending is None or ident!=pending["id"]:
            return self.render()
        self.pending_media = None
        active = event["active"]
        ok = event["ok"] and active
        target = pending["currentTime"]
        if pending["operation"]=="play" and (event["paused"] or seconds<=0):
            ok = False
        if pending["operation"]=="seek" and ok and abs(seconds-target)>.1:
            ok = False
        accepted = self.realm.command({"op":"mediaAck","id":ident,"ok":ok,"active":active,
                                       "paused":event["paused"],"currentTime":seconds})
        if accepted is not True:
            self.close()
            self.status = "stopped"
            raise ValueError("Invalid media acknowledgement state.")
        if not active and self.active_media==pending["binding"]:
            self.active_media = None
        if pending["operation"]=="play" and ok:
            self.active_media = pending["binding"]
        self.update()
        return self._take_media_action(self.render())

    def media_state(self, event):
        """Synchronize native controls with their exact live media element."""
        key = "videoURL" if type(event) is dict and "videoURL" in event else "audioURL"
        if type(event) is not dict or set(event)!={"op","node",key,"reason","active","paused","currentTime"}:
            raise ValueError("Invalid media state.")
        node,url = event["node"],event[key]
        reason,active,paused = event["reason"],event["active"],event["paused"]
        seconds = event["currentTime"]
        if (type(node) is not int or node<=0 or type(url) is not str or not url or len(url)>8192 or
                reason not in ("play","pause","seek","end","close") or
                type(active) is not bool or active != (reason!="close") or
                type(paused) is not bool or (reason=="play" and paused) or
                (reason in ("pause","end","close") and not paused) or
                type(seconds) not in (int,float) or
                not isfinite(seconds) or not 0<=seconds<=86_400):
            raise ValueError("Invalid media state.")
        binding = self.active_media
        if (binding is None or node!=binding["node"] or key!=binding["key"] or url!=binding["url"] or
                self.realm is None):
            return self.render()
        accepted = self.realm.command({"op":"mediaState","node":node,key:url,
                                       "reason":reason,"active":active,
                                       "paused":paused,"currentTime":seconds})
        if accepted is not True:
            self.close()
            self.status = "stopped"
            raise ValueError("Invalid media state binding.")
        if not active:
            self.active_media = None
        self.update()
        return self._take_media_action(self.render())

    def _navigate_form(self, url, body, *, restrict):
        # A submit listener can write just before a static response,
        # a policy change or a redirect. Keep those changes bound to
        # the submitting document, separate from destination scripts.
        seed = self.storage.next_document(url) if self.storage else None
        other = Session(url,*self.options,cafile=self.cafile,jar=self.jar,body=body,custom=self.custom,
                        block_js=self.block_js,width=self.width,height=self.height,storage=seed,
                        form_origin=origin(self.address) if restrict else None,style_probe=self.style_probe)
        if self.storage and self.status == "active":
            other.submitted_storage = self.storage.take()
        self.close()
        self.__dict__.update(other.__dict__)
        page = self.render()
        page["navigated"] = True
        return page


def navigate(address, mode, engine, resources=RESOURCES, *, cafile=None):
    session = Session(address,mode,engine,resources,cafile=cafile)
    try:
        return session.render()
    finally:
        session.close()


def main():
    job = json.loads(sys.stdin.buffer.readline(1024*1024))
    jar = Cookies(job.get("cookies",[]), job.get("initiator",""))
    storage = None
    if job.get("live") is True and job.get("blockJS") is not True:
        storage = WebStorage(job["address"],job.get("webStorage"))
    session = Session(job["address"],job["mode"],Path(sys.argv[1]).resolve(),jar=jar,custom=job.get("custom"),
                      block_js=job.get("blockJS") is True,width=job.get("width",1280),height=job.get("height",800),storage=storage,
                      style_probe=job.get("styleProbe") is True)
    try:
        def emit(page):
            if session.submitted_storage and page.get("navigated") and not page.get("provisional"):
                page = dict(page,submittedStorage=session.submitted_storage)
                session.submitted_storage = None
            if session.storage and session.status == "active" and not page.get("provisional"):
                update = session.storage.take()
                if update:
                    page = dict(page,webStorage=update)
            print(json.dumps(page),flush=True)
        progressive = job.get("live") is True and job.get("progressive") is True
        focus = job.get("imageFocus") if progressive and session.document_url == job["address"] else None
        emit(session.render(preview=emit if progressive else None,image_focus=focus))
        if job.get("live"):
            for line in sys.stdin.buffer:
                event = json.loads(line)
                try:
                    if event.get("op")=="resize":
                        session.sync_scroll(event.get("scrollY"))
                        page = session.resize(event["width"],event.get("height"))
                    elif event.get("op")=="traverse":
                        session.sync_scroll(event.get("scrollY"))
                        page = session.traverse(event.get("delta"))
                    elif event.get("op")=="script" and isinstance(event.get("source"),str):
                        ok = session.evaluate(event["source"],event.get("scrollY"))
                        session.update()
                        page = session.render()
                        page["notice"] = "Skriptet kördes." if ok else "JavaScript returnerade ett fel."
                    elif event.get("op")=="mediaAck":
                        page = session.media_ack(event)
                    elif event.get("op")=="mediaState":
                        page = session.media_state(event)
                    elif event.get("op") in ("click","commitSearch") and type(event.get("node")) is int:
                        session.sync_scroll(event.get("scrollY"))
                        if "cookies" in event:
                            session.jar.replace_site(session.address,event["cookies"])
                        if event["op"]=="commitSearch":
                            page = session.commit_search(event["node"],event.get("value"))
                        else:
                            page = session.click(event["node"],event.get("edits"),pointer=event.get("pointer") is True)
                    else:
                        break
                except ValueError as exc:
                    page = session.render()
                    page["notice"] = str(exc)
                emit(page)
    finally:
        session.close()


def navigation_error(error):
    # A connection timeout and a stalled document can have identical OS
    # messages. Send just the stage to the window, without the request text.
    if isinstance(error, TimeoutError):
        return "Tidsgränsen nåddes (" + network_phase(error) + ")"
    return str(error) or type(error).__name__


if __name__=="__main__":
    try:
        main()
    except Exception as error:
        print(json.dumps({"error":navigation_error(error)}),flush=True)
        sys.exit(1)
