"""Synthetic paired panel with no model calls."""

import json
import unittest
from itertools import product

if __package__:
    from .ramp_stats import score
else:
    from ramp_stats import score


def panel():
    cases, answers = [], {}
    gold = {"q1": "N100", "q2": "N200"}
    for d, n, r in product((2, 4, 6), (0, 24, 72), (1, 2, 3)):
        cid = f"d{d}-n{n}-r{r}"
        cases.append(
            {
                "id": cid,
                "depth": d,
                "noise": n,
                "rep": r,
                "gold": gold,
                "modes": {"q1": "live", "q2": "replay"},
            }
        )
        # G wins by two, loses by one, then ties on different questions.
        answers[cid + "-E"] = [{}, gold, {"q1": "N100"}][r - 1]
        answers[cid + "-G"] = [gold, {"q1": "N100"}, {"q2": "N200"}][r - 1]
    return cases, answers


class RampStats(unittest.TestCase):
    def test_pairing(self):
        stats = score(*panel())
        self.assertEqual(json.loads(json.dumps(stats)), stats)
        s = stats["overall"]
        self.assertEqual(
            (s["n"], s["E"], s["G"], s["both"], s["neither"]), (54, 27, 36, 9, 0)
        )
        self.assertEqual(s["delta_pp"], 16.667)
        self.assertEqual(s["packets"], {"improved": 9, "tied": 9, "worse": 9})
        self.assertEqual(s["questions"], {"improved": 27, "tied": 9, "worse": 18})
        self.assertEqual(stats["by_case"]["d2-n0-r3"]["both"], 0)
        self.assertEqual(stats["by_condition"]["d4-n24"]["n"], 6)
        self.assertEqual(stats["by_depth"]["6"]["n"], 18)
        self.assertEqual(stats["by_noise"]["72"]["n"], 18)
        self.assertEqual(stats["by_mode"]["live"]["delta_pp"], 0)
        self.assertEqual(stats["by_mode"]["replay"]["delta_pp"], 33.333)

    def test_omit_all_cells_of_a_repeat(self):
        stats = score(*panel())
        self.assertEqual(stats["by_rep"]["1"]["delta_pp"], 100)
        omitted = stats["leave_one_rep_out"]
        self.assertEqual(
            [omitted[str(i)]["delta_pp"] for i in (1, 2, 3)], [-25, 50, 25]
        )
        self.assertTrue(all(s["n"] == 36 for s in omitted.values()))

    def test_strict_values_and_missing_responses(self):
        case = panel()[0][0]
        del case["modes"]
        for bad in (
            None,
            [],
            {},
            {"q1": "N100 ", "q2": "n200"},
            {"q1": True, "q2": ["N200"]},
        ):
            result = score([case], {case["id"] + "-E": bad})
            self.assertEqual(result["overall"]["neither"], 2)
            self.assertIsNone(result["leave_one_rep_out"]["1"]["delta_pp"])
        with self.assertRaises(ValueError):
            score([case, case], {})


if __name__ == "__main__":
    unittest.main()
