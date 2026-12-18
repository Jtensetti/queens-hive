"""Equal flex bases can use Bee's existing wrapping tracks."""
import unittest

from test_page import Document, render


CSS = r"""
.cards { display:flex; flex-wrap:wrap; --space:16px; gap:var(--space) }
.cards > * { width:100% }
@media screen and (min-width:56em) {
    .card\@wide { flex:0 0 calc(33.3333333333% - calc(var(--space) * .6666666667)) }
}
"""
ROW = '<main class="cards">' + ''.join(f'<p class="card@wide">{i}</p>' for i in range(7)) + '</main>'


def tracks(css=CSS, body=ROW, width=1280):
    rows = render("<style>"+css+"</style>"+body, width)
    return [r["tracks"][0] for r in rows if r["kind"]=="text" and r["data"].strip()]


class FlexColumns(unittest.TestCase):
    def test_media_and_gap_adjusted_fractions(self):
        for width, n in [(390,1), (895,1), (896,3), (1024,3), (1440,3)]:
            with self.subTest(width=width):
                cells = tracks(width=width)
                self.assertEqual([(t["rowgap"],t["gap"]) for t in cells],[("16px","16px")]*7)
                self.assertEqual([(t["row"],t["column"],t["cols"]) for t in cells],
                                 [(i//n,i%n,n) for i in range(7)])

    def test_scoped_gaps_follow_the_container_and_cascade_per_axis(self):
        css = """:root{--space:3px}
            section{--space:4px 1rem}
            @media (min-width:800px){section{--space:12px 2rem}}
            main{display:grid;grid-template-columns:1fr 1fr;column-gap:0;gap:var(--space)}
            #tight{--y:6px;row-gap:var(--y)}
            b{--space:80px}"""
        body = """<section><main><b>A</b><b>B</b></main>
            <main id="tight"><b>C</b><b>D</b></main></section><main><b>E</b><b>F</b></main>"""
        for width, vertical, horizontal in [(390,"4px","16px"),(1280,"12px","32px")]:
            with self.subTest(width=width):
                cells = tracks(css,body,width)
                self.assertEqual([(t["rowgap"],t["gap"]) for t in cells],
                                 [(vertical,horizontal)]*2+[("6px",horizontal)]*2+[("3px","3px")]*2)

    def test_scaled_gaps_follow_the_local_spacing_variable(self):
        css = """:root{--space:.25rem}
            main{display:grid;gap:calc(var(--space) * 4) calc(8 * var(--space))}
            .loose{--space:6px} .broken{--space:url(/ignored)}"""
        body = '<main><b>A</b></main><main class="loose"><b>B</b></main><main class="broken"><b>C</b></main>'
        self.assertEqual([(t["rowgap"], t["gap"]) for t in tracks(css, body)],
                         [("16px","32px"), ("24px","48px"), ("0","0")])

    def test_divided_gaps_follow_each_containers_own_length(self):
        css = """:root{--space:2rem} nav{display:flex;column-gap:calc(var(--space) / 2)}
            .compact{--space:12px}"""
        body = '<nav><b>A</b><b>B</b></nav><nav class="compact"><b>C</b><b>D</b></nav>'
        self.assertEqual([t["gap"] for t in tracks(css,body)], ["16px","16px","6px","6px"])

    def test_scoped_gaps_admit_only_supported_lengths(self):
        css = """:root{--space:8px} main{display:flex;gap:var(--space)}
            .a{--space:-2px} .b{--space:1rem 2rem 3rem} .c{--space:url(/ignored)}
            .d{--space:1rem 2rem;column-gap:var(--space)}"""
        body = "".join(f'<main class="{c}"><b>X</b></main>' for c in "abcd")
        self.assertEqual([(t["rowgap"],t["gap"]) for t in tracks(css,body)],
                         [("0","0")]*3+[("16px","0")])

    def test_ignore_hidden_items_and_keep_different_rows_independent(self):
        mixed = ROW.replace('class="card@wide"', 'style="flex:1"', 1)
        hidden = ROW.replace('class="card@wide"', 'hidden', 1)
        self.assertEqual([t["cols"] for t in tracks(body=mixed+hidden+ROW)], [7]*7+[3]*13)

    def test_keep_existing_flow_for_unsupported_rules(self):
        for css in (CSS.replace("wrap:wrap","wrap:nowrap"),
                    CSS.replace("wrap:wrap","wrap:wrap;flex-direction:column"),
                    CSS.replace(".6666666667",".3"),
                    CSS.replace("var(--space) *", "var(--other) *"),
                    CSS+r".card\@wide {flex:1 1 auto}"):
            with self.subTest(css=css):
                self.assertNotEqual(tracks(css)[0]["cols"], 3)

    def test_percentages_and_repeated_resize(self):
        css = ".cards{display:flex;flex-wrap:wrap}.item{flex:0 0 50%}"
        self.assertEqual([t["cols"] for t in tracks(css,ROW.replace("card@wide","item"))], [2]*7)
        doc = Document("https://example.test/")
        doc.feed("<style>"+CSS+"</style>"+ROW)
        for width, n in [(1440,3), (390,1), (1024,3)]:
            node = next(x for x in doc.finish(width=width)["nodes"] if x["tag"]=="main")
            self.assertIn(f"-qh-columns:repeat({n},1fr)", node["style"])
        self.assertFalse(any("-qh-columns" in x["style"] for x in doc.nodes))

    def test_conflicting_sizing_falls_back_to_the_previous_layout(self):
        body = ROW.replace("card@wide","item").replace("<p ", '<p id="one" ', 1)
        css = ".cards{display:flex;flex-wrap:wrap}.item{flex:0 0 50%}"
        for extra in ("#one{flex:0 0 25%}", ".cards .item{flex:1}", ".cards{gap:10px}",
                      ".item{flex-basis:auto}", ".cards{flex-flow:column nowrap}"):
            with self.subTest(extra=extra):
                self.assertEqual([t["cols"] for t in tracks(css+extra,body)], [7]*7)

    def test_excess_rules_do_not_override_the_painter(self):
        css = ".cards{display:flex;flex-wrap:wrap}" + ".item{flex:0 0 50%}"*1100
        self.assertEqual([t["cols"] for t in tracks(css,ROW.replace("card@wide","item"))], [7]*7)

    def test_higher_priority_and_later_rules(self):
        body = ROW.replace("card@wide","item").replace("<p ", '<p id="one" ', 1)
        css = ".cards{display:flex;flex-wrap:wrap}.item{flex:0 0 50% !important}"
        self.assertEqual([t["cols"] for t in tracks(css+"#one{flex:1}.item{flex:1}",body)], [2]*7)
        self.assertEqual([t["cols"] for t in tracks(css+".item{flex:1!important}",body)], [7]*7)

    def test_scoped_conflicts_leave_unrelated_rows_intact(self):
        body = ROW.replace("card@wide","item")
        css = ".cards{display:flex;flex-wrap:wrap}.item{flex:0 0 50%}.other .item{flex:1}"
        self.assertEqual([t["cols"] for t in tracks(css,'<div class="other">'+body+'</div>'+body)],
                         [7]*7+[2]*7)
