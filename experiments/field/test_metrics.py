"""Synthetic checks for score accounting. No repositories or models needed."""

import json
import unittest
from itertools import product

if __package__:
    from .metrics import score
else:
    from metrics import score


def panel():
    return [
        {
            "case": case,
            "rep": rep,
            "arm": arm,
            "id": f"R{n}",
            "changed": n <= 4,
            "writer": True,
            "reader": True,
            "cited": True,
            "grounded": True,
            "kept": arm != "A",
            "stored": arm != "A",
        }
        for case, rep, arm, n in product(
            ("pe", "md", "ts"), (1, 2, 3), "ABCDIVPU", range(1, 9)
        )
    ]


class FieldMetrics(unittest.TestCase):
    def test_balanced(self):
        s = score(reversed(panel()))
        self.assertEqual(s, json.loads(json.dumps(s)))
        for group, key, n in (
            ("by_rep", "2", 24),
            ("by_case", "ts", 24),
            ("by_cell", "md-r3", 8),
            ("leave_one_repo_out", "pe", 48),
        ):
            cell = s[group][key]["arms"]["I"]
            self.assertEqual(cell["writer"], {"hits": n, "n": n})
            self.assertEqual(cell["changed_joint"], {"hits": n // 2, "n": n // 2})
        a = s["overall"]["arms"]["A"]
        self.assertEqual(a["reader"], {"hits": 72, "n": 72})
        self.assertNotIn("kept", a)
        self.assertNotIn("joint", a)
        self.assertNotIn("changed_joint", s["overall"]["paired"]["C-A"])
        self.assertEqual(s["overall"]["paired"]["C-A"]["supported"]["ties"], 9)

    def test_retention_and_evidence(self):
        rows = panel()
        for r in rows:
            if r["arm"] == "B":
                r.update(kept=False, stored=False)
            if r["arm"] != "P":
                continue
            if r["id"] == "R1":
                r.update(writer=False, stored=False)
            if r["id"] == "R2":
                r.update(grounded=False, kept=False, stored=False)
            if r["id"] == "R3":
                r.update(grounded=False)
            if r["id"] == "R5":
                r.update(reader=False)
        data = score(rows)["by_cell"]["ts-r2"]["arms"]
        self.assertEqual(data["B"]["precision"], {"hits": 0, "n": 0})
        p = data["P"]
        for key, hits in (
            ("stored", 6),
            ("wrong_kept", 1),
            ("kept", 7),
            ("writer", 7),
            ("cited", 8),
            ("supported", 5),
            ("joint", 5),
            ("supported_joint", 4),
        ):
            self.assertEqual(p[key], {"hits": hits, "n": 8})
        self.assertEqual(p["precision"], {"hits": 6, "n": 7})
        self.assertEqual(p["changed_joint"], {"hits": 2, "n": 4})
        self.assertEqual(p["stable_reader"], {"hits": 3, "n": 4})

    def test_signed_paired_deltas(self):
        rows = panel()
        for row in rows:
            if (row["case"], row["rep"], row["arm"], row["id"]) in {
                ("pe", 1, "C", "R1"),
                ("pe", 1, "C", "R2"),
                ("ts", 3, "C", "R1"),
                ("md", 2, "V", "R5"),
            }:
                row["reader"] = False
        result = score(rows)
        paired = result["overall"]["paired"]["V-C"]
        self.assertEqual(
            paired["reader"], {"wins": 2, "ties": 6, "losses": 1, "delta_pp": 2.778}
        )
        self.assertEqual(
            paired["changed_joint"],
            {"wins": 2, "ties": 7, "losses": 0, "delta_pp": 8.333},
        )
        self.assertEqual(
            result["leave_one_repo_out"]["pe"]["arms"]["C"]["reader"]["hits"], 47
        )
        self.assertEqual(result["overall"]["paired"]["V-U"]["reader"]["losses"], 1)

    def test_fail_closed(self):
        rows = panel()
        for bad in (rows[:-1], rows + [rows[0]], [*rows[1:], rows[1]]):
            with self.assertRaises(ValueError):
                score(bad)
        for edits in (
            {"case": "xx"},
            {"rep": True},
            {"changed": False},
            {"reader": 1},
            {"kept": True},
            {"cited": False},
            {"arm": "Z"},
            {"id": "R0"},
        ):
            with self.assertRaises(ValueError):
                score([{**rows[0], **edits}, *rows[1:]])
        with self.assertRaises(ValueError):
            score([dict(r, changed=False) for r in rows])
        for arm, edits in (("U", {"writer": False}), ("C", {"kept": False})):
            with self.assertRaises(ValueError):
                score([{**r, **edits} if r["arm"] == arm else r for r in rows])
