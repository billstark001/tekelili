"""Offline checks on the frozen reading tasks, independent of the session runner."""

import unittest
from itertools import product

if __package__:
    from . import ramp
else:
    import ramp


def records(case):
    return [
        line.split()
        for line in case["E"].splitlines()
        if line.startswith("R") and " | " in line
    ]


class ReadingPanel(unittest.TestCase):
    def test_rendered_registry(self):
        self.assertTrue(ramp.verify())
        self.assertEqual(
            sorted(c["id"] for c in ramp.cases()),
            sorted(
                f"d{d}-n{n}-r{r}"
                for d, n, r in product((2, 4, 6), (0, 24, 72), (1, 2, 3))
            ),
        )

    def test_depth_moves_only_output_targets(self):
        reference = {}
        for case in ramp.cases():
            rows = records(case)
            old = reference.setdefault((case["rep"], case["noise"]), rows)
            if case["depth"] == 2:
                continue
            self.assertEqual(len(old), len(rows))
            changed = [(a, b) for a, b in zip(old, rows) if a != b]
            self.assertEqual(len(changed), 8)
            for a, b in changed:
                self.assertEqual(a[6], "both")
                self.assertEqual(a[:4] + a[5:], b[:4] + b[5:])

    def test_compare_to_unpatched_inventory(self):
        for case in ramp.cases():
            queries = [
                line.split() for line in case["E"].splitlines() if line.startswith("q")
            ]
            self.assertEqual(len(queries), 8)
            for key, node, _, mode in queries:
                upstream = {r[2]: r[4] for r in records(case) if r[6] in (mode, "both")}
                for _ in range(case["depth"]):
                    node = upstream[node]
                self.assertNotIn(node, upstream)
                self.assertEqual(node != case["gold"][key[:-1]], mode == "live")


if __name__ == "__main__":
    unittest.main()
