"""Keep the locked counts separate from opt-in dynamic heading navigation."""
from contextlib import closing
import json
import os
from pathlib import Path
import sys
import unittest
from unittest.mock import patch
from urllib.parse import parse_qs, urlsplit

sys.path.insert(0, str(Path(__file__).parent))
from real_sites import (ROOT, Session, change_scripted_query, complete_search,
                        open_hit, search_probe)
from transport import Reply

ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
BASE = "https://library.test/"


class ResultRegions(unittest.TestCase):
    def run_dynamic(self, *, structured=True, field='', region='main', heading='h2',
                    update=True, status=200, cancel=False, opaque=False):
        def reply(url, *args, **kwargs):
            parts = urlsplit(url)
            if parts.path == "/find":
                word = parse_qs(parts.query)["term"][0]
                return Reply(json.dumps(word), url, "application/json", "", "", "", status=status)
            if parts.path != "/":
                word = ({"entry-1":"bibliotek","entry-2":"bygglov"}.get(parts.path.strip("/"))
                        if opaque else parts.path.strip("/"))
                return Reply(f"<title>{word}</title><h1>{word}</h1>", url, "text/html", "", "", "")
            html = "<form><input type=search name=term></form>"
            if parts.query:
                html = f"""<input type=search value=bibliotek>{field}
                    <{region} class="catalog-search__hits"><article>
                      <{heading}><a></a></{heading}>
                    </article></{region}>
                    <script>
                    const input=document.querySelector('input'), link=document.querySelector('a');
                    function show(q) {{
                        fetch('/find?term='+q).then(r=>r.json()).then(word=>{{
                            link.textContent=word;
                            link.href={"word==='bibliotek'?'/entry-1/':'/entry-2/'" if opaque else "'/'+word+'/'"};
                            {"history.replaceState(null,'','?term='+word);" if update else ""}
                        }});
                    }}
                    link.addEventListener('click', e=>{{{"e.preventDefault()" if cancel else ""}}});
                    input.addEventListener('input',()=>show(input.value));
                    show(input.value);
                    </script>"""
            return Reply(html, url, "text/html", "", "", "")

        with patch("browser.fetch", side_effect=reply) as network:
            result = search_probe(BASE, structured=structured)
        return result, [urlsplit(call.args[0]).path for call in network.call_args_list]

    def run_form_dynamic(self, *, method="get", action="/fallback", extra_field="",
                         decoy=False):
        def reply(url, *args, **kwargs):
            parts = urlsplit(url)
            if parts.path == "/api":
                word = parse_qs(parts.query)["term"][0]
                return Reply(json.dumps(word), url, "application/json", "", "", "")
            if parts.path not in ("/", "/results"):
                word = parts.path.strip("/")
                return Reply(f"<title>{word}</title><h1>{word}</h1>",
                             url, "text/html", "", "", "")
            if parts.path == "/":
                html = """
                    <form action=/fallback><input type=search name=searchrequest>
                      <button>Sök</button></form>
                    <script>
                    const input=document.querySelector('input');
                    document.querySelector('button').addEventListener('click',event=>{
                      window.location='/results#?cludoquery='+encodeURIComponent(input.value);
                      event.preventDefault();
                    });
                    </script>
                """
                return Reply(html, url, "text/html", "", "", "")
            word = parse_qs(parts.fragment.removeprefix("?"))["cludoquery"][0]
            decoy_form = ("<form action=/decoy><input type=search name=searchrequest "
                          "value=decoy><button>Decoy</button></form>") if decoy else ""
            html = f"""
                {decoy_form}
                <form id="verified-search" action="{action}" method="{method}">
                  <input type=search name=searchrequest value="{word}">{extra_field}
                  <button>Sök</button>
                </form>
                <main class="catalog-search__hits"><article><h3><a></a></h3></article></main>
                <script>
                const form=document.querySelector('#verified-search'), input=form.querySelector('input');
                const button=form.querySelector('button'), link=document.querySelector('a');
                function show(q) {{
                  fetch('/api?term='+encodeURIComponent(q)).then(r=>r.json()).then(word=>{{
                    link.textContent=word;
                    link.href='/'+word+'/';
                  }});
                }}
                button.addEventListener('click',event=>{{
                  event.preventDefault();
                  const q=input.value;
                  history.replaceState(null,'','#?cludoquery='+encodeURIComponent(q));
                  show(q);
                }});
                link.addEventListener('click',()=>{{}});
                show(input.value);
                </script>
            """
            return Reply(html, url, "text/html", "", "", "")

        with patch("browser.fetch", side_effect=reply) as network:
            result = search_probe(BASE, structured=True)
        return result, [urlsplit(call.args[0]).path for call in network.call_args_list]

    def test_strict_heading_probe_exercises_three_responses_and_keeps_old_counts(self):
        old, visits = self.run_dynamic(structured=False)
        self.assertFalse(complete_search(old))
        self.assertEqual(visits, ["/", "/", "/find"])
        result, visits = self.run_dynamic()
        self.assertTrue(complete_search(result), result)
        self.assertEqual(visits, ["/", "/", "/find", "/bibliotek/", "/", "/find", "/find", "/bygglov/"])
        self.assertEqual(result["matches"], 0)
        for stage in (result, result["back"], result["second"]):
            self.assertEqual(stage["additional_matches"], 1)
            self.assertEqual(stage["heading_matches"], 1)
            self.assertEqual([o["status"] for o in stage["fetch_observations"]], [200])

    def test_verified_heading_result_may_use_an_opaque_article_path(self):
        result, visits = self.run_dynamic(opaque=True)

        self.assertTrue(complete_search(result), result)
        self.assertEqual(visits,
                         ["/", "/", "/find", "/entry-1/", "/", "/find", "/find", "/entry-2/"])
        for stage in (result, result["back"], result["second"]):
            self.assertEqual(stage["heading_matches"], 1)

    def test_form_bound_dynamic_search_opens_restores_and_changes_query(self):
        result, visits = self.run_form_dynamic()

        self.assertTrue(complete_search(result), result)
        self.assertEqual(visits, ["/", "/results", "/api", "/bibliotek/",
                                  "/results", "/api", "/api", "/bygglov/"])
        for stage in (result, result["back"], result["second"]):
            self.assertEqual(stage["matches"], 0)
            self.assertEqual(stage["additional_matches"], 1)
            self.assertEqual(stage["heading_matches"], 1)
            self.assertEqual([row["status"] for row in stage["fetch_observations"]], [200])

    def test_second_query_uses_the_exact_verified_field_not_a_same_name_decoy(self):
        result, visits = self.run_form_dynamic(decoy=True)

        self.assertTrue(complete_search(result), result)
        self.assertNotIn("/decoy", visits)
        self.assertTrue(result["second"]["address_updated"])
        self.assertTrue(result["second"]["opened"] and result["second"]["distinct"])

    def test_form_bound_observer_rejects_unsafe_or_ambiguous_search_forms(self):
        cases = (
            {"method": "post"},
            {"action": "https://elsewhere.test/find"},
            {"extra_field": "<input type=search name=other value=bibliotek>"},
        )
        for options in cases:
            with self.subTest(options=options):
                result, visits = self.run_form_dynamic(**options)
                self.assertFalse(result["opened"], result)
                self.assertEqual(result["additional_matches"], 1)
                self.assertNotIn("heading_matches", result)
                self.assertNotIn("/bibliotek/", visits)

    def test_heading_probe_never_opens_unconfirmed_results(self):
        for options in (dict(region="nav"), dict(region="footer"), dict(heading="div"),
                        dict(field="<input type=search value=bibliotek>"), dict(status=403), dict(cancel=True)):
            with self.subTest(options=options):
                result, visits = self.run_dynamic(**options)
                self.assertFalse(result["opened"])
                self.assertNotIn("error", result)
                self.assertEqual(visits, ["/", "/", "/find"])
        result, visits = self.run_dynamic(update=False)
        self.assertFalse(complete_search(result))
        self.assertFalse(result["second"]["address_updated"])
        self.assertNotIn("/bygglov/", visits)

    def test_scripted_second_query_updates_a_query_like_fragment(self):
        address = BASE + "#?cludoquery=bibliotek"
        html = """
            <input type=search value=bibliotek>
            <script>
            const input=document.querySelector('input');
            input.addEventListener('input',()=>history.replaceState(
              null,'','#?cludoquery='+encodeURIComponent(input.value)));
            </script>
        """
        with patch("browser.fetch", return_value=Reply(
                html, address, "text/html", "", "", "")), \
                closing(Session(address, "compatible", ENGINE)) as session:
            page = session.render()
            result = {"query": "bygglov"}
            updated = change_scripted_query(session, page, "bibliotek", result)

        self.assertTrue(result["address_updated"], result)
        self.assertEqual(updated["address"], BASE + "#?cludoquery=bygglov")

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
