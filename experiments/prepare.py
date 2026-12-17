"""Materialize paired prior memories from the same base observations, offline."""

import hashlib
import json
import os
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
HERE = ROOT / "experiments"
CASES = HERE / "cases"
OUT = Path(os.environ.get("TEKELILI_TRIAL_DIR", ROOT / "target" / "trials"))
TKLL = ROOT / "target" / "debug" / "tkll"


def git(c, *args):
    return subprocess.check_output(["git", "-C", ROOT.parent / c["repo"], *args])


def prepare(c):
    base = c["base"]
    git(c, "merge-base", "--is-ancestor", base, c["head"])
    items = {}
    doc = [f"# {c['repo']} · {base[:10]}", c["first"]]
    names = {node[0]: node[1] for node in c["nodes"]}
    for key, name, text, at in c["nodes"]:
        path, line = at.rsplit(":", 1)
        n = int(line)
        raw = git(c, "show", f"{base}:{path}").splitlines()[n - 1]
        assert n > 0 and raw.strip(), (key, at)
        items[key] = dict(
            type="abstraction",
            name=name,
            description=text,
            sources=[dict(path=path, start=n, sha256=hashlib.sha256(raw).hexdigest())],
        )
        doc.append(f"## {name} [{key}]\n{text}  \n`{at}`")
        for src, verb, dest in c["edges"]:
            if src == key:
                doc.append(f"- {verb} {names[dest]} [{dest}]")
        for nid, target, value in c["notes"]:
            if target == key:
                doc.append(f"> [{nid}] {value}")
    for i, (src, verb, dest) in enumerate(c["edges"]):
        items[f"e{i:02}"] = {
            "type": "relation",
            "from": src,
            "predicate": verb,
            "to": dest,
        }
    for nid, target, value in c["notes"]:
        items[nid] = dict(
            type="annotation", target=target, content=value, origin=base[:10]
        )
    assert all(target in names for _, target, _ in c["notes"])
    assert all(src in names and dest in names for src, _, dest in c["edges"])
    assert len(items) == sum(len(c[k]) for k in ("nodes", "edges", "notes"))
    out = OUT / c["repo"]
    out.mkdir(parents=True, exist_ok=True)
    graph = out / "graph.json"
    graph.write_text(
        json.dumps(
            {"current": dict(revision=1, items=items)}, ensure_ascii=False, indent=2
        )
        + "\n"
    )
    (out / "memory.md").write_text("\n\n".join(doc) + "\n")
    result = json.loads(
        subprocess.check_output([TKLL, "--graph", graph, "--json", "find"])
    )
    assert set(result["items"]) == set(items)
    print(c["repo"], len(items), "objects", len(doc), "paragraphs")


if __name__ == "__main__":
    for case in sorted(CASES.glob("*.json")):
        prepare(json.loads(case.read_text()))
