"""Measure additional result markup without using it to navigate or pass a probe."""
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).parent))
from real_sites import ROOT, Session, open_hit, search_probe
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
BASE = "https://library.test/"


class ResultRegions(unittest.TestCase):
    def test_recorded_shapes_render_click_and_open_even_when_not_counted(self):
        controls = json.loads((ROOT / "docs/results/observer-b8102d7.json").read_text())
        for case in controls["cases"]:
            before, after = case["wrapper"]
            html = f"""{before}<a class="{case['anchorClass']}" href="/bibliotek/"></a>{after}
                <script>
                const link = document.querySelector("a");
                const title = document.createElement("span");
                title.textContent = "Bibliotek";
                link.append(title);
                link.addEventListener("click", () => {{}});
                </script>"""

            def reply(url, *args, **kwargs):
                self.assertIn(url, (BASE, BASE + "bibliotek/"))
                article = "<title>Bibliotek</title><h1>Bibliotek</h1>"
                return Reply(html if url == BASE else article, url, "text/html", "", "", "")

            with self.subTest(case=case["name"]), patch("browser.fetch", side_effect=reply) as network:
                with closing(Session(BASE, "compatible", ENGINE)) as session:
                    page = session.render()
                    result = {"query": "bibliotek"}
                    open_hit(session, page, result, ENGINE)
                    self.assertEqual(result["matches"], case["observerLinks"])
                    self.assertEqual(result["opened"], bool(case["observerLinks"]))
                    self.assertEqual(network.call_count, 1 + case["observerLinks"])
                    # Manually click skipped links in this isolated control only.
                    if not result["opened"]:
                        link, = [r for r in page["runs"] if r["data"] == "Bibliotek" and r["href"]]
                        self.assertGreaterEqual(link["target"], 0)
                        follow = session.click(link["target"])["follow"]
                        self.assertEqual(follow, BASE + "bibliotek/")
                        with closing(Session(follow, "compatible", ENGINE)) as dest:
                            self.assertEqual(dest.render()["title"], "Bibliotek")
                    self.assertEqual(network.call_count, 2)
                    self.assertEqual(result["matches"] + result["additional_matches"],
                                     case["expectedResultLinks"])

    def test_exclude_suggestions_navigation_unrelated_content_and_hidden_links(self):
        wrappers = [
            '<footer>{}</footer>', '<nav>{}</nav>', '<div role="navigation">{}</div>',
            '<div role="menu">{}</div>', '<div role="contentinfo">{}</div>',
            '<div role="listbox">{}</div>', '<div class="search-panel__suggestions">{}</div>',
            '<div class="search-autocomplete">{}</div>', '<div id="search-menu">{}</div>',
            '<div hidden>{}</div>',
        ]
        item = '<section class="search__results-list"><ul><li>{}</li></ul></section>'
        link = '<a href="/bibliotek-private">Bibliotek</a>'
        html = "".join(wrapper.format(item.format(link)) for wrapper in wrappers)
        html += f"""<section class="news__results"><article>{link}</article></section>
            <section class="research-results">{link}<ul><li>{link}</li></ul></section>
            <section class="search-no-results"><article>{link}</article></section>
            <section class="search-results">{link}<article><a href="/other">Other</a></article>
            <footer><article>{link}</article></footer></section>"""
        with patch("browser.fetch", return_value=Reply(html, BASE, "text/html", "", "", "")) as network:
            result = search_probe()
        self.assertEqual(result["matches"], 0)
        self.assertEqual(result["additional_matches"], 0)
        self.assertFalse(result["opened"])
        self.assertNotIn("private", repr(result))
        network.assert_called_once()

    def test_visible_negative_controls_remain_clickable(self):
        html = """<section class="search__results">
            <nav><ul><li><a href="/bibliotek-menu">Bibliotek</a></li></ul></nav>
            <footer><article><a href="/bibliotek-footer">Bibliotek</a></article></footer>
            <ul role="listbox"><li><a href="/bibliotek-suggest">Bibliotek</a></li></ul>
            </section><script>
            for (const link of document.querySelectorAll("a")) link.addEventListener("click", () => {});
            </script>"""
        with patch("browser.fetch", return_value=Reply(html, BASE, "text/html", "", "", "")) as network:
            with closing(Session(BASE, "compatible", ENGINE)) as session:
                page = session.render()
                result = {"query": "bibliotek"}
                open_hit(session, page, result, ENGINE)
                self.assertEqual((result["matches"], result["additional_matches"]), (0, 0))
                links = [r for r in page["runs"] if r["data"] == "Bibliotek" and r["href"]]
                self.assertEqual(len(links), 3)
                for link in links:
                    self.assertGreaterEqual(link["target"], 0)
                    self.assertEqual(session.click(link["target"])["follow"], link["href"])
            network.assert_called_once()

    def test_unique_additional_links_never_drive_navigation(self):
        def reply(url, *args, **kwargs):
            parts = urlsplit(url)
            if parts.path == "/":
                word = parse_qs(parts.query)["s"][0]
                primary = f'<a href="/{word}/">{word}</a>'
                extra = f'<a href="/{word}-private">{word}</a>'
                html = f"""<form><input type="search" name="s"><button>Go</button></form>
                    <div class="Catalog_SEARCH__results-list">
                        <ol><li>{extra}</li><li>{primary}</li></ol></div>
                    <section class="search-panel__hits">
                        <article>{extra}</article><article><a href="/private2">{word}</a></article>
                    </section>
                    <section part="results">{primary}</section>"""
            else:
                word = parts.path.strip("/")
                html = f"<title>{word}</title><h1>{word}</h1>"
            return Reply(html, url, "text/html", "", "", "")

        with patch("browser.fetch", side_effect=reply) as network:
            result = search_probe()
        self.assertEqual([urlsplit(c.args[0]).path for c in network.call_args_list],
                         ["/", "/bibliotek/", "/", "/", "/bygglov/"])
        self.assertTrue(result["restored"] and result["second"]["distinct"])
        self.assertEqual(result["matches"], 1)
        self.assertEqual(result["second"]["matches"], 1)
        for stage in (result, result["back"], result["second"]):
            self.assertEqual(stage["additional_matches"], 2)
        self.assertNotIn("private", repr(result))
