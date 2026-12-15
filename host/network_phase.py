"""Classify network operations without retaining private request or response data."""
import traceback

from transport import ResponseRejected


# Report only fixed operation names. A socket read can be part of the TLS
# handshake, the response headers or the body. Never record request arguments,
# headers, form data, server responses or exception messages for this flow.
NETWORK_PHASES = {
    ("socket", "getaddrinfo"): "dns",
    ("socket", "create_connection"): "connect",
    ("ssl", "do_handshake"): "tls",
    ("http.client", "request"): "send",
    ("http.client", "getresponse"): "headers",
    ("http.client", "read1"): "body",
}


def network_phase(exc):
    """Use the innermost known operation. A request may include DNS or TLS."""
    if isinstance(exc, ResponseRejected) and exc.phase in (
            "file-limit", "shared-limit", "status", "redirect", "media-type", "encoding", "compressed", "incomplete"):
        return exc.phase
    phase = "unknown"
    for frame, _ in traceback.walk_tb(exc.__traceback__):
        operation = (frame.f_globals.get("__name__"), frame.f_code.co_name)
        phase = NETWORK_PHASES.get(operation, phase)
    return phase
