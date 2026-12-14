"""Access restrictions belong to the requested document, never to a successful search."""
from email.message import Message
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from transport import fetch

ENGINE=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
START="https://example.test/search?q=test"


def response(status, content, media="text/html"):
    headers=Message()
    headers["Content-Type"]=media
    headers["Content-Security-Policy"]="default-src 'none'; form-action 'none'"
    reply=Mock(status=status, headers=headers, length=None)
    reply.getheader.return_value="identity"
    reply.read1.side_effect=[content,b""]
    return Mock(),reply,"X25519","TLSv1.3","TLS_AES_128_GCM_SHA256"


class AccessPage(unittest.TestCase):
    def test_redirected_denial_uses_response_origin_without_retry(self):
        challenge="https://verify.test/path?token=private"
        html=b'<a href="/info">Help</a><meta http-equiv=refresh content="0;url=/again">'
        for status in (403,429):
            redirect=response(302,b"")
            redirect[1].getheader.return_value=challenge
            with self.subTest(status=status),patch("transport._exchange",
                    side_effect=[redirect,response(status,html)]) as network:
                session=Session(START,"compatible",ENGINE)
                self.addCleanup(session.close)
                page=session.render()
                self.assertEqual((page["address"],page["httpStatus"]),(challenge,status))
                self.assertTrue(any(r["href"]=="https://verify.test/info" for r in page["runs"]))
                self.assertIsNone(page["continuation"])
                self.assertEqual(network.call_count,2)

    def test_denial_text_without_followup_requests(self):
        html=b"""<title>Too many requests</title>
            <link rel=stylesheet href=/style><img src=/image>
            <p>Please wait and try again later.</p><a href="/info">More information</a>
            <script>fetch('/again')</script><meta http-equiv=refresh content="0;url=/again">
            <form><input type=password name=p><button>Continue</button></form>"""
        for status in (403,429):
            with self.subTest(status=status),patch("transport._exchange",return_value=response(status,html)) as network, \
                    patch("browser.assets") as assets,patch("browser.scripts") as scripts:
                session=Session(START,"compatible",ENGINE)
                self.addCleanup(session.close)
                page=session.render()
                self.assertEqual(page["httpStatus"],status)
                self.assertEqual(page["address"],START)
                self.assertTrue(any("Please wait" in r["data"] for r in page["runs"]))
                self.assertTrue(any(r["href"]=="https://example.test/info" for r in page["runs"]))
                self.assertFalse(any(r["kind"]=="input" for r in page["runs"]))
                self.assertFalse(page["controls"] or page["interactive"] or page["continuation"])
                self.assertTrue(session.has_csp)
                with self.assertRaises(ValueError):
                    session.evaluate("fetch('/again')")
                network.assert_called_once()
                assets.assert_not_called()
                scripts.assert_not_called()

    def test_no_script_or_refresh_even_without_policy(self):
        conn,reply,*rest=response(403,b'<script>location.replace("/again")</script><meta http-equiv=refresh content="0;url=/again">')
        del reply.headers["Content-Security-Policy"]
        with patch("transport._exchange",return_value=(conn,reply,*rest)) as exchange:
            session=Session(START,"compatible",ENGINE)
            self.addCleanup(session.close)
            self.assertIsNone(session.render()["continuation"])
            self.assertIsNone(session.realm)
            exchange.assert_called_once()

    def test_plain_text_is_not_markup(self):
        with patch("transport._exchange",return_value=response(429,b'<a href="/retry">Wait</a>',"text/plain")):
            session=Session(START,"strict",ENGINE)
            self.addCleanup(session.close)
            page=session.render()
            self.assertFalse(any(r["href"] for r in page["runs"]))
            self.assertIn("Wait","".join(r["data"] for r in page["runs"]))

    def test_not_an_asset_login_or_generic_error_fallback(self):
        for status,options in ((403,{}),(429,{}),(404,{"navigation":True}),
                               (403,{"navigation":True,"body":b"a=b"}),
                               (429,{"navigation":True,"within":("example.test",443)})):
            with self.subTest(status=status,options=options),patch("transport._exchange",return_value=response(status,b"Error")):
                with self.assertRaisesRegex(ValueError,"HTTP "+str(status)):
                    fetch(START,"compatible",**options)

    def test_status_does_not_override_media_or_size_limits(self):
        for media in ("application/octet-stream","text/html"):
            with patch("transport._exchange",return_value=response(403,b"abc",media)):
                with self.assertRaisesRegex(ValueError,"Unsupported content type|size limit"):
                    fetch(START,"compatible",navigation=True,max_bytes=2)

if __name__=="__main__":
    unittest.main()
