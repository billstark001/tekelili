"""Check scoring on synthetic responses only. No CLI sessions or model calls."""

import json
import unittest

import controls
import score_controls
import session


class ControlScoring(unittest.TestCase):
    def setUp(self):
        cases = controls.inventory()
        self.rows = [
            {
                "id": job["id"],
                "input": session.digest(session.INSTRUCTION + job["prompt"]),
                "thread": job["id"],
                "usage": {"input_tokens": 1},
                "tools": [],
                "answer": dict(case["gold"]),
            }
            for case in cases
            for job in controls.plan([case])
        ]
        self.index = {row["id"]: row for row in self.rows}

    def test_perfect(self):
        m = score_controls.score(self.rows)
        self.assertEqual(json.loads(json.dumps(m)), m)
        for section, n in [("policy", 32), ("paths", 16)]:
            self.assertEqual(m[section]["answers"]["both"], n)
            self.assertEqual(m[section]["tasks"]["both"], 4)
            self.assertEqual(m[section]["errors"], {})
        for label in ("stable", "changed"):
            self.assertEqual(m["policy"]["counterfactual"][label]["both"], 8)
        self.assertEqual(m["bridge"]["correct"], 12)
        self.assertEqual(m["bridge"]["versions"]["b2"]["gold_yes"], 3)

    def test_invalid_and_missing_fields(self):
        self.index["h1-text"]["answer"] = None
        self.index["h2-graph"]["answer"]["q1"] += " "
        self.index["h3-text"]["answer"]["q2"] = True
        del self.index["h3-graph"]["answer"]["q2"]
        self.index["b1-text"]["answer"]["q1"] = False
        del self.index["b2-text"]["answer"]
        m = score_controls.score(self.rows)
        paths = m["paths"]
        self.assertEqual(
            paths["tasks"],
            {
                "n": 4,
                "both": 1,
                "graph_only": 1,
                "text_only": 1,
                "neither": 1,
                "text": 2,
                "graph": 2,
            },
        )
        self.assertEqual(paths["answers"]["graph_only"], 4)
        self.assertEqual(paths["questions"]["lost_live"]["neither"], 1)
        self.assertEqual(m["bridge"]["correct"], 5)

    def test_counterfactual(self):
        self.index["p2-graph"]["answer"].update(self.index["p1-graph"]["answer"])
        self.index["p3-text"]["answer"]["q3"] = "unrelated"
        m = score_controls.score(self.rows)["policy"]["counterfactual"]
        self.assertEqual(m["changed"]["text_only"], 4)
        self.assertEqual(m["stable"]["graph_only"], 1)
        self.assertEqual(m["stable"]["both"], 7)

    def test_wrong_prompt(self):
        self.rows[0]["input"] = "mismatch"
        with self.assertRaises(AssertionError):
            score_controls.score(self.rows)


if __name__ == "__main__":
    unittest.main()
