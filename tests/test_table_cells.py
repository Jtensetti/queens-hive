"""Bounded HTML table cells share one flow only when their structure is safe."""
import unittest

from tests.test_page import render


class TableCells(unittest.TestCase):
    def test_row_groups_share_columns_and_css_width_wins_over_html_hint(self):
        markup = ('<table><tbody><tr><td width="18" style="width:24px">A</td>'
                  '<td width="25%">B</td><td>C</td></tr>'
                  '<tr><td>D</td><td>E</td><td>F</td></tr></tbody></table>')
        for width in (390,1280):
            with self.subTest(width=width):
                text = {run["data"]:run for run in render(markup,width) if run["kind"]=="text"}
                tracks = [text[value]["tracks"][0] for value in "ABCDEF"]
                self.assertEqual(len({track["owner"] for track in tracks}),1)
                self.assertEqual([(track["row"],track["column"]) for track in tracks],
                                 [(0,0),(0,1),(0,2),(1,0),(1,1),(1,2)])
                self.assertEqual((tracks[0]["pixels"],tracks[0]["percent"]),(24,0))
                self.assertEqual((tracks[1]["pixels"],tracks[1]["percent"]),(0,25))
                self.assertEqual((tracks[2]["pixels"],tracks[2]["weight"]),(0,1))

    def test_unsafe_tables_keep_the_complete_legacy_run_shape(self):
        cells33 = "".join(f"<td>{i}</td>" for i in range(33))
        cells129 = "".join("<tr><td></td><td></td><td></td></tr>" for _ in range(43))
        atoms257 = "".join("<span>x</span>" for _ in range(90))
        cases = {
            "colspan":'<table><tr><td colspan="1">A</td><td>B</td></tr></table>',
            "rowspan":'<table><tr><td rowspan="2">A</td><td>B</td></tr><tr><td>C</td><td>D</td></tr></table>',
            "uneven":'<table><tr><td>A</td><td>B</td></tr><tr><td>C</td></tr></table>',
            "hidden-cell":'<table><tr><td hidden>A</td><td>B</td></tr></table>',
            "hidden-row":'<table><tr hidden><td>A</td><td>B</td></tr></table>',
            "hidden-group":'<table><tbody hidden><tr><td>A</td><td>B</td></tr></tbody></table>',
            "table-display":'<table style="display:block"><tr><td>A</td><td>B</td></tr></table>',
            "cell-display":'<table><tr><td style="display:block">A</td><td>B</td></tr></table>',
            "row-display":'<table><tr style="display:block"><td>A</td><td>B</td></tr></table>',
            "group-display":'<table><tbody style="display:block"><tr><td>A</td><td>B</td></tr></tbody></table>',
            "cell-background":'<table><tr><td style="background:#fff">A</td><td>B</td></tr></table>',
            "percent-overflow":'<table><tr><td style="width:80%">A</td><td style="width:80%">B</td></tr></table>',
            "columns":f"<table><tr>{cells33}</tr></table>",
            "cells":f"<table>{cells129}</table>",
            "atoms":f"<table><tr><td>{atoms257}</td><td>B</td></tr></table>",
        }
        for name,markup in cases.items():
            with self.subTest(case=name):
                current = render(markup,390)
                legacy = render(markup.replace("<table>",'<table style="display:block">',1),390)
                self.assertEqual(current,legacy)
                self.assertFalse(any(run["tracks"] for run in current))

    def test_nested_outer_falls_back_while_inner_table_can_qualify(self):
        runs = render('<table><tr><td>outer<table><tr><td>inner</td><td>two</td></tr></table>'
                      '</td><td>end</td></tr></table>',390)
        text = {run["data"]:run for run in runs if run["kind"]=="text"}
        self.assertEqual((text["outer"]["tracks"],text["end"]["tracks"]),([],[]))
        inner = [text[value]["tracks"][0] for value in ("inner","two")]
        self.assertEqual(len({track["owner"] for track in inner}),1)
        self.assertEqual([(track["row"],track["column"]) for track in inner],[(0,0),(0,1)])

    def test_many_tables_fail_closed_before_global_scan_growth(self):
        markup = "".join("<table><tr><td>A</td><td>B</td></tr></table>" for _ in range(65))
        runs = render(markup,390)
        self.assertFalse(any(run["tracks"] for run in runs))


if __name__ == "__main__":
    unittest.main()
