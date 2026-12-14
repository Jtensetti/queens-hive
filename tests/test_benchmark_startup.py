import unittest

from benchmark_startup import SITE, startup_status


class StartupEvidence(unittest.TestCase):
    def test_empty_frame_or_unrelated_request_is_not_a_start(self):
        state = dict(section="running", frames=1, sources=[])
        result = dict(clicked=True, after=state, uncaptured_documents=[SITE+"icon.png"])
        self.assertEqual(startup_status(result), dict(runner_created=True, frame_requested=False, started=False))
        state["sources"] = ["resources/test.html?value=1#entry"]
        self.assertFalse(startup_status(result)["started"])
        result["uncaptured_documents"].append(SITE+"resources/test.html?value=1")
        self.assertTrue(startup_status(result)["started"])
        result["clicked"] = False
        self.assertFalse(startup_status(result)["started"])
        result["clicked"] = True
        state["section"] = "home"
        self.assertFalse(startup_status(result)["started"])
