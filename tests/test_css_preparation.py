from pathlib import Path
import sys
import unittest
from unittest.mock import patch

sys.path.insert(0, str(Path(__file__).resolve().parents[1] / "host"))
import styles


class CSSPreparation(unittest.TestCase):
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
