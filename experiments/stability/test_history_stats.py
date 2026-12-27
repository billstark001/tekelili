"""Synthetic history panel. No CLI or model calls."""

import json
import unittest
from itertools import product

if __package__:
    from .history_stats import score
else:
    from history_stats import score


def panel(views="TEG"):
    records, controls = [], []
    for rep, i in product((1, 2, 3), range(32)):
        key = {"rep": rep, "memo": f"M{i}"}
        reads = {v: {"correct": v != "T", "faithful": v != "T"} for v in views}
        controls.append({**key, "reads": reads})
        for history, writer in product((1, 3, 5), views):
            last = i % 6
            updates = int(last > 5 - history)
            # Only one bad memo. E trusts it, G recovers the correct answer.
            bad = (rep, history, i, writer) == (1, 5, 1, "G")
            saved = dict(reads)
            if bad:
                saved["E"] = {"correct": False, "faithful": True}
                saved["G"] = {"correct": True, "faithful": False}
            records.append(
                {
                    **key,
                    "history": history,
                    "writer": writer,
                    "last": last,
                    "updates": updates,
                    "fixed": updates - bad,
                    "unaffected": history - updates,
                    "damaged": 0,
                    "stored": not bad,
                    "reads": saved,
                }
            )
    return records, controls


class HistoryStats(unittest.TestCase):
    def test_common_readers(self):
        m = score(*panel())
        self.assertEqual(json.loads(json.dumps(m)), m)
        g = m["overall"]["writers"]["G"]
        self.assertEqual(g["stored"], {"hits": 287, "n": 288})
        self.assertEqual(g["joint"], {"hits": 574, "n": 576})
        self.assertEqual(g["correct"], {"hits": 575, "n": 576})
        self.assertEqual(g["faithful"], {"hits": 575, "n": 576})
        self.assertEqual(g["wrong_inherited"], {"hits": 1, "n": 2})
        self.assertEqual(g["fixed"]["n"] - g["fixed"]["hits"], 1)
        self.assertEqual(g["damaged"]["n"] + g["fixed"]["n"], 864)
        self.assertEqual(m["cross"]["G"]["T"]["correct"], {"hits": 0, "n": 288})
        self.assertEqual(m["cross"]["G"]["E"]["wrong_inherited"], {"hits": 1, "n": 1})
        self.assertEqual(m["controls"]["G"], {"hits": 96, "n": 96})

    def test_paired_cells(self):
        m = score(*panel("EG"))
        self.assertEqual(
            m["by_cell"]["h5-r1"]["delta_pp"], {"stored": -3.125, "joint": -3.125}
        )
        self.assertEqual(m["by_rep"]["1"]["delta_pp"]["joint"], -1.042)
        self.assertEqual(m["by_history"]["1"]["delta_pp"]["stored"], 0)
        self.assertEqual(m["leave_one_rep_out"]["1"]["delta_pp"]["joint"], 0)
        self.assertEqual(m["leave_one_rep_out"]["3"]["delta_pp"]["joint"], -0.521)
        self.assertEqual(
            m["by_last"]["1-2"]["writers"]["G"]["stored"], {"hits": 98, "n": 99}
        )
        self.assertEqual(
            m["by_last"]["0"]["writers"]["E"]["fixed"], {"hits": 0, "n": 0}
        )

    def test_incomplete_or_mismatched(self):
        rows, controls = panel("EG")
        for bad, ctrl in [
            (rows[1:], controls),
            (rows, controls[1:]),
            (rows + rows[:1], controls),
            (rows, controls[1:] + controls[1:2]),
            ([dict(rows[0], reads={})] + rows[1:], controls),
            ([dict(rows[0], last=3)] + rows[1:], controls),
        ]:
            with self.assertRaises(ValueError):
                score(bad, ctrl)


if __name__ == "__main__":
    unittest.main()
