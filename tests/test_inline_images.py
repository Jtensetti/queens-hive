"""Inline replaced images keep text flow without changing block image transport."""
from contextlib import closing
import json
import subprocess
import sys
from pathlib import Path
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT / "host"))
from browser import Session
from document import Document
from transport import Reply


ENGINE = ROOT / ".build" / "hive-page"
BASE = "https://example.test/"
HTML = """<style>.block{display:block}</style>
<p><a href="/news"><img src="logo.png" width="18" height="18" alt="Y"></a> news</p>
<img class="block" src="cover.png" width="320" height="180" alt="Cover">
<p><img width="18" height="18" alt="Missing"> fallback</p>"""


class InlineImages(unittest.TestCase):
    def test_hn_row_keeps_logo_space_and_text_in_document_order(self):
        markup = ('<table><tr><td><a href="news"><img src="y18.svg" width="18" height="18" '
                  'alt="Y"></a></td><td><a href="newest">new</a> | <a href="past">past</a></td></tr></table>')
        doc = Document("https://news.ycombinator.com/")
        doc.feed(markup)
        result = subprocess.run([ENGINE],input=json.dumps(doc.finish(width=390)),text=True,
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
        runs = json.loads(result.stdout)
        visible = [(run["kind"],run["data"],run["href"],run["tracks"],run["linkBox"])
                   for run in runs if run["kind"] in ("image","space","text")]
        self.assertEqual(visible,[
            ("image","Y","news",[],"inline-image"),("space","","",[],""),
            ("text","new","newest",[],""),("text"," | ","",[],""),
            ("text","past","past",[],""),("space","","",[],"")])

    def test_engine_marks_only_inline_images_without_large_wire_growth(self):
        doc = Document(BASE)
        doc.feed(HTML)
        result = subprocess.run([ENGINE],input=json.dumps(doc.finish(width=390)),text=True,
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
        images = [run for run in json.loads(result.stdout) if run["kind"]=="image"]
        self.assertEqual([(run["kind"],run["mediaWidth"],run["image"],run["linkBox"])
                          for run in images],
                         [("image","18px","4","inline-image"),("image","320px","5",""),
                          ("image","18px","7","inline-image")])

    def test_inline_marker_does_not_replace_block_anchor_boundaries(self):
        markup = ('<a href="/card" style="display:block;padding:4px">'
                  '<img style="display:block" src="card.png" alt="Card"></a>')
        doc = Document(BASE)
        doc.feed(markup)
        result = subprocess.run([ENGINE],input=json.dumps(doc.finish(width=390)),text=True,
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
        runs = json.loads(result.stdout)
        self.assertEqual([run["linkBox"] for run in runs if run["linkBox"]],["start:4px","end"])
        image, = [run for run in runs if run["kind"]=="image"]
        self.assertEqual((image["linkBox"],image["mediaWidth"]),("",""))

    def test_only_inline_level_display_values_enter_text_flow(self):
        markup = "".join(f'<img id="{name}" style="display:{display}" alt="{name}">' for name,display in
                         (("default","inline"),("inline-block","inline-block"),
                          ("inline-grid","inline-grid"),("inline-flex","inline-flex"),
                          ("block","block"),("flex","flex"),("none","none")))
        doc = Document(BASE)
        doc.feed(markup)
        result = subprocess.run([ENGINE],input=json.dumps(doc.finish(width=390)),text=True,
                                stdout=subprocess.PIPE,stderr=subprocess.PIPE,check=True)
        images = {run["data"]:run["linkBox"] for run in json.loads(result.stdout)
                  if run["kind"]=="image"}
        self.assertEqual(images,{"default":"inline-image","inline-block":"inline-image",
                                 "inline-grid":"inline-image","inline-flex":"inline-image",
                                 "block":"","flex":""})

    def test_host_normalizes_inline_kind_and_preserves_block_and_missing_paths(self):
        document = Reply(HTML,BASE,"text/html","","","")
        image = Reply(b"not-decoded-by-host",BASE+"logo.png","image/png","","","")
        for width in (390,1280):
            with self.subTest(width=width), patch("browser.fetch",return_value=document), \
                    patch("assets.fetch",return_value=image), \
                    closing(Session(BASE,"compatible",ENGINE,width=width,block_js=True)) as session:
                page = session.render()
                images = [run for run in page["runs"] if run["kind"]=="image"]
                logo, cover, missing = images
                self.assertEqual((logo.get("inlineImage"),logo.get("mediaWidth"),
                                  logo["href"],logo["data"],logo["image"],logo["target"]),
                                 (True,"18px",BASE+"news","Y","logo.png",-1))
                self.assertNotIn("inlineImage",cover)
                self.assertNotIn("mediaHeight",cover)
                self.assertEqual((cover.get("mediaWidth"),cover["data"]),("320px","Cover"))
                self.assertEqual((missing.get("inlineImage"),missing.get("mediaWidth"),
                                  missing.get("mediaHeight"),missing["image"],missing["data"]),
                                 (True,"18px",None,"","Missing"))
                self.assertFalse(any(run.get("linkBox")=="inline-image" for run in page["runs"]))


if __name__ == "__main__":
    unittest.main()
