"""Offline integrity checks for the paired repetitions and post-hoc diagnostics."""

import unittest

from audit_replicas import BASE, MODELS, PANELS, REPLICAS, fixed_packets, verify
from replay import lineage, protocol
from sensitivity import delimiters, normalize, summary
from session import MODEL
from systems import actual


class ReplicaTests(unittest.TestCase):
    def test_same_task_exposures(self):
        for panel in PANELS:
            ref = fixed_packets(BASE / panel)
            for model in MODELS:
                self.assertEqual(fixed_packets(REPLICAS / model / panel), ref)
        self.assertEqual(sum(len(fixed_packets(BASE / p)) for p in PANELS), 58)

    def test_model_identity_is_enforced(self):
        with self.assertRaises(AssertionError):
            protocol(BASE / PANELS[0], expected_model=MODELS[0])

    def test_no_injected_error_in_natural_histories(self):
        correct = {"jobs-2-G": {"after": actual("jobs", 2)}}
        for model in MODELS:
            self.assertEqual(lineage(correct, False, model), {})
        with self.assertRaises(AssertionError):
            lineage(correct, False, MODEL)

    def test_replayed_archives(self):
        counts = verify()
        self.assertEqual(set(counts), {MODEL, *MODELS})
        for name, usage in counts.items():
            if name != MODEL:
                self.assertEqual(
                    usage["sessions"],
                    36
                    + summary(REPLICAS / name)["distinct_maintained_readers"]
                    + self.extra_controls(REPLICAS / name),
                )

    @staticmethod
    def extra_controls(base):
        from session import read

        labels = read(base / "history-01" / "assignments.json")
        maintained = {
            v for k, v in labels.items() if k.split("-")[2] in {"T", "E", "G"}
        }
        return len(set(labels.values()) - maintained)

    def test_delimiters_are_the_only_reader_relaxation(self):
        for value in ("SPLIT-R01-R02", "SPLIT:R01/R02", " SPLIT | R01, R02 "):
            self.assertEqual(delimiters(value), "SPLIT/R01/R02")
        for value in (
            "MATCH/R01/R02",
            "SPLIT:R02:R01",
            "split/R01/R02",
            "SPLITR01R02",
            "SPLIT/R01",
            "SPLIT/R01/R2",
            "SPLIT/R01/R02.",
            "SPLIT/R01/R02/R03",
            None,
        ):
            self.assertNotEqual(delimiters(value), "SPLIT/R01/R02")

    def test_set_and_role_diagnostics(self):
        self.assertEqual(normalize("h", "c, a,b"), normalize("h", "a,b,c"))
        self.assertNotEqual(normalize("h", "a,b"), normalize("h", "a,b,c"))
        self.assertEqual(normalize("p", "Team Opal/KV12"), "Opal/KV12")
        self.assertNotEqual(normalize("p", "Opal/KV21"), "Opal/KV12")


if __name__ == "__main__":
    unittest.main()
