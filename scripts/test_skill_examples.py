"""Run the five disposable Skill walkthroughs with the local build of tkll."""

import json
import os
import re
import shutil
import subprocess
import tempfile
import unittest
from pathlib import Path


ROOT = Path(__file__).resolve().parents[1]
SKILL = ROOT / ".agents/skills/tekelili"
TKLL = ROOT / "target/debug" / ("tkll.exe" if os.name == "nt" else "tkll")


def bash():
    if os.name != "nt":
        return shutil.which("bash")
    # The bash.exe on PATH can be the WSL launcher. Use Git for Windows.
    git = shutil.which("git")
    if git:
        for folder in Path(git).resolve().parents:
            candidate = folder / "bin/bash.exe"
            if candidate.is_file():
                return candidate


class SkillExamples(unittest.TestCase):
    def exercise(self, name, revision=1):
        shell = bash()
        self.assertTrue(shell, "Install Bash or Git for Windows")
        self.assertTrue(TKLL.is_file(), "Run cargo build --locked first")
        temporary = tempfile.TemporaryDirectory(prefix="tkll examples ")
        self.addCleanup(temporary.cleanup)
        root = Path(temporary.name)
        skill = shutil.copytree(SKILL, root / "skill")
        caller = skill / ".tekelili/graph.json"
        caller.parent.mkdir()
        caller.write_bytes(b"caller graph must remain untouched")

        # Keep $work across blocks. Only execute the disposable walkthroughs,
        # never snippets intended for the user's working graph.
        doc = (skill / f"references/{name}.md").read_text(encoding="utf-8")
        blocks = re.findall(r"^```sh\n(.*?)^```$", doc, re.M | re.S)
        self.assertTrue(blocks)
        self.env = {
            **os.environ,
            "PATH": str(TKLL.parent) + os.pathsep + os.environ["PATH"],
            "HOME": str(root),
            "APPDATA": str(root),
            "XDG_CONFIG_HOME": str(root),
            "BASH_ENV": "",
            "ENV": "",
        }
        run = subprocess.run(
            [shell, "--noprofile", "--norc", "-eu"],
            input='export TMPDIR="$PWD" PATH="$PATH:/usr/bin"\n' + "\n".join(blocks),
            cwd=skill,
            env=self.env,
            capture_output=True,
            encoding="utf-8",
            timeout=60,
        )
        self.assertEqual(caller.read_bytes(), b"caller graph must remain untouched")
        self.assertEqual(run.returncode, 0, run.stderr)
        (self.work,) = skill.glob("tkll-example.*")
        preview = json.loads((self.work / "preview.json").read_bytes())["preview"]
        self.assertEqual(preview, json.loads((self.work / "history.json").read_bytes()))
        status = self.cli("status", "--candidates")
        self.assertEqual(status["revision"], revision)
        if revision == 1:
            self.assertEqual(self.cli("history"), preview)
            self.assertTrue(all(c["matches"] for c in status["checks"]))
        return status["checks"]

    def cli(self, *args):
        output = subprocess.check_output([TKLL, "--json", *args], cwd=self.work, env=self.env)
        return json.loads(output)

    def test_column(self):
        self.exercise("column")
        self.assertEqual(self.cli("find", "--source", "query.sql:1:8")["matches"], ["reads"])
        self.assertEqual(self.cli("find", "--source", "query.sql:1:20")["matches"], ["outputs"])
        self.assertEqual(self.cli("find", "--target", "report")["matches"], ["gap"])
        self.assertNotIn("report", self.cli("expand", "column", "--incoming")["items"])

    def test_decision(self):
        self.exercise("decision")
        notes = self.cli("find", "--target", "api")["items"]
        self.assertEqual(set(notes), {"gate", "export"})
        self.assertEqual(self.cli("find", "--notes", "Y-55")["matches"], ["gate"])
        self.assertIn("Y-67", notes["gate"]["content"])
        receipts = (self.work / "receipts.txt").read_text(encoding="utf-8")
        self.assertIn("R-8", receipts)
        self.assertNotIn("Y-67", receipts)

    def test_display(self):
        self.exercise("display")
        debt = self.cli("find", "--notes", "[debt]")["items"]
        self.assertEqual(set(debt), {"pilot"})
        self.assertEqual(debt["pilot"]["target"], "wording")
        decision = (self.work / "debt.md").read_text(encoding="utf-8")
        self.assertIn("icons.ts", decision)
        self.assertNotIn("batch.ts", decision)
        self.assertFalse((self.work / "before/batch.ts").exists())
        self.assertEqual(self.cli("find", "--source", "batch.ts:2")["matches"], [])
        icon = (self.work / "icons.ts").read_text(encoding="utf-8").splitlines()[1]
        self.assertIn("匹配", icon)
        self.assertEqual((self.work / "batch.ts").read_text(encoding="utf-8").splitlines()[1], icon)

    def test_repair(self):
        first, second = self.exercise("repair", revision=2)
        self.assertTrue(first["matches"])
        self.assertEqual(first["source"]["start"], 3)
        self.assertEqual(second["source"], json.loads((self.work / "second.json").read_bytes()))
        self.assertEqual(second["reasonCode"], "ambiguous_context")
        (change,) = self.cli("--full-digests", "history")["changes"]
        self.assertEqual(change["id"], "reader")
        expected = change["before"]
        expected["sources"][0] = first["source"]
        self.assertEqual(change["after"], expected)

    def test_session(self):
        self.exercise("session")
        latest = self.cli("expand", "latest", "--incoming")["items"]
        success = self.cli("expand", "successful", "--incoming")["items"]
        self.assertEqual(set(latest), {"latest", "submit", "submitted", "diagnose", "failure"})
        self.assertEqual(set(success), {"successful", "finish", "completed", "export", "publish"})
