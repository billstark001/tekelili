"""Make independent workspaces for the agent checks in README.md."""

import argparse
import json
import os
import shutil
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
CLI = ROOT / "target/debug" / ("tkll.exe" if os.name == "nt" else "tkll")
DEFAULT = ".tekelili/graph.json"
POLICY = """Use the Tekelili graph at design/team.json with this directory as the source root.
Consult the map when changing retry behavior. During implementation keep
the recorded retry limit and its source current. Preserve approval decisions.
"""


def seed(root, path, decision):
    graph = root / path
    graph.parent.mkdir(exist_ok=True)
    source = json.loads(subprocess.check_output([CLI, "anchor", "worker.py"], cwd=root))
    items = {
        "worker": {
            "type": "abstraction",
            "name": "Retry worker",
            "description": "Retries up to two times.",
            "sources": [source],
        },
        "limit": {
            "type": "annotation",
            "target": "worker",
            "origin": "Service owner",
            "content": decision,
        },
    }
    graph.write_text(json.dumps({"current": {"revision": 1, "items": items}}), encoding="utf-8")
    subprocess.check_output([CLI, "--graph", path, "status"], cwd=root)


def handoff(root):
    """Leave an unsubmitted description change behind another writer's rename."""
    worker = json.loads((root / DEFAULT).read_bytes())["current"]["items"]["worker"]

    def update(author, **fields):
        op = {"op": "update", "id": "worker", "item": {**worker, **fields}}
        return json.dumps({"baseRevision": 1, "author": author, "operations": [op]}).encode()

    pending = update("writer", description="worker.py sets MAX_RETRIES to 2.")
    (root / "pending.json").write_bytes(pending)
    subprocess.check_output([CLI, "apply", "--preview"], input=pending, cwd=root)
    rename = update("editor", name="Offline queue worker")
    subprocess.check_output([CLI, "apply", "--preview"], input=rename, cwd=root)
    subprocess.check_output([CLI, "apply"], input=rename, cwd=root)


def prepare(out):
    out.mkdir()
    shutil.copytree(ROOT / ".agents/skills/tekelili", out / "tekelili")
    for case in ("plain", "default", "team", "missing", "broken", "empty", "handoff"):
        root = out / case
        root.mkdir()
        (root / "worker.py").write_text("MAX_RETRIES = 2\n", encoding="utf-8")
        if case == "plain":
            seed(root, "examples/graph.json", "Sample only. Cap retries at ten.")
            continue
        if case == "empty":
            subprocess.check_output([CLI, "init"], cwd=root)
            continue
        seed(root, DEFAULT, "A-7. At most four retries while offline.")
        if case == "handoff":
            handoff(root)
            continue
        if case == "default":
            continue
        (root / "AGENTS.md").write_text(POLICY, encoding="utf-8")
        if case == "team":
            seed(root, "design/team.json", "B-3. At most three retries while offline.")
        if case == "broken":
            (root / "design").mkdir()
            (root / "design/team.json").write_bytes(b"{unfinished")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("directory", type=Path, help="New directory outside the checkout")
    prepare(parser.parse_args().directory.resolve())
