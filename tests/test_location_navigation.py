"""A Location href written by a trusted click can navigate the top document."""
import os
from contextlib import closing
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))

from browser import Session
from transport import Reply


ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
START = "https://library.test/start"


def control(page, kind):
    return next(key for key, value in page["controls"].items() if value["kind"] == kind)


class LocationNavigationTests(unittest.TestCase):
    def test_strict_window_and_document_location_assignments_navigate_once(self):
        for owner in ("window", "document"):
            with self.subTest(owner=owner):
                destination = f"https://library.test/{owner}-result"
                source = f'''<button type="button">Öppna</button><script>
                    "use strict";
                    let conversions=0;
                    document.querySelector("button").addEventListener("click",event=>{{
                      {owner}.location={{toString(){{conversions++;return "/{owner}-result"}}}};
                      if (conversions!==1) throw Error("location converted more than once");
                      event.preventDefault();
                    }});
                </script>'''

                def network(address, *_, **__):
                    if address == START:
                        return Reply(source, START, "text/html", "", "", "")
                    if address == destination:
                        return Reply(f"<h1>{owner}</h1>", destination, "text/html", "", "", "")
                    raise AssertionError(f"unexpected navigation: {address}")

                with patch("browser.fetch", side_effect=network) as send, \
                        closing(Session(START, "strict", ENGINE)) as session:
                    first = session.render()
                    button = next(run["target"] for run in first["runs"] if run["data"] == "Öppna")
                    result = session.click(button)

                    self.assertTrue(result["navigated"])
                    self.assertEqual(result["address"], destination)
                    self.assertEqual(result["scriptErrors"], 0)
                    self.assertIn(owner, [run["data"] for run in result["runs"]])
                    self.assertEqual([call.args[0] for call in send.call_args_list], [START, destination])

    def test_click_href_fragment_stays_in_the_current_document(self):
        source = """
            <button type="button">Hoppa</button><p id="next">Mål</p>
            <script>
              document.querySelector("button").addEventListener("click", event=>{
                location.href="/discarded";
                location.href="#next";
                event.preventDefault();
              });
            </script>
        """
        with patch("browser.fetch", return_value=Reply(
                source, START, "text/html", "", "", "")) as send, \
                closing(Session(START, "strict", ENGINE)) as session:
            first = session.render()
            button = next(run["target"] for run in first["runs"] if run["data"] == "Hoppa")
            result = session.click(button)

            self.assertNotIn("navigated", result)
            self.assertEqual(result["address"], START + "#next")
            self.assertEqual(result["scriptErrors"], 0)
            self.assertEqual(send.call_count, 1)

    def test_click_href_beats_default_form_and_preserves_query_and_fragment(self):
        destination = "https://library.test/results?source=site#?cludoquery=bibliotek"
        fallback = "https://library.test/fallback?searchrequest=bibliotek"
        source = """
            <form action="/fallback">
              <input type="search" name="searchrequest"><button>Sök</button>
            </form>
            <script>
              const input=document.querySelector("input");
              const button=document.querySelector("button");
              button.addEventListener("click", event=>{
                location.href="/discarded";
                let conversions=0;
                location.href={toString(){conversions++;return "/results?source=site#?cludoquery="+
                    encodeURIComponent(input.value)}};
                if (conversions!==1) throw Error("href converted more than once");
                event.preventDefault();
              });
            </script>
        """

        def network(address, *_, **__):
            if address == START:
                return Reply(source, START, "text/html", "", "", "")
            if address == destination:
                return Reply("<h1>Bibliotek</h1>", destination, "text/html", "", "", "")
            if address == fallback:
                return Reply("<h1>Wrong fallback</h1>", fallback, "text/html", "", "", "")
            raise AssertionError(f"unexpected navigation: {address}")

        with patch("browser.fetch", side_effect=network) as send, \
                closing(Session(START, "strict", ENGINE)) as session:
            first = session.render()
            field = control(first, "search")
            button = first["submitTargets"][str(first["controls"][field]["form"])]
            result = session.click(button, {field: "bibliotek"})

            self.assertTrue(result["navigated"])
            self.assertEqual(result["address"], destination)
            self.assertEqual(result["scriptErrors"], 0)
            self.assertIn("Bibliotek", [run["data"] for run in result["runs"]])
            self.assertEqual([call.args[0] for call in send.call_args_list], [START, destination])

    def test_unsafe_click_href_is_rejected_without_falling_back_or_stopping(self):
        for spelling in ("location.href", "window.location", "document.location"):
            for unsafe in ("http://library.test/result", "https://user:secret@library.test/result"):
                with self.subTest(spelling=spelling, unsafe=unsafe):
                    source = f"""
                        <button type="button">Öppna</button>
                        <output>pending</output>
                        <script>
                          "use strict";
                          let conversions=0;
                          document.querySelector("button").addEventListener("click", event=>{{
                            {spelling}={{toString(){{conversions++;return {unsafe!r}}}}};
                            document.querySelector("output").textContent=String(conversions);
                            event.preventDefault();
                          }});
                        </script>
                    """
                    with patch("browser.fetch", return_value=Reply(
                            source, START, "text/html", "", "", "")) as send, \
                            closing(Session(START, "strict", ENGINE)) as session:
                        first = session.render()
                        button = next(run["target"] for run in first["runs"] if run["data"] == "Öppna")
                        result = session.click(button)

                        self.assertNotIn("navigated", result)
                        self.assertEqual(result["address"], START)
                        self.assertEqual(result["scriptErrors"], 0)
                        self.assertIn("1", [run["data"] for run in result["runs"]])
                        self.assertEqual(send.call_count, 1)
                        self.assertEqual(session.status, "active")

    def test_startup_and_timer_href_never_gain_a_later_click_activation(self):
        source = """
            <button type="button">Stanna</button>
            <output>pending</output>
            <script>
              let conversions=0;
              location.href={toString(){conversions++;return "/startup"}};
              setTimeout(()=>{
                location.href={toString(){conversions++;return "/timer"}};
                document.querySelector("output").textContent=String(conversions);
              },0);
              document.querySelector("button").addEventListener("click", event=>event.preventDefault());
            </script>
        """
        with patch("browser.fetch", return_value=Reply(
                source, START, "text/html", "", "", "")) as send, \
                closing(Session(START, "strict", ENGINE)) as session:
            first = session.render()
            self.assertEqual(first["address"], START)
            self.assertNotIn("navigated", first)
            self.assertIn("2", [run["data"] for run in first["runs"]])
            button = next(run["target"] for run in first["runs"] if run["data"] == "Stanna")
            result = session.click(button)

            self.assertNotIn("navigated", result)
            self.assertEqual(result["address"], START)
            self.assertEqual(result["scriptErrors"], 0)
            self.assertEqual(send.call_count, 1)

    def test_global_location_assignments_outside_click_never_gain_activation(self):
        source = '''<button type="button">Stanna</button><output>pending</output><script>
            "use strict";
            let conversions=0;
            window.location={toString(){conversions++;return "/startup"}};
            Promise.resolve().then(()=>{
              document.location={toString(){conversions++;return "/promise"}};
            });
            setTimeout(()=>{
              window.location={toString(){conversions++;return "/timer"}};
              document.querySelector("output").textContent=String(conversions);
            },0);
            document.querySelector("button").addEventListener("click",event=>event.preventDefault());
        </script>'''
        with patch("browser.fetch", return_value=Reply(
                source, START, "text/html", "", "", "")) as send, \
                closing(Session(START, "strict", ENGINE)) as session:
            first = session.render()
            self.assertEqual(first["address"], START)
            self.assertNotIn("navigated", first)
            self.assertIn("3", [run["data"] for run in first["runs"]])
            button = next(run["target"] for run in first["runs"] if run["data"] == "Stanna")
            result = session.click(button)

            self.assertNotIn("navigated", result)
            self.assertEqual(result["address"], START)
            self.assertEqual(result["scriptErrors"], 0)
            self.assertEqual(send.call_count, 1)

    def test_promise_created_inside_click_cannot_navigate_after_the_handler(self):
        source = '''<button type="button">Stanna</button><output>pending</output><script>
            "use strict";
            document.querySelector("button").addEventListener("click",event=>{
              Promise.resolve().then(()=>{
                window.location="/late";
                document.querySelector("output").textContent="promise settled";
              });
              event.preventDefault();
            });
        </script>'''
        with patch("browser.fetch", return_value=Reply(
                source, START, "text/html", "", "", "")) as send, \
                closing(Session(START, "strict", ENGINE)) as session:
            first = session.render()
            button = next(run["target"] for run in first["runs"] if run["data"] == "Stanna")
            result = session.click(button)

            self.assertNotIn("navigated", result)
            self.assertEqual(result["address"], START)
            self.assertIn("promise settled", [run["data"] for run in result["runs"]])
            self.assertEqual(result["scriptErrors"], 0)
            self.assertEqual(send.call_count, 1)


if __name__ == "__main__":
    unittest.main()
