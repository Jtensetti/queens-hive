"""Resolve navigation against the first eligible base, respecting all enforced policies."""
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT=Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))
from browser import Session
from transport import Reply

ENGINE=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
SITE="https://library.test/result/page"
FALLBACK="https://library.test/result/book"


class BasePolicy(unittest.TestCase):
    def link(self,html,*policies):
        body=html+'<a href="book">Book</a>'
        response=Reply(body,SITE,"text/html","","","",bool(policies),policies)
        with patch("browser.fetch",return_value=response),patch("browser.assets",return_value={}):
            session=Session(SITE,"compatible",ENGINE,block_js=True)
            self.addCleanup(session.close)
            return next(r["href"] for r in session.render()["runs"] if r["data"]=="Book")

    def test_header_intersection_and_meta(self):
        local='<base href="/new/">'
        remote='<base href="https://static.test/books/">'
        meta="""<meta http-equiv="Content-Security-Policy" content="base-uri 'none'">"""
        self.assertEqual(self.link(remote,"default-src 'none'"),"https://static.test/books/book")
        self.assertEqual(self.link(local,"BASE-URI 'self'"),"https://library.test/new/book")
        for rule in ("base-uri 'none'","base-uri 'self', base-uri 'none'","base-uri","base-uri https:"):
            self.assertEqual(self.link(local,rule),FALLBACK,rule)
        self.assertEqual(self.link(local,"base-uri 'self'","base-uri 'none'"),FALLBACK)
        self.assertEqual(self.link(meta+local,"base-uri 'self'"),FALLBACK)
        self.assertEqual(self.link("<template>"+meta+"</template>"+local),"https://library.test/new/book")

    def test_self_compares_the_effective_port(self):
        for host in ("static.test","library.test:8443"):
            self.assertEqual(self.link(f'<base href="https://{host}/books/">',"base-uri 'self'"),FALLBACK)
        self.assertEqual(self.link('<base href="https://library.test:443/books/">',"base-uri 'self'"),
                         "https://library.test:443/books/book")

    def test_first_base_wins_even_when_unusable(self):
        other='<base href="/other/">'
        for href in ("","https://[","https://user:pass@library.test/books/"):
            self.assertEqual(self.link(f'<base href="{href}">'+other),FALLBACK)
