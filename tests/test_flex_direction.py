"""Reverse flex directions change paint tracks without changing source order."""
import unittest

from test_page import render


class FlexDirection(unittest.TestCase):
    def test_responsive_columns_and_reverse_rows(self):
        markup = """<style>
            .tools {display:flex;flex-direction:column;gap:4px}
            .primary {flex-grow:2}.secondary {flex-grow:1}
            @media (min-width:800px) {.tools {flex-direction:row-reverse;gap:12px}}
            </style><nav class="tools"><a class="primary">Primary</a>
            <a class="secondary">Secondary</a></nav>"""
        for width, expected in ((390, [(0, 0, 1, 1), (1, 0, 1, 1)]),
                                (1280, [(0, 1, 2, 2), (0, 0, 2, 1)])):
            with self.subTest(width=width):
                text = [run for run in render(markup, width)
                        if run["kind"] == "text" and run["data"].strip()]
                self.assertEqual([run["data"] for run in text], ["Primary", "Secondary"])
                self.assertEqual([(track["row"], track["column"], track["cols"], track["weight"])
                                  for track in (run["tracks"][0] for run in text)], expected)
                self.assertTrue(all(run["tracks"][0]["gap"] == ("4px" if width == 390 else "12px")
                                    for run in text))


if __name__ == "__main__":
    unittest.main()
