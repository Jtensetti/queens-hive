"""Bounded CSS identifier escapes in painter and measurement selectors."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
import styles


def node(tag="div", classes=(), ident=""):
    return dict(tag=tag,classes=list(classes),ident=ident,parent=-1)


class CSSNames(unittest.TestCase):
    def test_decodes_simple_and_hex_escapes_in_names(self):
        nodes=[node(classes=("sm:flex","w-1/2","hover+ready","state[open]","md@flex","pct%wide","alert!","café"),
                    ident="hero:wide")]
        css=(r".sm\:flex{display:flex}.w-1\/2{display:grid}"
             r".hover\+ready{visibility:hidden}.state\[open\]{display:block}"
             r".md\@flex{display:flex}.pct\%wide{display:grid}.alert\!{display:block}"
             r".caf\e9{visibility:hidden}#hero\3a wide{display:flex}")
        self.assertEqual(styles.prepare(css,nodes,1280)[0],
                         ".sm:flex{display:flex}.w-1/2{display:grid}"
                         ".hover+ready{visibility:hidden}.state[open]{display:block}"
                         ".md@flex{display:flex}.pct%wide{display:grid}.alert!{display:block}"
                         ".café{visibility:hidden}"
                         "#hero:wide{display:flex}")

    def test_compounds_descendants_is_and_cascade_share_decoded_names(self):
        nodes=[node(classes=("group:hover",),ident="root/one"),
               node("span",("sm:flex","w-1/2"),"item:two")]
        css=(r"div#root\/one.group\:hover > span#item\:two.sm\:flex{display:none}"
             r".group\3a hover .w-1\2f 2{display:grid}"
             r":is(.sm\:flex){display:block}"
             r".sm\3a flex{display:flex}")
        self.assertEqual(styles.prepare(css,nodes,1280)[0],
                         "div#root/one.group:hover > span#item:two.sm:flex{display:none}"
                         ".group:hover .w-1/2{display:grid}.sm:flex{display:flex}")

    def test_is_does_not_move_the_subject_across_a_combinator(self):
        nodes=[node(classes=("outer","container")),node("span",("leaf",))]
        nodes[1]["parent"]=0
        css=".outer:is(.container>.leaf){display:none}"
        self.assertEqual(styles.prepare(css,nodes,1280)[0],"")
        self.assertEqual(styles.measurement_sheets({"s":css},styles.selector_names(nodes),1280),[])

    def test_rejects_escaped_internal_delimiters_without_promoting_fragments(self):
        nodes=[node(classes=("bad>child","bad.compound","bad,list","bad name","ok:name"))]
        css=(r".bad\>child{display:none}.bad\.compound{display:none}"
             r".bad\,list{display:none}.bad\ name{display:none}"
             r".missing,.ok\:name{display:flex}")
        self.assertEqual(styles.prepare(css,nodes,1280)[0],".ok:name{display:flex}")
        self.assertEqual(styles.prepare(r".bad\,div{display:none}",nodes,1280)[0],"")
        self.assertEqual(styles.measurement_sheets({"s":r".bad\,div{width:7px}"},{"div"},1280),[])
        self.assertEqual(styles._selector_name(".sm\\3a\r\nflex")[0],".sm:flex")

    def test_measurement_preserves_source_escapes_and_exact_names(self):
        nodes=[node(classes=("sm:flex","w-1/2","fooa","bar"),ident="hero:wide")]
        css=(r".sm\:flex{display:flex}.w-1\2f 2{width:50%}"
             r"#hero\3a wide{height:40px}.foo\61  .bar{gap:4px}"
             r".absent\:name{display:none}")
        self.assertEqual(styles.measurement_sheets({"layout.css":css},styles.selector_names(nodes),1280),
                         [["layout.css",r".sm\:flex{display:flex}.w-1\2f 2{width:50%}"
                                        r"#hero\3a wide{height:40px}.foo\61  .bar{gap:4px}"]])

    def test_hex_terminators_are_consumed_once_and_star_is_preserved(self):
        # A terminator belongs to the preceding escape. This adversarial tail
        # must be rejected in one forward scan, never re-read as combinators.
        self.assertIsNone(styles._selector_name("." + r"\61 "*50 + "!"))
        nodes=[node(classes=("group:hover",)),node("span",("item",))]
        self.assertEqual(styles.prepare(r"*{display:block}.group\:hover > *{visibility:hidden}",nodes,1280)[0],
                         "*{display:block}.group:hover > *{visibility:hidden}")


if __name__ == "__main__":
    unittest.main()
