"""Replay M0 anchors and archived notes through the CLI after cargo build --locked."""

import csv
import json
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from prepare import CASES, HERE, TKLL, git

ARCHIVE = HERE / "longitudinal"


def tk(root, *args, batch=None):
    if args[0] == "init":
        root.mkdir()
    graph = root / ".tekelili/graph.json"
    before = graph.read_bytes() if args[0] in ("anchor", "find", "status") else None
    output = subprocess.check_output(
        [TKLL, "--root", root, "--json", *args],
        input=json.dumps(batch).encode() if batch else None,
    )
    if before is not None and graph.read_bytes() != before:
        raise AssertionError(f"{root.name}: {args} changed the graph")
    return json.loads(output)


def apply(root, items, revision=0, existing=()):
    operations = [
        {"op": "update" if key in existing else "create", "id": key, "item": item}
        for key, item in items.items()
    ]
    batch = {"baseRevision": revision, "author": "m3", "operations": operations}
    tk(root, "apply", batch=batch)


def annotation(target, content, origin):
    return {
        "type": "annotation",
        "target": target,
        "content": content,
        "origin": origin,
    }


def notes(root, expected, *args):
    result = tk(root, "find", "--notes", *args)
    if result["items"] != expected or sorted(result["matches"]) != sorted(expected):
        raise AssertionError(f"{root.name}: {args} expected {expected}, got {result}")


def replay(root, case, rows):
    tk(root, "init")
    paths = {at.rsplit(":", 1)[0] for _, _, _, at in case["nodes"]}

    def materialize(rev):
        for path in sorted(paths):
            dest = root / path
            if not dest.resolve().is_relative_to(root.resolve()):
                raise ValueError(path)
            dest.parent.mkdir(parents=True, exist_ok=True)
            blob = git(
                case, "--no-replace-objects", "cat-file", "blob", f"{rev}:{path}"
            )
            dest.write_bytes(blob)

    materialize(case["base"])
    items = {}
    for key, name, description, at in case["nodes"]:
        path, line = at.rsplit(":", 1)
        items[key] = {
            "type": "abstraction",
            "name": name,
            "description": description,
            "sources": [tk(root, "anchor", path, line)],
        }
    gates = {}
    for key, target, content in case["notes"]:
        items[key] = annotation(target, content, case["base"][:10])
        if content.startswith("实验约定"):
            gates[key] = items[key]
    apply(root, items)
    materialize(case["head"])
    notes(root, gates, "实验约定")
    checks = tk(root, "status", "--candidates")["checks"]
    original = candidates = 0
    for check in checks:
        key = check["id"]
        row = rows.pop((case["repo"], key))
        source = items[key]["sources"][0]
        matches = row["original"] == "1"
        expected = None
        if not matches and row["context1"] != "-":
            expected = tk(root, "anchor", source["path"], row["context1"])
        if (
            source["start"] != int(row["old"])
            or check["source"] != source
            or check["matches"] is not matches
            or check["candidate"] != expected
        ):
            raise AssertionError(f"{root.name}/{key}: expected {row}, got {check}")
        original += check["matches"]
        candidates += check["candidate"] is not None
    return len(checks), original, candidates


def longitudinal(root):
    """Replay only archived notes and their targets, keeping the original IDs."""
    tk(root, "init")
    current = {}
    for n in range(1, 5):
        changes = {}
        for line in (ARCHIVE / f"runs/C{n}.jsonl").read_text().splitlines():
            record = json.loads(line)
            if record["cmd"] != "write" or record.get("error"):
                continue
            for entry in record["body"].splitlines():
                if entry.startswith("A|"):
                    _, key, target, content = entry.split("|")
                    if target not in current:
                        changes[target] = {"type": "abstraction", "name": target}
                    changes[key] = annotation(target, content, f"round{n}")
        apply(root, changes, n - 1, current)
        current.update(changes)
    # Some new codes also occur in independent test or coverage notes.
    for term, keys in {
        "Y-55": ["y02"],
        "Y-67": ["y02"],
        "F-89": ["f04"],
        "F-92": ["f04", "tests"],
        "M-28": ["i17", "m44"],
        "M-44": ["i17", "m44", "nt"],
    }.items():
        notes(root, {k: current[k] for k in keys}, term)
    notes(root, {"y02": current["y02"]}, "--target", "pinplan")
    print("C1–C4 notes: Y-55 → Y-67, F-89 → F-92, M-28 + M-44")


def main():
    with (ARCHIVE / "anchor-results.tsv").open() as file:
        rows = {(r["repo"], r["id"]): r for r in csv.DictReader(file, delimiter="\t")}
    with TemporaryDirectory() as tmp:
        print("repo total original candidates")
        results = []
        for path in sorted(CASES.glob("*.json")):
            result = replay(Path(tmp) / path.stem, json.loads(path.read_text()), rows)
            print(path.stem, *result)
            results.append(result)
        total = tuple(map(sum, zip(*results)))
        print("TOTAL", *total)
        if rows or total != (73, 12, 37):
            raise AssertionError(f"unexpected totals {total}, unchecked {list(rows)}")
        longitudinal(Path(tmp) / "longitudinal")


if __name__ == "__main__":
    main()
