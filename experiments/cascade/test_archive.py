"""Fast checks of the shipped cascade report, without calling Git or an agent."""

import re
import unittest

import audit_cascade as audit
import diagnostics
import tables
import trail
from network import HERE, io
from run_cascade import MODELS


class Archive(unittest.TestCase):
    def test_sessions_and_follow_up(self):
        found = set()
        for model in MODELS:
            folder = audit.RESULTS / model
            rows = audit.read_sessions(folder)
            for row in rows.values():
                self.assertNotIn(row["thread"], found)
                found.add(row["thread"])
            self.assertEqual(
                diagnostics.report(folder), io.read(folder / "diagnostics.json")
            )
        self.assertEqual(len(found), 558)

    def test_report_counts(self):
        report = (HERE / "RESULTS.md").read_text()
        base = audit.RESULTS / "gpt-6-luna"
        metrics = io.read(base / "metrics.json")
        for line in report.splitlines():
            if not re.match(r"^\| [ABCDLGP] ", line):
                continue
            label, *values = [s.strip() for s in line.strip("|").split("|")]
            r = metrics["arms"][label[0]]
            self.assertEqual(
                values,
                [
                    str(v)
                    for v in [
                        r["changed"]["writer"],
                        r["changed"].get("saved", "—"),
                        r["all"].get("saved", "—"),
                        r["final"]["reader"],
                        r["final"].get("joint", "—"),
                    ]
                ],
            )
        for file in ("README.md", "RESULTS.md", "TABLES.md"):
            for link in re.findall(r"\]\((.*?)\)", (HERE / file).read_text()):
                self.assertTrue((HERE / link).exists(), link)

    def test_views(self):
        self.assertEqual(tables.render(audit.RESULTS), (HERE / "TABLES.md").read_text())
        self.assertEqual(trail.render(audit.RESULTS), (HERE / "trail.html").read_text())
        self.assertNotIn("__TRANSITIONS__", (HERE / "paths.html").read_text())

    def test_recovery_ignores_duplicates(self):
        self.assertEqual(
            audit.unambiguous('{"R1":"A|a.ts:10","R2":"B|?","R2":"C|?"}"}', "R"),
            {"R1": "A"},
        )
