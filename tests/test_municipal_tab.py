"""Visit form, hit, Back and a second hit in a fresh, disposable browser session."""
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit
import unittest

from test_access_page import response
from real_sites import complete_search, search_probe, tab_probe


class MunicipalTab(unittest.TestCase):
    def test_isolated_cookie_required_after_redirect_and_after_back(self):
        for home in ("https://town.test/","https://library.test/"):
            visits = []

            def send(key,pool,target,method,body,headers,*args):
                self.assertEqual(method,"GET")
                self.assertIsNone(body)
                visits.append((target,headers.get("Cookie")))
                if not headers.get("Cookie"):
                    reply = response(302,b"")
                    reply[1].getheader.return_value = "/"
                    reply[1].headers.add_header("Set-Cookie","sid=private; Secure; HttpOnly; Path=/")
                    return reply
                self.assertEqual(headers["Cookie"],"sid=private")
                parts = urlsplit(target)
                if parts.path=="/":
                    html = '<form><input type=search name=q></form>'
                    if parts.query:
                        word = parse_qs(parts.query)["q"][0]
                        html += f'<div part="results"><a href="/{word}">{word}</a></div>'
                else:
                    word = parts.path.strip("/")
                    html = f"<title>{word}</title><h1>{word}</h1>"
                reply = response(200,html.encode())
                reply[1].headers.replace_header("Content-Security-Policy","form-action 'self'")
                return reply

            with patch("transport._exchange",side_effect=send):
                baseline = search_probe(home)
                self.assertEqual(baseline["redirect_reason"],"limit")
                self.assertEqual(baseline["redirect_count"],6)
                self.assertEqual(visits,[("/",None)]*6)
                for _ in range(2):
                    visits.clear()
                    result = tab_probe((home,baseline))
                    self.assertTrue(complete_search(result),result)
                    self.assertEqual([item[0] for item in visits],
                                     ["/","/","/?q=bibliotek","/bibliotek","/?q=bibliotek","/?q=bygglov","/bygglov"])
                    self.assertIsNone(visits[0][1])
                    self.assertNotIn("private",repr(result))

    def test_missing_location_or_refusal_cannot_trigger_another_attempt(self):
        home = "https://town.test/"
        for status in (302,403,429):
            reply = response(status,b"Private information")
            if status==302:
                reply[1].getheader.return_value = " "
            with patch("transport._exchange",return_value=reply) as send:
                result = search_probe(home)
                if status==302:
                    self.assertEqual(result["redirect_reason"],"missing")
                    self.assertEqual(result["redirect_count"],1)
                else:
                    self.assertEqual(result["httpStatus"],status)
                self.assertIn("skipped",tab_probe((home,result)))
                send.assert_called_once()
                self.assertNotIn("Private",repr(result))

    def test_no_retry_after_search_or_uncertain_server_response(self):
        with patch("real_sites.search_probe") as send:
            for failure in ({"failed_stage":"first_results","redirect_reason":"limit"},
                            {"failed_stage":"home","network_phase":"connect"},
                            {"opened":True,"restored":True,"second":{"opened":False}},
                            {"error":"MissingSearchControl"}):
                self.assertIn("skipped",tab_probe(("https://town.test/",failure)))
            send.assert_not_called()
