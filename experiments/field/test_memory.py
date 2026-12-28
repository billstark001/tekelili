"""Integration tests use tkll, never a checked-out project graph."""

import json
import shutil
import unittest

if __package__:
    from . import memory
else:
    import memory


@unittest.skipUnless(shutil.which("tkll"), "tkll unavailable")
class HandoffMemory(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.case = {
            "records": [
                {
                    "id": f"R{i}",
                    "topic": "Parsing" if i < 5 else "Rendering",
                    "title": f"task {i}",
                    "claim": f"Event {i} emits a value.",
                    "before": i % 2 == 0,
                    "old_anchor": ["src/a.py", i, i],
                }
                for i in range(1, 9)
            ]
        }
        cls.old = {"src/a.py": b"".join(f"line {i}\n".encode() for i in range(1, 9))}
        cls.new = {"src/a.py": cls.old["src/a.py"].replace(b"line 2", b"changed")}
        cls.graph, cls.status, cls.export = memory.build(cls.case, cls.old, cls.new)

    def test_reproducible_and_localized(self):
        self.assertEqual(
            memory.build(self.case, self.old, self.new),
            (self.graph, self.status, self.export),
        )
        self.assertEqual(
            [k for k, s in self.status.items() if not s["matches"]], ["R2"]
        )
        self.assertIn(
            "| R2 | Parsing | task 2 | Event 2 emits a value. Previous verdict = YES | src/a.py:2-2 |",
            self.export,
        )
        self.assertEqual(self.export.count("Previous verdict"), 8)

    def test_handoff(self):
        state = {
            f"R{i}": {"value": "NO", "ref": ["src/a.py", 2, 2]} for i in range(1, 9)
        }
        state["R1"] = {"value": "UNKNOWN", "ref": None}
        state["R3"]["ref"] = ["src/gone.py", 1, 2]
        state["R4"]["ref"] = ["src/a.py", 90, 95]
        data, doc = memory.update(self.case, self.new, self.graph, state)
        self.assertEqual(
            memory.update(self.case, self.new, self.graph, state), (data, doc)
        )
        parsed = json.loads(data)
        self.assertNotIn("previous", parsed)
        self.assertNotIn(b"Previous verdict", data)
        self.assertEqual(parsed["current"]["revision"], 2)
        self.assertEqual(doc.count("Submitted verdict = NO"), 7)
        self.assertEqual(doc.count("Submitted verdict = UNKNOWN"), 1)
        self.assertEqual(doc.count("unverified"), 3)
        self.assertEqual(doc.count("src/a.py:2-2"), 5)
