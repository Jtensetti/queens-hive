import sys
import unittest
from pathlib import Path
from unittest.mock import patch

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"host"))
from assets import assets, IMAGES
from document import Document
from forms import request
from transport import Reply, origin
from visuals import svg_paths, inactive_search


class Visuals(unittest.TestCase):
    def test_unavailable_script_does_not_claim_zero_results(self):
        tree=Document("https://example.test/")
        tree.feed('<demo-search><input type=search><div part="results">'
                  '<div class="hidden group-[:state(pending)]:block">waiting</div>'
                  '<div class="hidden group-[:state(found)]:block"><template></template></div>'
                  '</div></demo-search>')
        model=tree.finish()
        inactive_search(tree,model)
        self.assertTrue(model["nodes"][4]["hidden"])
        self.assertFalse(tree.nodes[4]["hidden"])
        self.assertTrue(any("JavaScript" in a["data"] for a in model["atoms"]))

    def test_svg_uses_only_geometry(self):
        image = svg_paths(b'<svg viewBox="0 0 4 5"><script>bad()</script><image href="a"/>'
                          b'<rect width="2" height="3" onload="bad()"/><path d="M1 2L2 2Z"/></svg>')
        self.assertIn(b'<rect',image)
        self.assertIn(b'<path',image)
        self.assertNotIn(b'bad',image)
        self.assertNotIn(b'href',image)
        self.assertIsNone(svg_paths(b'<!DOCTYPE svg><svg/>'))
        self.assertIsNone(svg_paths(b'<svg viewBox="0 0 0 1"/>'))

    def test_cross_origin_images_are_anonymous_and_other_assets_stay_same_origin(self):
        url = 'https://example.test/'
        refs = [('a','https://www.example.test/logo.png'),('b','https://other.example.test/a')]
        def image(address, *args, **kwargs):
            return Reply(b'image',address,'image/png','TLS','','')
        with patch("assets.fetch",side_effect=image) as fetch:
            opts=dict(count=2,size=300,jar=object())
            self.assertEqual(assets(refs,url,url,'compatible',None,media=IMAGES,**opts),
                             {'a':b'image','b':b'image'})
            self.assertEqual(fetch.call_count,2)
            for call in fetch.call_args_list:
                self.assertNotIn("jar",call.kwargs)
                self.assertEqual(call.kwargs["resource_origin"],("example.test",443))
                self.assertEqual(call.kwargs["within"],origin(call.args[0]))
            self.assertEqual(assets(refs,url,url,'compatible',None,media=('text/css',),**opts),{})
            self.assertEqual(fetch.call_count,2)

    def test_cross_origin_stylesheet_requires_anonymous_cors_transport(self):
        page='https://example.test/article'
        sheet='https://static.example-cdn.test/layout.css'
        def style(address,*args,**kwargs):
            self.assertEqual(address,sheet)
            self.assertEqual(kwargs['document_origin'],page)
            self.assertEqual(kwargs['resource_origin'],origin(page))
            self.assertEqual(kwargs['within'],origin(sheet))
            self.assertNotIn('jar',kwargs)
            return Reply('.desktop{display:flex}.mobile{display:none}',address,
                         'text/css','TLS','','',resource_bytes=44)
        options=dict(media=('text/css',),count=1,size=128*1024,jar=object(),
                     cors_keys=frozenset({sheet}),expanded_keys=frozenset({sheet}),
                     expanded_ceiling=1024*1024)
        with patch('assets.fetch',side_effect=style) as fetch:
            self.assertEqual(assets([(sheet,sheet)],page,page,'strict',None,**options),
                             {sheet:'.desktop{display:flex}.mobile{display:none}'})
            fetch.assert_called_once()
        # A CORS refusal is a failed stylesheet, never usable opaque CSS.
        with patch('assets.fetch',side_effect=ValueError('CORS response was refused.')) as fetch:
            self.assertEqual(assets([(sheet,sheet)],page,page,'strict',None,**options),{})
            fetch.assert_called_once()

    def test_css_wire_budget_does_not_count_utf8_reencoding(self):
        url='https://example.test/'
        reply=Reply('ääää',url+'style.css','text/css','TLS','','',resource_bytes=4)
        with patch("assets.fetch",return_value=reply):
            self.assertEqual(assets([('style','/style.css')],url,url,'compatible',None,
                                    media=('text/css',),count=1,size=4),{'style':'ääää'})

    def test_search_does_not_send_other_form_data(self):
        url='https://example.test/'
        doc=Document(url)
        doc.feed('<form action="https://www.example.test"><input type=search name=q><button>Search</button>')
        with self.assertRaises(ValueError):
            request(doc,1,3,url,{"2":"hej"})
        self.assertEqual(request(doc,1,3,url,{"2":"hej"},allow_search_alias=True),('https://www.example.test?q=hej',None))
        doc.feed('<input type=hidden name=token value=x>')
        with self.assertRaises(ValueError):
            request(doc,1,3,url,{"2":"hej"},allow_search_alias=True)
