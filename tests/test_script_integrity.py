"""Integrity checks apply separately to each already-eligible script element."""
import base64
from email.message import Message
import gzip
import hashlib
import io
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from csp import NoncePolicy
from document import Document
from script import scripts
from transport import Reply

SITE="https://library.test/"
POLICY="script-src 'nonce-Y29kZQ=='"
CODE='document.querySelector("p").textContent="Öppet";'.encode()


def sri(data, algorithm="sha384"):
    digest=hashlib.new(algorithm,data).digest()
    return algorithm+"-"+base64.b64encode(digest).decode()


def tag(integrity, url="/app.js", extra=""):
    return f'<script src="{url}" integrity="{integrity}" {extra}></script>'


def response(data, encoding="identity", media="text/javascript", status=200, location=None, corp=None):
    headers=Message()
    headers["Content-Type"]=media
    headers["Content-Encoding"]=encoding
    if location:
        headers["Location"]=location
    if corp:
        headers["Cross-Origin-Resource-Policy"]=corp
    res=Mock(status=status, headers=headers, length=None)
    res.getheader.side_effect=headers.get
    stream=io.BytesIO(data)
    res.read1.side_effect=stream.read
    return Mock(),res,"X25519","TLSv1.3","TLS_AES_128_GCM_SHA256"


class ScriptIntegrity(unittest.TestCase):
    def plan(self, markup, data=CODE, policy=None, **options):
        tree=Document(SITE)
        tree.feed(markup)
        tree.close()
        if policy:
            policy=NoncePolicy.from_headers([policy],tree)
            self.assertIsNotNone(policy)
        with patch("assets.context",return_value=object()), \
                patch("transport._exchange",side_effect=lambda *a: response(data,**options)) as get:
            result,_=scripts(tree,SITE,"compatible",None,policy=policy)
            return result,get.call_count

    def test_hash_decompressed_bytes_before_bom_and_utf8_decoding(self):
        data=b"\xef\xbb\xbf"+CODE
        zipped=gzip.compress(data)
        for expected in (data,CODE,zipped):
            with self.subTest(expected=expected[:4]):
                plan,n=self.plan(tag(sri(expected)),zipped,encoding="gzip")
                self.assertEqual(n,1)
                self.assertEqual(plan,[("s",CODE.decode())] if expected==data else [])
        self.assertEqual(self.plan(tag(sri(CODE)),CODE+b" "),([],1))
        self.assertEqual(self.plan(tag(sri(b"\xff")),b"\xff"),([],1))

    def test_strongest_metadata_per_tag_in_one_download(self):
        weak=sri(CODE,"sha256")
        good=sri(CODE,"sha512")
        bad=sri(CODE+b"X","sha512")
        markup=(tag(weak+" "+bad)+tag(bad+"\t"+good,extra='type="module"')
                +tag(sri(CODE))+tag(bad))
        self.assertEqual(self.plan(markup),([("s",CODE.decode()),("m",CODE.decode())],1))
        plain='<script src="/app.js"></script>'
        self.assertEqual(self.plan(plain+tag(bad)+tag(weak)),([("s",CODE.decode())]*2,1))

    def test_shared_url_keeps_ordinary_charset_and_requires_raw_script_bytes(self):
        latin=CODE.decode().encode("latin-1")
        markup='<script src="/app.js"></script>'+tag(sri(latin))
        self.assertEqual(self.plan(markup,latin,media="text/javascript; charset=iso-8859-1"),
                         ([("s",CODE.decode())],1))
        with patch("script.assets",side_effect=lambda refs,*a,**kw:{key:CODE.decode() for key,_ in refs}):
            self.assertEqual(self.plan(tag(sri(CODE))),([],0))

    def test_malformed_unsupported_or_inline_is_not_admitted(self):
        good=sri(CODE)
        for invalid in ("","sha384-","sha384-!!!!","sha512-YQ==",good+"?option",good+" sha1-abc",
                        good+" sha512-bad",good+"\u00a0"+good,good+" "*4096):
            with self.subTest(invalid=invalid[:12]):
                self.assertEqual(self.plan(tag(invalid)),([],0))
        self.assertEqual(self.plan(f'<script integrity="{good}">{CODE.decode()}</script>'),([],0))

    def test_no_new_origin_nonce_or_script_grants(self):
        good=sri(CODE)
        for markup in (tag(good),tag(good,extra='nonce="wrong"'),tag(good,extra='nonce="Y29kZQ==" nonce="bad"'),
                       tag(good,"https://www.library.test/app.js",'nonce="Y29kZQ=="'),
                       '<template>'+tag(good,extra='nonce="Y29kZQ=="')+'</template>'):
            with self.subTest(markup=markup):
                self.assertEqual(self.plan(markup,policy=POLICY),([],0))
        self.assertEqual(self.plan(tag(good,"https://another.test/app.js")),([],0))
        self.assertEqual(self.plan(tag(good),status=302,location="https://another.test/app.js"),([],1))

    def test_script_limits_mime_and_status(self):
        digest=sri(CODE)
        self.assertEqual(self.plan(tag(digest),media="text/html"),([],1))
        for status in (206,403):
            self.assertEqual(self.plan(tag(digest),status=status),([],1))
        large=b"x"*(384*1024+1)
        self.assertEqual(self.plan(tag(sri(large)),gzip.compress(large),encoding="gzip"),([],1))
        batch="".join(tag(digest,f"/{i}.js") for i in range(25))
        self.assertEqual(self.plan(batch),([("s",CODE.decode())]*24,24))
        self.assertEqual(self.plan(tag(digest)*65),([("s",CODE.decode())]*64,1))
        chunk=b"x"*(360*1024)
        self.assertEqual(self.plan(tag(sri(chunk))*3,chunk),([("s",chunk.decode())]*2,1))

    def test_late_external_script_survives_earlier_nonce_elements(self):
        inline="".join(f'<script nonce="Y29kZQ==">I{i}</script>' for i in range(30))
        plan,calls=self.plan(inline+tag(sri(CODE),"/late.js"),
                             policy="script-src 'nonce-Y29kZQ==' 'self'")
        self.assertEqual(plan,[("s",f"I{i}") for i in range(30)]+[("s",CODE.decode())])
        self.assertEqual(calls,1)

    def test_verified_module_executes_in_restricted_realm(self):
        markup="<p>Stängt</p>"+tag(sri(CODE),extra='nonce="Y29kZQ==" type="module"')
        reply=Reply(markup,SITE,"text/html","","","",True,(POLICY,))
        engine=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
        with patch("browser.fetch",return_value=reply), patch("assets.context",return_value=object()), \
                patch("transport._exchange",return_value=response(CODE)):
            session=Session(SITE,"compatible",engine)
        self.addCleanup(session.close)
        page=session.render()
        self.assertEqual(page["javascript"],"active")
        self.assertEqual(page["scriptErrors"],0)
        self.assertIn("Öppet",[r["data"] for r in page["runs"]])
        with self.assertRaises(ValueError):
            session.evaluate("1")
