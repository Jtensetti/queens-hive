"""Progressive media delivery keeps the existing HTTPS response checks."""
import gzip
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from io import BytesIO
import os
from pathlib import Path
import struct
import sys
import threading
import time
import unittest
from unittest.mock import patch


ROOT = Path(__file__).resolve().parents[1]
ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT/".build/hive-page"))
sys.path.insert(0, str(ROOT / "host"))
from transport import ResponseRejected, fetch, origin
from media import MovieWriter, download

# Reuse the repository's certificate generation and TLS policy helper.
sys.path.insert(0, str(Path(__file__).resolve().parent))
import test_transport as transport_tests


FIRST = b"A" * 8192
LAST = b"B" * 8192
BODY = FIRST + LAST
FTYP = struct.pack(">I", 16) + b"ftypmp42isom"
MOOV = struct.pack(">I", 16) + b"moov" + bytes(8)
PREFIX = (FTYP + MOOV).ljust(65536, b"0")


class MediaHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"

    def send_media(self, body, *, status=200, length=True, encoding=None):
        self.send_response(status)
        self.send_header("Content-Type", "video/mp4")
        if length:
            self.send_header("Content-Length", str(len(body)))
        else:
            self.send_header("Connection", "close")
            self.close_connection = True
        if encoding:
            self.send_header("Content-Encoding", encoding)
        self.end_headers()

    def do_GET(self):
        if self.path == "/bursts":
            self.send_media(PREFIX + FIRST + LAST)
            self.wfile.write(PREFIX)
            self.server.release.wait(2)
            self.wfile.write(FIRST)
            self.server.released_after_sink = self.server.second.wait(2)
            self.wfile.write(LAST)
            return
        if self.path == "/start":
            self.send_media(PREFIX + LAST)
            self.wfile.write(PREFIX)
            self.server.released_after_sink = self.server.release.wait(2)
            self.wfile.write(LAST)
            return
        if self.path == "/progressive":
            self.send_media(BODY)
            self.wfile.write(FIRST)
            self.wfile.flush()
            self.server.released_after_sink = self.server.release.wait(2)
            self.wfile.write(LAST)
            return
        if self.path == "/interrupted":
            self.send_media(BODY)
            self.wfile.write(FIRST)
            self.wfile.flush()
            self.close_connection = True
            self.connection.shutdown(1)
            return
        if self.path == "/oversize":
            self.close_connection = True
            self.send_media(BODY)
            try:
                self.wfile.write(BODY)
            except (BrokenPipeError, ConnectionResetError):
                pass
            return
        if self.path == "/unframed":
            self.send_media(BODY, length=False)
            self.wfile.write(BODY)
            return
        if self.path == "/encoded":
            encoded = gzip.compress(BODY)
            self.send_media(encoded, encoding="gzip")
            self.wfile.write(encoded)
            return
        if self.path == "/partial":
            self.send_media(BODY, status=206)
            self.wfile.write(BODY)
            return
        self.send_error(404)

    def log_message(self, *_):
        pass


class ProgressiveTransport(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        transport_tests.TLS.setUpClass.__func__(cls)
        cls.server = ThreadingHTTPServer(("127.0.0.1", 0), MediaHandler)
        cls.addClassCleanup(cls.server.server_close)
        context = transport_tests.TLS.server_context(cls, "X25519")
        cls.server.socket = context.wrap_socket(cls.server.socket, server_side=True)
        cls.thread = threading.Thread(target=cls.server.serve_forever, daemon=True)
        cls.thread.start()
        cls.base = f"https://localhost:{cls.server.server_port}"

    @classmethod
    def tearDownClass(cls):
        cls.server.shutdown()
        cls.thread.join(3)

    def setUp(self):
        self.server.release = threading.Event()
        self.server.released_after_sink = False

    def load(self, path, sink, max_bytes=len(BODY)):
        url = self.base + path
        return fetch(url, "compatible", self.cert, within=origin(url),
                     media_types=("video/mp4",), max_bytes=max_bytes,
                     deadline=time.monotonic() + 5, _body_sink=sink)

    def test_first_block_reaches_sink_before_server_releases_last(self):
        calls = []

        def sink(total, part):
            calls.append((total, part))
            self.server.release.set()

        reply = self.load("/progressive", sink)
        self.assertTrue(self.server.released_after_sink)
        self.assertEqual({total for total, _ in calls}, {len(BODY)})
        self.assertEqual(b"".join(part for _, part in calls), BODY)
        self.assertEqual((reply.body, reply.resource_bytes), (b"", len(BODY)))

    def test_interrupted_response_reports_failure_after_published_prefix(self):
        parts = []
        with self.assertRaises(ResponseRejected) as rejected:
            self.load("/interrupted", lambda total, part: parts.append((total, part)))
        self.assertEqual(rejected.exception.phase, "incomplete")
        self.assertEqual(b"".join(part for _,part in parts), FIRST)

    def test_fast_start_notifies_player_before_end(self):
        output = BytesIO()
        release = self.server.release
        class Progress(BytesIO):
            def flush(self):
                if output.getvalue() == PREFIX:
                    release.set()
        progress = Progress()
        writer = MovieWriter(ENGINE, output, progress)
        self.assertEqual(download(self.base,self.base+"/start","compatible",self.cert,stream=writer),b"")
        self.assertTrue(self.server.released_after_sink)
        self.assertEqual(progress.getvalue(),struct.pack(">II",len(PREFIX)+len(LAST),len(PREFIX)))
        self.assertEqual(output.getvalue(),PREFIX+LAST)

    def test_short_followup_reaches_player_while_tail_is_held(self):
        server = self.server
        server.second = threading.Event()
        output = BytesIO()
        flushed = []
        class Progress(BytesIO):
            def flush(self):
                flushed.append(output.getvalue())
                (server.release if len(flushed)==1 else server.second).set()
        progress = Progress()
        writer = MovieWriter(ENGINE,output,progress)
        download(self.base,self.base+"/bursts","compatible",self.cert,stream=writer)
        self.assertTrue(server.released_after_sink)
        self.assertEqual(flushed,[PREFIX,PREFIX+FIRST])
        self.assertEqual(output.getvalue(),PREFIX+BODY)
        self.assertEqual(list(struct.iter_unpack(">II",progress.getvalue())),
                         [(len(PREFIX+BODY),len(chunk)) for chunk in flushed])

    def test_followups_coalesce_and_cannot_publish_after_shutdown(self):
        size = len(PREFIX+BODY)
        for finish in ("cancel","complete","broken pipe"):
            with self.subTest(finish=finish), patch("media.threading.Timer") as timer:
                writer = MovieWriter(ENGINE,BytesIO(),BytesIO())
                writer(size,PREFIX)
                for part in (b"a",b"b",b"c"):
                    writer(size,part)
                timer.assert_called_once()
                _,callback,args = timer.call_args.args
                if finish=="cancel":
                    writer.stop()
                    timer.return_value.cancel.assert_called_once()
                elif finish=="complete":
                    writer(size,BODY[3:])
                else:
                    with patch.object(writer.output,"flush",side_effect=OSError):
                        callback(*args)
                    self.assertRaises(OSError,writer.stop)
                callback(*args)
                self.assertEqual(writer.progress.getvalue(),struct.pack(">II",size,len(PREFIX)))

    def test_only_top_level_early_metadata_allows_progress(self):
        for box, early in [(MOOV,True),(b"\0\0\0\x08free"+MOOV,True),
                           (b"\0\0\0\x08mdat"+MOOV,False),(b"\0\0\0\0moov",False),
                           (b"\xff\xff\xff\xffmoov",False),(b"\0\x01\0\x08moov",False)]:
            with self.subTest(box=box):
                writer = MovieWriter(ENGINE,BytesIO(),BytesIO())
                data = (FTYP+box).ljust(65536,b"0")
                for part in (data[:5],data[5:256],data[256:]):
                    writer(100000,part)
                self.assertEqual(bool(writer.progress.getvalue()),early)
                self.assertEqual(writer.output.getvalue(),data)
        writer = MovieWriter(ENGINE,BytesIO(),BytesIO())
        with self.assertRaises(ValueError):
            writer(100000,bytes(65536))
        self.assertFalse(writer.progress.getvalue())

    def test_short_movies_stay_on_the_complete_file_path(self):
        for size in (5202,65536):
            movie = PREFIX[:size]
            writer = MovieWriter(ENGINE,BytesIO(),BytesIO())
            writer(size,movie[:-128])
            self.assertFalse(writer.progress.getvalue())
            writer(size,movie[-128:])
            self.assertFalse(writer.progress.getvalue())
            self.assertEqual(writer.output.getvalue(),movie)

    def test_oversize_response_is_rejected_before_sink(self):
        parts = []
        with self.assertRaises(ResponseRejected) as rejected:
            self.load("/oversize", lambda total, part: parts.append((total, part)), len(BODY) - 1)
        self.assertEqual(rejected.exception.phase, "file-limit")
        self.assertEqual(parts, [])

    def test_ambiguous_encoded_or_non_200_response_is_not_streamed(self):
        for path, status in (("/unframed", 200), ("/encoded", 200), ("/partial", 206)):
            parts = []
            with self.subTest(path=path):
                reply = self.load(path, lambda total, part: parts.append((total, part)))
                self.assertEqual((reply.status, reply.body, parts), (status, BODY, []))


if __name__ == "__main__":
    unittest.main()
