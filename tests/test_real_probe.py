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
