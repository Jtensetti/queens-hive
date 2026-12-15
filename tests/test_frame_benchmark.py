"""The frame diagnostic distinguishes shared and private process memory."""
import unittest

from bench_frame_context import parse_smaps_rollup


class FrameBenchmarkMemory(unittest.TestCase):
    def test_rollup_separates_resident_proportional_and_private_pages(self):
        source = """Rss:                7608 kB
Pss:                5226 kB
Shared_Clean:       4700 kB
Private_Clean:       100 kB
Private_Dirty:       780 kB
Private_Hugetlb:      20 kB
Swap:                   0 kB
"""
        self.assertEqual(parse_smaps_rollup(source),
                         {"rss":7608,"pss":5226,"uss":900})

    def test_missing_or_malformed_values_stay_unknown(self):
        self.assertEqual(parse_smaps_rollup("Rss: nope kB\nShared_Clean: 12 kB\n"),
                         {"rss":None,"pss":None,"uss":None})


if __name__ == "__main__":
    unittest.main()
