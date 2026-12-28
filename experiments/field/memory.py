"""Pinned source anchors, real Tekelili batches and Markdown projections on disposable roots."""

import json
import subprocess
import tempfile
from pathlib import Path

GRAPH = Path(".tekelili/graph.json")


def _run(root, *args, batch=None):
    proc = subprocess.run(
        ["tkll", "--root", str(root), "--json", *args],
        cwd=root,
        input=json.dumps(batch) if batch is not None else None,
        capture_output=True,
        text=True,
        check=False,
    )
    if proc.returncode:
        raise RuntimeError(f"tkll {args} failed {proc.stderr.strip()}")
    return json.loads(proc.stdout)


def _materialize(root, files):
    if not __debug__:
        raise RuntimeError("Enable assertions to verify the experiment")
    for name, content in files.items():
        path = Path(name)
        assert not path.is_absolute() and ".." not in path.parts
        assert path.parts and path.parts[0] != ".tekelili"
        dest = root / path
        dest.parent.mkdir(parents=True, exist_ok=True)
        dest.write_bytes(content)


def _record(root, files, row, value, ref, *, previous):
    assert value in ("YES", "NO", "UNKNOWN")
    label = "Previous" if previous else "Submitted"
    item = {
        "type": "abstraction",
        "name": row["title"],
        "description": f"{row['claim']} {label} verdict = {value}",
    }
    if ref is not None:
        file, start, end = ref
        if (
            file in files
            and type(start) is type(end) is int
            and 1 <= start <= end <= len(files[file].splitlines())
        ):
            item["sources"] = [_run(root, "anchor", file, str(start), str(end))]
    if previous:
        assert item.get("sources")
    return item


def _apply(root, base, ops):
    batch = {"baseRevision": base, "author": "agent", "operations": ops}
    result = _run(root, "apply", batch=batch)
    assert result["revision"] == base + 1


def _export(root):
    items = _run(root, "find")["items"]
    lines = [
        "# Behavior inventory",
        "",
        "| ID | Topic | Title | Claim and verdict | Source |",
        "| --- | --- | --- | --- | --- |",
    ]
    edges = sorted(
        (e["to"], e["from"]) for e in items.values() if e["type"] == "relation"
    )
    for key, topic in edges:
        item = items[key]
        location = (
            ", ".join(
                f"{s['path']}:{s['start']}-{s['end']}" for s in item.get("sources", [])
            )
            or "unverified"
        )
        fields = [
            key,
            items[topic]["name"],
            item["name"],
            item["description"],
            location,
        ]
        lines.append("| " + " | ".join(v.replace("|", r"\|") for v in fields) + " |")
    assert len(edges) == 8
    return "\n".join(lines) + "\n"


def build(case, old, new):
    """Create the v0 graph, export its records, then check its anchors on v1."""
    with tempfile.TemporaryDirectory(prefix="tkll-old-") as work:
        root = Path(work)
        _materialize(root, old)
        initial = _run(root, "init")
        assert initial["revision"] == 0
        rows = case["records"]
        ops = [
            {
                "op": "create",
                "id": topic,
                "item": {"type": "abstraction", "name": topic},
            }
            for topic in sorted({r["topic"] for r in rows})
        ]
        for row in rows:
            verdict = "YES" if row["before"] else "NO"
            item = _record(root, old, row, verdict, row["old_anchor"], previous=True)
            ops.append({"op": "create", "id": row["id"], "item": item})
            ops.append(
                {
                    "op": "create",
                    "id": "in-" + row["id"],
                    "item": {
                        "type": "relation",
                        "from": row["topic"],
                        "predicate": "tkll:contains",
                        "to": row["id"],
                    },
                }
            )
        _apply(root, 0, ops)
        graph = (root / GRAPH).read_bytes()
        export = _export(root)
        for name in old.keys() - new.keys():
            (root / name).unlink()
        _materialize(root, new)
        checks = _run(root, "status")["checks"]
        status = {c["id"]: c for c in checks}
        assert len(checks) == len(status) == len(rows) == 8
        assert (root / GRAPH).read_bytes() == graph and work.encode() not in graph
        return graph, status, export


def update(case, new, graph, state):
    """Commit the supplied inventory at v1, then withhold the undo snapshot from readers."""
    with tempfile.TemporaryDirectory(prefix="tkll-current-") as work:
        root = Path(work)
        _materialize(root, new)
        (root / GRAPH).parent.mkdir()
        (root / GRAPH).write_bytes(graph)
        ops = []
        for row in case["records"]:
            entry = state[row["id"]]
            item = _record(root, new, row, entry["value"], entry["ref"], previous=False)
            ops.append({"op": "update", "id": row["id"], "item": item})
        _apply(root, 1, ops)
        snapshot = json.loads((root / GRAPH).read_bytes())
        del snapshot["previous"]
        data = (json.dumps(snapshot, ensure_ascii=False, indent=2) + "\n").encode()
        (root / GRAPH).write_bytes(data)
        export = _export(root)
        assert all(c["matches"] for c in _run(root, "status")["checks"])
        assert "Previous verdict" not in export and work.encode() not in data
        return data, export
