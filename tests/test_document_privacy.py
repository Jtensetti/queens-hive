"""Private navigations must not expose network cookies or previous addresses."""
from contextlib import closing
from email.message import Message
import unittest
from unittest.mock import patch

from test_nonce_policy import ENGINE, SITE, TOKEN, reply
from browser import Session
from session_cookies import Cookies
from transport import Reply


class DocumentPrivacy(unittest.TestCase):
    def render(self, html, jar=None):
        with patch("browser.fetch",return_value=Reply(html,SITE,"text/html","","","")), \
                patch("assets.fetch") as assets, patch("media.fetch") as download, \
                closing(Session(SITE,"compatible",ENGINE,jar=jar)) as session:
            page = session.render()
            assets.assert_not_called()
            download.assert_not_called()
            return page, session.realm.failed_source_details

    def test_text_checks_before_media_selection(self):
        for check in ('document.cookie.split(";").length === 1',
                      'document.referrer.match(/^$/) !== null'):
            with self.subTest(check=check):
                html = f"""<video controls><source id="slot" type="video/mp4"></video>
                    <script>if ({check}) document.getElementById("slot").src="/clip.mp4"</script>"""
                page, failures = self.render(html)
                self.assertEqual(failures,[])
                self.assertEqual([r["videoURL"] for r in page["runs"] if r.get("videoURL")],[SITE+"clip.mp4"])

    def test_writes_neither_shadow_cookie_nor_change_host_jar(self):
        jar = Cookies()
        headers = Message()
        headers.add_header("Set-Cookie","sid=host; Secure; HttpOnly; Path=/")
        headers.add_header("Set-Cookie","pref=host; Secure; Path=/")
        jar.accept(SITE,headers)
        before = jar.header(SITE,"GET")
        self.assertIn("sid=host",before)
        self.assertIn("pref=host",before)
        page, failures = self.render("""<title>pending</title><script>
            "use strict";
            let converted = 0;
            document.cookie = {toString(){ converted++; return "sid=changed; Path=/"; }};
            let detached = document.implementation.createHTMLDocument();
            detached.cookie = "temporary=value";
            if (document.cookie === "" && detached.cookie === "" && converted === 1 &&
                !Object.hasOwn(document, "cookie") && detached.referrer === "") document.title="ok";
            </script>""",jar)
        self.assertEqual(failures,[])
        self.assertEqual(page["title"],"ok")
        self.assertEqual(jar.header(SITE,"GET"),before)

    def test_restricted_script_gets_no_referrer_and_cannot_replace_it(self):
        html = f"""<title>pending</title><script nonce="{TOKEN}">
            document.referrer="https://other.test/";
            if (document.referrer === "" && document.cookie === "") document.title="ok";
            </script>"""
        with patch("browser.fetch",return_value=reply(html)), closing(Session(SITE,"compatible",ENGINE)) as session:
            self.assertEqual(session.render()["title"],"ok")
