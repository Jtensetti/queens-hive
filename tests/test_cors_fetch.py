"""Credentialless CORS Fetch, preflight and document-origin boundaries."""
import gzip
import json
import os
from pathlib import Path
import shutil
import ssl
import subprocess
import sys
import tempfile
import threading
import unittest
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from session_cookies import Cookies, site_key
from transport import _cors_unsafe_headers, fetch, origin

ENGINE=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))


class Api(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def record(self,body=b""):
        self.server.calls.append(dict(method=self.command,path=self.path,body=body,
            origin=self.headers.get("Origin"),cookie=self.headers.get("Cookie"),
            search_key=self.headers.get("X-Search-API-Key"),
            authorization=self.headers.get("Authorization"),content_type=self.headers.get("Content-Type"),
            request_method=self.headers.get("Access-Control-Request-Method"),
            request_headers=self.headers.get("Access-Control-Request-Headers")))

    def cors(self):
        for value in self.server.allow_origins:
            self.send_header("Access-Control-Allow-Origin",value)
        if self.server.allow_headers is not None:
            self.send_header("Access-Control-Allow-Headers",self.server.allow_headers)
        if self.server.allow_methods is not None:
            self.send_header("Access-Control-Allow-Methods",self.server.allow_methods)

    def do_OPTIONS(self):
        self.record()
        if self.server.preflight_redirect:
            self.send_response(307)
            self.send_header("Location","/api/elsewhere")
        else:
            self.send_response(self.server.preflight_status)
            self.cors()
        self.send_header("Content-Length",str(len(self.server.preflight_body)))
        self.end_headers()
        self.wfile.write(self.server.preflight_body)

    def do_GET(self):
        self.record()
        segment=self.path=="/api/segment"
        stylesheet=self.path.startswith("/style") and self.path.endswith(".css")
        if self.path=="/style-redirect.css":
            self.send_response(302)
            self.send_header("Location","/style.css")
            if self.server.redirect_cors:
                self.cors()
            self.send_header("Content-Length","0")
            self.end_headers()
            return
        if segment:
            data=gzip.compress(self.server.segment)
        elif stylesheet:
            data=(gzip.compress(self.server.style_body) if self.server.style_encoding=="gzip"
                  else self.server.style_body)
        else:
            data=b'{"title":"Bibliotek"}'
        self.send_response(self.server.style_status if stylesheet else 200)
        self.send_header("Content-Type","video/mp4" if segment else
                         self.server.style_media if stylesheet else "application/json")
        if segment:
            self.send_header("Content-Encoding","gzip")
        elif stylesheet and self.server.style_encoding:
            self.send_header("Content-Encoding",self.server.style_encoding)
        self.cors()
        if stylesheet and self.server.style_corp is not None:
            values=(self.server.style_corp if isinstance(self.server.style_corp,tuple)
                    else (self.server.style_corp,))
            for value in values:
                self.send_header("Cross-Origin-Resource-Policy",value)
        self.send_header("Set-Cookie","api=secret; Secure; SameSite=None")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        try:
            self.wfile.write(data)
        except (BrokenPipeError,ConnectionResetError):
            # A header- or decoded-size refusal intentionally closes before
            # the fixture can finish writing its rejected representation.
            pass

    def do_POST(self):
        body=self.rfile.read(int(self.headers.get("Content-Length","0")))
        self.record(body)
        if self.path=="/api/same-redirect":
            self.send_response(303)
            self.send_header("Location","/api/simple")
            self.send_header("Content-Length","0")
            self.end_headers()
            return
        data=b'{"title":"Bibliotek","href":"/library"}'
        self.send_response(200)
        self.send_header("Content-Type","application/json")
        self.cors()
        self.send_header("Set-Cookie","api=secret; Secure; SameSite=None")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class Document(BaseHTTPRequestHandler):
    def log_message(self,*args):
        pass

    def do_GET(self):
        api=self.server.api+"/api/search"
        phase_sources={
            "/phase-init.js":('window.term="bibliotek";',772819),
            "/phase-search.js":('window.searchReady=window.term==="bibliotek";',342171),
            "/phase-results.js":(f'''document.querySelector("button").addEventListener("click",async()=>{{
              const paragraph=document.querySelector("p");
              try {{
                if (!window.searchReady) throw new Error("not ready");
                const response=await fetch({json.dumps(api)},{{method:"POST",credentials:"same-origin",
                  headers:{{Accept:"application/json",Authorization:"SiteKey public",
                           "Content-Type":"application/json; charset=UTF-8"}},
                  body:JSON.stringify({{q:window.term}})}});
                const result=await response.json();
                const hit=document.createElement("a");
                hit.href=result.href; hit.textContent=result.title;
                paragraph.textContent=""; paragraph.appendChild(hit);
              }} catch (_) {{ paragraph.textContent="blocked"; }}
            }});''',757896),
        }
        if self.path in phase_sources:
            source,size=phase_sources[self.path]
            data=source.encode("ascii").ljust(size,b" ")
            self.send_response(200)
            self.send_header("Content-Type","text/javascript; charset=utf-8")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path=="/phase-budget":
            data=('''<button type="button">Sök</button><p>waiting</p>
                <script src="/phase-init.js"></script>
                <script defer src="/phase-search.js"></script>
                <script defer src="/phase-results.js"></script>''').encode()
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Security-Policy",
                             f"script-src 'self'; connect-src {self.server.api}/api/")
            self.send_header("Set-Cookie","doc=one; Secure; SameSite=None")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path=="/style-page":
            sheet=self.server.api+self.server.style_path
            data=(f'''<link rel="stylesheet" href="{sheet}">
                <main class="tile">Measured</main>
                <script nonce="Y29kZQ==">
                document.addEventListener("DOMContentLoaded",()=>{{
                  document.title=String(document.querySelector("main").offsetWidth)+
                    "/"+typeof document.styleSheets;
                }});
                </script>''').encode()
            self.send_response(200)
            self.send_header("Content-Type","text/html; charset=utf-8")
            self.send_header("Content-Security-Policy",
                             f"script-src 'nonce-Y29kZQ=='; {self.server.style_csp}")
            self.send_header("Set-Cookie","doc=one; Secure; SameSite=None")
            self.send_header("Content-Length",str(len(data)))
            self.end_headers()
            self.wfile.write(data)
            return
        if self.path=="/bytes":
            script='''(async()=>{
                const url=API+"/api/segment", p=document.querySelector("p");
                try {
                    const r=await fetch(url);
                    const mirror=r.clone();
                    const streamed=r.clone(), chunks=[];
                    let optionRead=false;
                    try {
                        streamed.body.values.call({getReader(){throw new Error()}},{
                            get preventCancel(){optionRead=true; return false}
                        });
                        throw new Error();
                    } catch(e) {
                        if(!(e instanceof TypeError) || optionRead) throw e;
                    }
                    for await (const chunk of streamed.body) chunks.push(chunk);
                    if(!streamed.bodyUsed || streamed.body.locked || chunks.length>1) throw new Error();
                    if(mirror.headers===r.headers || mirror.headers.get("content-type")!=="video/mp4" ||
                       mirror.headers.has("set-cookie") || mirror.url!==url || mirror.status!==200 ||
                       mirror.redirected!==false || mirror.bodyUsed || r.bodyUsed) throw new Error();
                    const pending=r.arrayBuffer(), used=r.bodyUsed;
                    try { r.clone(); throw new Error() } catch(e) { if(!(e instanceof TypeError)) throw e }
                    if(mirror.bodyUsed) throw new Error();
                    const mirrored=await mirror.arrayBuffer();
                    if ((chunks[0]?.toHex() ?? "")!==new Uint8Array(mirrored).toHex()) throw new Error();
                    const second=await r.text().then(()=>false,e=>e instanceof TypeError);
                    const data=await pending;
                    if(!mirror.bodyUsed || new Uint8Array(mirrored).toHex()!==new Uint8Array(data).toHex()) throw new Error();
                    const copy=await new Response(data).arrayBuffer();
                    if(new Uint8Array(copy).toHex()!==new Uint8Array(data).toHex()) throw new Error();
                    const request=new XMLHttpRequest();
                    request.open("GET",url); request.responseType="arraybuffer";
                    request.onload=()=>{
                        let blocked=false;
                        try { request.responseText } catch(e) { blocked=e.name==="InvalidStateError" }
                        p.textContent=[used,second,blocked,data instanceof ArrayBuffer,
                            new Uint8Array(data).toHex(),new Uint8Array(request.response).toHex()].join("/");
                    };
                    request.send();
                } catch(e) { p.textContent="failed" }
            })()'''.replace("API",json.dumps(self.server.api))
        elif self.path=="/binary-limit":
            script='''(async()=>{
                const url=API+"/api/segment", p=document.querySelector("p");
                const xhr=type=>new Promise(resolve=>{
                    const r=new XMLHttpRequest();
                    r.open("GET",url); r.responseType=type;
                    r.onload=()=>resolve(r.response.byteLength);
                    r.onerror=()=>resolve("error-"+r.status);
                    r.send();
                });
                try {
                    const data=new Uint8Array(await (await fetch(url)).arrayBuffer());
                    const r=await fetch(url);
                    const mirror=r.clone();
                    const reader=r.clone().body.getReader();
                    const first=await reader.read();
                    if(first.value.length!==data.length || !(await reader.read()).done) throw new Error();
                    const denied=await r.text().then(()=>false,e=>e instanceof TypeError);
                    if(!await mirror.text().then(()=>false,e=>e instanceof TypeError)) throw new Error();
                    p.textContent=[data.length,data[0],data.at(-1),denied,r.bodyUsed,
                        await xhr("arraybuffer"),await xhr("text")].join("/");
                } catch(e) { p.textContent="failed" }
            })()'''.replace("API",json.dumps(self.server.api))
        elif self.path=="/views":
            script=r'''(async()=>{
                const bytes=Uint8Array.of(7,0,255,128,9);
                const slice=bytes.subarray(1,4);
                Object.defineProperties(slice,{byteOffset:{value:0},byteLength:{value:5}});
                const response=new Response(slice);
                const view=new Response(new DataView(bytes.buffer,1,3));
                const whole=new Response(bytes.buffer);
                const twin=view.clone();
                bytes.fill(1);
                new Uint8Array(await twin.arrayBuffer()).fill(0);
                try { Response.prototype.clone.call({}); throw new Error() }
                catch(e) { if(!(e instanceof TypeError)) throw e }
                const text=await new Response(Uint8Array.of(239,187,191,195,165,226,130,65)).text();
                const decoded=await response.text();
                const hex=async r=>new Uint8Array(await r.arrayBuffer()).toHex();
                document.querySelector("p").textContent=[
                    await hex(view),await hex(whole),text,decoded==="\0\ufffd\ufffd",
                    await response.arrayBuffer().then(()=>false,e=>e instanceof TypeError)
                ].join("/");
            })()'''
        elif self.path=="/key":
            script=f'''(()=>{{
                const request=new XMLHttpRequest();
                request.open("GET",{json.dumps(api)});
                request.setRequestHeader("Accept","application/json");
                request.setRequestHeader("X-Search-API-Key","sample");
                request.onload=()=>document.querySelector("p").textContent=JSON.parse(request.responseText).title;
                request.onerror=()=>document.querySelector("p").textContent="blocked";
                request.send();
            }})()'''
        elif self.path=="/xhr":
            script=f'''(()=>{{
              const states=[], request=new XMLHttpRequest();
              const key=btoa("3180:14493:SearchKey");
              request.onreadystatechange=()=>states.push(request.readyState);
              request.open("POST",{json.dumps(api)});
              request.responseType="json";
              request.setRequestHeader("Accept","application/json");
              request.setRequestHeader("Authorization","SiteKey "+key);
              request.setRequestHeader("Content-Type","application/json; charset=UTF-8");
              request.onload=()=>document.querySelector("p").textContent=
                [request.response.title,request.status,states.join("")].join("/");
              request.onloadend=()=>document.querySelector("p").textContent+="/end";
              request.onerror=()=>document.querySelector("p").textContent="blocked";
              request.send(JSON.stringify({{q:"bibliotek"}}));
            }})()'''
        elif self.path=="/xhr-text":
            script=f'''(()=>{{
              const request=new XMLHttpRequest();
              request.open("POST",{json.dumps(api)});
              request.setRequestHeader("Accept","application/json");
              request.setRequestHeader("Content-Type","text/plain; charset=UTF-8");
              request.onload=()=>document.querySelector("p").textContent=
                JSON.parse(request.responseText).title;
              request.onerror=()=>document.querySelector("p").textContent="blocked";
              request.send(JSON.stringify({{q:"bibliotek"}}));
            }})()'''
        elif self.path=="/xhr-text-parameters":
            script='''(()=>{
              const values=["text/plain; charset=iso-8859-1","text/plain; profile=search",
                "text/plain"+" ".repeat(120)+";charset=UTF-8"];
              const rejected=values.every(value=>{
                const request=new XMLHttpRequest();
                request.open("POST","/unused");
                try { request.setRequestHeader("Content-Type",value); return false }
                catch (_) { return true }
              });
              document.querySelector("p").textContent=rejected ? "blocked" : "allowed";
            })()'''
        elif self.path=="/xhr-credentials":
            script=f'''(()=>{{
              const request=new XMLHttpRequest();
              request.open("GET",{json.dumps(api)});
              request.withCredentials=true;
              request.onload=()=>document.querySelector("p").textContent="bad-load";
              request.onerror=()=>document.querySelector("p").textContent=
                [request.status,request.readyState].join("/");
              request.send();
            }})()'''
        else:
            script=f'''(async()=>{{
          try {{
            const response=await fetch({json.dumps(api)},{{method:"POST",credentials:"same-origin",
              headers:{{Accept:"application/json",Authorization:"SiteKey public",
                       "Content-Type":"application/json; charset=UTF-8"}},
              body:JSON.stringify({{q:"bibliotek"}})}});
            document.querySelector("p").textContent=(await response.json()).title;
          }} catch (_) {{ document.querySelector("p").textContent="blocked"; }}
        }})()'''
        data=(f'<p>loading</p><script nonce="Y29kZQ==">{script}</script>').encode()
        self.send_response(200)
        self.send_header("Content-Type","text/html; charset=utf-8")
        self.send_header("Content-Security-Policy",
                         f"script-src 'nonce-Y29kZQ=='; connect-src {self.server.api}/api/")
        self.send_header("Set-Cookie","doc=one; Secure; SameSite=None")
        self.send_header("Content-Length",str(len(data)))
        self.end_headers()
        self.wfile.write(data)


class CorsFetch(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.temp=tempfile.TemporaryDirectory()
        cls.addClassCleanup(cls.temp.cleanup)
        cls.cert,cls.key=[str(Path(cls.temp.name)/name) for name in ("site.pem","key.pem")]
        openssl=os.environ.get("OPENSSL_BIN") or shutil.which("openssl")
        subprocess.run([openssl,"req","-x509","-nodes","-newkey","rsa:2048","-keyout",cls.key,
                        "-out",cls.cert,"-subj","/CN=localhost","-days","1",
                        "-addext","subjectAltName=DNS:localhost","-addext","basicConstraints=critical,CA:TRUE"],
                       check=True,capture_output=True)

    def tls(self,server):
        context=ssl.SSLContext(ssl.PROTOCOL_TLS_SERVER)
        context.minimum_version=context.maximum_version=ssl.TLSVersion.TLSv1_3
        context.set_groups("SecP384r1MLKEM1024")
        context.load_cert_chain(self.cert,self.key)
        server.socket=context.wrap_socket(server.socket,server_side=True)

    def servers(self):
        api=ThreadingHTTPServer(("127.0.0.1",0),Api)
        self.tls(api)
        api.calls=[]; api.allow_origins=[]; api.allow_headers="authorization, content-type"
        api.allow_methods="POST"; api.preflight_status=204; api.preflight_redirect=False
        api.preflight_body=b""
        api.style_body=b'.tile{width:93px}'
        api.style_media="text/css"
        api.style_status=200
        api.style_corp=None
        api.style_encoding=None
        api.redirect_cors=True
        api_url=f"https://localhost:{api.server_port}"
        document=ThreadingHTTPServer(("127.0.0.1",0),Document)
        self.tls(document)
        doc_url=f"https://localhost:{document.server_port}"
        document.api=api_url
        document.style_path="/style.css"
        document.style_csp=f"style-src 'unsafe-inline' {api_url}"
        api.allow_origins=[doc_url]
        threads=[threading.Thread(target=server.serve_forever,daemon=True) for server in (api,document)]
        for thread in threads: thread.start()
        def stop():
            for server in (api,document): server.shutdown(); server.server_close()
            for thread in threads: thread.join(3)
        self.addCleanup(stop)
        return api,api_url,document,doc_url

    def test_response_copies_only_the_view_at_construction(self):
        api,_,_,doc=self.servers()
        page=Session(doc+"/views","strict",ENGINE,cafile=self.cert)
        self.addCleanup(page.close)
        self.assertIn("00ff80/0700ff8009/å\ufffdA/true/true",[r["data"] for r in page.render()["runs"]])
        self.assertEqual(api.calls,[])

    def test_cross_origin_stylesheet_is_credentialless_and_server_granted(self):
        api,api_url,document,doc=self.servers()
        jar=Cookies()
        page=Session(doc+"/style-page","strict",ENGINE,cafile=self.cert,jar=jar)
        self.addCleanup(page.close)
        self.assertEqual(page.render()["title"],"93/undefined")
        call,=api.calls
        self.assertEqual((call["path"],call["origin"],call["cookie"]),
                         ("/style.css",doc,None))
        self.assertEqual(jar.header(api_url+"/style.css","GET"),"")
        self.assertEqual(page.style_resources,
                         {"initial":1,"ready":1,"admitted":1,"loaded":1,"failed":0})

        # Missing, wrong and ambiguous ACAO grants all fail closed.
        for origins in ([],["null"],["https://wrong.test"],[doc,"*"]):
            with self.subTest(origins=origins):
                api.calls.clear()
                api.allow_origins=origins
                denied=Session(doc+"/style-page","strict",ENGINE,cafile=self.cert,jar=jar)
                self.addCleanup(denied.close)
                self.assertNotEqual(denied.render()["title"].split("/",1)[0],"93")
                self.assertEqual(denied.style_resources,
                                 {"initial":1,"ready":1,"admitted":1,"loaded":0,"failed":1})
                refused,=api.calls
                self.assertEqual((refused["origin"],refused["cookie"]),(doc,None))

        # A redirect must carry its own CORS grant, independently of the final
        # response. The resource also stays on the exact stylesheet origin.
        api.calls.clear()
        api.allow_origins=[doc]
        api.redirect_cors=False
        document.style_path="/style-redirect.css"
        redirected=Session(doc+"/style-page","strict",ENGINE,cafile=self.cert,jar=jar)
        self.addCleanup(redirected.close)
        self.assertEqual(redirected.style_resources["loaded"],0)
        self.assertEqual([call["path"] for call in api.calls],["/style-redirect.css"])

        # CSP denies the URL before a stylesheet request, even when the server
        # would have granted anonymous CORS.
        api.calls.clear()
        document.style_path="/style.css"
        document.style_csp="style-src 'unsafe-inline' 'self'"
        blocked=Session(doc+"/style-page","strict",ENGINE,cafile=self.cert,jar=jar)
        self.addCleanup(blocked.close)
        self.assertEqual(blocked.style_resources["loaded"],0)
        self.assertEqual(api.calls,[])

    def test_cross_origin_stylesheet_keeps_mime_status_and_corp_gates(self):
        api,_,_,doc=self.servers()
        cases=(
            ("mime",dict(style_media="application/json")),
            ("status",dict(style_status=206)),
            ("empty-status",dict(style_status=204)),
            ("error-status",dict(style_status=404)),
            ("corp",dict(style_corp="same-origin")),
            ("ambiguous-corp",dict(style_corp=("cross-origin","cross-origin"))),
            ("file",dict(style_body=b"x"*(1024*1024+1))),
            ("gzip-file",dict(style_body=b"x"*(1024*1024+1),style_encoding="gzip")),
        )
        defaults={"style_media":"text/css","style_status":200,"style_corp":None,
                  "style_body":b'.tile{width:93px}',"style_encoding":None}
        for name,changes in cases:
            with self.subTest(gate=name):
                for key,value in changes.items():
                    setattr(api,key,value)
                page=Session(doc+"/style-page","strict",ENGINE,cafile=self.cert)
                self.addCleanup(page.close)
                self.assertEqual(page.style_resources["loaded"],0)
                for key in changes:
                    setattr(api,key,defaults[key])

    def test_binary_fetch_and_xhr_preserve_gzip_bytes_and_cors(self):
        api,_,_,doc=self.servers()
        binary=b"\xef\xbb\xbf\x00\x00\x00\x10moof\xff\x80\x00\xc3\xa5"
        for data in (binary,b"\xef\xbb\xbfok","å🍯".encode(),b""):
            api.segment=data
            page=Session(doc+"/bytes","strict",ENGINE,cafile=self.cert,jar=Cookies())
            self.addCleanup(page.close)
            expected="true/true/true/true/"+"/".join([data.hex()]*2)
            self.assertIn(expected,[r["data"] for r in page.render()["runs"]])
            self.assertEqual(page.fetch_bytes,2*len(gzip.compress(data)))
        self.assertEqual([call["cookie"] for call in api.calls],[None]*8)
        for data,origins in ((binary,[]),(b"x"*(256*1024+1),[doc])):
            api.segment,api.allow_origins=data,origins
            denied=Session(doc+"/bytes","strict",ENGINE,cafile=self.cert)
            self.addCleanup(denied.close)
            self.assertIn("failed",[r["data"] for r in denied.render()["runs"]])
        self.assertEqual(len(api.calls),10)

    def test_binary_limit_charges_bytes_without_delivering_oversize_replacement_text(self):
        api,_,_,doc=self.servers()
        limit=256*1024
        api.segment=b"\xff"*limit
        page=Session(doc+"/binary-limit","strict",ENGINE,cafile=self.cert)
        self.addCleanup(page.close)
        expected=f"{limit}/255/255/true/true/{limit}/error-0"
        self.assertIn(expected,[r["data"] for r in page.render()["runs"]])
        self.assertEqual(page.fetch_bytes,4*limit)
        self.assertEqual(len(api.calls),4)

    def test_json_authorization_preflight_and_response_in_one_realm(self):
        api,api_url,_,doc_url=self.servers()
        jar=Cookies()
        session=Session(doc_url+"/","strict",ENGINE,cafile=self.cert,jar=jar)
        self.addCleanup(session.close)
        self.assertIn("Bibliotek",[run["data"] for run in session.render()["runs"]])
        self.assertEqual([call["method"] for call in api.calls],["OPTIONS","POST"])
        preflight,post=api.calls
        self.assertEqual((preflight["origin"],preflight["request_method"],preflight["request_headers"]),
                         (doc_url,"POST","authorization, content-type"))
        self.assertIsNone(preflight["cookie"])
        self.assertIsNone(preflight["authorization"])
        self.assertEqual((post["origin"],post["authorization"],post["content_type"],post["body"]),
                         (doc_url,"SiteKey public","application/json;charset=UTF-8",b'{"q":"bibliotek"}'))
        self.assertIsNone(post["cookie"])
        self.assertFalse(any(key[0]==site_key(api_url) for key in jar.rows))

    def test_lund_sized_script_phases_reach_a_tls_cors_search_result(self):
        api,_,_,doc_url=self.servers()
        session=Session(doc_url+"/phase-budget","strict",ENGINE,cafile=self.cert,jar=Cookies())
        self.addCleanup(session.close)
        before=session.render()
        self.assertIsNone(session.script_source_limit)
        self.assertEqual([row.get("status") for row in session.script_loads],[200,200,200])
        self.assertEqual(api.calls,[])
        self.assertIn("waiting",[run["data"] for run in before["runs"]])
        button=next(ref for ref,name,_,_ in session.tree.dom if name=="button")
        after=session.click(button)
        self.assertEqual(after["scriptErrors"],0)
        self.assertEqual([call["method"] for call in api.calls],["OPTIONS","POST"])
        preflight,post=api.calls
        self.assertEqual((preflight["origin"],preflight["request_method"],preflight["request_headers"]),
                         (doc_url,"POST","authorization, content-type"))
        self.assertIsNone(preflight["authorization"])
        self.assertEqual((post["authorization"],post["content_type"],post["body"]),
                         ("SiteKey public","application/json;charset=UTF-8",b'{"q":"bibliotek"}'))
        self.assertIn(("Bibliotek",doc_url+"/library"),
                      [(run["data"],run["href"]) for run in after["runs"] if run["href"]])
        observation,=session.fetch_observations
        self.assertEqual({key:observation[key] for key in (
            "status","method","origin_relation","request_headers","has_body",
            "response_type","response_size","redirected")},{
                "status":200,"method":"POST","origin_relation":"cross-origin",
                "request_headers":["accept","authorization","content-type"],
                "has_body":True,"response_type":"json","response_size":"1-1024",
                "redirected":False,
            })
        self.assertNotIn("SiteKey",repr(observation))
        self.assertNotIn(api.calls[1]["path"],repr(observation))

    def test_lund_sized_script_phases_cannot_bypass_a_refused_preflight(self):
        api,_,_,doc_url=self.servers()
        api.allow_headers="content-type"
        session=Session(doc_url+"/phase-budget","strict",ENGINE,cafile=self.cert,jar=Cookies())
        self.addCleanup(session.close)
        before=session.render()
        self.assertIsNone(session.script_source_limit)
        self.assertEqual([row.get("status") for row in session.script_loads],[200,200,200])
        self.assertEqual(api.calls,[])
        button=next(ref for ref,name,_,_ in session.tree.dom if name=="button")
        after=session.click(button)
        self.assertEqual(after["scriptErrors"],0)
        self.assertEqual([call["method"] for call in api.calls],["OPTIONS"])
        self.assertIsNone(api.calls[0]["authorization"])
        self.assertIn("blocked",[run["data"] for run in after["runs"]])
        self.assertFalse(any(run["href"] for run in after["runs"]))

    def test_async_xhr_reuses_the_same_cors_queue_and_json_response(self):
        api,_,_,doc_url=self.servers()
        session=Session(doc_url+"/xhr","strict",ENGINE,cafile=self.cert,jar=Cookies())
        self.addCleanup(session.close)
        self.assertIn("Bibliotek/200/1234/end",[run["data"] for run in session.render()["runs"]])
        self.assertEqual([call["method"] for call in api.calls],["OPTIONS","POST"])
        self.assertEqual(api.calls[1]["authorization"],
                         "SiteKey MzE4MDoxNDQ5MzpTZWFyY2hLZXk=")

    def test_api_key_stays_out_of_preflight_and_requires_cors(self):
        api,_,_,doc_url=self.servers()
        for allowed,expected in [("X-Search-API-Key","Bibliotek"),("Content-Type","blocked")]:
            with self.subTest(allowed=allowed):
                api.calls.clear()
                api.allow_headers=allowed
                session=Session(doc_url+"/key","strict",ENGINE,cafile=self.cert,jar=Cookies())
                self.addCleanup(session.close)
                self.assertIn(expected,[r["data"] for r in session.render()["runs"]])
                self.assertEqual([r["method"] for r in api.calls],
                                 ["OPTIONS","GET"] if expected=="Bibliotek" else ["OPTIONS"])
                self.assertEqual(api.calls[0]["request_headers"],"x-search-api-key")
                self.assertIsNone(api.calls[0]["search_key"])
                self.assertTrue(all(c["cookie"] is None for c in api.calls))
                if expected=="Bibliotek":
                    self.assertEqual(api.calls[1]["search_key"],"sample")
                    observation,=session.fetch_observations
                    self.assertEqual(observation["request_headers"],["accept","api-key"])
                    self.assertNotIn("search",repr(observation))
                self.assertNotIn("sample",json.dumps(session.fetch_observations))

    def test_api_key_header_grammar_and_redirect_boundaries(self):
        api,url,_,doc_url=self.servers()
        opts=dict(cafile=self.cert,media_types=("*/*",),fetch_api=True,
                  within=origin(url),document_origin=doc_url)
        for invalid in ("x-anything","x-api-key\n","x--api-key","x-"+"a"*33+"-api-key",
                        "x-forwarded-for","cookie","proxy-authorization"):
            with self.subTest(name=invalid), self.assertRaises(ValueError):
                fetch(url+"/api/search","strict",request_headers={invalid:"sample"},**opts)
        self.assertEqual(api.calls,[])
        api.allow_headers="X-API-Key"
        with self.assertRaisesRegex(ValueError,"(?i)redirect"):
            fetch(url+"/api/same-redirect","strict",request_headers={"x-api-key":"sample"},
                  request_method="POST",body=b"",**opts)
        self.assertEqual([c["method"] for c in api.calls],["OPTIONS","POST"])
        self.assertEqual(api.calls[0]["request_headers"],"x-api-key")
        api.calls.clear()
        opts["document_origin"]=url
        with self.assertRaisesRegex(ValueError,"(?i)redirect"):
            fetch(url+"/api/same-redirect","strict",request_headers={"x-api-key":"sample"},
                  request_method="POST",body=b"",**opts)
        self.assertEqual([c["method"] for c in api.calls],["POST"])

    def test_safelisted_text_plain_xhr_posts_without_preflight(self):
        api,_,_,doc_url=self.servers()
        session=Session(doc_url+"/xhr-text","strict",ENGINE,cafile=self.cert,jar=Cookies())
        self.addCleanup(session.close)
        self.assertIn("Bibliotek",[run["data"] for run in session.render()["runs"]])
        self.assertEqual([call["method"] for call in api.calls],["POST"])
        post=api.calls[0]
        self.assertEqual((post["origin"],post["content_type"],post["body"]),
                         (doc_url,"text/plain;charset=UTF-8",b'{"q":"bibliotek"}'))

    def test_text_plain_keeps_a_narrow_content_type_grammar(self):
        api,api_url,_,doc_url=self.servers()
        session=Session(doc_url+"/xhr-text-parameters","strict",ENGINE,cafile=self.cert,jar=Cookies())
        self.addCleanup(session.close)
        self.assertIn("blocked",[run["data"] for run in session.render()["runs"]])
        self.assertEqual(api.calls,[])
        values=("text/plain; charset=iso-8859-1", "text/plain; profile=search",
                "text/plain"+" "*120+";charset=UTF-8")
        for value in values:
            with self.assertRaisesRegex(ValueError,"content type"):
                fetch(api_url+"/api/search","strict",self.cert,within=origin(api_url),
                      fetch_api=True,media_types=("*/*",),request_method="POST",body=b'{}',
                      request_headers={"content-type":value},document_origin=doc_url,
                      deadline=__import__("time").monotonic()+3)
        self.assertIn("content-type",_cors_unsafe_headers({"content-type":values[-1]}))

    def test_cross_origin_xhr_credentials_fail_before_api_network(self):
        api,_,_,doc_url=self.servers()
        session=Session(doc_url+"/xhr-credentials","strict",ENGINE,cafile=self.cert,jar=Cookies())
        self.addCleanup(session.close)
        self.assertIn("0/4",[run["data"] for run in session.render()["runs"]])
        self.assertEqual(api.calls,[])

    def test_refused_preflight_never_sends_actual_request(self):
        api,api_url,_,doc_url=self.servers()
        api.allow_headers="content-type"
        with self.assertRaisesRegex(ValueError,"headers were refused"):
            fetch(api_url+"/api/search","strict",self.cert,within=origin(api_url),fetch_api=True,media_types=("*/*",),
                  request_method="POST",body=b'{}',request_headers={
                      "authorization":"SiteKey public","content-type":"application/json"},
                  document_origin=doc_url,deadline=__import__("time").monotonic()+3)
        self.assertEqual([call["method"] for call in api.calls],["OPTIONS"])

    def test_redirected_preflight_and_ambiguous_origin_fail_closed(self):
        api,api_url,_,doc_url=self.servers()
        api.preflight_redirect=True
        with self.assertRaisesRegex(ValueError,"Redirect"):
            fetch(api_url+"/api/search","strict",self.cert,within=origin(api_url),fetch_api=True,media_types=("*/*",),
                  request_method="GET",request_headers={"authorization":"SiteKey public"},
                  document_origin=doc_url,deadline=__import__("time").monotonic()+3)
        self.assertEqual([call["method"] for call in api.calls],["OPTIONS"])
        api.calls.clear(); api.preflight_redirect=False; api.allow_origins=[doc_url,"*"]
        with self.assertRaisesRegex(ValueError,"CORS response"):
            fetch(api_url+"/api/simple","strict",self.cert,within=origin(api_url),fetch_api=True,media_types=("*/*",),
                  request_method="GET",request_headers={"accept":"application/json"},
                  document_origin=doc_url,deadline=__import__("time").monotonic()+3)
        self.assertEqual([call["method"] for call in api.calls],["GET"])

    def test_wildcard_allows_only_anonymous_simple_response(self):
        api,api_url,_,doc_url=self.servers()
        api.allow_origins=["*"]
        reply=fetch(api_url+"/api/simple","strict",self.cert,within=origin(api_url),fetch_api=True,media_types=("*/*",),
                    request_method="GET",request_headers={"accept":"application/json"},
                    document_origin=doc_url,deadline=__import__("time").monotonic()+3)
        self.assertEqual(json.loads(reply.body)["title"],"Bibliotek")
        self.assertEqual(api.calls[0]["origin"],doc_url)
        with self.assertRaisesRegex(ValueError,"credentials"):
            fetch(api_url+"/api/simple","strict",self.cert,within=origin(api_url),fetch_api=True,media_types=("*/*",),
                  request_method="GET",document_origin=doc_url,jar=Cookies(),
                  deadline=__import__("time").monotonic()+3)

    def test_get_content_type_is_preflighted_and_sent(self):
        api,api_url,_,doc_url=self.servers()
        api.allow_headers="content-type"
        fetch(api_url+"/api/simple","strict",self.cert,within=origin(api_url),fetch_api=True,media_types=("*/*",),
              request_method="GET",request_headers={"content-type":"application/json"},
              document_origin=doc_url,deadline=__import__("time").monotonic()+3)
        self.assertEqual([call["method"] for call in api.calls],["OPTIONS","GET"])
        self.assertEqual(api.calls[0]["request_headers"],"content-type")
        self.assertEqual(api.calls[1]["content_type"],"application/json")

    def test_post_redirect_to_get_drops_its_body_content_type(self):
        api,api_url,_,_=self.servers()
        fetch(api_url+"/api/same-redirect","strict",self.cert,within=origin(api_url),fetch_api=True,
              media_types=("*/*",),request_method="POST",body=b'{}',
              request_headers={"content-type":"application/json"},document_origin=api_url,
              deadline=__import__("time").monotonic()+3)
        self.assertEqual([call["method"] for call in api.calls],["POST","GET"])
        self.assertEqual(api.calls[0]["content_type"],"application/json")
        self.assertIsNone(api.calls[1]["content_type"])

    def test_unsafe_accept_and_preflight_body_cannot_bypass_limits(self):
        api,api_url,_,doc_url=self.servers()
        with self.assertRaisesRegex(ValueError,"headers were refused"):
            fetch(api_url+"/api/simple","strict",self.cert,within=origin(api_url),fetch_api=True,media_types=("*/*",),
                  request_method="GET",request_headers={"accept":"text/`plain"},
                  document_origin=doc_url,deadline=__import__("time").monotonic()+3)
        self.assertEqual([call["method"] for call in api.calls],["OPTIONS"])
        api.calls.clear(); api.preflight_status=200; api.preflight_body=b"x"
        with self.assertRaisesRegex(ValueError,"size limit"):
            fetch(api_url+"/api/search","strict",self.cert,within=origin(api_url),fetch_api=True,media_types=("*/*",),
                  request_method="GET",request_headers={"authorization":"SiteKey public"},
                  document_origin=doc_url,deadline=__import__("time").monotonic()+3)
        self.assertEqual([call["method"] for call in api.calls],["OPTIONS"])


if __name__=="__main__":
    unittest.main()
