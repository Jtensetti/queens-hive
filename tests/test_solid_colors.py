"""Conservative CSS background decoding and preservation of layout priority."""
from pathlib import Path
import sys
import unittest

sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"host"))
from styles import inline_backgrounds, prepare, properties, solid_color
from test_page import Document, render


def sheet(css, classes=("a","b"), count=1, width=1024):
    node = dict(tag="p", ident="", classes=classes)
    return prepare(css,[node]*count,width)[0]


class SolidColors(unittest.TestCase):
    def test_hex_names_and_rgb(self):
        for raw, expected in (("#F6c","#ff66cc"), (" #0A1B2c ","#0a1b2c"),
                              ("NAVY","#000080"), ("GrEeN","#008000"),
                              ("rgb(0, 128, 255)","#0080ff"), ("RGB(100% 50% 0%)","#ff8000"),
                              ("rgba(0%,100%,0%,1.0)","#00ff00"), ("rgb(1 2 3/100%)","#010203"),
                              ("rgb(100% 25.5 0)","#ff1a00")):
            with self.subTest(value=raw):
                self.assertEqual(solid_color(raw),expected)

    def test_unsupported_colors_do_not_override_valid_declarations(self):
        for value in ("#ff", "#12345678", "currentColor", "rgb(0 1 2 / .5)", "rgba(255,255,255,101%)",
                      "rgb(0,10%,3)", "rgb(2, 4 5)", "rgb(0 2 3/)", "rgb(1 2 3 4)", "rgb(256 1 2)",
                      "rgb(-1 0 0)", "rgb(0 0 100.1%)", "rgb(1 1 1/1/1)", "rgb(1 0 1) blue",
                      "red!importantblue", "r!importanted", "url(/banner)", "linear-gradient(red, blue)",
                      "red no-repeat", "blue, white", "#fff\x00", "rgb("+"0"*5000+" 0 0)"):
            with self.subTest(value=value[:32]):
                self.assertEqual(solid_color(value),"")
                self.assertEqual(properties("background:navy;background-color:"+value,{},900),
                                 {"background-color":"#000080"})

    def test_resets_and_shorthand_order(self):
        for value in ("transparent","initial","unset","none","rgba(10,20,30,0)"):
            with self.subTest(value=value):
                self.assertEqual(solid_color(value),"")
                self.assertEqual(properties("background-color:red;background:"+value,{},1000),
                                 {"background-color":"transparent"})
        self.assertEqual(properties("background-color:red;background:blue;background-color:inherit",{},1000),
                         {"background-color":"inherit"})
        self.assertEqual(properties("background:blue;background-color:#Fc0!important;color:White",{},1000),
                         {"background-color":"#ffcc00","color":"White"})

    def test_variables_and_media_rules(self):
        css = """:root{--surface: 1 2 3} .a{background:rgb(var(--surface) / 1)}
                 @media screen and (min-width:800px){.a{background-color:var(--other,#DeF)}}"""
        self.assertEqual(sheet(css,width=390),".a{background-color:#010203}")
        self.assertEqual(sheet(css,width=1024),".a{background-color:#ddeeff}")

    def test_root_properties_apply_before_definition_and_after_reassignment(self):
        css = """.a{background-color:var(--warn);color:var(--ink);font-size:var(--size)}
                 :root{--warn:red;--ink:#111;--size:1rem}
                 :root{--warn:#ffe921;--ink:navy;--size:2rem}"""
        self.assertEqual(sheet(css),".a{color:navy;font-size:32px;background-color:#ffe921}")

    def test_only_root_selector_list_members_contribute(self):
        css = """body, :root{--tone:navy}
                 :root .b{--tone:red} :root:hover{--tone:red} :not(:root){--tone:red}
                 [data-style=":root"]{--tone:red} html .b{--tone:red}
                 .a{background:var(--tone)}"""
        self.assertEqual(sheet(css),".a{background-color:#000080}")

    def test_root_specificity_and_case_sensitive_names(self):
        css = """:ROOT{--tone:red;--Tone:green !IMPORTANT}
                 html{--tone:blue;--Tone:orange}
                 :root{--Tone:blue}
                 .a{background:var(--tone);color:var(--Tone)}"""
        self.assertEqual(sheet(css),".a{color:green;background-color:#ff0000}")
        self.assertEqual(sheet(css+"html{--tone:navy!important}"),".a{color:green;background-color:#000080}")

    def test_forward_aliases_media_and_nested_fallback_functions(self):
        css = """.a{background:var(--surface);font-size:var(--absent,clamp(1rem, 3vw, 2rem))}
                 html{--surface:var(--a);--a:var(--b);--b:var(--c);--c:var(--missing,var(--d))}
                 :root{--d:rgb(10, var(--unknown, 20), 30)}
                 @media(min-width:800px){:root{--d:orange}}"""
        self.assertEqual(sheet(css,width=390),".a{font-size:16px;background-color:#0a141e}")
        self.assertEqual(sheet(css,width=900),".a{font-size:27px;background-color:#ffa500}")

    def test_cycles_and_invalid_dependencies_preserve_outer_fallback(self):
        css = """:root{--a:var(--b);--b:var(--a,red);--self:var(--self);--ok:green;
                       --unused:var(--ok,var(--unused));--bad:var(--missing)}
                 .a{background:var(--a,navy);color:var(--self,blue)}
                 .b{background:var(--bad,var(--unused,orange));font-size:var(--unknown)}"""
        self.assertEqual(sheet(css),".a{color:blue;background-color:#000080}.b{background-color:#008000}")

    def test_variable_limits_and_literal_strings(self):
        css = ':root{--v0:blue;'+"".join(f"--v{i}:var(--v{i-1})var(--v{i-1});" for i in range(1,80))+"}"
        self.assertEqual(sheet(css+'.a{font-family:"var(--v0)";color:var(--v79);background:var(--v0)}'),
                         '.a{font-family:"var(--v0)";background-color:#0000ff}')
        self.assertEqual(sheet(".a{color:var(--x);background:var(--x,#acf)}:root{--x:"+"r"*129+"}"),
                         ".a{background-color:#aaccff}")

    def test_inline_keeps_images_and_unrelated_declarations_intact(self):
        start = 'background-image:url("data:image/png;base64,abc;background:blue;"); color: #fee;'
        end = "background:url('/img;a') no-repeat;--unrelated:green"
        src = start+" BACKGROUND:blue;display:block;background-color:rgb(255 0 0);"+end
        self.assertEqual(inline_backgrounds(src),
                         start+"background-color:#0000ff;display:block;background-color:#ff0000;"+end)
        self.assertEqual(inline_backgrounds("background:red;background-color:invalid;overflow:auto"),
                         "background-color:#ff0000;;overflow:auto")
        self.assertEqual(inline_backgrounds("color:red; font-size:12px"),"color:red; font-size:12px")
        self.assertEqual(properties(start+end,{},1024),{"color":"#fee"})

    def test_url_contents_cannot_supply_a_color_to_layout(self):
        image = 'background-image:url("data:image/png;base64,abc; Background-Color: #123456;")'
        for prefix, expected in (("",[]), ("background:red;", ["#ff0000"])):
            markup = f"<p style='{prefix}{image}'>Example</p>"
            tree = Document("https://library.test/")
            tree.feed(markup)
            tree.finish()
            self.assertEqual(tree.nodes[1]["style"],prefix+image)
            self.assertEqual(tree.dom[1][2]["style"],prefix+image)
            self.assertEqual([r["background"] for r in render(markup) if r.get("background")],expected)

    def test_background_and_layout_orders_are_independent(self):
        self.assertEqual(sheet(".a{display:block}.b{display:inline}.a{background:red}"),
                         ".a{display:block}.b{display:inline}.a{background-color:#ff0000}")
        self.assertEqual(sheet(".a{background:red}.b{background:blue}.a{display:block}"),
                         ".a{background-color:#ff0000}.b{background-color:#0000ff}.a{display:block}")
        self.assertEqual(sheet(".a{background:red}.b{background:blue}.a{background-color:navy}"),
                         ".b{background-color:#0000ff}.a{background-color:#000080}")

    def test_spare_selector_budget_only(self):
        names = [f"c{i}" for i in range(50)]
        paint = "".join(f".{name}{{background:red}}" for name in names[:26])
        layout = "".join(f".{name}{{font-size:12px}}" for name in names[26:])
        baseline = sheet(layout,names,5000)
        self.assertEqual(baseline.count("{"),24)
        self.assertEqual(sheet(paint+layout,names,5000),baseline)

    def test_spare_byte_budget_only(self):
        names = [f"c{i}" for i in range(200)]
        rules = "".join(f".{name}{{font-family:{'x'*490}}}" for name in names)
        paint = "".join(f".{name}{{background:blue}}" for name in names)
        expected = sheet(rules,names)
        actual = sheet(paint+rules,names)
        self.assertLessEqual(len(actual),65536)
        self.assertGreater(len(expected),65000)
        self.assertTrue(actual.endswith(expected))
