"""Synthetic HTTPS replies through the real transport, navigation and layout code."""
from email.message import Message
import json
from pathlib import Path
import sys
import unittest
from unittest.mock import Mock, patch
from urllib.parse import quote

sys.path.insert(0,str(Path(__file__).parent))
from provider_probe import ARTICLE, PROVIDERS, probe, search_url

TOKEN = "ab"*32
LINK = "https://duckduckgo.com/l/?uddg=" + quote(ARTICLE,safe="") + "&rut=" + TOKEN
HIT = f'<h2><a href="{ARTICLE}">Bibliotek - Trelleborgs kommun</a></h2>'
ARTICLE_BODY = "<title>Bibliotek - Trelleborgs kommun</title><h1>Bibliotek</h1><p>Anderslöv och bokbuss</p>"


def reply(html,status=200,**headers):
    fields = Message()
    fields["Content-Type"]="text/html"
    for key,value in headers.items():
        fields[key]=value
    response=Mock(status=status,headers=fields,length=None)
    response.getheader.side_effect=fields.get
    response.read1.side_effect=[html.encode(),b""]
    return Mock(),response,"X25519","TLSv1.3","TLS_AES_128_GCM_SHA256"


class Providers(unittest.TestCase):
    def simulate(self,*replies,provider="DuckDuckGo"):
        with patch("transport.context",return_value=object()),patch("transport._exchange",side_effect=replies) as send:
            result = probe(provider)
        self.assertEqual(send.call_count,len(replies))
        self.assertNotIn(TOKEN,json.dumps(result))
        self.assertNotIn("https:",json.dumps(result))
        for call in send.call_args_list:
            self.assertEqual(call.args[3:5],("GET",None))
            self.assertNotIn("Cookie",call.args[5])
        return result

    def test_exact_locked_query_and_return(self):
        for provider,base in PROVIDERS.items():
            self.assertEqual(search_url(provider),base+"bibliotek%20i%20Trelleborg")
            result=self.simulate(reply(HIT),reply(ARTICLE_BODY),reply(HIT),provider=provider)
            self.assertTrue(result["passed"])
            self.assertEqual(list(result["stages_ms"]),["search","article","back"])

    def test_explicit_intermediate_and_policy(self):
        redirect='<noscript><meta http-equiv=refresh content="0;url='+ARTICLE+'"></noscript>'
        hit=HIT.replace(ARTICLE,LINK)
        self.assertTrue(self.simulate(reply(hit),reply(redirect),reply(ARTICLE_BODY),reply(hit))["passed"])
        for intermediate in (reply(redirect,**{"Content-Security-Policy":"sandbox"}),
                             reply(redirect.replace(ARTICLE,"https://other.invalid/")),reply(redirect+"<p>Wait</p>")):
            self.assertEqual(self.simulate(reply(hit),intermediate)["outcome"],"no_verified_continuation")

    def test_no_navigation_from_untrusted_links_or_menus(self):
        for html in ("<nav>"+HIT+"</nav>", "<form>"+HIT+"</form>", "<footer>"+HIT+"</footer>",
                     HIT.replace("h2","div"), HIT.replace("https:","http:"), HIT.replace(ARTICLE,ARTICLE+"?q=token"),
                     HIT.replace(ARTICLE,LINK+"&extra=1"), HIT.replace(ARTICLE,LINK.replace("www.","wrong."))):
            self.assertEqual(self.simulate(reply(html))["outcome"],"no_verified_result")
        self.assertFalse(self.simulate(reply(HIT.replace(ARTICLE,LINK)),provider="Google")["passed"])

    def test_stop_at_challenge_error_or_redirect(self):
        for status in (200,202,403):
            result=self.simulate(reply(HIT+"<p>Verify you are human</p>",status))
            self.assertEqual(result["outcome"],"verification_or_automation_block")
            self.assertEqual(result["httpStatus"],status)
        for status in (403,429,503):
            self.assertEqual(self.simulate(reply(HIT,status))["outcome"],"http_error")
        for location in ("https://other.invalid/",search_url("Google"),ARTICLE):
            self.assertEqual(self.simulate(reply("",302,Location=location))["outcome"],"redirect_not_followed")

    def test_requires_content_and_same_result_on_back(self):
        for html in (ARTICLE_BODY.replace("h1","div"),ARTICLE_BODY.replace("bokbuss","")):
            self.assertEqual(self.simulate(reply(HIT),reply(html))["outcome"],"wrong_content")
        for end in (reply("No results"),reply(HIT,429),reply("<p>Captcha</p>"+HIT)):
            result=self.simulate(reply(HIT),reply(ARTICLE_BODY),end)
            self.assertFalse(result["passed"])
            self.assertEqual(result["failed_stage"],"back")

    def test_suggestion_or_landmark_cannot_count_as_a_result_or_restored_hit(self):
        for wrapper in ('menu','div role="navigation"','div role="MENU"','div role="listbox"',
                        'div role="option"','section role="contentinfo"','div aria-hidden="true"'):
            with self.subTest(wrapper=wrapper):
                menu=f"<{wrapper}>{HIT}</{wrapper.split()[0]}>"
                result=self.simulate(reply(menu))
                self.assertEqual(result["outcome"],"no_verified_result")
                result=self.simulate(reply(HIT),reply(ARTICLE_BODY),reply(menu))
                self.assertEqual((result["outcome"],result["failed_stage"]),("no_verified_result","back"))

    def test_unrelated_chrome_cannot_verify_article(self):
        for article in (ARTICLE_BODY.replace("<h1>","<nav><h1>").replace("</h1>","</h1></nav>"),
                        ARTICLE_BODY.replace("bokbuss",'<span role="navigation">bokbuss</span>'),
                        ARTICLE_BODY.replace("Anderslöv",'<button>Anderslöv</button>')):
            with self.subTest(article=article):
                result=self.simulate(reply(HIT),reply(article))
                self.assertEqual((result["outcome"],result["failed_stage"]),("wrong_content","article"))
        article=ARTICLE_BODY.replace("<h1>","<header><h1>").replace("</h1>","</h1></header>")
        self.assertTrue(self.simulate(reply(HIT),reply(article),reply(HIT))["passed"])

    def test_verification_stops_before_following_split_text(self):
        for notice in ("Veri<strong>fy you</strong> are human","VERIFY\n you&nbsp;are human",
                       "Verifie<span>ra att</span> du är människa", "CAP<b>TCH</b>A"):
            with self.subTest(notice=notice):
                result=self.simulate(reply("<p>"+notice+"</p>"+HIT))
                self.assertEqual(result["outcome"],"verification_or_automation_block")
                self.assertEqual(list(result["stages_ms"]),["search"])

    def test_no_script_subresource_or_retry(self):
        html = '<script>fetch("/data")</script><img src="/image"><link rel="stylesheet" href="/style">'
        result=self.simulate(reply(html+HIT),TimeoutError("secret"))
        self.assertEqual(result["outcome"],"TimeoutError")
        self.assertEqual(result["failed_stage"],"article")
        self.assertEqual(result["httpStatus"],0)
        self.assertNotIn("secret",json.dumps(result))


if __name__=="__main__":
    unittest.main()
