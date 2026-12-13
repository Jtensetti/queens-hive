"""Cookie policy regression checks using synthetic HTTPS origins and local headers."""
from email.message import Message
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
from session_cookies import Cookies


SITE = "https://example.test"


class CookiePolicy(unittest.TestCase):
    def setUp(self):
        self.jar = Cookies()

    def accept(self, *fields, url=SITE + "/login"):
        headers = Message()
        for field in fields:
            headers.add_header("Set-Cookie", field)
        self.jar.accept(url, headers)

    def test_extensions_do_not_split_or_weaken_cookies(self):
        self.accept("sid=day==; Priority=High; Secure; HttpOnly; SameSite=Strict; Path=/news",
                    'colour="blue"; Future-Flag; Secure; Path=/')
        self.assertEqual(self.jar.header(SITE + "/news", "GET"), 'sid=day==; colour="blue"')
        self.assertEqual(self.jar.header(SITE, "GET"), 'colour="blue"')
        self.jar.initiator = "https://other.test"
        self.assertEqual(self.jar.header(SITE + "/news", "GET"), 'colour="blue"')
        self.assertEqual(self.jar.header(SITE + "/news", "POST"), "")
        self.assertEqual([r["name"] for r in self.jar.drain()], ["sid", "colour"])

    def test_prefix_constraints_are_case_insensitive(self):
        self.accept("__SeCuRe-one=a", "__host-two=b; Secure",
                    "__Host-three=c; Secure; Path=/; Domain=example.test",
                    "__Host-four=d; Secure; Path=/news",
                    "__Http-five=e; Secure", "__HTTP-six=f; HttpOnly",
                    "__Host-Http-seven=g; Path=/; Secure",
                    "__HOST-HTTP-eight=h; Path=/; Secure; HttpOnly")
        self.assertEqual(self.jar.header(SITE, "GET"), "__HOST-HTTP-eight=h")
        self.assertEqual(len(self.jar.drain()), 1)

    def test_no_downgrade_of_partitioned_or_insecure_none(self):
        self.accept("plain=a; SameSite=nOne", "scoped=b; Secure; Partitioned",
                    "https=c; SameSite=None; Secure", "https=; SameSite=None; Max-Age=0")
        self.assertEqual(self.jar.header(SITE, "GET"), "https=c")
        self.assertEqual(len(self.jar.drain()), 1)

    def test_host_port_scheme_and_repeated_path_separators(self):
        self.accept("sid=abc; Path=/a//; Domain=.EXAMPLE.TEST", "foreign=x; Domain=other.test")
        self.accept("not_https=d", url="http://example.test/")
        for url in (SITE + "/a/b", SITE + "/a/", SITE + ":444/a//",
                    "https://sub.example.test/a//", "http://example.test/a//"):
            self.assertEqual(self.jar.header(url, "GET"), "", url)
        self.assertEqual(self.jar.header(SITE + ":443/a//b", "GET"), "sid=abc")
        self.assertEqual(len(self.jar.drain()), 1)

    @patch("session_cookies.time", return_value=1700000000)
    def test_max_age_precedence_and_upper_bound(self, clock):
        self.accept("short=1; Max-Age=1; Expires=Thu, 01 Jan 1970 00:00:00 GMT",
                    "limited=1; Max-Age=99999999999999999999",
                    "future=1; Expires=Fri, 01 Jan 2100 00:00:00 GMT",
                    "session=1; Expires=invalid")
        self.assertEqual(self.jar.header(SITE, "GET"), "short=1; limited=1; future=1; session=1")
        clock.return_value += 1
        self.assertEqual(self.jar.header(SITE, "GET"), "limited=1; future=1; session=1")
        clock.return_value += 400 * 86400
        self.assertEqual(self.jar.header(SITE, "GET"), "session=1")

    @patch("session_cookies.time", return_value=1700000000)
    def test_expired_entries_release_the_origin_quota(self, clock):
        self.accept(*(f"c{i}=x; Max-Age=5" for i in range(64)))
        self.accept("sid=full")
        self.assertNotIn("sid=", self.jar.header(SITE, "GET"))
        clock.return_value += 6
        self.accept("sid=live")
        self.assertEqual(self.jar.header(SITE, "GET"), "sid=live")

    def test_epoch_deletion_does_not_restore_session_cookie(self):
        self.accept("sid=abc")
        self.accept("sid=; Max-Age=invalid; Expires=Thu, 01 Jan 1970 00:00:00 GMT")
        rows = self.jar.drain()
        self.assertTrue(rows[0]["deleted"])
        self.assertEqual(Cookies(rows).header(SITE, "GET"), "")
        self.jar.replace_site(SITE, rows)
        self.assertEqual(self.jar.header(SITE, "GET"), "")
