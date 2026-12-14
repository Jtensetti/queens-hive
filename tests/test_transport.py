import gzip
import base64
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))
from transport import context, fetch, validate
from browser import navigate, Session
from assets import assets, IMAGES
from media import download


class Handler(BaseHTTPRequestHandler):
    def do_GET(self):
        if self.path in ("/large.css","/oversize.css"):
            size = 800_000 if self.path == "/large.css" else 1_100_000
            css = gzip.compress(b"/*" + b"x"*size + b"*/ p{color:#2468ab}")
            self.send_response(200)
            self.send_header("Content-Type","text/css")
            self.send_header("Content-Encoding","gzip")
            self.send_header("Content-Length",str(len(css)))
            self.end_headers()
            self.wfile.write(css)
            return
        if self.path == "/movie.mp4":
            self.send_response(200)
            self.send_header("Content-Type","video/mp4")
        elif self.path == "/partial.mp4":
            self.send_response(206)
            self.send_header("Content-Type","video/mp4")
        elif self.path == "/redirect":
            self.send_response(302)
            self.send_header("Location", "/page")
        elif self.path == "/downgrade":
            self.send_response(302)
            self.send_header("Location", "http://localhost/")
        elif self.path == "/data":
            self.send_response(200)
            self.send_header("Content-Type","application/json; charset=iso-8859-1")
        elif self.path == "/defer.js":
            self.send_response(200)
            self.send_header("Content-Type","text/javascript")
        elif self.path == "/policy":
            self.send_response(200)
            self.send_header("Content-Type","text/html")
            self.send_header("Content-Security-Policy","script-src 'self'")
        elif self.path == "/framed":
            self.send_response(200)
            self.send_header("Content-Type","text/html")
            self.send_header("Content-Security-Policy","frame-ancestors 'self'")
            self.send_header("X-Frame-Options","SAMEORIGIN")
        elif self.path in ("/site.css", "/image.png"):
            self.send_response(200)
            self.send_header("Content-Type", "text/css" if self.path.endswith(".css") else "image/png")
        else:
            self.send_response(200)
            self.send_header("Content-Type", "text/html; charset=utf-8")
        self.end_headers()
        if self.path == "/large":
            self.wfile.write(b'<link rel="stylesheet" href="/large.css"><p>Visible</p>')
        elif self.path in ("/movie.mp4","/partial.mp4"):
            self.wfile.write(b"\x00\x00\x00\x10ftypmp42\x00\x00\x00\x00")
        elif self.path == "/page":
            self.wfile.write(('<title>Räksmörgås</title><link rel="stylesheet" href="/site.css">'
                              '<p>Bee</p><img src="/image.png" alt="Bild">').encode())
        elif self.path == "/data":
            self.wfile.write('{"name":"Räksmörgås"}'.encode("utf-8-sig"))
        elif self.path in ("/script", "/policy"):
            self.wfile.write(b'<button>Counter</button><p>Idle</p><script src="/defer.js" defer></script>')
        elif self.path == "/framed":
            self.wfile.write(b'<p>Framed</p>')
        elif self.path == "/defer.js":
            self.wfile.write(b'const b=document.querySelector("button");b.addEventListener("click",()=>document.querySelector("p").textContent="External click");')
        elif self.path == "/site.css":
            self.wfile.write(b"p { color: #aa6600 }")
        elif self.path == "/image.png":
            self.wfile.write(base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+jRZkAAAAASUVORK5CYII="))
    def log_message(self, *args):
        pass


class StaticHandler(BaseHTTPRequestHandler):
    protocol_version = "HTTP/1.1"
    disable_nagle_algorithm = True

    def do_GET(self):
        category, name = self.path.strip("/").split("/")
        with self.server.lock:
            self.server.clients.setdefault(category, set()).add(self.client_address)
        data = name.encode()
        self.send_response(200)
        self.send_header("Content-Type","image/png")
        self.send_header("Content-Length",str(len(data) + (category == "truncated")))
        if category == "close":
            self.send_header("Connection","close")
        self.end_headers()
        self.wfile.write(data)
        if category in ("stale", "truncated"):
            self.close_connection = True

    def log_message(self, *args):
        pass


class TLS(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp = tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.cert, cls.key = [str(Path(cls.temp.name) / n) for n in ("site.pem", "key.pem")]
        openssl = os.environ.get("OPENSSL_BIN") or shutil.which("openssl")
        subprocess.run([openssl, "req", "-x509", "-nodes", "-newkey", "rsa:2048", "-keyout", cls.key,
                        "-out", cls.cert, "-subj", "/CN=localhost", "-days", "1",
                        "-addext", "subjectAltName=DNS:localhost", "-addext", "basicConstraints=critical,CA:TRUE"],
                       check=True, capture_output=True)

    def server_context(self, group):
        s = ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        s.minimum_version = s.maximum_version = ssl.TLSVersion.TLSv1_3
        s.set_groups(group)
        s.load_cert_chain(self.cert, self.key)
        return s

    def handshake(self, group, mode, host="localhost", trusted=True):
        client_ctx = context(mode, self.cert if trusted else None)
        cin, cout, sin, sout = [ssl.MemoryBIO() for _ in range(4)]
        client = client_ctx.wrap_bio(cin, cout, server_hostname=host)
        server = self.server_context(group).wrap_bio(sin, sout, server_side=True)
        for _ in range(20):
            completed = 0
            for actor, outgoing, peer in [(client, cout, sin), (server, sout, cin)]:
                try:
                    actor.do_handshake()
                    completed += 1
                except ssl.SSLWantReadError:
                    pass
                if data := outgoing.read():
                    peer.write(data)
            if completed == 2:
                return client.version(), client.group(), client.cipher()[0]
        self.fail("TLS handshake stalled")

    def test_strict_negotiation(self):
        tls, group, cipher = self.handshake("SecP384r1MLKEM1024", "strict")
        self.assertEqual((tls, group.lower(), cipher), ("TLSv1.3", "secp384r1mlkem1024", "TLS_AES_256_GCM_SHA384"))

    def test_fallback_is_explicit(self):
        with self.assertRaises(ssl.SSLError):
            self.handshake("X25519", "strict")
        with self.assertRaises(ssl.SSLError):
            self.handshake("X25519", "hybrid")
        self.assertEqual(self.handshake("X25519MLKEM768", "hybrid")[1].lower(), "x25519mlkem768")
        self.assertEqual(self.handshake("X25519", "compatible")[1].lower(), "x25519")

    def test_certificate_and_identity(self):
        for host, trusted in [("wrong.invalid", True), ("localhost", False)]:
            with self.assertRaises(ssl.SSLCertVerificationError):
                self.handshake("SecP384r1MLKEM1024", "strict", host, trusted)

    def test_compatible_policy(self):
        ctx = context("compatible")
        self.assertTrue(ctx.check_hostname)
        self.assertEqual(ctx.verify_mode, ssl.CERT_REQUIRED)
        self.assertEqual(ctx.minimum_version, ssl.TLSVersion.TLSv1_2)
        for mode in ("strict", "hybrid"):
            self.assertEqual(context(mode).minimum_version, ssl.TLSVersion.TLSv1_3)
        for host, trusted in [("wrong.invalid", True), ("localhost", False)]:
            with self.assertRaises(ssl.SSLCertVerificationError):
                self.handshake("X25519", "compatible", host, trusted)

    def test_schemes(self):
        for address in ("http://example.org", "file:///etc/hosts", "https://foo@example.org/", "javascript:1"):
            with self.assertRaises(ValueError):
                validate(address)

    def test_navigation_and_first_fetch_share_only_the_document_connection(self):
        class InitialLoad(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True

            def do_GET(self):
                case,part=self.path.strip("/").split("/")
                self.server.visits.append((self.client_address,part))
                if part=="page":
                    data=b"""<p>Loading</p><script>
                      fetch("data").then(r=>r.json()).then(data=>{
                        document.querySelector("p").textContent=data.title;
                      });
                    </script>"""
                    if case=="anonymous":
                        data=data.replace(b'fetch("data")',b'fetch("data",{credentials:"omit"})')
                else:
                    data=b'{"title":"Library"}'
                self.send_response(200)
                self.send_header("Content-Type","text/html" if part=="page" else "application/json")
                self.send_header("Content-Length",str(len(data)))
                if case=="close":
                    self.send_header("Connection","close")
                self.end_headers()
                self.wfile.write(data)

            def log_message(self,*args):
                pass

        with ThreadingHTTPServer(("127.0.0.1",0),InitialLoad) as server:
            server.socket = self.server_context("X25519").wrap_socket(server.socket,server_side=True)
            server.visits = []
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            base = f"https://localhost:{server.server_port}"
            engine = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
            try:
                for case in ("first","second","close","anonymous"):
                    page=Session(f"{base}/{case}/page","compatible",engine,cafile=self.cert)
                    try:
                        self.assertIn("Library",[r["data"] for r in page.render()["runs"]])
                        self.assertEqual(page.fetch_count,1)
                    finally:
                        page.close()
                self.assertEqual([p for _,p in server.visits],["page","data"]*4)
                clients = [client for client,_ in server.visits]
                self.assertEqual(clients[0],clients[1])
                self.assertEqual(clients[2],clients[3])
                self.assertNotEqual(clients[0],clients[2])
                self.assertNotEqual(clients[4],clients[5])
                self.assertNotEqual(clients[6],clients[7])
            finally:
                server.shutdown()
                thread.join(3)

    def test_concurrent_posts_reverse_replies_and_dependent_fetch(self):
        from session_cookies import Cookies
        first_here, second_sent = threading.Event(), threading.Event()
        lock = threading.Lock()
        posts, finished, followups = [], [], []

        class Pair(BaseHTTPRequestHandler):
            def reply(self, body, cookie=None, media="text/plain"):
                self.send_response(200)
                self.send_header("Content-Type",media)
                self.send_header("Content-Length",str(len(body)))
                if cookie:
                    self.send_header("Set-Cookie",cookie+"; Secure; HttpOnly; Path=/")
                self.end_headers()
                self.wfile.write(body)

            def do_GET(self):
                if self.path=="/":
                    self.reply(b"""<p>Waiting</p><script>
                        const post=(q,credentials)=>fetch("/query",{method:"POST",
                            body:new URLSearchParams({q}),credentials}).then(r=>r.text());
                        Promise.all([post("first & one","same-origin"),post("second + two","omit")])
                          .then(async pair=>{
                            const joined=pair.join("-");
                            const next=await fetch("/after/"+joined);
                            document.querySelector("p").textContent=joined+":"+await next.text();
                          });
                    </script>""","sid=start","text/html")
                    return
                with lock:
                    followups.append((self.path,self.headers.get("Cookie"),finished.copy()))
                self.reply(b"ready")

            def do_POST(self):
                body=self.rfile.read(int(self.headers["Content-Length"]))
                with lock:
                    posts.append((self.path,body,self.headers.get("Cookie"),self.headers.get_content_type()))
                # Each handler needs the other to progress. A serial client
                # triggers the guard and never receives the expected pair.
                first=body==b"q=first+%26+one"
                if first:
                    first_here.set()
                if not (second_sent if first else first_here).wait(4):
                    self.send_error(504)
                    return
                with lock:
                    self.reply(b"A" if first else b"B","sid=done" if first else "ignored=1")
                    finished.append(body)
                if not first:
                    second_sent.set()

            def log_message(self,*args):
                pass

        with ThreadingHTTPServer(("127.0.0.1",0),Pair) as server:
            server.socket = self.server_context("X25519").wrap_socket(server.socket,server_side=True)
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            base = f"https://localhost:{server.server_port}/"
            engine = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
            try:
                session=Session(base,"compatible",engine,cafile=self.cert,jar=Cookies())
                try:
                    page=session.render()
                    form="application/x-www-form-urlencoded"
                    self.assertCountEqual(posts,[("/query",b"q=first+%26+one","sid=start",form),
                                                 ("/query",b"q=second+%2B+two",None,form)])
                    self.assertEqual(finished,[b"q=second+%2B+two",b"q=first+%26+one"])
                    self.assertEqual(followups,[("/after/A-B","sid=done",finished)])
                    self.assertEqual(session.fetch_count,3)
                    self.assertEqual(page["scriptErrors"],0)
                    self.assertIn("A-B:ready",[r["data"] for r in page["runs"]])
                finally:
                    session.close()
            finally:
                server.shutdown()
                thread.join(3)

    def test_only_initial_live_styles_can_reuse_script_connection(self):
        from session_cookies import Cookies
        visits = []

        class Document(BaseHTTPRequestHandler):
            protocol_version = "HTTP/1.1"
            disable_nagle_algorithm = True

            def do_GET(self):
                visits.append((self.path,self.client_address,self.headers.get("Cookie")))
                self.send_response(200)
                if self.path == "/":
                    media = "text/html"
                    data = (b'<link rel="stylesheet" href="/style.css"><p>Visible</p>'
                            b'<script src="/app.js"></script><img src="/image.png">')
                elif self.path == "/app.js":
                    media = "text/javascript"
                    self.send_header("Set-Cookie","style=ok; Secure; HttpOnly; Path=/style.css")
                    data = b'document.addEventListener("DOMContentLoaded",()=>document.title="Ready");'
                elif self.path == "/style.css":
                    media,data = "text/css",b"p { color:#123456 }"
                else:
                    media,data = "image/png",b"png"
                self.send_header("Content-Type",media)
                self.send_header("Content-Length",str(len(data)))
                self.end_headers()
                self.wfile.write(data)

            def log_message(self, *args):
                pass

        with ThreadingHTTPServer(("127.0.0.1",0),Document) as server:
            server.socket = self.server_context("X25519").wrap_socket(server.socket,server_side=True)
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            base = f"https://localhost:{server.server_port}/"
            engine = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
            try:
                for _ in range(2):
                    session = Session(base,"compatible",engine,cafile=self.cert,jar=Cookies())
                    try:
                        page = session.render()
                        self.assertEqual(page["title"],"Ready")
                        self.assertEqual(next(r["color"] for r in page["runs"] if r["data"]=="Visible"),"#123456")
                        self.assertEqual(session.style_handoffs,1)
                    finally:
                        session.close()
            finally:
                server.shutdown()
                thread.join(3)
        self.assertEqual(len(visits),8)
        for offset in (0,4):
            doc, script, style, image = visits[offset:offset+4]
            self.assertEqual([x[0] for x in (doc,script,style,image)],["/","/app.js","/style.css","/image.png"])
            self.assertEqual(script[1],style[1])
            self.assertEqual([x[2] for x in (doc,script,style,image)],[None,None,"style=ok",None])
        self.assertEqual(len({entry[1] for entry in visits}),6)

    def test_asset_handoffs_respect_batch_identity_and_stale_sockets(self):
        from assets import AssetPool, JS_MEDIA
        from unittest.mock import Mock
        site = "https://example.test/"
        jar = object()
        for index,replacement in enumerate(("https://other.test/","strict","different.pem",object(),IMAGES)):
            pool = AssetPool()
            pool.begin(site,"compatible",self.cert,jar,JS_MEDIA)
            args = [site,"compatible",self.cert,jar,("text/css",)]
            args[index] = replacement
            with self.assertRaises(ValueError):
                pool.begin(*args)
            pool.close()
        for failure in ("expired","pending","readable","closed"):
            pool = AssetPool()
            conn = Mock()
            conn.sock.pending.return_value = failure=="pending"
            if failure=="closed":
                conn.sock = None
            tls = pool.begin(site,"compatible",self.cert,jar,JS_MEDIA)
            key = (tls,"compatible","example.test",None,jar)
            with patch("assets.monotonic",return_value=0 if failure=="expired" else 10):
                pool.put(key,conn)
            pool.begin(site,"compatible",self.cert,jar,("text/css",))
            with patch("transport.time.monotonic",return_value=10), \
                    patch("transport.select.select",return_value=([1] if failure=="readable" else [],[],[])):
                self.assertIsNone(pool.take(key))
            conn.close.assert_called_once()
            pool.close()

    def test_connect_request_and_headers_share_one_absolute_deadline(self):
        from transport import _exchange
        from unittest.mock import Mock
        clock=[0.0]
        conn=Mock()
        conn.sock.group.return_value="X25519"
        conn.sock.version.return_value="TLSv1.3"
        conn.sock.cipher.return_value=("TLS_AES_128_GCM_SHA256",None,None)
        conn.connect.side_effect=lambda:clock.__setitem__(0,2.5)
        conn.request.side_effect=lambda *a,**k:clock.__setitem__(0,5.0)
        key=(object(),"compatible","example.test",443,None)
        with patch("transport.time.monotonic",side_effect=lambda:clock[0]), \
                patch("transport.HTTPSConnection",return_value=conn) as connection, \
                self.assertRaises(TimeoutError):
            _exchange(key,None,"/","GET",None,{},4.0,False)
        connection.assert_called_once_with("example.test",port=443,context=key[0],timeout=3)
        conn.sock.settimeout.assert_called_once_with(1.5)
        conn.getresponse.assert_not_called()
        conn.close.assert_called_once()

    def test_each_body_read_uses_the_remaining_absolute_deadline(self):
        from email.message import Message
        from unittest.mock import Mock
        clock=[0.0]
        headers=Message()
        headers["Content-Type"]="text/javascript"
        response=Mock(status=200,headers=headers,length=None,version=11,will_close=True)
        response.getheader.side_effect=headers.get
        response.isclosed.return_value=False
        reads=0
        def read1(size):
            nonlocal reads
            reads += 1
            clock[0] = 3.9 if reads==1 else 7.8
            return b"x"
        response.read1.side_effect=read1
        conn=Mock()
        with patch("transport.time.monotonic",side_effect=lambda:clock[0]), \
                patch("transport._exchange",return_value=(conn,response,"X25519","TLSv1.3",
                                                          "TLS_AES_128_GCM_SHA256")), \
                self.assertRaises(TimeoutError):
            fetch("https://example.test/a.js","compatible",media_types=("text/javascript",),
                  within=("example.test",443),deadline=4.0,max_bytes=10,_batch=object())
        timeouts=[entry.args[0] for entry in conn.sock.settimeout.call_args_list]
        self.assertEqual(len(timeouts),2)
        self.assertAlmostEqual(timeouts[0],3.0)
        self.assertAlmostEqual(timeouts[1],0.1)
        response.close.assert_called_once()
        conn.close.assert_called_once()

    def test_detached_close_delimited_body_keeps_the_absolute_deadline(self):
        from email.message import Message
        from unittest.mock import Mock
        clock=[0.0]
        headers=Message()
        headers["Content-Type"]="text/javascript"
        response=Mock(status=200,headers=headers,length=None,version=10,will_close=True)
        response.getheader.side_effect=headers.get
        response.isclosed.return_value=False
        reads=0
        def read1(size):
            nonlocal reads
            reads += 1
            clock[0] = 3.9 if reads==1 else 7.8
            return b"x"
        response.read1.side_effect=read1
        conn=Mock()
        conn.sock=None
        read_sock=Mock()
        with patch("transport.time.monotonic",side_effect=lambda:clock[0]), \
                patch("transport._exchange",return_value=(conn,response,"X25519","TLSv1.3",
                                                          "TLS_AES_128_GCM_SHA256",read_sock)), \
                self.assertRaises(TimeoutError):
            fetch("https://example.test/a.js","compatible",media_types=("text/javascript",),
                  within=("example.test",443),deadline=4.0,max_bytes=10,_batch=object())
        timeouts=[entry.args[0] for entry in read_sock.settimeout.call_args_list]
        self.assertEqual(len(timeouts),2)
        self.assertAlmostEqual(timeouts[0],3.0)
        self.assertAlmostEqual(timeouts[1],0.1)
        response.close.assert_called_once()
        conn.close.assert_called_once()

    def test_expired_headers_cannot_mutate_the_cookie_jar(self):
        from unittest.mock import Mock
        response=Mock()
        conn=Mock()
        jar=Mock()
        with patch("transport.time.monotonic",return_value=5.0), \
                patch("transport._exchange",return_value=(conn,response,"X25519","TLSv1.3",
                                                          "TLS_AES_128_GCM_SHA256")), \
                self.assertRaises(TimeoutError):
            fetch("https://example.test/a.js","compatible",media_types=("text/javascript",),
                  within=("example.test",443),deadline=4.0,max_bytes=10,_batch=object(),jar=jar)
        jar.accept.assert_not_called()
        response.close.assert_called_once()
        conn.close.assert_called_once()

    def test_persistent_asset_batch(self):
        with ThreadingHTTPServer(("127.0.0.1",0),StaticHandler) as server:
            server.socket = self.server_context("X25519").wrap_socket(server.socket,server_side=True)
            server.lock = threading.Lock()
            server.clients = {}
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            base = f"https://localhost:{server.server_port}"
            def batch(category):
                refs = [(i,f"/{category}/{i}") for i in range(12)]
                return assets(refs,base,base,"compatible",self.cert,media=IMAGES,count=12,size=64)
            try:
                wanted = {i:str(i).encode() for i in range(12)}
                self.assertEqual(batch("close"),wanted)
                self.assertEqual(len(server.clients["close"]),12)
                for category in ("one","two"):
                    self.assertEqual(batch(category),wanted)
                    self.assertLessEqual(len(server.clients[category]),4)
                self.assertTrue(server.clients["one"].isdisjoint(server.clients["two"]))
                self.assertEqual(batch("stale"),wanted)
                self.assertEqual(len(server.clients["stale"]),12)
                self.assertEqual(batch("truncated"),{})
            finally:
                server.shutdown()
                thread.join(3)

    def test_media_and_batch_over_tls(self):
        with ThreadingHTTPServer(("127.0.0.1",0),Handler) as server:
            server.socket = self.server_context("SecP384r1MLKEM1024").wrap_socket(server.socket,server_side=True)
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            base = f"https://localhost:{server.server_port}"
            try:
                engine = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
                page = navigate(base+"/large","strict",engine,cafile=self.cert)
                self.assertEqual(next(r["color"] for r in page["runs"] if r["data"]=="Visible"),"#2468ab")
                with self.assertRaises(ValueError):
                    fetch(base+"/oversize.css","strict",self.cert,media_types=("text/css",),max_bytes=1024*1024)
                self.assertEqual(download(base,base+"/movie.mp4","strict",self.cert)[4:8],b"ftyp")
                with self.assertRaises(ValueError):
                    download(base,base+"/partial.mp4","strict",self.cert)
                with self.assertRaises(ValueError):
                    download(base,base+"/image.png","strict",self.cert)
                with patch("assets.context",wraps=context) as make:
                    for mode in ("strict","compatible"):
                        refs = [(i,f"/image.png#{i}") for i in range(5)]
                        photos = assets(refs,base,base,mode,self.cert,media=IMAGES,count=5,size=1024)
                        self.assertEqual(len(photos),5)
                        self.assertEqual(len(set(photos.values())),1)
                        make.assert_called_with(mode,self.cert)
                    self.assertEqual(make.call_count,2)
            finally:
                server.shutdown()
                thread.join(3)

    def test_dynamic_search_over_tls(self):
        class Search(BaseHTTPRequestHandler):
            def log_message(self, *args):
                pass

            def do_GET(self):
                self.send_response(200)
                self.send_header("Content-Type","text/html; charset=utf-8")
                self.end_headers()
                if self.path != "/":
                    self.wfile.write(b"<p>Opened</p>")
                    return
                self.wfile.write("""<form data-endpoint="/submit" data-token="a+b">
                    <input type="search" name="q"><button>Sök</button></form><main></main>
                    <script>
                    const form=document.querySelector("form");
                    form.addEventListener("submit",async e=>{
                        e.preventDefault();
                        const query={q:new FormData(form).get("q")};
                        const data=new URLSearchParams({token:form.dataset.token,data:JSON.stringify(query)});
                        const response=await fetch(form.dataset.endpoint,{method:"POST",credentials:"omit",
                            headers:{"Content-Type":"application/x-www-form-urlencoded; charset=UTF-8"},body:data});
                        const hit=await response.json();
                        const a=document.createElement("a");
                        a.href=hit.path; a.textContent=hit.label;
                        if (hit.path==="/hours") a.addEventListener("click",()=>a.className="visited");
                        document.querySelector("main").replaceChildren(a);
                    });
                    </script>""".encode())

            def do_POST(self):
                body = self.rfile.read(int(self.headers["Content-Length"]))
                sent.append((self.path, body, self.headers["Origin"], self.headers["Content-Type"], self.headers["Cookie"]))
                if self.path in ("/submit","/other","/change"):
                    self.send_response(303 if self.path=="/change" else 307)
                    self.send_header("Location", {"/submit":"/results","/other":"https://other.invalid/",
                                                  "/change":"/landing"}[self.path])
                    self.end_headers()
                    return
                self.send_response(200)
                self.send_header("Content-Type","application/json")
                self.end_headers()
                self.wfile.write(b'{"path":"/library","label":"Bibliotek"}' if b"bibliotek" in body
                                 else b'{"path":"/hours","label":"Tider"}')

        sent = []
        engine = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
        with ThreadingHTTPServer(("127.0.0.1", 0), Search) as server:
            server.socket = self.server_context("SecP384r1MLKEM1024").wrap_socket(server.socket,server_side=True)
            thread = threading.Thread(target=server.serve_forever,daemon=True)
            thread.start()
            base = f"https://localhost:{server.server_port}"
            try:
                s = Session(base+"/","strict",engine,cafile=self.cert)
                self.addCleanup(s.close)
                page = s.render()
                self.assertEqual(sent, [])
                for query, encoded, label, path in (
                        ("bibliotek", "bibliotek", "Bibliotek", "/library"),
                        ("öppet & lån", "%C3%B6ppet+%26+l%C3%A5n", "Tider", "/hours")):
                    field = next(iter(page["controls"]))
                    button = next(r["target"] for r in page["runs"] if r["data"]=="Sök")
                    page = s.click(button,{field:query})
                    self.assertEqual(page["scriptErrors"],0)
                    expected = f"token=a%2Bb&data=%7B%22q%22%3A%22{encoded}%22%7D".encode()
                    self.assertEqual(sent,[(route,expected,base,"application/x-www-form-urlencoded;charset=UTF-8",None)
                                           for route in ("/submit","/results")])
                    sent.clear()
                    links = [r for r in page["runs"] if r["href"]]
                    self.assertEqual([(r["data"],r["href"]) for r in links],[(label,base+path)])
                    # Canvas follows plain links directly and dispatches scripted clicks first.
                    target = links[0]["target"]
                    self.assertEqual(target >= 0, path=="/hours")
                    dest = s.click(target)["follow"] if target >= 0 else links[0]["href"]
                    self.assertEqual(dest,base+path)
                    self.assertIn("Opened",[r["data"] for r in navigate(dest,"strict",engine,cafile=self.cert)["runs"]])
                options = dict(within=("localhost", server.server_port),body=b"q=x",fetch_api=True)
                reply = fetch(base+"/change","strict",self.cert,**options)
                self.assertEqual((reply.address,reply.body),(base+"/landing","<p>Opened</p>"))
                with self.assertRaisesRegex(ValueError,"same origin"):
                    fetch(base+"/other","strict",self.cert,**options)
                self.assertEqual([row[0] for row in sent],["/change","/other"])
            finally:
                server.shutdown()
                thread.join(3)

    def test_http_over_real_tls(self):
        with ThreadingHTTPServer(("127.0.0.1", 0), Handler) as server:
            server.socket = self.server_context("SecP384r1MLKEM1024").wrap_socket(server.socket, server_side=True)
            thread = threading.Thread(target=server.serve_forever, daemon=True)
            thread.start()
            base = f"https://localhost:{server.server_port}"
            try:
                reply = fetch(base + "/redirect", "strict", self.cert)
                self.assertEqual(reply.address, base + "/page")
                self.assertIn("Räksmörgås", reply.body)
                data = fetch(base+"/data", "strict", self.cert, media_types=("*/*",), fetch_api=True)
                self.assertEqual(data.body, '{"name":"Räksmörgås"}')
                self.assertEqual(reply.group.lower(), "secp384r1mlkem1024")
                framed = fetch(base+"/framed","strict",self.cert)
                self.assertEqual(framed.policies,("frame-ancestors 'self'",))
                self.assertEqual(framed.frame_options,("SAMEORIGIN",))
                with self.assertRaises(PermissionError):
                    fetch(base+"/framed","strict",self.cert,
                          response_policy=lambda *_: False)
                engine = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
                page = navigate(base + "/redirect", "strict", engine, cafile=self.cert)
                self.assertEqual((page["title"], page["address"]), ("Räksmörgås", base + "/page"))
                self.assertIn("mlkem1024", page["security"].lower())
                text = next(r for r in page["runs"] if r["data"] == "Bee")
                self.assertEqual(text["color"], "#aa6600")
                picture = next(r for r in page["runs"] if r["kind"] == "image")
                self.assertTrue(base64.b64decode(page["images"][picture["image"]]).startswith(b"\x89PNG"))
                session = Session(base+"/script", "strict", engine, cafile=self.cert)
                try:
                    first = session.render()
                    node = next(r["target"] for r in first["runs"] if r["data"]=="Counter")
                    self.assertIn("External click",[r["data"] for r in session.click(node)["runs"]])
                finally:
                    session.close()
                # An explicit 'self' source admits this same-origin external
                # script without weakening the nonce requirement for inline JS.
                self.assertEqual(navigate(base+"/policy","strict",engine,cafile=self.cert)["javascript"],"active")
                with self.assertRaises(ValueError):
                    fetch(base + "/downgrade", "strict", self.cert)
            finally:
                server.shutdown()
                thread.join(3)
