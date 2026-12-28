"""Source-anchored dependency graphs. Only the OLD edges may trigger an alert."""

import json
import sys
import tempfile
from collections import deque
from functools import lru_cache
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.insert(0, str(HERE.parent / "field"))
import run_field as runner
from memory import GRAPH, _apply, _materialize, _run

io, w = runner.io, runner.w


def walk(start, edges):
    """Return one shortest consumer-to-provider path per reachable node."""
    paths = {start: [start]}
    queue = deque([start])
    while queue:
        here = queue.popleft()
        for a, b in edges:
            if a == here and b not in paths:
                paths[b] = paths[here] + [b]
                queue.append(b)
    return paths


def detect(old, files, current, checks):
    # Retain the native fixed-range result. Treat exactly relocated spans as
    # intact for the primary detector. This never uses the next version's graph.
    drift = {}
    for key, node in old["nodes"].items():
        path, lo, hi = node["ref"]
        lines = files[path].decode().splitlines()[lo - 1 : hi]
        assert len(lines) == hi - lo + 1 and any(s.strip() for s in lines)
        now = current.get(path, b"").decode().splitlines()
        shifted = [
            i + 1
            for i, t in enumerate(now)
            if t == lines[0] and now[i : i + len(lines)] == lines
        ]
        fixed = checks[key]["matches"]
        assert not fixed or lo in shifted
        drift[key] = {
            "fixed": fixed,
            "modified": not shifted,
            "hits": shifted,
            "file": files[path] != current.get(path),
        }
    result = {}
    for key, entry in old["entry"].items():
        paths = walk(entry, old["edges"])
        touched = [p for k, p in paths.items() if drift[k]["modified"]]
        result[key] = {
            "paths": touched,
            "depth": min((len(p) - 1 for p in touched), default=None),
            "fixed_miss": not drift[entry]["fixed"],
            "file": drift[entry]["file"],
            "downstream_file": any(drift[k]["file"] for k in paths),
            "reachable": len(paths),
        }
    return {"nodes": drift, "impacts": result}


def warnings(version, report, propagate):
    lines = [
        "Automatic review hints from the previous version. A flagged span no longer occurs verbatim in that file. Movement, new callers or other edits can fool this check. Reassess the behavior in the current code.",
    ]
    for key, row in report["impacts"].items():
        paths = [p for p in row["paths"] if propagate or len(p) == 1]
        if not paths:
            continue
        trail = []
        for path in paths[:3]:
            end = version["nodes"][path[-1]]
            f, a, b = end["ref"]
            trail.append(" -> ".join(path) + f" ({end['name']}, old {f}:{a}-{b})")
        lines.append(key + " " + " | ".join(trail))
    if len(lines) == 1:
        lines.append("No review paths flagged.")
    return "\n".join(lines)


def loc(ref):
    if not ref:
        return "unverified"
    return f"{ref[0]}:{ref[1]}-{ref[2]}"


def record(r, state):
    return (
        f"{r['topic']} / {r['title']}. {r['claim']} "
        f"Saved choice = {state['choice']}. Citation = {loc(state['ref'])}."
    )


def link(a, b, verb):
    return {
        "op": "create",
        "id": f"e-{a}-{b}",
        "item": {"type": "relation", "from": a, "to": b, "predicate": verb},
    }


class Graph:
    def __init__(self, version, files, current=None):
        self.version = version
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            _materialize(root, files)
            _run(root, "init")
            ops = []
            for name, node in version["nodes"].items():
                file, a, b = node["ref"]
                assert file in files and 1 <= a <= b <= len(files[file].splitlines())
                anchor = _run(root, "anchor", file, str(a), str(b))
                item = {
                    "type": "abstraction",
                    "name": node["name"],
                    "sources": [anchor],
                }
                ops.append({"op": "create", "id": name, "item": item})
            ops += [link(a, b, "uses") for a, b in version["edges"]]
            _apply(root, 0, ops)
            self.base = (root / GRAPH).read_bytes()
            items = _run(root, "find")["items"]
            edges = sorted(
                [v["from"], v["to"]] for v in items.values() if v["type"] == "relation"
            )
            assert edges == sorted(version["edges"])
            if current is not None:
                for name in files.keys() - current.keys():
                    (root / name).unlink()
                _materialize(root, current)
                checks = {r["id"]: r for r in _run(root, "status")["checks"]}
                assert checks.keys() == version["nodes"].keys()
                self.report = detect(
                    {**version, "edges": edges}, files, current, checks
                )
        self.files = files

    @lru_cache(maxsize=350)  # noqa: B019 — bounded to this experiment
    def package(self, cases, states):
        """Precompute the graph and its content-equivalent Markdown view."""
        rs, state = json.loads(cases), json.loads(states)
        with tempfile.TemporaryDirectory() as d:
            root = Path(d)
            _materialize(root, self.files)
            (root / GRAPH).parent.mkdir()
            (root / GRAPH).write_bytes(self.base)
            ops = []
            for r in rs:
                rid = r["id"]
                item = {
                    "type": "abstraction",
                    "name": r["title"],
                    "description": record(r, state[rid]),
                }
                ops.append({"op": "create", "id": rid, "item": item})
                ops.append(link(rid, self.version["entry"][rid], "relies on"))
            _apply(root, 1, ops)
            graph = json.loads((root / GRAPH).read_bytes())
            graph.pop("previous", None)
            blob = (json.dumps(graph, ensure_ascii=False, indent=2) + "\n").encode()
            assert d.encode() not in blob
            items = _run(root, "find")["items"]
            lines = ["# Release inventory", ""]
            for r in rs:
                k = r["id"]
                lines.append(f"- [{k}] " + items[k]["description"])
            lines += ["", "## Implementation locations", ""]
            for key in sorted(self.version["nodes"]):
                it = items[key]
                a = it["sources"][0]
                lines.append(
                    f"- [{key}] {it['name']} @ {a['path']}:{a['start']}-{a['end']}"
                )
            lines += ["", "## Dependencies (consumer to provider)", ""]
            for _, it in sorted(items.items()):
                if it["type"] == "relation":
                    lines.append(f"- {it['from']} {it['predicate']} {it['to']}")
            return blob, ("\n".join(lines) + "\n").encode()


class Project:
    def __init__(self, case):
        self.case = case
        versions = case["versions"]
        assert len(versions) >= 3
        self.recs = case["records"]
        self.keys = [r["id"] for r in self.recs]
        self.name = case["id"]
        self.files = [w.contents(case, v["rev"]) for v in versions]
        self.graphs = []
        self.src = [None]
        for i, v in enumerate(versions):
            assert len(v["rev"]) == 40
            assert (
                set(self.keys)
                == v["answers"].keys()
                == v["reader"].keys()
                == v["entry"].keys()
            )
            assert all(
                x in "ABCD" and len(x) == 1
                for k in ("answers", "reader")
                for x in v[k].values()
            )
            assert set(v["entry"].values()) <= v["nodes"].keys()
            if i:
                prev = versions[i - 1]
                w.git(case, "merge-base", "--is-ancestor", prev["rev"], v["rev"])
                assert prev["answers"] != v["answers"]
                self.src.append(
                    {
                        **self.files[i],
                        "changes.diff": w.diff(self.files[i - 1], self.files[i]),
                    }
                )
            self.graphs.append(
                Graph(
                    v,
                    self.files[i],
                    self.files[i + 1] if i + 1 < len(versions) else None,
                )
            )
        self.versions = versions
        v = versions[0]
        self.initial = {
            k: {"choice": v["answers"][k], "ref": v["nodes"][v["entry"][k]]["ref"]}
            for k in self.keys
        }

    def materials(self, ver, arm, state):
        if arm == "A":
            return {}
        if arm == "B":
            lines = ["# Release notes", ""]
            for topic in dict.fromkeys(r["topic"] for r in self.recs):
                lines += ["## " + topic, ""]
                for r in self.recs:
                    if r["topic"] == topic:
                        k = r["id"]
                        lines += [f"[{k}] " + record(r, state[k]), ""]
            return {"handoff.md": "\n".join(lines).encode()}
        graph, md = self.graphs[ver].package(io.compact(self.recs), io.compact(state))
        result = {}
        if arm in "CLG":
            result[str(GRAPH)] = graph
        if arm in "DLGP":
            result["handoff.md"] = md
        assert result
        return result
