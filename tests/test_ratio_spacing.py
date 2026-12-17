"""Preserve boundaries between CSS ratio tokens in the bounded layout copy."""
from contextlib import closing
import unittest
from unittest.mock import patch

from test_video_posters import BASE, ENGINE
from browser import Session
from document import Document
from styles import blocks, layout_style, properties
from transport import Reply


class RatioSpacing(unittest.TestCase):
    def aspect(self, style, *, inline):
        rule = "aspect-ratio:3/2;"+style
        attrs = f' style="{rule}"' if inline else ""
        sheet = "" if inline else "<style>video{"+rule+"}</style>"
        markup = sheet+f'<video controls src="film.mp4"{attrs}></video>'
        with patch("browser.fetch",return_value=Reply(markup,BASE,"text/html","","","")), \
                closing(Session(BASE,"compatible",ENGINE,block_js=True)) as session:
            play, = [r for r in session.render()["runs"] if r.get("videoURL")]
            return play.get("mediaAspect")

    def test_tokens_across_style_budgets(self):
        for size in (513,4097,16385):
            for inline in (True,False):
                with self.subTest(size=size,inline=inline):
                    style = "aspect-ratio:AUTO"+("\t"*size)+"16 / 9;"
                    self.assertEqual(self.aspect(style,inline=inline),"auto 16/9")

    def test_separated_digits_do_not_join_or_override(self):
        for inline in (True,False):
            for value in ("auto 1 6/9","16/9 0","16 / /9","16 /","1 auto / 2"):
                with self.subTest(value=value,inline=inline):
                    self.assertEqual(self.aspect("aspect-ratio:"+value,inline=inline),"3/2")

    def test_invalid_inline_number_cannot_hide_a_previous_video_ratio(self):
        for value in ("auto1/2","16px/9","16/9x","-1/2","1.2.3","16e/9","1::2","16/+","1./9"):
            with self.subTest(value=value):
                self.assertEqual(self.aspect("aspect-ratio:"+value,inline=True),"3/2")
        for value in ("1.25",".5/1","1.25e+1","+12/+6","1/2.5e-2","auto 16/9"):
            with self.subTest(value=value):
                self.assertEqual(self.aspect("aspect-ratio:"+value,inline=True),value)

    def test_overflow_never_exposes_a_valid_prefix(self):
        style = "aspect-ratio:16/9"+" "*5000+"junk"
        self.assertEqual(self.aspect(style,inline=True),"3/2")
        at_limit = "x"*4096
        self.assertEqual(layout_style(at_limit+";color:red"),at_limit)
        self.assertEqual(layout_style("color:red;"+at_limit),"color:red")

    def test_only_layout_copy_changes(self):
        style = "aspect-ratio:16 / 9"+(" "*4096)+"auto"
        document = Document(BASE)
        document.feed(f'<video id="v" style="{style}"></video>')
        document.close()
        i = document.ids["v"]
        self.assertEqual(document.dom[i][2]["style"],style)
        self.assertEqual(document.nodes[i]["style"],"aspect-ratio:16 / 9 auto")
        self.assertEqual(document.finish(allow_style_attributes=False)["nodes"][i]["style"],"")

    def test_non_space_overflow_and_embedded_styles_stay_out(self):
        value = "aspect-ratio:auto"+" "*17000+"16/9"
        for source in (value+"junk",'content:";'+value+';"',value.replace(" ","\u00a0")):
            self.assertFalse(list(blocks("video{"+source+"}",800)))
        self.assertNotIn("aspect-ratio",properties("aspect-ratio:"+"1"*513,{},800))
