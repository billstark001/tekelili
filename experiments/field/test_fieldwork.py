"""Integration checks use deterministic stand-ins, with no model calls."""

import copy
import unittest

import analysis_field
import audit_field
import export_control
import run_field as runner
from run_field import w


class HandOffTest(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.projects = [w.build(m) for m in w.MODULES]

    def test_no_gold_in_author_questions_or_source_automation(self):
        for p in self.projects:
            masked = copy.deepcopy(p)
            for r in masked.case["records"]:
                for k in ("evidence", "after", "reader_before", "reader_after"):
                    del r[k]
            for arm in w.WRITE:
                self.assertEqual(w.prompts(p, arm, 1), w.prompts(masked, arm, 1))
            for arm in w.READ:
                self.assertEqual(
                    w.prompts(p, arm, 2, True), w.prompts(masked, arm, 2, True)
                )
            for rep in w.REPS:
                keys = w.order_keys(p.case, rep)
                self.assertEqual(set(keys.values()), {f"Q{i}" for i in range(1, 9)})
                for r in p.case["records"]:
                    self.assertIn(
                        keys[r["id"]] + " " + r["reader_claim"],
                        w.prompts(p, "C", rep, True),
                    )

    def test_publication(self):
        for p in self.projects:
            first, second, *_ = p.case["records"]
            path, line, _ = first["evidence"][0]
            a = {
                first["id"]: f"{w.verdict(not first['after'])}|{path}:{line}",
                second["id"]: w.verdict(second["after"]) + "|?",
            }
            raw, checked = (w.snapshot(p, v, a) for v in ("U", "V"))
            self.assertIsNotNone(raw[first["id"]]["ref"])
            self.assertEqual(raw[second["id"]]["value"], w.verdict(second["after"]))
            self.assertTrue(
                all(x == {"value": "UNKNOWN", "ref": None} for x in checked.values())
            )

    def test_perfect_author_and_reader(self):
        answers = {}
        for p in self.projects:
            for rep in w.REPS:
                truth = {}
                read = {}
                for r in p.case["records"]:
                    name = r["id"]
                    file, lo, hi = r["evidence"][0]
                    code = p.files[file].splitlines()
                    n = next(k for k in range(lo, hi + 1) if code[k - 1].strip())
                    truth[name] = f"{w.verdict(r['after'])}|{file}:{n}"
                    read[w.order_keys(p.case, rep)[name]] = w.verdict(r["reader_after"])
                for arm in w.WRITE:
                    answers[w.name(p, rep, arm)] = truth
                for arm in w.READ + "X":
                    answers[w.name(p, rep, arm, True)] = read
        jobs, mapping = runner.readers(self.projects, answers)
        self.assertEqual(len(jobs), 63)
        extra, also = export_control.projects_plan(self.projects, answers)
        self.assertEqual(extra, [])
        scores = analysis_field.scores(self.projects, answers, mapping | also)
        for a, summary in scores["overall"]["arms"].items():
            self.assertEqual(summary["reader"]["hits"], 72)
            self.assertEqual(summary["supported"]["hits"], 72)
            if a != "A":
                self.assertEqual(summary["changed_joint"]["hits"], 36)
        self.assertEqual(scores["diagnostic"]["shared_readers"], {"U": 9, "X": 9})

    def test_format_sensitivity(self):
        self.assertEqual(
            audit_field.relax('{"R1":"YES|a.py:2","R2":"NO|?"}"}', "write"),
            {"R1": "YES", "R2": "NO"},
        )
        self.assertEqual(audit_field.relax('{"Q1":"YES","Q1":"NO"}', "read"), {})
