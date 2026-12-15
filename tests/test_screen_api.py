"""The bounded Screen surface is stable and usable by async page code."""
import os
from contextlib import closing
from pathlib import Path
import sys
import unittest
from unittest.mock import patch

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "host"))

from browser import Session
from document import Document
from script import Realm
from transport import Reply


ENGINE = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page"))
SITE = "https://library.test/"


class ScreenApiTests(unittest.TestCase):
    def test_dimensions_are_read_only_and_stable_across_window_resize(self):
        tree = Document(SITE)
        tree.feed("<main></main>")
        tree.close()
        realm = Realm(ENGINE, SITE, tree, [], width=777, height=555, restricted=True)
        self.addCleanup(realm.close)

        first = realm.command(
            """
            "use strict";
            const check=ok=>{if (!ok) throw Error("check failed")};
            check(screen===window.screen);
            check(Number.isInteger(screen.width) && screen.width===777);
            check(Number.isInteger(screen.height) && screen.height===555);
            check(screen.availWidth===screen.width && screen.availHeight===screen.height);
            check(!("colorDepth" in screen) ||
                (Number.isInteger(screen.colorDepth) && screen.colorDepth>0 &&
                 screen.colorDepth<=64 && screen.pixelDepth===screen.colorDepth));
            const before=[screen.width,screen.height,screen.availWidth,screen.availHeight];
            try { screen.width=1 } catch (_) {}
            try { globalThis.screen={} } catch (_) {}
            check(screen===window.screen);
            check([screen.width,screen.height,screen.availWidth,screen.availHeight].join()===before.join());
            """,
            "s",
        )
        self.assertIs(first, True)

        self.assertIs(realm.command({"op": "resize", "width": 390, "height": 420}), True)
        resized = realm.command(
            """
            if (innerWidth!==390 || innerHeight!==420 ||
                screen.width!==777 || screen.height!==555 ||
                screen.availWidth!==777 || screen.availHeight!==555)
                throw Error("screen dimensions followed the window");
            """,
            "s",
        )
        self.assertIs(resized, True)

    def test_fetch_continuation_can_render_the_screen_resolution(self):
        source = """
            <p>loading</p><script>
            fetch('/api/result').then(response=>response.json()).then(result=>{
                document.querySelector('p').textContent=
                    result.title+' '+screen.width+'x'+screen.height;
            });
            </script>
        """

        def network(address, *_, **__):
            if address == SITE:
                return Reply(source, SITE, "text/html", "", "", "")
            if address == SITE + "api/result":
                return Reply('{"title":"Bibliotek"}', address, "application/json", "", "", "")
            raise AssertionError(f"unexpected request: {address}")

        with patch("browser.fetch", side_effect=network) as send, \
                closing(Session(SITE, "strict", ENGINE, width=777, height=555)) as session:
            page = session.render()
            self.assertEqual(send.call_count, 2)
            self.assertEqual(page["scriptErrors"], 0)
            self.assertIn("Bibliotek 777x555", [run["data"] for run in page["runs"]])


if __name__ == "__main__":
    unittest.main()
