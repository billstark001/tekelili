"""Replay the actual TenSnap edit against a disposable copy of the initial graph."""

import json
import shutil
import subprocess
import tempfile
from pathlib import Path

from prepare import HERE, OUT, ROOT, TKLL


def replay(folder):
    file = folder / "graph.json"
    shutil.copyfile(OUT / "tensnap/graph.json", file)
    batch = (HERE / "tensnap-update.json").read_bytes()

    def run(*args, conflict=None):
        result = subprocess.run(
            [TKLL, "--root", ROOT.parent / "tensnap", "--graph", file, "--json", *args],
            input=batch if args[0] == "apply" else None,
            capture_output=True,
        )
        if conflict:
            assert (
                result.returncode and conflict in result.stderr.decode()
            ), result.stderr
        else:
            assert not result.returncode, result.stderr
            return json.loads(result.stdout)

    before = run("find")
    preview = run("apply", "--preview")["preview"]
    assert run("find") == before
    assert run("apply")["revision"] == 2
    assert run("history") == preview
    updated = run("find")
    assert before["items"]["TS-19"] == updated["items"]["TS-19"]
    assert "collections" in run("expand", "waitroute", "--outgoing")["items"]
    stale = {s["id"] for s in run("status")["checks"] if not s["matches"]}
    assert stale == {"counter", "policy", "retention", "stop"}, stale
    run("apply", conflict="revision conflict")
    assert run("find") == updated
    assert run("undo", "--base-revision", "2")["revision"] == 3
    assert run("find")["items"] == before["items"]
    print(
        f"{len(preview['changes'])} changes, {len(stale)} remaining stale references."
        " Preview, apply, conflict rejection and undo passed."
    )


if __name__ == "__main__":
    with tempfile.TemporaryDirectory() as tmp:
        replay(Path(tmp))
