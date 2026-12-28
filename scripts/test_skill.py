"""Check the distributed Skill, its live examples and the checkout's map policy."""

import json
import re
import shlex
import subprocess
import tempfile
import unittest
from pathlib import Path

import release

CLI = release.ROOT / "target/debug" / release.BIN
SKILL = release.SKILL.parent


def block(file, language):
    code, = re.findall(
        rf"^```{language}\n(.*?)^```$", file.read_text(encoding="utf-8"), re.M | re.S
    )
    return code


class SkillDelivery(unittest.TestCase):
    def test_entry_points_resolve_in_the_example(self):
        # A checkout may have files a release never includes. Resolve the
        # links against the actual example manifest and check paths by case.
        paths = set(release.check_graph(CLI))
        self.assertNotIn("AGENTS.md", paths)
        files = set(release.SKILL_FILES)
        self.assertTrue({(SKILL / f).relative_to(release.ROOT).as_posix() for f in files} <= paths)
        entry = release.SKILL.read_text(encoding="utf-8")
        links = set(re.findall(r"\]\((references/[^)#]+\.md)\)", entry))
        self.assertEqual(links, {f for f in files if f.startswith("references/")})
        self.assertEqual(links, {f"references/{f.name}" for f in (SKILL / "references").glob("*.md")})
        for name in ("SKILL.md", *links):
            doc = (SKILL / name).read_text(encoding="utf-8")
            for href in re.findall(r"\]\(([^)]+)\)", doc):
                if "://" not in href and not href.startswith("#"):
                    target = (SKILL / name).parent / href.split("#")[0]
                    self.assertIn(target.resolve().relative_to(SKILL).as_posix(), files)

    def test_checkout_query_finds_the_skills_evidence(self):
        # Run the documented query with a deliberately unrelated default
        # graph. Only the checkout's named graph can answer it.
        executable, *query = shlex.split(block(release.ROOT / "AGENTS.md", "sh"))
        self.assertEqual(executable, "target/debug/tkll")
        self.assertEqual(query[:3], ["--graph", "map/tekelili.json", "find"])
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            graph = root / query[1]
            graph.parent.mkdir()
            graph.write_bytes(release.SEED.read_bytes())
            subprocess.check_output([CLI, "init"], cwd=root)
            default = root / ".tekelili/graph.json"
            before = default.read_bytes()
            result = json.loads(subprocess.check_output([CLI, "--json", *query], cwd=root))
            self.assertIn("scopeplan", result["matches"])
            self.assertEqual(default.read_bytes(), before)
            self.assertEqual(graph.read_bytes(), release.SEED.read_bytes())

    def test_published_batch_and_stale_preview(self):
        batch = json.loads(block(SKILL / "references/maintain.md", "json"))
        base = batch["baseRevision"]
        with tempfile.TemporaryDirectory() as directory:
            root = Path(directory)
            graph = root / "team.json"
            graph.write_text(json.dumps({"current": {"revision": base, "items": {}}}), encoding="utf-8")

            def apply(data, *options):
                return subprocess.run(
                    [CLI, "--graph", graph, "apply", *options],
                    input=json.dumps(data).encode(), cwd=root, capture_output=True,
                )

            before = graph.read_bytes()
            preview = json.loads(apply(batch, "--preview").stdout)
            self.assertEqual(graph.read_bytes(), before)
            token = preview["baseToken"]
            receipt = json.loads(apply(batch, "--base-token", token).stdout)
            self.assertEqual(receipt["revision"], base + 1)
            history = json.loads(subprocess.check_output([CLI, "--graph", graph, "history"], cwd=root))
            self.assertEqual(history, preview["preview"])
            self.assertEqual({c["id"] for c in history["changes"]}, {"api", "label", "returns", "why"})

            # A competing client replaces the graph at the same revision.
            # The original batch would still be valid against this empty map.
            other = {"current": {"revision": base, "items": {}, "retired": ["old"]}}
            replacement = json.dumps(other).encode()
            graph.write_bytes(replacement)
            self.assertEqual(apply(batch, "--preview").returncode, 0)
            stale = apply(batch, "--base-token", token)
            self.assertNotEqual(stale.returncode, 0)
            self.assertIn(b"revision conflict", stale.stderr)
            self.assertEqual(graph.read_bytes(), replacement)
            self.assertFalse((root / ".tekelili").exists())
