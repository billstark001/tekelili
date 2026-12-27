"""Materialize each distinct handoff in a temporary Tekelili graph."""

import json
import subprocess
import tempfile
from functools import lru_cache


def readback(edges, source, new, previous, current=None):
    """Return the complete export and a two-seed reverse traversal in export order.

    The experiment supplies the dependency registry for this stage. Only the
    stored delay facts can change during an update. Desk and ticket relations
    are carried through to both views, independent of dependency reachability.
    """
    deps = tuple((a, scope, b) for a, b, scope in edges)
    prior = tuple(map(tuple, previous))
    final = prior if current is None else tuple(map(tuple, current))
    full, selected = _readback(deps, source, new, prior, final)
    return list(full), list(selected)


def _concept(name):
    return {"op": "create", "id": name, "item": {"type": "abstraction", "name": name}}


def _relation(row):
    a, p, b = row
    return {"type": "relation", "from": a, "predicate": p, "to": b}


def _rows(items):
    return {
        key: (v["from"], v["predicate"], v["to"])
        for key, v in items.items()
        if v["type"] == "relation"
    }


def _verify_walk(deps, start, result):
    # Independent relaxation over the original registry. Check shortest
    # paths as well as redundant arcs and cycles, even within the last layer.
    distance = {start: 0}
    active = [r for r in deps if r[1] in ("live", "both")]
    for depth in range(1, 9):
        frontier = {a for a, _, b in active if b in distance}
        for a in frontier:
            distance.setdefault(a, depth)
    assert result["distance"] == distance
    assert not result["truncated"]
    expected = {r for r in active if r[2] in distance}
    assert set(_rows(result["items"]).values()) == expected


@lru_cache(maxsize=256)
def _readback(deps, source, new, prior, final):
    assert all(p in ("live", "both", "replay") for _, p, _ in deps)
    assert len(set(deps)) == len(deps)
    positions = {(a, p): i for i, (a, p, _) in enumerate(prior, len(deps))}
    assert len(positions) == len(prior) == len(final)
    assert set(positions) == {(a, p) for a, p, _ in final}
    registry = {f"edge{i}": row for i, row in enumerate(deps + prior)}
    nodes = {n for a, _, b in deps + prior for n in (a, b)}
    assert nodes.isdisjoint(registry)
    concepts = sorted(nodes)
    order = [f"edge{i}" for i in range(len(deps))]
    changes = []
    for a, p, b in final:
        key = f"edge{positions[a, p]}"
        order.append(key)
        if (a, p, b) != registry[key]:
            assert p == "delay"
            if b not in nodes:
                nodes.add(b)
                changes.append(_concept(b))
            changes.append({"op": "update", "id": key, "item": _relation((a, p, b))})

    with tempfile.TemporaryDirectory(prefix="tkll-handoff-") as root:

        def cli(*args, batch=None):
            return json.loads(
                subprocess.check_output(
                    ["tkll", "--root", root, "--json", *args],
                    cwd=root,
                    text=True,
                    input=json.dumps(batch) if batch else None,
                )
            )

        def apply(base, ops):
            response = cli(
                "apply",
                batch={"baseRevision": base, "author": "agent", "operations": ops},
            )
            assert response["revision"] == base + 1

        initial = cli("init")
        assert initial["revision"] == 0
        operations = [_concept(name) for name in concepts]
        operations.extend(
            {"op": "create", "id": key, "item": _relation(row)}
            for key, row in registry.items()
        )
        apply(0, operations)
        if changes:
            apply(1, changes)
        saved = cli("find")
        assert saved["revision"] == 1 + int(bool(changes))
        rows = _rows(saved["items"])
        assert rows.keys() == registry.keys()
        full = tuple(rows[key] for key in order)
        assert full == deps + final

        selected = set(order[len(deps) :])
        for seed in (source, new):
            result = cli(
                "expand",
                seed,
                "--incoming",
                "--relation",
                "live",
                "--relation",
                "both",
                "--depth",
                "8",
            )
            assert result["revision"] == saved["revision"]
            _verify_walk(deps, seed, result)
            selected.update(_rows(result["items"]))
        return full, tuple(rows[k] for k in order if k in selected)
