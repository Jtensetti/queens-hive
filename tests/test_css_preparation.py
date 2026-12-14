from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
import styles


class CSSPreparation(unittest.TestCase):
    def test_overflow_keeps_responsive_and_state_rules_in_source_order(self):
        # 5,000 nodes leave 24 slots. The long tail of unrelated descendant
        # rules must not split a base rule from its open or wide state.
        names=["item"+str(i) for i in range(24)]
        nodes=[dict(tag="div",classes=["open","list"],ident="",parent=-1),
               dict(tag="button",classes=["hidden","wide@lg","panel"]+names,ident="",parent=0)]
        nodes.extend(dict(tag="p",classes=[],ident="",parent=0) for _ in range(4998))
        filler="".join(".list ."+name+"{display:block}" for name in names)
        base=".hidden{display:none}.panel{display:none}"
        states=r".open .panel{display:block}@media(min-width:900px){.wide\@lg{display:flex}}"
        for width in (640,1280):
            css,_=styles.prepare(base+filler+states,nodes,width)
            self.assertEqual(css.count("{"),24)
            self.assertTrue(css.startswith(base))
            self.assertTrue(css.endswith(".open .panel{display:block}"+
                                         (".wide@lg{display:flex}" if width>=900 else "")))
            self.assertNotIn(".item23{",css)

    def test_compact_media_and_escaped_class_in_screen_and_measurement_sheets(self):
        nodes=[dict(tag="button",classes=["panel@wide"],ident="action",parent=-1)]
        names=styles.selector_names(nodes)
        query="screen and (min-width:78em)and (max-width:99.9375em)"
        css="@media "+query+r"{.panel\@wide{display:flex}}"
        for width,expected in ((1247,False),(1248,True),(1280,True),(1599,True),(1600,False)):
            with self.subTest(width=width):
                self.assertEqual(styles.screen(query,width),expected)
                self.assertEqual(styles.prepare(css,nodes,width),(".panel@wide{display:flex}" if expected else "",True))
                self.assertEqual(styles.measurement_sheets({"s":css},names,width),
                                 [["s",r".panel\@wide{display:flex}"]] if expected else [])
        for bad in (query.replace(")and (",")and("),query.replace("screen and (","screen and(")):
            self.assertFalse(styles.screen(bad,1280))
        for bad in (".panel@wide",r".panel\\@wide",r".panel\@missing"):
            rule=bad+"{display:flex}"
            self.assertEqual(styles.prepare(rule,nodes,1280)[0],"")
            self.assertFalse(styles.measurement_sheets({"s":rule},names,1280))

    def test_delimiters_in_comments_strings_and_escapes(self):
        css = r""".a{content:';}';x:"{\"";}/*{;}*/.b\;c{color:red}"""
        self.assertEqual([m[0] for m in styles.TOKEN.finditer(css)],
                         ["{", "';}'", ";", r'"{\""', ";", "}", "/*{;}*/", r"\;", "{", "}"])

    def test_repeated_media_respects_ancestors_and_resize(self):
        css = """
            @media(min-width:700px){.wide{color:red}}
            @media(max-width:699px){.narrow{color:blue}
                @media(min-width:700px){.never{color:gray}}}
            @layer base {
                @media(min-width:700px){.wide2{color:black}}
                @media(max-width:699px){.narrow2{color:white}}
            }
        """
        with patch.object(styles, "screen", wraps=styles.screen) as screen:
            for width, expected in ((700, [".wide", ".wide2"]), (699, [".narrow", ".narrow2"])):
                self.assertEqual([sel for sel, _ in styles.blocks(css, width)], expected)
                self.assertEqual(screen.call_count, 2)
                screen.reset_mock()

    def test_media_over_cache_budget_still_applies(self):
        css = "".join("@media(min-width:%dpx){.a{color:red}}" % i for i in range(128))
        css += "@media(min-width:500px){.b{color:black}}" * 2
        css += ("@media(" + " " * 256 + "min-width:500px){.c{color:white}}") * 2
        self.assertEqual([sel for sel, _ in styles.blocks(css, 500)], [".a"]*128 + [".b"]*2 + [".c"]*2)

    def test_prefilter_keeps_exact_classes_and_root_colors(self):
        nodes = [dict(tag="div", classes=["active", "sm:grid", "w-1/2"], ident="main", parent=-1)]
        css = r"""
            :ROOT,html { --tone:#123456 }
            div#main.active { color:var(--tone) }
            .sm\:grid,.w-1\/2 { display:grid }
            .active:hover,.missing #main,#bad,[hidden],.active + div,span { display:none }
        """
        self.assertEqual(styles.prepare(css, nodes, 1024, {})[0],
                         "div#main.active{color:#123456}.sm:grid{display:grid}.w-1/2{display:grid}")


if __name__ == "__main__":
    unittest.main()
