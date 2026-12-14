"""Keep diagnostic failures visible even when the ordinary realm succeeds."""
from contextlib import redirect_stdout
from io import StringIO
import json
import sys
import unittest
from unittest.mock import patch

import benchmark_api_compare as probe


class BenchmarkAPICompare(unittest.TestCase):
    def test_partial_or_malformed_result_cannot_pass(self):
        complete = dict.fromkeys(probe.FEATURES, True)
        for data in ({}, dict(complete, fetch=1), dict(complete, extra=True),
                     dict(reversed(complete.items()))):
            with self.assertRaises(ValueError):
                probe.decode(json.dumps(data))

    def test_restricted_failure_is_preserved_in_report_and_exit_status(self):
        normal = dict.fromkeys(probe.FEATURES, True)
        restricted = dict(normal, Worker=False)
        output = StringIO()
        with patch.object(sys, "argv", ["compare", "--browser", "crownboard"]), \
                patch.object(probe, "crownboard", side_effect=[normal, restricted]), \
                patch.object(probe.Path, "read_bytes", return_value=b"fixture"), \
                redirect_stdout(output):
            self.assertEqual(probe.main(), 1)
        report = json.loads(output.getvalue())
        self.assertEqual(report["results"], {"normal": normal, "restricted": restricted})
        self.assertNotIn("score", report)
