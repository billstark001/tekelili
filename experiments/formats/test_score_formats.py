"""Small deterministic packets for validating the offline comparison."""

import json
import unittest

if __package__:
    from .score_formats import score, winner
else:
    from score_formats import score, winner


def example():
    cases, answers, states = [], {}, {}
    for service in range(4):
        for rep in range(1, 4):
            cid = f"s{service}-r{rep}"
            old = {"a": 0, "b": 2, "c": 1, "d": 0}
            new = {"a": 1, "b": 2, "c": 2, "d": 0}
            tickets = {k: "T" + k for k in new}
            cases.append(
                {
                    "id": cid,
                    "service": f"system {service}",
                    "rep": rep,
                    "before": old,
                    "after": new,
                    "tickets": tickets,
                    "queries": [
                        tuple(pair)
                        for pair in ("ab", "ba", "cb", "bc", "ac", "ca", "bd", "db")
                    ],
                }
            )
            for arm in "ABCDX":
                name = f"{cid}-w-{arm}"
                answers[name] = dict(new)
                if arm != "A":
                    states[name] = dict(new)
            for arm in "ABCDXF":
                reply = answers[f"{cid}-r-{arm}"] = {}
                for i, pick in enumerate("aacbaabb", 1):
                    reply[f"q{i}"] = pick
                    reply[f"p{i}"] = "UNKNOWN" if arm == "A" else tickets[pick]
    return cases, answers, states


class Scoring(unittest.TestCase):
    def test_reachable_and_ties(self):
        d = {"a": 2, "b": 0, "c": 2, "x": 0}
        for a, b, gold in ("aba", "baa", "aca", "cac", "bxb", "xbx"):
            self.assertEqual(winner(d, a, b), gold)

    def test_perfect_panel(self):
        result = score(*example())
        self.assertEqual(json.loads(json.dumps(result)), result)
        s = result["overall"]
        self.assertEqual(s["writer"]["A"]["changed"], {"hits": 24, "n": 24})
        self.assertEqual(s["reader"]["C"]["changed"], {"hits": 60, "n": 60})
        self.assertEqual(s["reader"]["C"]["old_on_change"]["hits"], 0)
        self.assertEqual(s["reader"]["A"]["unknown"], {"hits": 96, "n": 96})
        self.assertNotIn("winner_ticket", s["reader"]["A"])
        self.assertEqual(s["reader"]["C"]["wrong_saved_inherited"], {"hits": 0, "n": 0})
        self.assertEqual(
            result["by_service"]["system 2"]["writer"]["D"]["all"]["n"], 12
        )
        self.assertEqual(result["by_rep"]["2"]["reader"]["F"]["winner"]["n"], 32)
        self.assertEqual(
            result["by_case"]["s1-r2"]["reader"]["B"]["winner_ticket"]["hits"], 8
        )

    def test_independent_fields_and_pairing(self):
        cases, answers, states = example()
        answers["s0-r1-w-C"] = {"a": True, "b": 2.0, "c": "2", "d": False}
        answers["s0-r2-w-D"] = None
        answers["s0-r3-w-D"] = {}
        answers["s2-r2-r-D"]["q1"] = "b"
        answers["s2-r2-r-D"]["p2"] = "UNKNOWN"
        answers["s2-r2-r-A"] = None
        result = score(cases, answers, states)
        s = result["overall"]
        self.assertEqual(s["writer"]["C"]["all"], {"hits": 44, "n": 48})
        self.assertEqual(
            s["paired"]["writer"]["C-D"],
            {"wins": 2, "ties": 9, "losses": 1, "delta_pp": 8.333},
        )
        self.assertEqual(s["paired"]["reader"]["C-D"]["wins"], 1)
        self.assertEqual(s["reader"]["D"]["winner"]["hits"], 95)
        self.assertEqual(s["reader"]["D"]["winner_ticket"]["hits"], 94)
        self.assertEqual(s["reader"]["A"]["unknown"]["hits"], 88)

    def test_shared_and_separate_snapshots(self):
        cases, answers, states = example()
        states["s0-r1-w-C"] = cases[0]["before"]
        for arm in "BCDXF":
            answers[f"s0-r1-r-{arm}"]["q1"] = "b"
        cells = score(cases, answers, states)["by_case"]["s0-r1"]["reader"]
        for arm in "CDX":
            self.assertEqual(cells[arm]["wrong_saved_inherited"], {"hits": 1, "n": 5})
            self.assertEqual(cells[arm]["both_stored_joint"]["hits"], 2)
            self.assertEqual(cells[arm]["faithful_saved"]["hits"], 4)
        for arm in "BF":
            self.assertEqual(cells[arm]["both_stored_joint"]["hits"], 7)
            self.assertEqual(cells[arm]["wrong_saved_inherited"]["n"], 0)

    def test_missing_session_and_invalid_state(self):
        cases, answers, states = example()
        with self.assertRaises(KeyError):
            score(cases, {}, states)
        states["s1-r2-w-X"]["a"] = False
        with self.assertRaises(ValueError):
            score(cases, answers, states)
