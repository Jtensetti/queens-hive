"""One top-level document request. TLS policy applies at every redirect hop."""
from dataclasses import dataclass
from http.client import HTTPSConnection, RemoteDisconnected
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from pathlib import Path
import sys
import ssl
import select
import time
import zlib
import re

MAX_BYTES = 4 * 1024 * 1024
GROUPS = {
    "strict": "SecP384r1MLKEM1024",
    "hybrid": "SecP384r1MLKEM1024:X25519MLKEM768",
    "compatible": "SecP384r1MLKEM1024:X25519MLKEM768:X25519:secp256r1",
}


class ResponseRejected(ValueError):
    """Fixed rejection phase for diagnostics, independent of server text."""
    def __init__(self, phase, message, *, status=None):
        super().__init__(message)
        self.phase = phase
        self.limit_detail = None
        self.status = status if phase=="status" and type(status) is int and 400<=status<=599 else None


class RedirectError(ValueError):
    """Keep only the reason and hop count, never a Location or cookie."""
    def __init__(self, reason, count):
        self.reason, self.count = reason, count
        super().__init__("Webbplatsen skickade ingen adress att gå vidare till." if reason=="missing"
                         else "Webbplatsen skickade dig vidare för många gånger.")


@dataclass
class Reply:
    body: str | bytes
    address: str
    media: str
    tls: str
    group: str
    cipher: str
    csp: bool = False
    policies: tuple = ()
    status: int = 200
    charset: str | None = None
    resource_bytes: int = 0
    cors_headers: tuple = ()
    frame_options: tuple = ()
    # Private monotonic timestamp taken immediately after the final response
    # headers arrive.  It never crosses into page code directly; the document
    # realm receives only a bounded millisecond age relative to navigation.
    response_start_ns: int | None = None


def decode_text(data, charset):
    try:
        return data.decode(charset or "utf-8", errors="replace")
    except (LookupError, UnicodeError):
        return data.decode("utf-8", errors="replace")


def context(mode, cafile=None):
    if mode not in GROUPS:
        raise ValueError("Unknown TLS mode.")
    ctx = ssl.create_default_context(cafile=cafile)
    if cafile is None and sys.platform == "darwin":
        # The static macOS PEM file can lag the system trust store. Include
        # Mozilla roots from the packaged Python distribution, never for a custom CA.
        roots = Path(sys.base_prefix) / "lib/python3.15/site-packages/pip/_vendor/certifi/cacert.pem"
        for path in (Path("/etc/ssl/cert.pem"), roots):
            if path.is_file():
                ctx.load_verify_locations(cafile=str(path))
    ctx.maximum_version = ssl.TLSVersion.TLSv1_3
    ctx.minimum_version = ssl.TLSVersion.TLSv1_2 if mode == "compatible" else ssl.TLSVersion.TLSv1_3
    if mode == "compatible":
        ctx.set_ciphers("ECDHE+AESGCM:ECDHE+CHACHA20")
    ctx.set_groups(GROUPS[mode])
    if mode == "strict":
        ctx.set_ciphersuites("TLS_AES_256_GCM_SHA384")
    ctx.set_alpn_protocols(["http/1.1"])
    return ctx


def validate(address):
    if len(address) > 8192 or any(ord(c) < 32 or ord(c) == 127 for c in address) or "\\" in address:
        raise ValueError("Invalid address.")
    p = urlsplit(address)
    if p.scheme != "https" or not p.hostname or p.port == 0 or p.username is not None or p.password is not None:
        raise ValueError("Enter an HTTPS address without embedded credentials.")
    return p


def origin(address):
    p = validate(address)
    return p.hostname.lower(), p.port or 443


def serialized_origin(address):
    """Return the canonical HTTPS origin chosen by the host document."""
    p = validate(address)
    host = p.hostname.encode("idna").decode("ascii").lower()
    if ":" in host:
        host = "["+host+"]"
    return "https://"+host+(f":{p.port}" if p.port and p.port!=443 else "")


_API_KEY_HEADER = re.compile(r"x-(?:[a-z0-9]{1,32}-)?api-key")


def validated_author_headers(values):
    """Validate the host-side copy; never forward a realm dictionary."""
    if values is None:
        return {}
    if not isinstance(values,dict) or len(values)>3:
        raise ValueError("Invalid request headers.")
    result, total = {}, 0
    for name,value in values.items():
        if (not isinstance(name,str) or not isinstance(value,str) or
                (name not in ("accept","authorization","content-type") and not _API_KEY_HEADER.fullmatch(name))
                or not value.isascii() or re.search(r"[\x00-\x1f\x7f]",value)
                or len(value)>2048):
            raise ValueError("Unsupported request header.")
        if name=="content-type" and (len(value)>128 or not re.fullmatch(
                r"(?:application/(?:json|x-www-form-urlencoded)|text/plain)(?:[ \t]*;[ \t]*charset=utf-8)?",
                value,re.I)):
            raise ValueError("Unsupported request content type.")
        total += len(name)+len(value)
        if total>4096:
            raise ValueError("Request headers are too large.")
        result[name] = value
    return result


def _cors_unsafe_headers(headers):
    unsafe = []
    for name,value in headers.items():
        if name=="authorization" or _API_KEY_HEADER.fullmatch(name):
            unsafe.append(name)
        elif name=="content-type" and (len(value)>128 or value.split(";",1)[0].strip().lower() not in (
                "application/x-www-form-urlencoded","multipart/form-data","text/plain")):
            unsafe.append(name)
        elif name=="accept" and (len(value)>128 or re.search(r'["():<>?@\[\\\]{}\x60\x7f]',value)):
            unsafe.append(name)
    return sorted(unsafe)


def _cors_values(rows, name):
    return [value.strip() for key,value in rows if key==name]


def _cors_origin_allowed(rows, expected):
    values = _cors_values(rows,"access-control-allow-origin")
    return len(values)==1 and values[0] in ("*",expected)


def _cors_tokens(rows, name):
    values = _cors_values(rows,name)
    if not values:
        return set()
    tokens = [token.strip().lower() for value in values for token in value.split(",")]
    if any(not re.fullmatch(r"[!#$%&'*+.^_`|~0-9a-z-]+",token) for token in tokens):
        return set()
    return set(tokens)


def _fetch_timeout(deadline):
    remaining = deadline - time.monotonic()
    if remaining <= 0:
        raise TimeoutError("Resource deadline reached.")
    return remaining


def _io_timeout(deadline, fetch_api):
    remaining = _fetch_timeout(deadline)
    return remaining if fetch_api else min(3,remaining)


def idle_usable(conn, since):
    """Reject stale sockets or unsolicited data before a later request phase."""
    try:
        sock = conn.sock
        return (time.monotonic()-since < 1 and sock is not None and
                not sock.pending() and not select.select([sock],[],[],0)[0])
    except (OSError,ValueError):
        return False


class InitialConnection:
    """One HTTP/1.1 socket for a document's initial same-origin GETs only."""
    def __init__(self):
        self.idle = None
        self.tls = None

    def context(self, mode, cafile):
        if self.tls is None:
            self.tls = (mode,cafile,context(mode,cafile))
        if self.tls[:2] != (mode,cafile):
            raise ValueError("TLS policy changed during document load.")
        return self.tls[2]

    def put(self, key, conn):
        self.close()
        self.idle = (key,conn,time.monotonic())

    def take(self, key):
        if self.idle is None:
            return None
        last,conn,since = self.idle
        self.idle = None
        # A server may have closed the idle connection or sent extra bytes.
        # Discard it before sending, never replay a page's Fetch request.
        if last[:4] == key[:4] and last[4] is key[4] and idle_usable(conn,since):
            return conn
        conn.close()
        return None

    def close(self):
        if self.idle is not None:
            self.idle[1].close()
            self.idle = None


def _exchange(key, pool, target, method, body, headers, deadline, fetch_api):
    ctx, mode, host, port, _ = key
    while True:
        remaining = 10 if deadline is None else min(3, deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError("Resource deadline reached.")
        conn = pool.take(key) if pool is not None else None
        reused = conn is not None
        if not reused:
            conn = HTTPSConnection(host, port=port, context=ctx, timeout=remaining)
        try:
            if reused:
                conn.sock.settimeout(remaining)
            else:
                conn.connect()
            sock = conn.sock
            group, tls, cipher = sock.group(), sock.version(), sock.cipher()[0]
            allowed = {g.lower() for g in GROUPS[mode].split(":")}
            if mode == "compatible":
                allowed.update(("prime256v1", "p-256"))
            if not group or group.lower() not in allowed:
                raise ValueError("TLS peer selected a group outside the active policy.")
            if deadline is not None:
                sock.settimeout(_io_timeout(deadline,fetch_api))
            conn.request(method, target, body=body, headers=headers)
            # Connect, request transmission and response headers all consume
            # the same absolute resource deadline.
            if deadline is not None:
                sock.settimeout(_io_timeout(deadline,fetch_api))
            return conn, conn.getresponse(), group, tls, cipher, sock
        except (RemoteDisconnected, ConnectionResetError, BrokenPipeError, ssl.SSLEOFError):
            conn.close()
            if not reused or fetch_api:
                raise
            # One fresh attempt for a stale idle GET, never after receiving a response.
            pool = None
        except BaseException:
            conn.close()
            raise


def fetch(address, mode, cafile=None, *, media_types=("text/html", "text/plain"),
          max_bytes=MAX_BYTES, within=None, deadline=None, jar=None, body=None, fetch_api=False, navigation=False, raw_body=False,
          _batch=None, _pool=None, _initial=None, _budget=None, _ceiling=0, form_origin=None, url_policy=None,
          resource_origin=None, request_method=None, request_headers=None, document_origin=None,
          allow_redirects=True, response_policy=None, _preflight=False, _body_sink=None):
    method = (request_method or ("POST" if body is not None else "GET")).upper()
    if _initial is not None and method=="GET" and body is None and (navigation or (fetch_api and within is not None)):
        ctx = _initial.context(mode,cafile)
    else:
        _initial = None
        ctx = context(mode, cafile) if _batch is None else _batch
    if method not in ("GET","POST","OPTIONS") or (method in ("GET","OPTIONS") and body is not None):
        raise ValueError("Unsupported HTTP method or body.")
    if _preflight:
        if (set(request_headers or {}) != {"Origin","Access-Control-Request-Method",
                "Access-Control-Request-Headers"} or jar is not None or method!="OPTIONS"):
            raise ValueError("Invalid CORS preflight.")
        author_headers = dict(request_headers)
    else:
        author_headers = validated_author_headers(request_headers)
        if any(_API_KEY_HEADER.fullmatch(name) for name in author_headers):
            # Never forward a key to another endpoint, even on the same origin.
            if not fetch_api or document_origin is None:
                raise ValueError("API keys require a document request.")
            allow_redirects = False
    document = serialized_origin(document_origin) if document_origin is not None else None
    document_site = origin(document_origin) if document_origin is not None else None
    cors_cross = document_site is not None and origin(address)!=document_site
    if cors_cross and jar is not None:
        raise ValueError("Cross-origin credentials are not supported.")
    unsafe = _cors_unsafe_headers(author_headers) if cors_cross else []
    preflight_bytes = 0
    if unsafe:
        target = origin(address)
        requested = ", ".join(unsafe)
        # A preflight body is never exposed. Accept zero representation bytes
        # so OPTIONS cannot create a second download budget beside the API
        # response; a framed non-empty body fails before it is read.
        preflight = fetch(address,mode,cafile,media_types=("*/*",),max_bytes=0,
                          within=target,deadline=deadline,jar=None,fetch_api=True,
                          request_method="OPTIONS",request_headers={
                              "Origin":document,
                              "Access-Control-Request-Method":method,
                              "Access-Control-Request-Headers":requested},
                          _batch=ctx,url_policy=url_policy,allow_redirects=False,_preflight=True)
        if not (200<=preflight.status<300 and _cors_origin_allowed(preflight.cors_headers,document)):
            raise ValueError("CORS preflight was refused.")
        methods = _cors_tokens(preflight.cors_headers,"access-control-allow-methods")
        if method not in ("GET","POST") and method.lower() not in methods:
            raise ValueError("CORS method was refused.")
        allowed = _cors_tokens(preflight.cors_headers,"access-control-allow-headers")
        if any(name=="authorization" and name not in allowed or
               name!="authorization" and name not in allowed and "*" not in allowed for name in unsafe):
            raise ValueError("CORS request headers were refused.")
        preflight_bytes = preflight.resource_bytes
    # A top-level GET may display a refusal. Never reinterpret an asset,
    # form POST (including its redirects) or API response as a document.
    show_denial = navigation and body is None and within is None and media_types == ("text/html", "text/plain")
    for hop in range(6):
        p = validate(address)
        if url_policy is not None and url_policy(address) is not True:
            raise ValueError("Subresource left its content security policy.")
        if within is not None and origin(address) != within:
            raise ValueError("Subresource changed origin.")
        # A restricted navigation can still display a refusal. Check each hop
        # before creating any request, including redirects that turn POST into GET.
        if form_origin is not None and origin(address) != form_origin:
            raise ValueError("Formuläret måste stanna på samma HTTPS-ursprung.")
        host = p.hostname.encode("idna").decode("ascii")
        port = p.port
        target = urlunsplit(("", "", quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~"),
                             quote(p.query, safe="=&?/:%@!$'()*+,;-._~"), ""))
        headers = {"Accept": ",".join(media_types), "Accept-Encoding": "gzip, deflate", "User-Agent":"QueensHive/0.4"}
        if _preflight:
            headers.update(author_headers)
        else:
            names = {"accept":"Accept","authorization":"Authorization","content-type":"Content-Type"}
            for name,value in author_headers.items():
                headers[names.get(name,name)] = value
            if body is not None and "Content-Type" not in headers:
                headers["Content-Type"] = "application/x-www-form-urlencoded" + (";charset=UTF-8" if fetch_api else "")
            if document is not None and (cors_cross or method=="POST"):
                headers["Origin"] = document
            elif body is not None:
                headers["Origin"] = serialized_origin(address)
        if jar is not None and (cookies := jar.header(address, method)):
            headers["Cookie"] = cookies
        key = (ctx, mode, host, port, jar)
        pool = _pool if method == "GET" and within is not None and not fetch_api else _initial
        exchange = _exchange(key, pool, target, method, body, headers, deadline, fetch_api)
        conn, response, group, tls, cipher = exchange[:5]
        response_start_ns = time.monotonic_ns()
        read_sock = exchange[5] if len(exchange)>5 else conn.sock
        reusable = False
        try:
            if deadline is not None:
                _fetch_timeout(deadline)
            if jar is not None:
                jar.accept(address, response.headers)
            if response.status in (301, 302, 303, 307, 308):
                if not allow_redirects:
                    raise ResponseRejected("redirect", "Redirect is not allowed for this request.")
                selected = tuple((name.lower(),value) for name,value in response.headers.raw_items()
                                 if name.lower().startswith("access-control-allow-"))
                if cors_cross and not _cors_origin_allowed(selected,document):
                    raise ValueError("CORS redirect was refused.")
                if cors_cross and unsafe:
                    raise ValueError("A preflighted request may not redirect.")
                location = response.getheader("Location")
                if not location or not location.strip():
                    raise RedirectError("missing",hop+1)
                if hop == 5:
                    raise RedirectError("limit",hop+1)
                redirected = urljoin(address, location)
                if response.status in (301,302,303):
                    body = None
                    method = "GET"
                    author_headers.pop("content-type",None)
                if body is not None and origin(redirected) != origin(address):
                    raise ValueError("A POST redirect must stay on the same origin.")
                address = redirected
                continue
            selected = tuple((name.lower(),value) for name,value in response.headers.raw_items()
                             if name.lower().startswith("access-control-allow-"))
            if cors_cross and not _cors_origin_allowed(selected,document):
                raise ValueError("CORS response was refused.")
            if response.status >= 400 and not fetch_api and not (show_denial and response.status in (403,429)):
                raise ResponseRejected("status", f"Server returned HTTP {response.status}.",status=response.status)
            if resource_origin is not None and origin(address)!=resource_origin:
                policies = response.headers.get_all("Cross-Origin-Resource-Policy", [])
                if policies and (len(policies)!=1 or policies[0].strip().lower()!="cross-origin"):
                    raise ValueError("Cross-origin resource policy blocks the response.")
            media = response.headers.get_content_type()
            if media not in media_types and "*/*" not in media_types:
                raise ResponseRejected("media-type", f"Unsupported content type: {media}.")
            policies = tuple(response.headers.get_all("Content-Security-Policy", []))
            frame_options = tuple(response.headers.get_all("X-Frame-Options", []))
            # A trusted host policy can reject the final response from headers
            # alone. Do this before reading or decompressing an unexposable
            # body (for example a document that forbids this frame ancestor).
            if response_policy is not None and response_policy(
                    address,policies,frame_options) is not True:
                raise PermissionError("Response policy blocks this resource.")
            encoding = response.getheader("Content-Encoding", "identity").lower().strip()
            if encoding not in ("identity","gzip","deflate"):
                raise ResponseRejected("encoding", "Unsupported content encoding.")
            def extend(required, stage):
                try:
                    if _budget is None or (stage=="header" and required>_ceiling):
                        raise ResponseRejected("file-limit", "Response exceeds the size limit.")
                    return _budget.grow(max_bytes,_ceiling,required)
                except ResponseRejected as exc:
                    if _budget is not None:
                        # Body probes give a lower bound, never a full length.
                        exc.limit_detail = dict(stage=stage,encoding=encoding,
                                                minimum_bytes=required,ceiling=_ceiling)
                    raise

            if response.length is not None and response.length > max_bytes:
                max_bytes = extend(response.length,"header")
            # Only publish a prefix when the final representation has a single,
            # bounded length. Encoded and unframed bodies need full validation.
            length = response.length
            stream = (_body_sink is not None and _budget is None and _pool is None and
                      within is not None and media_types in (("video/mp4",),("audio/mp4",)) and
                      response.status == 200 and length is not None and length > 0 and
                      response.headers.get_all("Content-Length") == [str(length)] and
                      len(response.headers.get_all("Content-Type", [])) == 1 and
                      not response.headers.get_all("Transfer-Encoding") and
                      not response.headers.get_all("Content-Range") and encoding == "identity")
            streamed = 0
            chunks = bytearray()
            while len(chunks) <= max_bytes:
                if deadline is not None:
                    left = _fetch_timeout(deadline)
                    if read_sock is not None:
                        try:
                            read_sock.settimeout(left if fetch_api else min(3,left))
                        except OSError:
                            if response.isclosed() is True:
                                break
                            raise
                if _budget is not None and len(chunks)==max_bytes:
                    if response.length==0 or response.isclosed() is True:
                        break
                    # Probe an unframed boundary before borrowing. An exact
                    # fit must not need a fictitious accepted payload byte
                    # merely to observe EOF. If growth is denied, at most this
                    # one validation byte was read; it is never retained,
                    # returned or executed.
                    probe = response.read1(1)
                    if not probe:
                        break
                    max_bytes = extend(max_bytes+1,"wire")
                    chunks.extend(probe)
                    continue
                remaining = max_bytes-len(chunks) + int(_budget is None)
                part = response.read1(min(65536,remaining))
                if not part:
                    break
                if stream:
                    streamed += len(part)
                    if streamed > length:
                        raise ResponseRejected("file-limit", "Unexpected media length.")
                    _body_sink(length, part)
                else:
                    chunks.extend(part)
            if response.length or (stream and streamed != length):
                raise ResponseRejected("incomplete", "Incomplete HTTP response.")
            if len(chunks) > max_bytes:
                raise ResponseRejected("file-limit", "Response exceeds the size limit.")
            data = bytes(chunks)
            if deadline is not None:
                _fetch_timeout(deadline)
            if encoding != "identity":
                encoded_bytes = len(data)
                unpack = zlib.decompressobj(zlib.MAX_WBITS + (16 if encoding == "gzip" else 0))
                try:
                    data = unpack.decompress(data,max_bytes+int(_budget is None))
                    while _budget is not None and not unpack.eof and len(data)==max_bytes:
                        # Let zlib consume an exact-fit stream trailer before
                        # asking the shared payload budget for another byte.
                        # A denied one-byte probe is never retained or returned.
                        probe = unpack.decompress(unpack.unconsumed_tail,1)
                        if not probe:
                            break
                        try:
                            max_bytes = extend(max_bytes+1,"decoded")
                        except ResponseRejected as exc:
                            # Count only bytes zlib already inspected; never decode past the cap.
                            exc.limit_detail.update(encoded_bytes=encoded_bytes,
                                encoded_consumed_bytes=max(0,encoded_bytes-len(unpack.unconsumed_tail)
                                    -len(unpack.unused_data)))
                            raise
                        data += probe
                        data += unpack.decompress(unpack.unconsumed_tail,max_bytes-len(data))
                except zlib.error as exc:
                    raise ResponseRejected("compressed", "Invalid compressed response.") from exc
                if len(data)>max_bytes or not unpack.eof or unpack.unused_data:
                    raise ResponseRejected("compressed", "Compressed response exceeds the limit or is incomplete.")
            if deadline is not None:
                _fetch_timeout(deadline)
            if (media.startswith("image/") or media in ("video/mp4","audio/mp4")) and "*/*" not in media_types:
                reply = Reply(data, address, media, tls, group, cipher, status=response.status,
                              cors_headers=selected,frame_options=frame_options,
                              response_start_ns=response_start_ns)
            else:
                charset = "utf-8-sig" if fetch_api else (response.headers.get_content_charset() or "utf-8")
                # SRI covers the representation after decompressing, before any text conversion.
                decoded = data if raw_body else decode_text(data, charset)
                reply = Reply(decoded, address, media, tls, group, cipher, bool(policies), policies, response.status,
                              charset if raw_body else None,cors_headers=selected,frame_options=frame_options,
                              response_start_ns=response_start_ns)
            reply.resource_bytes = preflight_bytes+max(streamed,len(chunks),len(data))
            if deadline is not None:
                _fetch_timeout(deadline)
            if _budget is not None:
                # The larger representation pays for the bytes in transit
                # as well as the decompressed bytes retained for SRI.
                _budget.release(max_bytes-max(len(chunks),len(data)))
            # Only fully consumed, unambiguously framed success responses are reusable.
            reusable = (pool is not None and response.status == 200 and response.version == 11
                    and not response.will_close and response.isclosed() and conn.sock is not None
                    and not response.headers.get_all("Transfer-Encoding")
                    and not response.headers.get_all("Upgrade")
                    and response.headers.get_all("Content-Length") == [str(len(chunks))]
                    and not any("close" in v.lower() for v in response.headers.get_all("Connection", [])))
            return reply
        finally:
            try:
                response.close()
                if reusable:
                    pool.put(key, conn)
                    conn = None
            finally:
                if conn is not None:
                    conn.close()
