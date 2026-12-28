"""Controls exercise only detector inputs and executable labels."""

import copy
import json
import unittest
from collections import Counter
from pathlib import Path
from unittest.mock import patch

if __package__:
    from . import placebo
else:
    import placebo


def _tiny():
    old = {
        "nodes": dict.fromkeys("abpq"),
        "edges": [["a", "p"], ["b", "q"]],
        "entry": {"R1": "a", "R2": "b"},
        "answers": {"R1": "A", "R2": "C"},
    }
    report = {
        "nodes": {n: {"modified": n == "p"} for n in old["nodes"]},
        "impacts": {"R1": {"paths": [["a", "p"]]}, "R2": {"paths": []}},
    }
    return {
        "cases": {"demo": {"versions": [old, {"answers": {"R1": "D", "R2": "C"}}]}},
        "detector": {"demo": [report]},
    }


class TestPlacebo(unittest.TestCase):
    @patch.object(placebo, "DRAWS", 20)
    def test_single_possible_alternative(self):
        protocol = _tiny()
        original = copy.deepcopy(protocol)
        result = placebo.summarize(protocol)
        self.assertEqual(protocol, original)
        self.assertEqual(result, placebo.summarize(protocol))
        self.assertEqual(result, json.loads(json.dumps(result, allow_nan=False)))
        total = result["overall"]
        self.assertEqual(total, result["by_repo"]["demo"])
        self.assertEqual(total["edge_change_rate"], 1)
        for arm, tp, fp in [
            ("original", 1, 0),
            ("rewired", 0, 1),
            ("equal_alerts", 0.5, 0.5),
        ]:
            self.assertEqual((total[arm]["tp"], total[arm]["fp"]), (tp, fp))
        support = result["support"]["demo"][0]
        self.assertEqual(support["draws"], 20)
        self.assertEqual(support["distinct_graphs"], 1)
        self.assertEqual(support["distinct_alert_sets"], 1)
        self.assertEqual(support["alert_set_change_rate"], 1)

    def test_randomization_preserves_both_degrees_and_acyclicity(self):
        edges = frozenset(map(tuple, ("ab", "ac", "bd", "be", "ce", "cf", "df")))
        shuffled = list(placebo._rewire(edges, "topology", 100))
        self.assertEqual(len(shuffled), 100)
        self.assertGreater(len(set(shuffled)), 1)
        for sample in shuffled:
            self.assertNotEqual(edges, sample)
            self.assertEqual(len(edges), len(sample))
            for end in (0, 1):
                self.assertEqual(
                    Counter(e[end] for e in edges), Counter(e[end] for e in sample)
                )
            self.assertTrue(all(a not in placebo.walk(b, sample) for a, b in sample))

    @patch.object(placebo, "DRAWS", 5)
    def test_no_legal_alternative(self):
        protocol = _tiny()
        protocol["cases"]["demo"]["versions"][0]["edges"].pop()
        result = placebo.summarize(protocol)
        self.assertIsNone(result["overall"]["rewired"])
        self.assertEqual(result["support"]["demo"][0]["draws"], 0)

    def test_replay_mismatch(self):
        protocol = _tiny()
        protocol["detector"]["demo"][0]["impacts"]["R1"]["paths"] = []
        with self.assertRaisesRegex(ValueError, "frozen detector"):
            placebo.summarize(protocol)

    def test_shared_entry_and_direct_drift(self):
        entries = {"R1": "a", "R2": "a", "R3": "b"}
        edges = [("a", "b"), ("b", "c")]
        self.assertEqual(placebo._alerts(entries, {"a"}, edges), {"R1", "R2"})
        self.assertEqual(placebo._alerts(entries, {"c"}, edges), set(entries))

    def test_frozen_protocol_when_available(self):
        path = (
            Path(__file__).resolve().parents[2]
            / "target/cascade-lab/gpt-6-sol/protocol.json"
        )
        if not path.is_file():
            self.skipTest("Requires local frozen protocol")
        protocol = json.loads(path.read_text())
        result = placebo.summarize(protocol)
        total = result["overall"]
        self.assertEqual(
            (total["steps"], total["records"], total["changed"]), (8, 48, 18)
        )
        self.assertEqual((total["original"]["tp"], total["original"]["fp"]), (18, 7))
        self.assertEqual(total["equal_alerts"]["alerts"], 25)
        self.assertAlmostEqual(total["equal_alerts"]["tp"], 31 / 3, places=4)
        for support in result["support"].values():
            for row in support:
                self.assertEqual(row["draws"], placebo.DRAWS)
                self.assertGreater(row["distinct_graphs"], 1)
        self.assertAlmostEqual(
            sum(group["rewired"]["fp"] for group in result["by_repo"].values()),
            total["rewired"]["fp"],
            places=3,
        )


if __name__ == "__main__":
    unittest.main()
