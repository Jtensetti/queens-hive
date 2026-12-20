import unittest

from test_page import Document, render


class GridAdmission(unittest.TestCase):
    def test_explicit_result_columns_keep_the_cover_beside_content(self):
        page = """<style>
            .result {display:grid;grid-template-columns:minmax(0,70%) minmax(8rem,30%)}
            .content {grid-column:1;grid-row:1}
            .cover {grid-column:2;grid-row:1}
            </style><main class="result"><img class="cover" src="/cover.png">
            <span class="content">Copy</span></main>"""
        for width in (390,1280):
            with self.subTest(width=width):
                runs = render(page,width)
                content = next(r for r in runs if r["kind"]=="text" and r["data"]=="Copy")
                cover = next(r for r in runs if r["kind"]=="image")
                self.assertEqual((content["tracks"][0]["row"],content["tracks"][0]["column"],
                                  content["tracks"][0]["percent"],content["tracks"][0]["minimumPixels"]),
                                 (0,0,70,0))
                self.assertEqual((cover["tracks"][0]["row"],cover["tracks"][0]["column"],
                                  cover["tracks"][0]["percent"],cover["tracks"][0]["minimumPixels"]),
                                 (0,1,30,128))

    def test_explicit_cover_leaves_the_auto_placed_content_in_the_first_column(self):
        page = """<style>
            .result {display:grid;grid-template-columns:minmax(0,70%) minmax(8rem,30%)}
            .cover {grid-column:2;grid-row:1}
            </style><main class="result"><figure class="cover"><img src="/cover.png"></figure>
            <div class="content"><span>Copy</span></div></main>"""
        for width in (390,1280):
            with self.subTest(width=width):
                runs = render(page,width)
                content = next(r for r in runs if r["kind"]=="text" and r["data"]=="Copy")
                cover = next(r for r in runs if r["kind"]=="image")
                self.assertEqual((content["tracks"][0]["column"],content["tracks"][0]["percent"]),(0,70))
                self.assertEqual((cover["tracks"][0]["column"],cover["tracks"][0]["percent"]),(1,30))

    def test_explicit_auto_matches_an_undeclared_grid_position(self):
        page = ("<style>.result{display:grid;grid-template-columns:70% 30%}"
                ".cover{grid-column:2;grid-row:1}</style>"
                "<main class=result><figure class=cover><img src=/cover.png></figure>"
                "<div class=content>Copy</div></main>")
        explicit = page.replace(".cover{", ".content{grid-column:auto;grid-row:auto}.cover{")
        self.assertEqual(render(page,1280),render(explicit,1280))

    def test_explicit_grid_placement_survives_selector_cap(self):
        decoy_css = "".join(
            f".a{i:02d}{{color:red;font-size:12px;font-weight:bold}}"
            for i in range(24)
        )
        classes = " ".join(f"a{i:02d}" for i in range(24))
        page = (f"<style>.g{{display:grid;grid-template-columns:1fr 1fr}}{decoy_css}"
                ".content{grid-column:1;grid-row:1}"
                ".cover{grid-column:2;grid-row:1}</style>"
                "<main class=g><img class=cover src=/c><b class=content>Copy</b></main>"
                f"<i class='{classes}'></i>" + "<i></i>" * 4795)
        doc = Document("https://example.test/")
        doc.feed(page)
        projected = doc.finish(width=390)
        self.assertGreater(len(doc.nodes),4800)
        self.assertIn(".content{grid-column:1;grid-row:1}",projected["css"])
        self.assertIn(".cover{grid-column:2;grid-row:1}",projected["css"])
        runs = render(page,390)
        content = next(r for r in runs if r["kind"]=="text" and r["data"]=="Copy")
        cover = next(r for r in runs if r["kind"]=="image")
        self.assertEqual((content["tracks"][0]["column"],cover["tracks"][0]["column"]),(0,1))

    def test_auto_placed_content_survives_selector_cap(self):
        decoy_css = "".join(f".a{i:02d}{{color:red;font-size:12px;font-weight:bold}}" for i in range(24))
        classes = " ".join(f"a{i:02d}" for i in range(24))
        page = (f"<style>.g{{display:grid;grid-template-columns:70% 30%}}{decoy_css}"
                ".cover{grid-column:2;grid-row:1}</style>"
                "<main class=g><figure class=cover><img src=/c></figure><div>Copy</div></main>"
                f"<i class='{classes}'></i>" + "<i></i>" * 4795)
        doc = Document("https://example.test/")
        doc.feed(page)
        projected = doc.finish(width=1280)
        self.assertGreater(len(doc.nodes),4800)
        self.assertIn(".cover{grid-column:2;grid-row:1}",projected["css"])
        runs = render(page,1280)
        content = next(r for r in runs if r["kind"]=="text" and r["data"]=="Copy")
        cover = next(r for r in runs if r["kind"]=="image")
        self.assertEqual((content["tracks"][0]["column"],cover["tracks"][0]["column"]),(0,1))

    def test_unsafe_explicit_placement_falls_back_to_dom_order(self):
        template = "minmax(0,70%) minmax(8rem,30%)"

        def positions(styles):
            children = "".join(f'<b style="{style}">{name}</b>'
                               for name,style in zip("ABC",styles))
            page = f'<main style="display:grid;grid-template-columns:{template}">{children}</main>'
            text = {r["data"]:r["tracks"][0] for r in render(page)
                    if r["kind"]=="text" and r["data"] in ("A","B","C")}
            return [(text[name]["row"],text[name]["column"]) for name in "ABC"]

        fallback = positions(["","",""])
        self.assertEqual(fallback,[(0,0),(0,1),(1,0)])
        cases = {
            "partial":["grid-column:2;grid-row:1","grid-column:1","grid-column:1;grid-row:2"],
            "overlap":["grid-column:2;grid-row:1","grid-column:2;grid-row:1","grid-column:1;grid-row:2"],
            "nonmonotonic":["grid-column:1;grid-row:2","grid-column:2;grid-row:1","grid-column:1;grid-row:3"],
            "skipped-row":["grid-column:1;grid-row:1","grid-column:1;grid-row:3","grid-column:2;grid-row:3"],
        }
        for bad in ("0","-1","33","auto","span 1","1 / 2"):
            cases["invalid-"+bad] = [f"grid-column:{bad};grid-row:1",
                                     "grid-column:2;grid-row:1","grid-column:1;grid-row:2"]
        for name,styles in cases.items():
            with self.subTest(name=name):
                self.assertEqual(positions(styles),fallback)

    def test_unsafe_fixed_minimum_grid_keeps_one_column(self):
        for value in ("minmax(128px,30%) minmax(0,70%)",
                      "1fr minmax(128px,30%)",
                      "minmax(0,60%) minmax(128px,30%)"):
            with self.subTest(value=value):
                body = f'<main style="display:grid;grid-template-columns:{value}"><b>A</b><b>B</b></main>'
                tracks = [r["tracks"][0] for r in render(body) if r["kind"]=="text"]
                self.assertEqual([track["cols"] for track in tracks],[1,1])

    def test_linked_thumbnails_keep_columns_with_spaced_grid_functions(self):
        cards = "".join(f'<a href="/{i}"><img src="/{i}.png">{i}</a>' for i in range(3))
        for tracks, columns in (("repeat( 3, minmax( 0 , 1fr ) )", [0, 1, 2]),
                                ("repeat(3,minmax(0px,1fr))", [0, 1, 2]),
                                ("repeat(3,minmax(0rem,1fr))", [0, 1, 2]),
                                ("repeat(3,minmax(.01rem,1fr))", [0, 0, 0]),
                                ("repeat(3,minmax(0%,1fr))", [0, 1, 2]),
                                ("repeat(3,minmax(1px,1fr))", [0, 0, 0]),
                                ("repeat(3,minmax(0,1fr,2fr))", [0, 0, 0])):
            with self.subTest(tracks=tracks):
                page = f'<main style="display:grid;grid-template-columns:{tracks}">{cards}</main>'
                images = [r for r in render(page) if r["kind"] == "image"]
                self.assertEqual([(r["href"], r["tracks"][0]["column"]) for r in images],
                                 [(f"/{i}", col) for i, col in enumerate(columns)])

    def test_repeat_between_navigation_tracks_matches_explicit_columns(self):
        links = "".join(f'<a href="/{i}">Link {i}</a>' for i in range(7))
        for width in (390, 1280):
            for value, expanded in (
                ("repeat(2,1fr) repeat(2,40px)", "1fr 1fr 40px 40px"),
                ("1fr repeat(31, 8px)", "1fr" + " 8px" * 31),
                ("1fr repeat(2, 96px)", "1fr 96px 96px"),
                ("1fr repeat(2,2.25rem)", "1fr 36px 36px"),
                ("3REM minmax(0, 1fr) .5rem", "48px minmax(0,1fr) 8px"),
                ("1fr repeat(2, minmax(0, .5fr))", "1000fr 500fr 500fr"),
                ("1.25fr 40px .375fr", "1250fr 40px 375fr"),
                ("20% .6fr 0.4fr", "20% 600fr 400fr"),
                ("repeat(2, 20%) minmax(0,1fr)", "20% 20% minmax(0,1fr)"),
                ("36px repeat(2, minmax(0, 1fr) 30px) 2fr", "36px minmax(0,1fr) 30px minmax(0,1fr) 30px 2fr"),
            ):
                with self.subTest(width=width, value=value):
                    body = f'<nav style="display:grid;grid-template-columns:{value};gap:calc(8px * 4)">{links}</nav>'
                    self.assertEqual(render(body, width), render(body.replace(value, expanded), width))

    def test_inline_search_button_stays_beside_the_field(self):
        body = ('<form style="display:inline-grid;grid-template-columns:1fr 4rem">'
                '<input type="search" name="q"><button>Go</button></form>')
        for width in (390, 1280):
            self.assertEqual(render(body, width), render(body.replace("4rem", "64px"), width))

    def test_fraction_total_below_one_leaves_space(self):
        page = '<nav style="display:grid;grid-template-columns:.25fr .4fr"><b>A</b><b>B</b></nav>'
        tracks = [r["tracks"][0] for r in render(page) if r["kind"] == "text"]
        self.assertEqual([(t["offset"], t["weight"], t["units"]) for t in tracks],
                         [(0, 250, 1000), (250, 400, 1000)])

    def test_invalid_or_oversized_repeat_keeps_one_column(self):
        for value in ("1fr 0.0001fr", "1fr 1.fr", "1fr 2.5px", "1fr .4.5fr", "1fr -0.5fr",
                      "1fr 1025rem", "1fr 1rem2rem", "1fr 2remrem", "1fr 1e999rem",
                      "1fr 16384.1fr", "1fr repeat(32, 1fr)", "1fr repeat(2,40px", "1fr repeat(0,40px)",
                      "1fr repeat(2,unknown)", "1fr repeat(2, minmax(0,1fr)", "repeat(2,1fr)40px",
                      "repeat(2,repeat(2,1fr))", "repeat(16,1fr) repeat(17,1fr)"):
            with self.subTest(value=value):
                body = f'<nav style="display:grid;grid-template-columns:{value}"><b>A</b><b>B</b></nav>'
                self.assertEqual(render(body), render(body.replace(value, "1fr")))

    def test_scoped_surfaces_and_responsive_columns_under_selector_cap(self):
        hints = "".join(f".hint{i}{{display:inline-flex}}" for i in range(360))
        elements = "".join(f'<i class="hint{i}"></i>' for i in range(360))
        page = f"""<style>.hide,.wait {{color:blue}}
            .group .hide {{display:none}} .group .wait {{visibility:hidden}}
            .group .item {{display:flex;flex-direction:column}}
            .group.raised .item {{background-color:#ffeb23}}
            .grid {{display:grid}}
            {hints}
            @media (min-width:800px) {{.wide {{grid-template-columns:repeat(3,minmax(0px,1fr))}}}}
            </style><main class="group raised grid wide">
            <section class="item">One</section><section class="item">Two</section>
            <section class="item">Three</section></main>
            <aside class="group"><section class="item">Outside</section>
            <div class="hide">Hidden</div><div class="wait">Waiting</div></aside>{elements}"""
        doc = Document("https://library.test/")
        doc.feed(page)
        css = doc.finish(width=1280)["css"]
        self.assertLessEqual(css.count("}"),120_000//len(doc.nodes))
        self.assertLessEqual(len(css),65536)
        for width,columns in ((390,1),(1280,3)):
            runs = render(page,width)
            text = {r["data"]:r for r in runs if r["kind"]=="text" and r["data"].strip()}
            self.assertEqual(set(text),{"One","Two","Three","Outside"})
            self.assertEqual(text["Two"]["tracks"][0]["cols"],columns)
            self.assertEqual(sum(r["background"]=="#ffeb23" for r in runs),3)
