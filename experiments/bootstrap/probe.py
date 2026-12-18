"""Exercise the map's proposed save policy on disposable copies only."""

import json
import shutil
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from replay import HERE, ROOT, build, commit, tk


def batch(rev, key, item, op="update"):
    return {
        "author": "probe",
        "baseRevision": rev,
        "operations": [{"op": op, "id": key, "item": item}],
    }


def drift(root, p, q):
    """Insert above P, and actually change the first selected line of Q."""
    file = root / p["path"]
    file.write_text("// inserted\n" + file.read_text())
    other = root / q["path"]
    lines = other.read_text().splitlines()
    lines[q["start"] - 1] += " // changed"
    other.write_text("\n".join(lines) + "\n")
    return file


def legacy(before):
    # Use the pre-M3 CLI to seed a one-item graph with genuine legacy references.
    dest = ROOT / "target/bootstrap/old-build"
    subprocess.run(
        ["cargo", "build", "--quiet", "--locked", "--offline", "--target-dir", dest],
        cwd=before,
        check=True,
    )

    def old(*args, **kwargs):
        return tk(before, *args, binary=dest / "debug/tkll", **kwargs)

    item = json.loads((HERE / "seed.json").read_text())["undo"]
    p = old("anchor", "src/store.rs", "208")
    q = old("anchor", "tests/cli.rs", "120", "125")
    item["sources"] = [p, q]
    old("init")
    old("apply", batch=batch(0, "undo", item, "create"))
    drift(before, p, q)
    # No historical context in a legacy range. Rebind P by hand in both CLIs.
    checks = tk(before, "status", "undo", "--candidates")["checks"]
    assert all(not c["matches"] and not c["candidate"] for c in checks)
    fresh = old("anchor", p["path"], "209")
    assert p["sha256"] == fresh["sha256"]
    item["sources"] = [fresh, q]
    old(
        "apply",
        batch=batch(1, "undo", item),
        reject="tests/cli.rs:120-125: content changed",
    )
    item["sources"][0] = tk(before, "anchor", p["path"], "209")
    commit(before, batch(1, "undo", item))
    assert [c["matches"] for c in tk(before, "status")["checks"]] == [True, False]
    print("P-only manual rebind on a legacy graph: M2 rejected Q, M3 kept Q stale")


def save(root):
    # On the actual migrated self-graph, use the two references of 'undo'.
    graph = root / ".tekelili/graph.json"
    view = tk(root, "show", "undo")
    item = view["items"]["undo"]
    p, q = item["sources"]
    # The first manual rebind chose line 236 alone, between ");" and "};".
    weak = tk(root, "anchor", "src/store.rs", "236")
    assert "context_sha256" not in weak and "context_sha256" in p
    loc = {
        "type": "placement",
        "target": "undo",
        "center": [0, 0],
        "size": [1, 1],
        "level": 0,
        "primary": True,
    }
    commit(root, batch(view["revision"], "L", loc, "create"))
    file = drift(root, p, q)
    review = tk(root, "status", "undo", "--candidates")
    a, b = review["checks"]
    assert a["candidate"]["start"] == p["start"] + 1
    assert not b["matches"] and not b["candidate"]
    repaired = {**item, "sources": [a["candidate"], q]}
    renamed = {**repaired, "name": "changed name"}
    rev = review["revision"]
    move = batch(rev, "L", {**loc, "center": [3, 4]})
    fix = batch(rev, "undo", repaired)
    rename = batch(rev, "undo", renamed)
    unchanged = graph.read_bytes()
    for change in [move, fix, rename]:
        for options in [("--preview",), ()]:
            tk(
                root,
                "apply",
                *options,
                batch={**change, "inputs": [q, p]},
                reject=q["path"],
            )
    tk(root, "apply", batch=rename, reject=q["path"])
    tk(root, "apply", "--preview", batch=fix)
    original = file.read_bytes()
    file.write_bytes(original + b"// unrelated edit\n")
    assert (
        tk(
            root,
            "anchor",
            p["path"],
            str(a["candidate"]["start"]),
            *([str(a["candidate"]["end"])] if "end" in a["candidate"] else []),
        )["sha256"]
        == p["sha256"]
    )
    tk(root, "apply", batch=fix, reject="file version changed")
    assert graph.read_bytes() == unchanged
    file.write_bytes(original)
    commit(root, move)
    tk(root, "apply", batch=fix, reject="revision conflict")
    review = tk(root, "status", "undo", "--candidates")
    assert review["checks"] == [a, b]
    fix["baseRevision"] = review["revision"]
    commit(root, fix)
    checks = tk(root, "status", "undo")["checks"]
    assert [c["matches"] for c in checks] == [True, False]
    tk(root, "undo", "--base-revision", str(rev + 2))
    restored = tk(root, "show", "undo")
    assert restored["revision"] == rev + 3 and restored["items"]["undo"] == item
    assert restored["items"]["L"]["center"] == [3, 4] and file.read_bytes() == original
    print(
        "All visible inputs: 3 rejected. Scoped: move OK, repair OK, rename rejected."
    )
    print("Unrelated file edit, graph conflict and undo verified.")


def shift(root):
    """Insert one blank line per file. Here the correct coordinates are known."""
    items = tk(root, "find", "--full-digests")["items"]
    paths = {s["path"] for item in items.values() for s in item.get("sources", [])}
    for path in paths:
        file = root / path
        file.write_bytes(b"\n" + file.read_bytes())
    report = tk(root, "status", "--candidates")
    edits = {}
    fixed = 0
    for check in report["checks"]:
        source, candidate = check["source"], check["candidate"]
        assert not check["matches"]
        if candidate is None:
            assert check["reason"] == "no saved usable context"
            continue
        assert candidate["start"] == source["start"] + 1
        assert candidate["sha256"] == source["sha256"]
        key = check["id"]
        edits[key] = items[key]
        edits[key]["sources"][check["sourceIndex"]] = candidate
        fixed += 1
    ops = [{"op": "update", "id": k, "item": v} for k, v in edits.items()]
    commit(
        root, {"baseRevision": report["revision"], "author": "shift", "operations": ops}
    )
    checks = tk(root, "status")["checks"]
    assert sum(c["matches"] for c in checks) == fixed == 32
    assert len(checks) == 46
    print(
        len(paths),
        "files shifted,",
        len(ops),
        "items updated, 32/46 recovered, 14 unresolved",
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        after = build(Path(tmp))
        legacy(after.parent / "before")
        shift(shutil.copytree(after, after.parent / "shift"))
        save(after)
