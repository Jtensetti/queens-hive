"""Inline style authority is removed before host-side CSS preparation."""
from pathlib import Path
import sys
import unittest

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


if __name__ == "__main__":
    unittest.main()
