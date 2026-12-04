import unittest

from backend.api.observation_review import audit_observations, checked_paragraph, observation_statistics
from backend.react_agent.capabilities import ToolError


class ObservationReviewTests(unittest.TestCase):
    def setUp(self):
        self.rows = [["UTC", "WVHT_m"],
                     ["2024-01-01T00:00Z", "1"], ["2024-01-01T00:30Z", "1"],
                     ["2024-01-01T01:00Z", "7"], ["2024-01-01T01:30Z", "99.00"],
                     ["2024-01-01T02:00Z", "6"], ["2024-01-02T00:00Z", "5"]]
        self.stats = observation_statistics(self.rows)
        self.good = {
            "paragraph": "全期最大值为7米，最高日中位数为5米。峰值附近存在观测空档。",
            "claims": [{"key": "period.max", "value": 7}, {"key": "peak_window", "value": "gap"},
                       {"key": "2024-01-02.median", "value": 5, "rank": "highest"}],
        }

    def test_checks_population_rank_and_gap(self):
        for claim, error in [
            ({"key": "period.median", "value": 7}, "复算"),
            ({"key": "2024-01-01.median", "value": "3.5", "rank": "highest"}, "排名"),
            ({"key": "peak_window", "value": "no_detected_gap"}, "间隔"),
        ]:
            with self.subTest(claim=claim), self.assertRaisesRegex(ValueError, error):
                checked_paragraph({**self.good, "claims": [claim, self.good["claims"][1]]}, self.stats)
        self.assertEqual(self.stats["valid"], 5)
        with self.assertRaises(ToolError):
            observation_statistics(self.rows + [self.rows[-1]])
        self.assertIsNone(observation_statistics([["date", "mean"]]))

    def test_rewrite_and_exhaustion(self):
        wrong = {**self.good, "claims": [{"key": "period.max", "value": 8}, self.good["claims"][1]]}
        def writer(model, prompt, payload):
            if "paragraph" in payload:
                return {"approved": True, "claims": self.good["claims"], "explanation": "峰值附近存在观测空档。"}
            if previous := payload["previous_attempts"]:
                self.assertIn("复算", previous[-1]["error"])
                return self.good
            return wrong

        text, attempts = audit_observations(None, writer, self.stats)
        self.assertEqual(text, self.good["paragraph"])
        self.assertEqual(len(attempts), 2)
        text, attempts = audit_observations(None, lambda *args: wrong, self.stats)
        self.assertIsNone(text)
        self.assertEqual(len(attempts), 3)

    def test_rejects_prose_that_reverses_correct_declared_rank(self):
        # The writer supplied the right raw values, but its prose assigns the top rank to the wrong day.
        draft = {
            "paragraph": "第一天的日中位数3.5米最高，峰值附近有空档。",
            "claims": [{"key": "2024-01-01.median", "value": "3.5"}, {"key": "peak_window", "value": "gap"}],
        }
        def model(_, prompt, payload):
            if "paragraph" in payload:
                return {"approved": True, "claims": [{**draft["claims"][0], "rank": "highest"}, draft["claims"][1]]}
            return draft

        text, attempts = audit_observations(None, model, self.stats)
        self.assertIsNone(text)
        self.assertTrue(all("排名" in attempt["error"] for attempt in attempts))
