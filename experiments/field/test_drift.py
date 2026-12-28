"""Only source text and historical locations are inputs to drift alerts."""

import unittest

if __package__:
    from .drift import alerts
else:
    from drift import alerts


class DriftTests(unittest.TestCase):
    def view(self, text, matching=False, details=True, extra=None):
        row = {"id": "R1", "old_anchor": ["sample", 2, 2], **(extra or {})}
        return alerts(
            {"records": [row]},
            {"sample": b"prefix\nclause\nnext\n"},
            {} if text is None else {"sample": text},
            {"R1": {"matches": matching}},
            detail=details,
        )

    def test_no_gold_dependency(self):
        updated = b"new\nprefix\nclause\nnext\n"
        text = self.view(updated)
        self.assertTrue(text.startswith(self.view(updated, details=False)))
        self.assertIn("Mismatch or missing — R1", text)
        self.assertIn("Current L3-3 (exact)", text)
        self.assertEqual(
            text,
            self.view(
                updated,
                extra={
                    "evidence": None,
                    "after": "hidden",
                    "reader_claim": "hidden",
                    "claim": "hidden",
                    "before": "hidden",
                },
            ),
        )

    def test_location_and_file_are_separate(self):
        self.assertIn(
            "Same range in changed file — R1",
            self.view(b"before\nclause\nnext\n", True),
        )
        self.assertIn(
            "Unchanged file and range — R1", self.view(b"prefix\nclause\nnext\n", True)
        )
        self.assertIn("2 exact matches", self.view(b"clause\nclause\n"))

    def test_uncertainty(self):
        self.assertIn("No mapping", self.view(None))
        self.assertIn("No reliable mapping", self.view(b"prefix\nnext\n"))
        self.assertIn("No reliable mapping", self.view(b"new\n" * 40))
        self.assertIn(
            "diff candidate, uncertain", self.view(b"prefix\nupdated\nnext\n")
        )
