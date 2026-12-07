import gzip
import json
from email.message import Message
from http.server import BaseHTTPRequestHandler,ThreadingHTTPServer
import os
from pathlib import Path
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from session_cookies import Cookies
from transport import Reply, fetch

ENGINE = Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))


class Login(BaseHTTPRequestHandler):
    def send(self,data,compressed=False):
        self.send_response(200)
        self.send_header("Content-Type","text/html")
        if compressed:
            self.send_header("Content-Encoding","gzip")
            data=gzip.compress(data)
        self.end_headers();self.wfile.write(data)

    def do_GET(self):
        if self.path=="/account":
            ok = self.headers.get("Cookie")=="sid=local-demo"
            self.send(b"<p>Account open</p>" if ok else b"<p>Guest</p>",True)
        elif self.path=="/big":
            self.send(b"x"*8192,True)
        else:
            self.send(b'<form method="post" action="/login"><input name="user" autocomplete="username">'
                      b'<input type="password" name="pass"><input type="hidden" name="csrf" value="unit">'
                      b'<input type="submit" value="Sign in"></form>')
    def do_POST(self):
        body=self.rfile.read(int(self.headers["Content-Length"]))
        if body!=b"user=test&pass=fixture&csrf=unit" or self.path!="/login":
            self.send_error(403);return
        self.send_response(303);self.send_header("Set-Cookie","sid=local-demo; HttpOnly; Secure; Path=/; SameSite=Lax")
        self.send_header("Location","/account");self.end_headers()
    def log_message(self,*args): pass


class WorkspaceTests(unittest.TestCase):
    def test_https_login_and_cookie_isolation(self):
        with tempfile.TemporaryDirectory() as temp:
            crt,key=[str(Path(temp)/n) for n in ("site.crt","site.key")]
            subprocess.run([os.environ.get("OPENSSL_BIN","openssl"),"req","-x509","-newkey","rsa:2048","-nodes",
                "-subj","/CN=localhost","-addext","subjectAltName=DNS:localhost","-days","1","-keyout",key,"-out",crt],check=True,capture_output=True)
            ctx=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER);ctx.load_cert_chain(crt,key)
            with ThreadingHTTPServer(("127.0.0.1",0),Login) as server:
                server.socket=ctx.wrap_socket(server.socket,server_side=True)
                worker=threading.Thread(target=server.serve_forever,daemon=True);worker.start()
                base=f"https://localhost:{server.server_port}"
                try:
                    jar=Cookies()
                    s=Session(base,"compatible",ENGINE,cafile=crt,jar=jar);self.addCleanup(s.close)
                    p=s.render()
                    user,password=[next(k for k,c in p["controls"].items() if c["kind"]==kind) for kind in ("text","password")]
                    self.assertTrue(p["controls"][password]["login"])
                    node=next(r["target"] for r in p["runs"] if r["data"]=="Sign in")
                    end=s.click(node,{user:"test",password:"fixture"})
                    self.assertTrue(end["navigated"]);self.assertEqual(end["address"],base+"/account")
                    self.assertIn("Account open",[r["data"] for r in end["runs"]])
                    self.assertNotIn("fixture",json.dumps(end))
                    self.assertEqual(fetch(base+"/account","compatible",crt,jar=Cookies()).body,"<p>Guest</p>")
                    self.assertEqual(fetch(base+"/account","compatible",crt,jar=Cookies(end["cookies"])).body,"<p>Account open</p>")
                    with self.assertRaises(ValueError): fetch(base+"/big","compatible",crt,max_bytes=1024)
                finally: server.shutdown();worker.join(3)

    def test_cookie_scopes_and_deletion(self):
        jar=Cookies()
        def accept(cookie):
            h=Message();h.add_header("Set-Cookie",cookie);jar.accept("https://a.example.test/login",h)
        accept("sid=one; Path=/account; Secure; SameSite=Strict")
        self.assertEqual(jar.header("https://a.example.test/account/a","GET"),"sid=one")
        for url in ("https://a.example.test/accounts","https://b.example.test/account","https://a.example.test:444/account"):
            self.assertEqual(jar.header(url,"GET"),"")
        jar.initiator="https://other.test"
        self.assertEqual(jar.header("https://a.example.test/account","GET"),"")
        accept("sid=; Max-Age=0; Path=/account")
        self.assertTrue(jar.drain()[0]["deleted"])

    def test_personal_styles_and_scripts(self):
        addr="https://example.test/"
        custom={"site":"https://example.test","css":"p {color: red}","js":"document.querySelector('p').textContent='custom'"}
        with patch("browser.fetch",return_value=Reply("<p>base</p>",addr,"text/html","","","")):
            s=Session(addr,"compatible",ENGINE,custom=custom);self.addCleanup(s.close)
            self.assertEqual(next(r for r in s.render()["runs"] if r["data"]=="custom")["color"],"red")
            self.assertTrue(s.evaluate("document.querySelector('p').textContent='again'"));s.update()
            self.assertIn("again",[r["data"] for r in s.render()["runs"]])
            other=Session(addr,"compatible",ENGINE,custom=dict(custom,site="https://other.test"));self.addCleanup(other.close)
            self.assertIn("base",[r["data"] for r in other.render()["runs"]])
        with patch("browser.fetch",return_value=Reply("<p>base</p>",addr,"text/html","","","",True)):
            blocked=Session(addr,"compatible",ENGINE,custom=custom);self.addCleanup(blocked.close)
            with self.assertRaises(ValueError): blocked.evaluate("document.title='x'")

    def test_password_forms_require_exact_origin_post(self):
        for method,url in (("get","/search"),("post","https://other.test/login")):
            markup=f'<form method="{method}" action="{url}"><input type=password name=p><button>Send</button></form>'
            with patch("browser.fetch",return_value=Reply(markup,"https://a.test/","text/html","","","")):
                s=Session("https://a.test/","compatible",ENGINE);self.addCleanup(s.close)
                p=s.render()
                self.assertFalse(next(iter(p["controls"].values()))["login"])
                with self.assertRaises(ValueError):
                    s.click(next(r["target"] for r in p["runs"] if r["data"]=="Send"),{})
