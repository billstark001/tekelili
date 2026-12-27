"""Reconstruct stored packets and exercise negative controls without new inference."""

import copy
import unittest

from ownership import impacts, material
from replay import HERE, NAMES, inspect_run, load_rows
from score_history import read_score, reconstruct
from systems import actual, delta
from transfer import probes, resolve


class ReplayTests(unittest.TestCase):
    def test_all_stored_metrics_and_prompts(self):
        identifiers = []
        for name in NAMES:
            path = HERE / "results" / name
            self.assertTrue((path / "metrics.json").is_file())
            inspect_run(path)
            identifiers.extend(r["thread"] for r in load_rows(path))
        self.assertEqual(len(set(identifiers)), len(identifiers))

    def test_changed_answer_breaks_packet_identity(self):
        rows = copy.deepcopy(load_rows(HERE / "results/history-01"))
        rows[0]["answer"] = {}
        with self.assertRaises(AssertionError):
            reconstruct(rows)

    def test_correct_parity_does_not_prove_inheritance(self):
        a, b = actual("jobs", 0), actual("jobs", 1)
        changed = delta(a, b)
        pairs = probes("jobs", 1)
        damaged = b.copy()
        first = next(pair for pair in pairs.values() if len(set(pair) & changed) == 1)
        for k in first:
            damaged[k] = ("OFF" if b[k].startswith("ON") else "ON") + "@" + b[k][-1]
        answers = {q: resolve(t, damaged) for q, t in pairs.items()}
        m, _, _ = read_score("jobs", 1, damaged, answers, changed - set(first))
        self.assertGreaterEqual(m["two_wrong_inputs"], 1)
        self.assertEqual(m["sensitive_exact"], 16)
        self.assertEqual(m["joint_both_flags"], 15)

    def test_one_wrong_clause_changes_exactly_two_impact_sets(self):
        saved, corrected = material().values()
        self.assertEqual(delta(saved, corrected), set())
        a, b = impacts(saved), impacts(corrected)
        self.assertEqual({q for q in a if a[q] != b[q]}, {"q2", "q4"})
        for q in ("q2", "q4"):
            self.assertEqual(set(a[q].split(",")) ^ set(b[q].split(",")), {"badge"})


if __name__ == "__main__":
    unittest.main()
