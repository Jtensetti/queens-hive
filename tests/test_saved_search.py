"""Verify offline capture plans against a loopback TLS server and simulated downloads."""
import json
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch

from test_page import ENGINE
from bench_saved_search import SITE, builds, capture


class SavedSearch(unittest.TestCase):
    def test_paired_replay_requires_both_engines_and_records_exact_builds(self):
        with tempfile.TemporaryDirectory() as temp:
            base, current = Path(temp)/"old", Path(temp)/"new"
            for tree in (base,current):
                (tree/".build").mkdir(parents=True)
                (tree/".build/hive-page").write_bytes(b"common")
            with patch("bench_saved_search.ROOT",current):
                (current/".build/crownboard-js").write_bytes(b"new")
                old,new = builds(base,False)
                self.assertEqual(old[2:],new[2:])
                with self.assertRaises(FileNotFoundError):
                    list(builds(base,True))
                (base/".build/crownboard-js").write_bytes(b"old")
                old,new = builds(base,True)
                self.assertEqual(old[2],base/".build")
                self.assertEqual(new[2],current/".build")
                self.assertEqual(old[3]["hive-page"],new[3]["hive-page"])
                self.assertNotEqual(old[3]["crownboard-js"],new[3]["crownboard-js"])

    def collect(self, html, headers="", scripts=None):
        requests = []

        def download(command):
            url = command[-1]
            self.assertTrue(url.startswith(SITE))
            path = url[len(SITE):]
            requests.append(path)
            if not path:
                body, media = html, "text/html"
            elif path.endswith(".css"):
                body, media = "p{color:red}", "text/css"
            else:
                body, media = scripts[path], "application/javascript"
            Path(command[command.index("-o")+1]).write_text(body)
            response = f"HTTP/2 200\r\nContent-Type: {media}\r\n"
            if not path:
                response += headers
            return (response+"\r\n").encode()

        with tempfile.TemporaryDirectory() as temp, patch("subprocess.check_output", side_effect=download):
            directory = Path(temp)/"fixture"
            capture(directory, engine=ENGINE)
            data = json.loads((directory/"fixture.json").read_text())
            self.assertCountEqual(data["files"], ["/"+path for path in requests])
            return data

    def test_meta_only_and_static_imports_without_executing_page_code(self):
        styles = "".join(f'<link rel="stylesheet" href="{i}.css">' for i in range(12))
        fixture = self.collect(
            '<meta http-equiv="Content-Security-Policy" content="upgrade-insecure-requests">'
            '<script type="module" src="root.js"></script>' + styles,
            scripts={"root.js": 'import "./child.js"; fetch("/never")',
                     "child.js": 'import "./root.js";'})
        self.assertEqual(fixture["csp"], [])  # Never turn a meta policy into an HTTP header.
        self.assertEqual(set(fixture["files"]), {"/","/root.js","/child.js"} |
                         {f"/{i}.css" for i in range(12)})

    def test_meta_and_header_intersect_before_capture(self):
        fixture = self.collect(
            """<meta http-equiv="Content-Security-Policy" content="script-src 'none'">
            <script src="blocked.js"></script>
            <link rel="stylesheet" href="blocked.css">""",
            "Content-Security-Policy: script-src 'self'; style-src 'unsafe-inline'\r\n")
        self.assertEqual(list(fixture["files"]), ["/"])

    def test_unsupported_and_inert_policies_do_not_authorize_capture(self):
        for html in ('<meta http-equiv="Content-Security-Policy" content="sandbox">',
                     '<template><meta http-equiv="Content-Security-Policy" '
                     'content="upgrade-insecure-requests"></template>'):
            with self.assertRaisesRegex(ValueError,"admitted script policy"):
                self.collect(html + '<script src="blocked.js"></script>')
