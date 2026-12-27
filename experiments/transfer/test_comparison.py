"""Offline checks for distinct sessions and paired reader contrasts."""

import unittest

from comparison import HERE, summarize, wtl


class ComparisonTests(unittest.TestCase):
    def test_duplicates_and_invalid_answers(self):
        a = {"thread": "a", "answer": {"a": "1", "b": "0", "c": "1"}}
        b = {"thread": "b", "answer": {"a": "0", "b": "0", "c": "0"}}
        truth = {"a": "1", "b": "0", "c": "0", "d": "2"}
        self.assertEqual(
            wtl([(a, b, truth)] * 3), {"packets": 1, "wins": 1, "ties": 2, "losses": 1}
        )
        self.assertEqual(wtl([(a, {"thread": "c", "answer": None}, truth)])["wins"], 2)

    def test_frozen_astra(self):
        report = summarize(HERE / "results")
        self.assertEqual(
            (report["sessions"], report["logical_reads"], report["distinct_reads"]),
            (67, 64, 31),
        )
        self.assertEqual(
            report["by_writer"]["G"]["mean_count_across_read_views"]["joint"], 64
        )
        self.assertEqual(report["fixed"]["last-G"]["faithful"], 96)
        self.assertEqual(report["fixed"]["last-G"]["exact"], 32)
        self.assertEqual(report["fixed"]["gold-E"]["cost"]["output_tokens"], 980)
        self.assertEqual(report["fixed"]["source-code"]["cost"]["output_tokens"], 1421)
        for results in report["reader_wtl"].values():
            self.assertEqual(results["gold"]["ties"], 96)
            self.assertEqual(results["maintained_distinct"]["ties"], 120)


if __name__ == "__main__":
    unittest.main()
