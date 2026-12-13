"""One top-level document request. TLS policy applies at every redirect hop."""
from dataclasses import dataclass
from http.client import HTTPSConnection
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from pathlib import Path
import sys
import ssl
import time
import zlib

MAX_BYTES = 4 * 1024 * 1024
GROUPS = {
    "strict": "SecP384r1MLKEM1024",
    "hybrid": "SecP384r1MLKEM1024:X25519MLKEM768",
    "compatible": "SecP384r1MLKEM1024:X25519MLKEM768:X25519:secp256r1",
}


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
    if p.scheme != "https" or not p.hostname or p.username is not None or p.password is not None:
        raise ValueError("Enter an HTTPS address without embedded credentials.")
    return p


def origin(address):
    p = validate(address)
    return p.hostname.lower(), p.port or 443


def fetch(address, mode, cafile=None, *, media_types=("text/html", "text/plain"),
          max_bytes=MAX_BYTES, within=None, deadline=None, jar=None, body=None, fetch_api=False, _batch=None):
    ctx = context(mode, cafile) if _batch is None else _batch
    for hop in range(6):
        p = validate(address)
        if within is not None and origin(address) != within:
            raise ValueError("Subresource changed origin.")
        remaining = 10 if deadline is None else min(3, deadline - time.monotonic())
        if remaining <= 0:
            raise TimeoutError("Resource deadline reached.")
        host = p.hostname.encode("idna").decode("ascii")
        port = p.port
        target = urlunsplit(("", "", quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~"),
                             quote(p.query, safe="=&?/:%@!$'()*+,;-._~"), ""))
        conn = HTTPSConnection(host, port=port, context=ctx, timeout=remaining)
        try:
            conn.connect()
            sock = conn.sock
            group, tls, cipher = sock.group(), sock.version(), sock.cipher()[0]
            allowed = {g.lower() for g in GROUPS[mode].split(":")}
            if mode == "compatible":
                allowed.update(("prime256v1", "p-256"))
            if not group or group.lower() not in allowed:
                raise ValueError("TLS peer selected a group outside the active policy.")
            method = "POST" if body is not None else "GET"
            headers = {"Accept": ",".join(media_types), "Accept-Encoding": "gzip, deflate", "User-Agent":"QueensHive/0.4"}
            if body is not None:
                headers["Content-Type"] = "application/x-www-form-urlencoded"
                headers["Origin"] = "https://" + p.netloc
            if jar is not None and (cookies := jar.header(address, method)):
                headers["Cookie"] = cookies
            conn.request(method, target, body=body, headers=headers)
            response = conn.getresponse()
            if jar is not None:
                jar.accept(address, response.headers)
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location or hop == 5:
                    raise ValueError("Invalid redirect or redirect limit reached.")
                redirected = urljoin(address, location)
                if response.status in (301,302,303):
                    body = None
                if body is not None and origin(redirected) != origin(address):
                    raise ValueError("A POST redirect must stay on the same origin.")
                address = redirected
                continue
            if response.status >= 400 and not fetch_api:
                raise ValueError(f"Server returned HTTP {response.status}.")
            media = response.headers.get_content_type()
            if media not in media_types and "*/*" not in media_types:
                raise ValueError(f"Unsupported content type: {media}.")
            encoding = response.getheader("Content-Encoding", "identity").lower().strip()
            if encoding not in ("identity","gzip","deflate"):
                raise ValueError("Unsupported content encoding.")
            if response.length is not None and response.length > max_bytes:
                raise ValueError("Response exceeds the size limit.")
            chunks = bytearray()
            while len(chunks) <= max_bytes:
                if deadline is not None and time.monotonic() > deadline:
                    raise TimeoutError("Resource deadline reached.")
                part = response.read1(min(65536, max_bytes + 1 - len(chunks)))
                if not part:
                    break
                chunks.extend(part)
            if response.length:
                raise ValueError("Incomplete HTTP response.")
            if len(chunks) > max_bytes:
                raise ValueError("Response exceeds the size limit.")
            data = bytes(chunks)
            if encoding != "identity":
                unpack = zlib.decompressobj(zlib.MAX_WBITS + (16 if encoding == "gzip" else 0))
                try:
                    data = unpack.decompress(data,max_bytes+1)
                except zlib.error as exc:
                    raise ValueError("Invalid compressed response.") from exc
                if len(data)>max_bytes or not unpack.eof or unpack.unused_data:
                    raise ValueError("Compressed response exceeds the limit or is incomplete.")
            if (media.startswith("image/") or media=="video/mp4") and "*/*" not in media_types:
                return Reply(data, address, media, tls, group, cipher, status=response.status)
            charset = "utf-8-sig" if fetch_api else (response.headers.get_content_charset() or "utf-8")
            try:
                body = data.decode(charset, errors="replace")
            except (LookupError, UnicodeError):
                body = data.decode("utf-8", errors="replace")
            return Reply(body, address, media, tls, group, cipher, bool(response.headers.get_all("Content-Security-Policy")), tuple(response.headers.get_all("Content-Security-Policy", [])), response.status)
        finally:
            conn.close()
