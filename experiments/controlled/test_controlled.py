"""Offline design checks. No GPU, application source, or network required."""

import copy
import unittest
from itertools import product
from pathlib import Path

from audit import check_handoff, check_review, lines, load, summarize
from diagnostics import diagnostics
from fixtures import CASES
from handoff import score_edit, update
from records import BUDGETS, CONDITIONS, EDGES, POLICIES, RECORDS, lookup, packet
from review import deliver, make_plan, score

RESULTS = Path(__file__).resolve().parent / "results"


class AgentStub:
    def __init__(self, request):
        self.request = request

    def ask(self, *args):
        return self.request


class CalibrationTests(unittest.TestCase):
    def test_complete_plan(self):
        cells = {tuple(job) for job in make_plan()}
        expected = set(product(CASES, BUDGETS, CONDITIONS))
        expected.update((t, "none", "source") for t in CASES)
        self.assertEqual(cells, expected)
        self.assertEqual(len(cells), len(make_plan()))

    def test_display_and_content_controls(self):
        for t, b in product(CASES, BUDGETS):
            with self.subTest(task=t, budget=b):
                text_ids, text = packet(t, "T0", b)
                graph_ids, graph = packet(t, "G0", b)
                masked_ids, masked = packet(t, "M0", b)
                _, grouped = packet(t, "G3", b)
                self.assertEqual(text_ids, graph_ids)
                self.assertEqual(text_ids, masked_ids)
                self.assertEqual(len(text), len(masked))
                self.assertEqual(
                    text.replace(" makes calls to ", " --calls--> "), graph
                )
                self.assertCountEqual(graph.splitlines(), grouped.splitlines())
                self.assertNotEqual(graph, grouped)
                delta = [
                    i
                    for i, (x, y) in enumerate(
                        zip(text.splitlines(), masked.splitlines(), strict=True)
                    )
                    if x != y
                ]
                self.assertEqual(delta, [text_ids.index(t)])
                self.assertNotIn(POLICIES[t][2], masked)

    def test_lookup_indexes_against_flat_records(self):
        index = load(RESULTS / "review-cal-01" / "protocol.json")["index"]
        for name, ids in index.items():
            mode, node = name.split(":")
            pos = {"incoming": 1, "outgoing": 0}[mode]
            expected = [
                key
                for key in RECORDS
                if (EDGES[key][pos] if key in EDGES else POLICIES[key][0]) == node
            ]
            self.assertEqual(ids, expected)

    def test_pagination_and_invalid_calls(self):
        index = load(RESULTS / "review-cal-01" / "protocol.json")["index"]
        for action in ("find", "incoming"):
            stub = AgentStub({"action": action, "term": "getSlotStyle"})
            results = [
                deliver(stub, "example", "slot", arm, "tight", index, 12, True)
                for arm in ("T2", "G2")
            ]
            self.assertEqual(results[0][0], lookup(index, action, "getSlotStyle")[:6])
            self.assertEqual(results[0][0], results[1][0])
            self.assertEqual(results[0][2], results[1][2])
            self.assertEqual(results[0][2][1]["start"], 3)
        stub = AgentStub({"action": "method", "term": "getSlotStyle"})
        ids, _, log = deliver(stub, "example", "slot", "T2", "tight", index, 12)
        self.assertEqual(ids, [])
        self.assertTrue(all(not q["valid"] for q in log))

    def test_missing_information_and_wrong_types(self):
        target = {"after": [1, 2, 3, 4], "callers": ["Viewer:111"], "changed": True}
        response = {
            "after": [True, 2, 3, 4],
            "callers": [],
            "changed": 1,
            "team": "unknown",
            "ticket": "unknown",
        }
        s = score("slot", response, target, False, True)
        self.assertIsNone(s["decision"])
        self.assertTrue(s["appropriate_unknown"])
        self.assertFalse(s["changed"] or s["output"] or s["sites"])
        response.update(team="design", ticket="V41")
        s = score("slot", response, target, False, False)
        self.assertTrue(s["unsupported"])
        self.assertFalse(s["decision"])

    def test_revision_preserves_wrong_answers(self):
        seed = {"W": [False, "A", 0], "Z": [False, "A", 0], "N": [False, "B", 0]}
        after, bad = update(
            seed, {"Z": [True, "A"], "N": [True, "D"], "W": ["true", "A"]}, 1
        )
        self.assertEqual(bad, ["W"])
        self.assertEqual(seed["Z"], [False, "A", 0])
        self.assertEqual(after["Z"], [True, "A", 1])
        self.assertEqual(after["W"], seed["W"])
        s = score_edit(seed, after, 1, {"W": True, "Z": False, "N": True})
        self.assertEqual(s["required"], ["W", "N"])
        self.assertEqual(s["verified"], [])  # Right value with a wrong source block.
        self.assertEqual(s["damaged"], ["Z"])

    def test_rejects_broken_lineage(self):
        p = RESULTS / "handoff-cal-01"
        rows = lines(p / "sessions.jsonl")
        rows[1]["snapshot"] = "repaired"
        with self.assertRaises(AssertionError):
            check_handoff(rows, load(p / "protocol.json"))

    def test_rejects_false_scores(self):
        p = RESULTS / "review-cal-01"
        rows = lines(p / "sessions.jsonl")
        altered = copy.deepcopy(rows)
        altered[0]["scores"]["output"] = not rows[0]["scores"]["output"]
        with self.assertRaises(AssertionError):
            check_review(altered, load(p / "protocol.json"))

    def test_reproduce_metrics(self):
        for name in ("review-cal-01", "review-cal-02", "handoff-cal-01"):
            p = RESULTS / name
            with self.subTest(run=name):
                self.assertEqual(summarize(p), load(p / "metrics.json"))

    def test_pairing_diagnostics(self):
        p = RESULTS / "handoff-cal-01"
        data = diagnostics(p)
        self.assertEqual(sum(data["paired_reads"].values()), 72)
        self.assertEqual(sum(data["record_vs_reader"].values()), 144)
        for claim in data["reader_by_claim"].values():
            self.assertEqual(sum(claim.values()), 24)

    def test_two_complete_review_calibrations(self):
        a, b = [RESULTS / name for name in ("review-cal-01", "review-cal-02")]
        first, second = [load(p / "protocol.json") for p in (a, b)]
        for key in (
            "jobs",
            "refs",
            "index",
            "source_hashes",
            "hidden_tests",
            "engine",
            "policies",
        ):
            self.assertEqual(first[key], second[key])
        self.assertNotIn("calibration_version", first)
        self.assertEqual(second["calibration_version"], 2)
        self.assertEqual(load(a / "checks.json"), load(b / "checks.json"))
        for p in (a, b):
            groups = diagnostics(p)["observed_search"]
            self.assertEqual(
                sum(sum(g["actions"].values()) for g in groups.values()), 32
            )


if __name__ == "__main__":
    unittest.main()
