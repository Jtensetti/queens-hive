"""Inline style authority is removed before host-side CSS preparation."""
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0,str(ROOT/"host"))

from document import Document


class DocumentStyleGate(unittest.TestCase):
    def test_attribute_style_is_blank_before_layout_preparation(self):
        document = Document("https://example.test/")
        document.feed('<main id="target" style="display:none;width:777px;color:red">plain</main>')
        document.close()
        target = document.ids["target"]

        allowed = document.finish(width=800)
        blocked = document.finish(width=800,allow_style_attributes=False)

        self.assertIn("display:none",allowed["nodes"][target]["style"])
        self.assertEqual(blocked["nodes"][target]["style"],"")
        self.assertNotIn("777",blocked["css"])
        self.assertNotIn("red",blocked["css"])

    def test_bgcolor_hint_survives_style_gate_without_reviving_inline_css(self):
        document = Document("https://example.test/")
        document.feed('<table id="target" bgcolor="#f6f6ef" '
                      'style="background:red;background-image:url(/pixel)">plain</table>')
        document.close()
        target = document.ids["target"]

        blocked = document.finish(width=800,allow_style_attributes=False)

        self.assertEqual(blocked["nodes"][target]["style"],"")
        self.assertEqual(blocked["palette"]["html-backgrounds"],
                         {str(target):"#f6f6ef"})
        self.assertNotIn("red",blocked["css"])
        self.assertNotIn("pixel",blocked["css"])

    def test_absent_bgcolor_does_not_enter_color_parser(self):
        document = Document("https://example.test/")
        document.feed("<main>"+"<div>plain</div>"*100+"</main>")
        with patch("document.solid_color") as color:
            model = document.finish(width=800)
        color.assert_not_called()
        self.assertNotIn("html-backgrounds",model["palette"])


if __name__ == "__main__":
    unittest.main()
