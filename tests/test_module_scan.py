"""Exercise Crownboard's bounded, parse-only static module scanner."""
import json
import os
from pathlib import Path
import subprocess
import time
import unittest


ROOT = Path(__file__).resolve().parents[1]
BINARY = Path(os.environ.get("HIVE_ENGINE", ROOT / ".build/hive-page")).with_name(
    "crownboard-js"
)
SCAN = "--scan-imports"
SOURCE_LIMIT = 1024 * 1024


class ModuleScan(unittest.TestCase):
    def scan(self, source: bytes | str, *extra: str) -> subprocess.CompletedProcess:
        if isinstance(source, str):
            source = source.encode("utf-8")
        return subprocess.run(
            [BINARY, SCAN, *extra],
            input=source,
            capture_output=True,
            env={},
            timeout=5,
        )

    def assert_rejected(self, source: bytes | str) -> subprocess.CompletedProcess:
        result = self.scan(source)
        self.assertNotEqual(result.returncode, 0)
        self.assertEqual(result.stdout, b"")
        return result

    def test_all_static_forms_are_unique_and_in_parser_order(self):
        source = r'''
            import "./side-effect.js";
            import primary from "./default.js";
            import {thing as alias} from "./named.js";
            import * as namespace from "./namespace.js";
            import secondary, {other} from "./default-named.js";
            import tertiary, * as another from "./default-namespace.js";
            export {remote as renamed} from "./export-from.js";
            export * from "./export-star.js";
            export * as bundle from "./export-namespace.js";
            import "./side-effect.js";

            // import "./line-comment.js";
            /* export * from "./block-comment.js"; */
            const quoted = "import './string.js'";
            const pattern = /import\s+["']\.\/regex\.js/;
            const template = `export * from "./template-text.js"`;
            void import("./dynamic.js");
            void import.meta.url;
            globalThis.mustNotRun = true;
            while (true) {}
        '''
        started = time.monotonic()
        result = self.scan(source)
        elapsed = time.monotonic() - started
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertLess(elapsed, 2)
        self.assertEqual(
            json.loads(result.stdout),
            [
                "./side-effect.js",
                "./default.js",
                "./named.js",
                "./namespace.js",
                "./default-named.js",
                "./default-namespace.js",
                "./export-from.js",
                "./export-star.js",
                "./export-namespace.js",
            ],
        )
        self.assertEqual(result.stdout.count(b"\n"), 1)
        self.assertEqual(result.stderr, b"")

    def test_empty_and_unicode_sources(self):
        empty = self.scan(b"")
        self.assertEqual((empty.returncode, empty.stdout), (0, b"[]\n"))

        source = 'import "./r\u00e4ka-\U0001f364.js"; import "./caf\\u00e9.js";'
        result = self.scan(source)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), ["./räka-🍤.js", "./café.js"])

    def test_syntax_attributes_and_bad_bytes_have_no_partial_output(self):
        secret = b"DO_NOT_LEAK_MODULE_SOURCE"
        cases = [
            b'import { broken from "./x.js"; //' + secret,
            b'import data from "./x.json" with {type: "json"}; //' + secret,
            b'export * from "./x.json" with {type: "json"}; //' + secret,
            b'import "./nul\x00module.js"; //' + secret,
            rb'import "./escaped-\u0000.js"; //' + secret,
            b'import "./bad-\xff.js"; //' + secret,
            b'import "./overlong-\xc0\xaf.js"; //' + secret,
            b'import "./surrogate-\xed\xa0\x80.js"; //' + secret,
            rb'import "./escaped-surrogate-\ud800.js"; //' + secret,
        ]
        for source in cases:
            with self.subTest(source=source[:40]):
                result = self.assert_rejected(source)
                self.assertNotIn(secret, result.stderr)

    def test_specifier_count_and_size_limits(self):
        twenty_four = "\n".join(f'import "./module-{i}.js";' for i in range(24))
        result = self.scan(twenty_four)
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(len(json.loads(result.stdout)), 24)

        self.assert_rejected(twenty_four + '\nimport "./module-24.js";')

        exact = "./" + "a" * 2046
        result = self.scan(f'import "{exact}";')
        self.assertEqual(result.returncode, 0, result.stderr)
        self.assertEqual(json.loads(result.stdout), [exact])
        self.assert_rejected(f'import "{exact}a";')

    def test_source_size_limit(self):
        exact = self.scan(b" " * SOURCE_LIMIT)
        self.assertEqual((exact.returncode, exact.stdout), (0, b"[]\n"), exact.stderr)
        self.assert_rejected(b" " * (SOURCE_LIMIT + 1))

    def test_switch_cannot_be_combined(self):
        for args in [
            (SCAN,),
            ("--restrict-codegen",),
            ("--unknown",),
        ]:
            with self.subTest(args=args):
                result = self.scan(b"", *args)
                self.assertEqual(result.returncode, 64)
                self.assertEqual(result.stdout, b"")


if __name__ == "__main__":
    unittest.main()
