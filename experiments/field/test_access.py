"""Synthetic command logs only."""

import unittest

if __package__:
    from .access import classify
else:
    from access import classify


def audit(key, *calls):
    job = {
        "id": "pe-2-" + key,
        "src": {
            "src/a.ts": b"let x = 2\nreturn x\n",
            "changes.diff": b"@@ -1 +1 @@\n-let x = 1\n+let x = 2\n return x\n",
        },
    }
    events = [
        {
            "type": "item.completed",
            "item": {
                "type": "command_execution",
                "command": cmd,
                "exit_code": 0 if output else 1,
                "aggregated_output": output,
            },
        }
        for cmd, output in calls
    ]
    return classify(job, {}, events)


class TestAccess(unittest.TestCase):
    def test_status(self):
        got = audit("write-C", ("tkll status", "[R1] ? src/a.ts:4-5: content changed"))
        self.assertFalse(got["material"])
        self.assertEqual(got["anchor_ids"], ["R1"])
        self.assertEqual(got["tkll"]["status"], 1)

    def test_operations(self):
        got = audit(
            "read-V",
            (
                "/bin/zsh -lc 'tkll find a; tkll show R1 | head; tkll expand R2 --incoming'",
                "[R1] a Submitted verdict = NO src/a.ts:5\n[R2] b Submitted verdict = UNKNOWN",
            ),
        )
        self.assertEqual(got["seen_ids"], ["R1", "R2"])
        self.assertEqual(got["unknown_ids"], ["R2"])
        self.assertEqual(sum(got["tkll"].values()), 3)
        self.assertEqual(got["flags"], [])

    def test_markdown(self):
        for arm in "DPX":
            got = audit(
                "write-" + arm,
                (
                    "rg 'hello|abc'",
                    "handoff.md:2:| R5 | t | hello Previous verdict = YES | src/a.ts:1 |",
                ),
            )
            self.assertEqual(got["seen_ids"], ["R5"])
            self.assertFalse(got["flags"])
        self.assertTrue(
            audit("write-B", ("cat handoff.md", "hello [R1] (src/a.ts:3-4)"))[
                "material"
            ]
        )
        self.assertTrue(
            audit("read-B", ("cat handoff.md", "[R2] hello Assessment: YES."))[
                "material"
            ]
        )

    def test_sources(self):
        got = audit(
            "read-A", ("cat changes.diff", "@@ -1 +1 @@\n+let x = 2\n return x")
        )
        self.assertTrue(got["diff"])
        self.assertFalse(got["source"])
        self.assertTrue(
            audit("read-A", ("nl -ba src/a.ts", "   2\treturn x"))["source"]
        )
        self.assertTrue(audit("read-A", ("rg x", "src/a.ts:2:return x"))["source"])

    def test_review(self):
        got = audit(
            "read-D",
            *[("rg xyz", "")] * 8,
            ("git status; cat ../x; cat .tekelili/graph.json", "foo"),
        )
        self.assertTrue(got["over_budget"])
        self.assertEqual(got["failed"], 8)
        self.assertEqual(len(got["flags"]), 3)
