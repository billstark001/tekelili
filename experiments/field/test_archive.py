"""Offline checks for the published tables, chart and session counts."""

import unittest

import audit_field
import dashboard
import report_field
from run_field import LIMITS, io, w


class PublicationTest(unittest.TestCase):
    def test_sessions(self):
        threads = set()
        for model in LIMITS:
            base = audit_field.RESULTS / model
            for p in (base, base / "matched", base / "searchable"):
                if p.exists():
                    for r in audit_field.read_sessions(p):
                        self.assertNotIn(r["thread"], threads)
                        threads.add(r["thread"])
        self.assertEqual(len(threads), 296)

    def test_document_table(self):
        p = audit_field.RESULTS / "gpt-6-luna"
        counts = report_field.summary(p)["counts"]
        doc = (w.HERE / "RESULTS.md").read_text()
        table = [
            s
            for s in doc.split("**Sol 的变化项", 1)[0].splitlines()
            if s.startswith("| ") and s[2:4] in {a + " " for a in counts}
        ]
        self.assertEqual(len(table), len(counts))
        for line in table:
            label, *values = [v.strip() for v in line.strip("|").split("|")]
            row = counts[label[0]]
            kept = row["kept"]
            fields = [
                "changed_writer",
                "changed_reader",
                "changed_joint",
                "writer",
                "supported",
                "reader",
                "joint",
            ]
            expected = ["—" if row[k] is None else str(row[k]) for k in fields]
            expected.insert(
                5,
                "—"
                if kept is None
                else f"{row['stored']} / {row['wrong_kept']} / {72 - kept}",
            )
            self.assertEqual(values, expected, label)

    def test_chart(self):
        self.assertEqual((w.HERE / "compare.html").read_text(), dashboard.render())
        for model in LIMITS:
            p = audit_field.RESULTS / model
            chart = dashboard.matrix(io.read(p / "items.json"))
            for arm, group in report_field.summary(p)["counts"].items():
                for i, key in enumerate(
                    (
                        "changed_writer",
                        "changed_reader",
                        "changed_joint",
                        "writer",
                        "reader",
                        "joint",
                        "supported",
                    )
                ):
                    actual = sum(cell[i] for cell in chart[arm].values())
                    self.assertEqual(actual, group[key] or 0, (model, arm, key))
