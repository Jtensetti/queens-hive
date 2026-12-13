"""The live search observer must exercise links and never count unrelated menus."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import urlsplit, parse_qs

sys.path.insert(0,str(Path(__file__).parent))
from real_sites import search_probe
from transport import Reply


class SearchObserver(unittest.TestCase):
    def simulate(self, results):
        def reply(url,*args,**kwargs):
            parts=urlsplit(url)
            if parts.path=="/":
                query=parse_qs(parts.query)["s"][0]
                hit=f'<a href="/{query}/">{query.title()}</a>'
                html=f"""<header>{hit}</header><form><input type="search" name="s" value="{query}">
                    <button>Search</button></form>
                    <div part="results">{hit if results else ""}</div>"""
            else:
                title=parts.path.strip("/").title()
                html=f"<title>{title}</title><h1>{title}</h1>"
            return Reply(html,url,"text/html","","","")
        with patch("browser.fetch",side_effect=reply) as network:
            result=search_probe()
            self.assertNotIn("error",result)
            return result,[urlsplit(c.args[0]).path for c in network.call_args_list]

    def test_follow_restore_change_follow(self):
        result,visits=self.simulate(True)
        self.assertEqual(visits,["/","/bibliotek/","/","/","/bygglov/"])
        self.assertEqual(result["matches"],1)
        self.assertTrue(result["opened"] and result["restored"])
        second=result["second"]
        self.assertTrue(second["opened"] and second["distinct"] and second["address_updated"])

    def test_navigation_links_are_not_results(self):
        result,visits=self.simulate(False)
        self.assertEqual(visits,["/"])
        self.assertEqual(result["matches"],0)
        self.assertFalse(result["opened"])

    def test_submit_from_home_and_ignore_matching_news(self):
        def reply(url,*args,**kwargs):
            parts=urlsplit(url)
            self.assertEqual(parts.hostname,"example.org")
            if parts.path=="/" or parts.path=="/search":
                phrase=parse_qs(parts.query).get("query",[""])[0]
                html="""<form action="/search"><input type="search" name="query">
                     <button>Search</button></form>
                     <ul class="news"><li><a href="/bibliotek-news">Bibliotek</a></li></ul>"""
                if phrase:
                    html+=f'<ol class="site-search-results"><li><a href="/{phrase}">{phrase}</a></li></ol>'
            else:
                heading=parts.path.strip("/")
                html=f"<title>{heading}</title><h1>{heading}</h1>"
            return Reply(html,url,"text/html","","","")
        with patch("browser.fetch",side_effect=reply) as network:
            result=search_probe("https://example.org/")
        self.assertTrue(result["address_updated"] and result["opened"] and result["restored"])
        self.assertTrue(result["second"]["opened"] and result["second"]["distinct"])
        self.assertEqual([urlsplit(c.args[0]).path for c in network.call_args_list],
                         ["/","/search","/bibliotek","/search","/search","/bygglov"])

    def test_no_post_to_search_like_forms(self):
        url="https://example.org/"
        html='<form method="post"><input type="search" name="q"><button>Submit</button></form>'
        with patch("browser.fetch",return_value=Reply(html,url,"text/html","","","")) as network:
            self.assertEqual(search_probe(url)["error"],"MissingSearchControl")
            self.assertEqual(network.call_count,1)


class FailureReport(unittest.TestCase):
    def test_script_failures_counted_by_execution_order(self):
        from document import Document
        from script import Realm
        from real_sites import ROOT
        import os
        engine=Path(os.environ.get("HIVE_ENGINE",ROOT/".build/hive-page"))
        url="https://library.test/"
        tree=Document(url)
        tree.feed("<p>Test</p>")
        tree.close()
        realm=Realm(engine,url,tree,[("s","throw Error('private data')"),("s","1+1"),("s","throw 42")])
        self.addCleanup(realm.close)
        self.assertEqual(realm.errors,2)
        self.assertEqual(realm.failed_sources,[1,3])
