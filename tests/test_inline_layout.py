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

    def test_inline_rem_gaps_match_pixel_tracks_and_keep_declaration_order(self):
        for style, expected in (
            ("row-gap:2px;gap:.75rem 1.5rem", ("12px", "24px")),
            ("gap:2rem;column-gap:4px", ("32px", "4px")),
            ("grid-row-gap:1REM;column-gap:.5rem", ("16px", "8px")),
            ("gap:.15625rem .21875rem", ("2px", "4px")),
            ("gap:7px 4px;gap:2rem 1remrem", ("7px", "4px")),
            ("gap:7px 4px;gap:1e999rem", ("7px", "4px")),
        ):
            with self.subTest(style=style):
                page = f'<nav style="display:flex;{style}"><a href="/map">Map</a><a href="/bus">Bus</a></nav>'
                links = [r for r in render(page) if r["kind"] == "text"]
                self.assertEqual([(t["rowgap"], t["gap"]) for r in links for t in r["tracks"]],
                                 [expected, expected])

    def test_scaled_gaps_match_literal_tracks(self):
        cards = '<a href="/news">News</a><a href="/map">Map</a>'
        for width in (390, 1280):
            for value, expected in (
                ("calc(4px * 8)", "32px"),
                ("calc( 8*.25rem ) calc(.125rem * 6)", "32px 12px"),
                ("calc(2.5 * 3px)", "7.5px"),
                ("calc(.1rem * 10)", "16px"),
                ("calc( 1rem / 2 ) calc(48px/1.5)", "8px 32px"),
                ("calc(15px/2) calc(.25rem * 3)", "7.5px 12px"),
            ):
                with self.subTest(width=width, value=value):
                    page = (f"<style>main{{display:grid;gap:{value}}}</style><main>{cards}</main>"
                            f'<nav style="display:flex;gap:{value}">{cards}</nav>')
                    self.assertEqual(render(page, width), render(page.replace(value, expected), width))

    def test_scaled_gaps_keep_the_prior_spacing_on_unsupported_expressions(self):
        for bad in ("1px*2px", "4*8", "1px*2*3", "1px*1e999", "4 px*8", "1rem*2)",
                    "2/1rem", "8px/4px", "4rem/0", "16px/2/2", "8px/2*3"):
            with self.subTest(bad=bad):
                page = f'<nav style="display:flex;gap:7px;gap:calc({bad})"><b>A</b><b>B</b></nav>'
                t = next(r["tracks"][0] for r in render(page) if r["data"] == "B")
                self.assertEqual((t["rowgap"], t["gap"]), ("7px", "7px"))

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
