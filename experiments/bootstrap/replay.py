"""Rebuild Tekelili's own investigation from two pinned trees with the M3 CLI."""

import argparse
import json
import subprocess
import tempfile
from collections import Counter
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
TK = ROOT / "target/debug/tkll"
BEFORE = "661f7e5a6a12adfec451e9c6e1e68fe8a9aea41b"
AFTER = "4f827d7caa21b0b1d73f791b1d6ef35efcfc95c0"
FILES = [
    "src",
    "tests",
    "README.md",
    "Cargo.toml",
    "Cargo.lock",
    "skills/tekelili/SKILL.md",
    "artifacts/tekelili_spec.md",
    "experiments/prepare.py",
    "experiments/maintenance.py",
    "experiments/tensnap-update.json",
    "experiments/longitudinal/lab.py",
    "experiments/longitudinal/ANCHORS.md",
]


def snapshot(root, rev):
    root.mkdir(parents=True)
    files = FILES + (["experiments/m3.py"] if rev == AFTER else [])
    data = subprocess.check_output(
        ["git", "--no-replace-objects", "archive", rev, "--", *files], cwd=ROOT
    )
    subprocess.run(["tar", "-xf", "-", "-C", root], input=data, check=True)


def tk(root, *args, batch=None, reject=None, binary=TK):
    p = subprocess.run(
        [binary, "--root", root, "--json", *args],
        input=json.dumps(batch, ensure_ascii=False) if batch else None,
        text=True,
        capture_output=True,
        check=False,
    )
    if reject:
        assert p.returncode and reject in p.stderr, (args, p.stderr)
        return
    if p.returncode:
        raise ValueError((args, p.stderr))
    return json.loads(p.stdout)


def anchor(root, at):
    path, span = at.rsplit(":", 1)
    return tk(root, "anchor", path, *span.split("-"))


def commit(root, batch):
    prior = tk(root, "find")
    preview = tk(root, "apply", "--preview", batch=batch)["preview"]
    assert tk(root, "find") == prior
    tk(root, "apply", batch=batch)
    assert tk(root, "history") == preview
    return len(preview["changes"])


def apply_notes(root, filename, checks=()):
    """Only follow explicit, reviewed coordinates in the input, never auto-accept."""
    current = tk(root, "find", "--full-digests")
    items = current["items"]
    candidates = {}
    for check in checks:
        i = check["sourceIndex"]
        assert items[check["id"]]["sources"][i] == check["source"]
        if check["candidate"]:
            candidates[check["id"], i, check["candidateAt"]] = check["candidate"]
    ops = []
    reused = 0
    for key, changes in json.loads((HERE / filename).read_text()).items():
        item = {**items.get(key, {}), **changes}
        if "sources" in changes:
            refs = []
            for i, at in enumerate(changes["sources"]):
                if (key, i, at) in candidates:
                    ref = candidates[key, i, at]
                    assert ref == anchor(root, at)
                    reused += 1
                else:
                    ref = anchor(root, at)
                refs.append(ref)
            item["sources"] = refs
        if items.get(key) != item:
            ops.append(
                {"op": "update" if key in items else "create", "id": key, "item": item}
            )
    batch = {"author": filename, "baseRevision": current["revision"], "operations": ops}
    count = commit(root, batch)
    print(filename, "changes", count, "reviewed candidates", reused)
    return reused


def inspect(root):
    report = tk(root, "status", "--candidates")
    checks = report["checks"]
    print(
        "revision",
        report["revision"],
        "ranges",
        len(checks),
        "in place",
        sum(c["matches"] for c in checks),
        "candidates",
        sum(bool(c["candidate"]) for c in checks),
        "warnings",
        sum(bool(c.get("warning")) for c in checks),
    )
    return checks


def build(folder):
    before, after = folder / "before", folder / "after"
    snapshot(before, BEFORE)
    snapshot(after, AFTER)
    tk(before, "init")
    apply_notes(before, "seed.json")
    assert all(c["matches"] for c in inspect(before))
    (before / ".tekelili").rename(after / ".tekelili")
    old = inspect(after)
    assert len(old) == 30 and sum(c["matches"] for c in old) == 15
    # Spec text still matches although the implementation has closed the gap.
    stale = tk(after, "find", "--target", "inputs")
    assert stale["noteChecks"]["partial"][0]["matches"]
    assert "被拒绝" in stale["items"]["partial"]["content"]
    reused = apply_notes(after, "update.json", old)
    assert reused == 3
    checks = inspect(after)
    assert len(checks) == 46 and all(
        c["matches"] and not c.get("warning") for c in checks
    )
    items = tk(after, "find")["items"]
    assert items["report"]["to"] == items["notechecks"]["to"] == "inspect"
    assert items["recheck"]["to"] == items["precheck"]["to"] == "check"
    assert "可原样保留" in items["partial"]["content"]
    kinds = Counter()
    for change in tk(after, "history")["changes"]:
        before, now = change["before"], change["after"]
        if before is None:
            kinds["added"] += 1
        elif {**before, "sources": []} == {**now, "sources": []}:
            kinds["sources only"] += 1
        else:
            kinds["content"] += 1
    print(kinds)
    print(Counter(item["type"] for item in items.values()))
    return after


def install(after):
    """Start an independent local graph at the reviewed state. Never overwrite."""
    items = tk(after, "find", "--full-digests")["items"]
    batch = {
        "author": "bootstrap@" + AFTER[:7],
        "baseRevision": 0,
        "operations": [{"op": "create", "id": k, "item": v} for k, v in items.items()],
    }
    # Refuse a changed checkout before creating even an empty local graph.
    refs = [s for item in items.values() for s in item.get("sources", [])]
    for path in {s["path"] for s in refs}:
        if tk(ROOT, "anchor", path) != tk(after, "anchor", path):
            raise ValueError(f"{path} differs from the reviewed revision")
    tk(ROOT, "init")
    commit(ROOT, batch)
    assert tk(ROOT, "find", "--full-digests")["items"] == items
    apply_notes(ROOT, "feedback.json")
    assert all(c["matches"] and not c.get("warning") for c in inspect(ROOT))
    print("Local graph initialized", ROOT / ".tekelili/graph.json")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--init-local",
        action="store_true",
        help="initialize a new graph in this checkout",
    )
    args = parser.parse_args()
    with tempfile.TemporaryDirectory() as tmp:
        after = build(Path(tmp))
        if args.init_local:
            install(after)
