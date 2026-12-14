"""In-memory checks for the scoring rules. No benchmark measurements."""
import hashlib
import json
from pathlib import Path
import unittest

from score_performance import METRICS, PAGES, score, template


class PerformanceGate(unittest.TestCase):
    def setUp(self):
        self.plan = template("linux")
        self.plan.update(os="test", hardware="test", network="local", viewport="1280x800")
        for name, spec in self.plan["browsers"].items():
            spec["version"] = name+"-1"
        for url, page in self.plan["pages"].items():
            page.update(fixture_sha256=hashlib.sha256(url.encode()).hexdigest(),
                        task="Open a link", expect="article")

    def runs(self):
        digest = hashlib.sha256(self.encode()).hexdigest()
        for url, page in self.plan["pages"].items():
            for cache in ("cold", "warm"):
                for name, spec in self.plan["browsers"].items():
                    for index in range(1, self.plan["rounds"]+1):
                        value = {"chrome": 100, "firefox": 120, "crownboard": 90, "extra": 130}[name]
                        yield dict(plan_sha256=digest, url=url, cache=cache, round=index,
                                   browser=name, version=spec["version"], status="ok",
                                   observed=page["expect"], fixture_sha256=page["fixture_sha256"],
                                   **dict.fromkeys(METRICS, value))

    def encode(self):
        return json.dumps(self.plan).encode()

    def evaluate(self, rows):
        return score(self.encode(), map(json.dumps, rows))

    def test_strict_boundary_and_nearest_rank_p95(self):
        fixed = Path(__file__).with_name("visual").joinpath("sites.txt").read_text().splitlines()
        self.assertEqual(len(set(PAGES)), 20)
        self.assertTrue(set(PAGES) <= {"https://"+url for url in fixed})
        rows = list(self.runs())
        for row in rows[:30]:
            row.update(energy_mj=105, peak_mib=105, usable_ms=90)
        rows[28]["usable_ms"] = 105
        rows[29]["usable_ms"] = 200
        report = self.evaluate(reversed(rows))
        self.assertTrue(report["passed"])
        self.assertEqual(len(report["groups"]), 40)
        first = report["groups"][0]["results"]["crownboard"]
        self.assertEqual(first["usable_ms"], dict(median=90, p95=105))

    def test_best_per_metric_and_tail_in_one_cache_block_overall_pass(self):
        rows = list(self.runs())
        for row in rows:
            if row["url"] != PAGES[-1] or row["cache"] != "warm":
                continue
            if row["browser"] == "firefox":
                row.update(energy_mj=85, input_ms=98)
            elif row["browser"] == "crownboard":
                row.update(peak_mib=106, usable_ms=106 if row["round"] > 28 else 90)
        report = self.evaluate(rows)
        self.assertFalse(report["passed"])
        last = report["groups"][-1]
        self.assertEqual(last["best"]["input_ms.median"], "firefox")
        self.assertEqual(last["best"]["usable_ms.p95"], "chrome")
        self.assertCountEqual(last["missed"], ["input_ms.median", "usable_ms.p95", "peak_mib.median",
                                               "peak_mib.p95", "energy_mj.median", "energy_mj.p95"])

    def test_invalid_or_failed_rows_are_never_scored(self):
        rows = list(self.runs())
        problems = [dict(energy_mj=0), dict(cpu_ms=True), dict(peak_mib=float("inf")),
                    dict(usable_ms=float("nan")), dict(input_ms=-1), dict(fcp_ms=111),
                    dict(observed="challenge"), dict(status="timeout"), dict(version="wrong"),
                    dict(plan_sha256="wrong"), dict(fixture_sha256="wrong")]
        for row, changes in zip(rows, problems):
            row.update(changes)
        del rows[89]["energy_mj"]
        report = self.evaluate(rows)
        self.assertFalse(report["passed"])
        self.assertEqual(len(report["errors"]), len(problems)+1)
        group = report["groups"][0]
        self.assertEqual(group["failed"]["firefox"], 1)
        self.assertNotIn("results", group)

    def test_one_missing_round_on_extra_browser_blocks_comparison(self):
        self.plan["browsers"]["extra"] = dict(version="1", engine="blink")
        rows = list(self.runs())
        report = self.evaluate(rows[:-1])
        self.assertFalse(report["passed"])
        self.assertEqual(report["groups"][-1]["missing"]["extra"], 1)
        self.assertNotIn("results", report["groups"][-1])

    def test_refuse_duplicate_or_out_of_range_ids(self):
        row = next(self.runs())
        for index in (1, 0, 31, 1.0, False):
            with self.assertRaises(ValueError):
                self.evaluate([row, {**row, "round": index}])

    def test_incomplete_plan_or_missing_required_browser(self):
        for changes in (dict(rounds=29), dict(platform="macos"), dict(hardware=""), dict(pages={}),
                        dict(platform="grapheneos"), dict(platform="windows"), dict(platform="ios")):
            with self.assertRaises(ValueError):
                score(json.dumps(dict(self.plan, **changes)).encode(), [])
        self.plan["browsers"]["firefox"]["engine"] = "blink"
        with self.assertRaises(ValueError):
            self.evaluate([])

    def test_ios_records_shared_engine_but_still_requires_each_product(self):
        self.plan["platform"] = "ios"
        self.plan["browsers"]["safari"] = dict(version="1", engine="webkit")
        for product in ("chrome", "firefox"):
            self.plan["browsers"][product]["engine"] = "webkit"
        group = self.evaluate([])["groups"][0]
        self.assertEqual(group["missing"], dict(crownboard=30, safari=30, firefox=30, chrome=30))
