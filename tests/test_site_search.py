from contextlib import closing
from unittest.mock import patch
import unittest

from test_page import ENGINE
from browser import Session
from transport import Reply

ROOT = "https://library.test/"
MIME = "application/opensearchdescription+xml"
LINK = '<link rel="search" type="'+MIME+'" href="/search.xml">'
DOC = '<html><head>'+LINK+'</head><body><script>void 0</script><script>void 0</script></body></html>'
NS = 'http://a9.com/-/spec/opensearch/1.1/'
URL = ROOT+'results?q={searchTerms}'
XML = f'<OpenSearchDescription xmlns="{NS}"><Url type="text/html" template="{URL}"/></OpenSearchDescription>'


class SiteSearch(unittest.TestCase):
    def page(self, markup=DOC, xml=XML, policies=(), status=200, limit=8):
        doc = Reply(markup,ROOT,"text/html","","","",bool(policies),policies,status)
        result = Reply(xml.encode(),ROOT+"search.xml",MIME,"","","")
        with patch("script.MAX_SCRIPT_BYTES",limit), patch("browser.fetch",return_value=doc) as nav, \
                patch("transport.fetch",return_value=result) as descriptor, \
                closing(Session(ROOT,"compatible",ENGINE)) as session:
            first = session.render()
            second = session.resize(390)
            self.assertEqual(second.get("siteSearchTemplate"),first.get("siteSearchTemplate"))
            nav.assert_called_once()
            return first,descriptor

    def test_explicit_site_search_is_separate_from_forms(self):
        page,fetch = self.page(xml=XML.replace(URL,URL+"&amp;page={startPage?}&amp;lang=sv"))
        self.assertEqual(page.get("siteSearchTemplate"),URL+"&lang=sv")
        self.assertFalse(page["controls"])
        fetch.assert_called_once()
        self.assertEqual(fetch.call_args.args[0],ROOT+"search.xml")
        self.assertEqual(fetch.call_args.kwargs["within"],("library.test",443))
        self.assertFalse(fetch.call_args.kwargs["allow_redirects"])
        self.assertIsNone(fetch.call_args.kwargs.get("jar"))

    def test_no_discovery_outside_static_empty_document_or_against_policy(self):
        for args in [dict(limit=32),dict(status=403),dict(status=202),
                     dict(markup=DOC+'<input type="search">'),dict(markup=DOC+"<p>Ready</p>"),
                     dict(markup=DOC.replace(LINK,'<template>'+LINK+'</template>')),
                     dict(markup=DOC.replace(LINK,'').replace('<body>','<body>'+LINK)),
                     dict(markup=DOC.replace('/search.xml','https://other.test/x')),
                     dict(markup=DOC.replace('<head>','<head><title>Verify you are human</title>')),
                     dict(policies=("connect-src 'none'",)),dict(policies=("form-action 'none'",)),
                     dict(policies=("default-src 'none'",)),dict(policies=("sandbox",))]:
            with self.subTest(args=args):
                page,fetch=self.page(**args)
                self.assertIsNone(page.get('siteSearchTemplate'))
                fetch.assert_not_called()

    def test_malformed_descriptions_never_offer_an_action(self):
        for xml in [XML.replace(NS,"urn:foreign"),XML.replace(ROOT,"https://other.test/"),
                    XML.replace(ROOT,"http://library.test/"),XML.replace(ROOT,"https://u@library.test/"),
                    XML.replace('q=',"q=prefix"),XML.replace('q=',"q={searchTerms}&amp;b="),
                    XML.replace('q=',"q={unsupported}&amp;b="),XML.replace('q=',"q=x&amp;q="),
                    XML.replace("template=",'method="POST" template='),XML.replace("text/html","application/json"),
                    "<!DOCTYPE test>"+XML, XML[:-2], "x"*32769]:
            with self.subTest(xml=xml[:128]):
                page,_=self.page(xml=xml)
                self.assertIsNone(page.get("siteSearchTemplate"))

    def test_explicit_probe_follows_once_and_reports_only_counts(self):
        from real_sites import media_entry
        def navigate(url,*args,**kwargs):
            return Reply(DOC,url,"text/html","","","")
        desc=Reply(XML.encode(),ROOT+"search.xml",MIME,"","","")
        with patch("script.MAX_SCRIPT_BYTES",8),patch("browser.fetch",side_effect=navigate) as visit, \
                patch("transport.fetch",return_value=desc):
            row=media_entry(ROOT,sample="privat & + ö")
            self.assertEqual(visit.call_count,2)
            self.assertEqual(visit.call_args.args[0],ROOT+"results?q=privat%20%26%20%2B%20%C3%B6")
            self.assertTrue(row["site_action"])
            self.assertEqual(row["search_inputs"],0)
            self.assertEqual(row["site_results"]["videos"],0)
            self.assertNotIn("site_results",row["site_results"])
            self.assertNotIn("privat",repr(row))
            self.assertNotIn("library.test",repr(row))
