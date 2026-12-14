"""HTML token recovery must keep following controls under the right parent."""
from unittest import TestCase

from test_page import Document, PageTooLarge
from script import scripts

URL = "https://library.test/"


def parse(markup, prefix="<!doctype html>"):
    doc = Document(URL)
    doc.feed(prefix + "<html><body>" + markup + "</body></html>")
    doc.close()
    return doc


def children(doc, key):
    return [(doc.nodes[i]["tag"], doc.nodes[i]["ident"])
            for i in doc.nodes[doc.ids[key]]["children"]]


class Paragraphs(TestCase):
    def test_stray_end_tag_after_table_inserts_one_empty_paragraph(self):
        body = ('<section id="hits"><p id="one"><table><tbody><tr><td><p id="cell"></p>'
                '</td></tr></tbody></table></p><p id="two"></p></section>')
        doc = parse(body)
        self.assertEqual(children(doc, "hits"), [("p","one"),("table",""),("p",""),("p","two")])
        self.assertEqual(children(doc, "one"), [])
        self.assertEqual(doc.dom[doc.ids["two"]-1][2:], [{}, []])
        # Without a doctype an HTML table can stay inside the paragraph.
        legacy = parse(body, "")
        self.assertEqual(children(legacy, "hits"), [("p","one"),("p","two")])
        self.assertEqual(children(legacy, "one"), [("table","")])

    def test_implicit_paragraph_end_before_blocks(self):
        for tag in ("details","summary","dialog","figure","figcaption","search","menu",
                    "hgroup","listing","center","dir","li","dd","dt"):
            with self.subTest(tag=tag):
                doc = parse(f'<section id="hits"><p>intro<{tag}>hit</{tag}></p></section>')
                self.assertEqual(children(doc, "hits"), [("p",""),(tag,""),("p","")])

    def test_end_tag_and_block_cannot_escape_a_button_or_object(self):
        for tag in ("button","object"):
            with self.subTest(tag=tag):
                doc = parse(f'<p id="outer"><{tag} id="action"><div>label</div></p>'
                            f'<span>next</span></{tag}></p>')
                self.assertEqual(children(doc, "outer"), [(tag,"action")])
                self.assertEqual(children(doc, "action"), [("div",""),("p",""),("span","")])

    def test_recovery_does_not_activate_scripts_or_template_controls(self):
        for tag in ("template","object","iframe","noscript","math","svg"):
            with self.subTest(tag=tag):
                doc = parse(f'<p><{tag}></p><search><script>void 0</script></search></{tag}>')
                self.assertEqual(scripts(doc,URL,"strict",None), ([],False))
        doc = parse('<p><template id="t"></p><base href="/other/"><input id="q"></template>')
        self.assertEqual(children(doc,"t"), [("base",""),("input","q")])
        self.assertNotIn("q",doc.ids)
        self.assertEqual(doc.base, URL)

    def test_generated_paragraphs_share_document_limits(self):
        with self.assertRaises(PageTooLarge):
            parse("</p>"*10000)
