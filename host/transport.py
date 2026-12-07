"""One top-level document request. TLS policy applies at every redirect hop."""
from dataclasses import dataclass
from http.client import HTTPSConnection
from urllib.parse import quote, urljoin, urlsplit, urlunsplit
from pathlib import Path
import sys
import ssl

MAX_BYTES = 1024 * 1024
GROUPS = {
    "strict": "SecP384r1MLKEM1024",
    "hybrid": "SecP384r1MLKEM1024:X25519MLKEM768",
    "compatible": "SecP384r1MLKEM1024:X25519MLKEM768:X25519:secp256r1",
}


@dataclass
class Reply:
    body: str
    address: str
    media: str
    tls: str
    group: str
    cipher: str


def context(mode, cafile=None):
    if mode not in GROUPS:
        raise ValueError("Unknown TLS mode.")
    if cafile is None and sys.platform == "darwin" and Path("/etc/ssl/cert.pem").is_file():
        cafile = "/etc/ssl/cert.pem"
    ctx = ssl.create_default_context(cafile=cafile)
    ctx.minimum_version = ctx.maximum_version = ssl.TLSVersion.TLSv1_3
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


def fetch(address, mode, cafile=None):
    ctx = context(mode, cafile)
    for hop in range(6):
        p = validate(address)
        host = p.hostname.encode("idna").decode("ascii")
        port = p.port
        target = urlunsplit(("", "", quote(p.path or "/", safe="/%:@!$&'()*+,;=-._~"),
                             quote(p.query, safe="=&?/:%@!$'()*+,;-._~"), ""))
        conn = HTTPSConnection(host, port=port, context=ctx, timeout=10)
        try:
            conn.connect()
            sock = conn.sock
            group, tls, cipher = sock.group(), sock.version(), sock.cipher()[0]
            if not group or group.lower() not in {g.lower() for g in GROUPS[mode].split(":")}:
                raise ValueError("TLS peer selected a group outside the active policy.")
            conn.request("GET", target, headers={"Accept": "text/html,text/plain;q=0.8",
                                                 "Accept-Encoding": "identity", "User-Agent": "QueensHive/0.1"})
            response = conn.getresponse()
            if response.status in (301, 302, 303, 307, 308):
                location = response.getheader("Location")
                if not location or hop == 5:
                    raise ValueError("Invalid redirect or redirect limit reached.")
                address = urljoin(address, location)
                continue
            if response.status >= 400:
                raise ValueError(f"Server returned HTTP {response.status}.")
            media = response.headers.get_content_type()
            if media not in {"text/html", "text/plain"}:
                raise ValueError(f"Unsupported content type: {media}.")
            if response.getheader("Content-Encoding", "identity").lower() != "identity":
                raise ValueError("Unsupported content encoding.")
            data = response.read(MAX_BYTES + 1)
            if len(data) > MAX_BYTES:
                raise ValueError("Document exceeds 1 MiB.")
            charset = response.headers.get_content_charset() or "utf-8"
            try:
                body = data.decode(charset, errors="replace")
            except (LookupError, UnicodeError):
                body = data.decode("utf-8", errors="replace")
            return Reply(body, address, media, tls, group, cipher)
        finally:
            conn.close()
