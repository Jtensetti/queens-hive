"""Inline layout containers keep their internal grid and flex tracks."""
import unittest

from test_page import render


class InlineLayout(unittest.TestCase):
    def test_inline_grid_and_flex_keep_child_tracks(self):
        markup = """<form style="display:inline-grid;grid-template-columns:1fr 80px;gap:8px">
            <label>Query</label><button>Search</button></form>
            <nav style="display:inline-flex;gap:12px"><a href="/a">A</a><a href="/b">B</a></nav>"""
        for width in (390, 1280):
            with self.subTest(width=width):
                text = {run["data"]: run for run in render(markup, width)
                        if run["kind"] == "text" and run["data"].strip()}
                query, search = text["Query"]["tracks"][0], text["Search"]["tracks"][0]
                first, second = text["A"]["tracks"][0], text["B"]["tracks"][0]
                self.assertEqual((query["cols"], query["column"], query["gap"]), (2, 0, "8px"))
                self.assertEqual((search["cols"], search["column"], search["pixels"]), (2, 1, 80))
                self.assertEqual((first["cols"], first["column"], first["gap"]), (2, 0, "12px"))
                self.assertEqual((second["cols"], second["column"]), (2, 1))

    def test_inline_container_does_not_split_surrounding_text(self):
        for display in ("inline-grid", "inline-flex"):
            with self.subTest(display=display):
                tracks = "grid-template-columns:1fr 1fr" if display == "inline-grid" else ""
                runs = render(f'<p>Before <span style="display:{display};{tracks}">'
                              '<b>A</b><i>B</i></span> after</p>')
                self.assertEqual("".join(run["data"] for run in runs if run["kind"] == "text"),
                                 "Before AB after")
                self.assertEqual(sum(run["kind"] == "block" for run in runs), 2)
                self.assertEqual([run["tracks"][0]["column"] for run in runs
                                  if run["data"] in ("A", "B")], [0, 1])


if __name__ == "__main__":
    unittest.main()
