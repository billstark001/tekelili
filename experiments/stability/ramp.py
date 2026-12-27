"""Frozen software handoff panel. E and G differ only in record order."""

import json
import random
import subprocess
import tempfile
from collections import Counter, defaultdict, deque
from itertools import groupby, product
from pathlib import Path

DEPTHS = (2, 4, 6)
NOISE = (0, 24, 72)
REPS = (1, 2, 3)
MODES = ("live", "replay")


def _case(depth, noise, rep):
    # Draw the whole registry before subsetting so depth/noise never reseed it.
    rng = random.Random(940728 + rep)
    ids = [f"N{i}" for i in rng.sample(range(100, 1000), 68)]
    layers = [ids[i : i + 4] for i in range(0, 24, 4)]
    feeds = layers[0]
    outputs = ids[24:32]
    a, b, c = rng.sample((1, 2, 3), 3)
    # Paths alternate between scopes. Each pair of extra replay hops
    # cancels its permutation, so increasing depth preserves the true owner.
    masks = ((a, b, b, c, c), (a, a, a, b, b), (a, c, c, c, c))[rep - 1]
    edges = []
    for layer, mask in enumerate(masks, 1):
        for j, node in enumerate(layers[layer]):
            edges.append((node, layers[layer - 1][j], "live"))
            edges.append((node, layers[layer - 1][j ^ mask], "replay"))
    queries = []
    for i, node in enumerate(outputs):
        lane = i % 4
        edges.append((node, layers[depth - 1][lane], "both"))
        mode = MODES[i // 4]
        owner = feeds[lane ^ (b if mode == "live" else a)]
        queries.append((node, mode, owner))
    rng.shuffle(queries)
    # Extra consumers can themselves be invalidated but never feed an output.
    for node in ids[32:]:
        for mode, target in zip(MODES, rng.sample(ids[:24], 2)):
            edges.append((node, target, mode))
    labels = rng.sample(range(100, 1000), len(edges))
    order = rng.sample(range(len(edges)), len(edges))
    order = [i for i in order if i < 48 + noise]
    groups = rng.sample(ids[:24], 24)
    grouped = sorted(order, key=lambda i: groups.index(edges[i][1]))

    pairs = [(n, feeds[j ^ b]) for j, n in enumerate(feeds) if j < (j ^ b)]
    patch = " and ".join(f"{x} with {y}" for x, y in pairs)
    questions = "\n".join(
        f"q{i}: {node} in {mode}" for i, (node, mode, _) in enumerate(queries, 1)
    )

    def render(indices):
        rows = []
        for i in indices:
            node, target, mode = edges[i]
            rows.append(f"R{labels[i]} | {node} reads {target} | {mode}")
        records = "\n".join(rows)
        return f"""You inherited a build cache service. The source feeds are {", ".join(feeds)}.
Each cache reads exactly one upstream in each mode. A record marked both
applies in live and replay. Refreshing a feed invalidates its direct readers
and recursively invalidates their readers in the same mode. No other effects.

Verified inventory before the change (record | dependency | scope):
{records}

Proposed migration: in live mode only, swap the direct readers of the feeds
in these pairs: {patch}. Each direct reader of either
feed will read the other instead. Make both swaps simultaneously. All other
links stay as recorded. Replay is unchanged.

After migration, which single feed's refresh would invalidate each output?
{questions}

Use only this handoff. Do not call tools. Return only a flat JSON object
with keys q1 through q8. Each value must be one exact feed ID string."""

    return {
        "id": f"d{depth}-n{noise}-r{rep}",
        "depth": depth,
        "noise": noise,
        "rep": rep,
        "E": render(order),
        "G": render(grouped),
        "gold": {f"q{i}": owner for i, (_, _, owner) in enumerate(queries, 1)},
        "modes": {f"q{i}": mode for i, (_, mode, _) in enumerate(queries, 1)},
    }


def cases():
    return [_case(*cell) for cell in product(DEPTHS, NOISE, REPS)]


def _tkll(path, arcs, source, depth):
    nodes = {n for pair in arcs for n in pair}
    items = {n: {"type": "abstraction", "name": n} for n in nodes}
    for i, (x, y) in enumerate(arcs):
        items[f"e{i}"] = {"type": "relation", "from": x, "to": y, "predicate": "reads"}
    path.write_text(json.dumps({"current": {"revision": 1, "items": items}}))
    graph = json.loads(
        subprocess.check_output(
            [
                "tkll",
                "--graph",
                path,
                "--json",
                "expand",
                source,
                "--incoming",
                "--relation",
                "reads",
                "--depth",
                str(depth),
            ]
        )
    )
    return nodes.intersection(graph["items"])


def verify(full=False):
    """Reconstruct the patch and propagate from each source using rendered records."""
    import re

    previous = {}
    baselines = {}
    with tempfile.TemporaryDirectory() as tmp:
        for case in cases():
            e, g = case["E"].splitlines(), case["G"].splitlines()
            depth, noise, rep = case["depth"], case["noise"], case["rep"]
            assert e != g and sorted(e) == sorted(g)

            def records(lines):
                return [
                    line.split()
                    for line in lines
                    if line.startswith("R") and " | " in line
                ]

            rows = records(e)
            assert len(rows) == len({r[0] for r in rows}) == 48 + noise
            assert len({tuple(r[2:]) for r in rows}) == len(rows)
            groups = [(k, list(v)) for k, v in groupby(records(g), key=lambda r: r[4])]
            assert len(groups) == len(dict(groups))
            for k, group in groups:
                assert group == [r for r in rows if r[4] == k]
            for key, lines in (("E", e), ("G", g)):
                old = previous.get((depth, rep, key), [])
                assert [r for r in lines if r in old] == old
                previous[depth, rep, key] = lines

            feeds = re.findall(r"N\d+", e[0])
            swap = {}
            for x, y in re.findall(r"(N\d+) with (N\d+)", case["E"]):
                swap[x] = y
                swap[y] = x
            assert len(swap) == 4 and set(swap) == set(feeds)
            qs = [
                (r[0][:-1], r[1], r[3])
                for r in map(str.split, e)
                if r and r[0].startswith("q") and r[0].endswith(":")
            ]
            assert len(qs) == len({node for _, node, _ in qs}) == 8
            assert {q: m for q, _, m in qs} == case["modes"]
            truth = (case["gold"], qs, swap)
            assert truth == baselines.setdefault(rep, truth)
            for mode in MODES:
                arcs = [(r[2], r[4]) for r in rows if r[6] in ("both", mode)]
                assert len({x for x, _ in arcs}) == len(arcs) == 28 + noise // 2
                if mode == "live":
                    arcs = [(x, swap.get(y, y)) for x, y in arcs]
                expected = {n: case["gold"][q] for q, n, m in qs if m == mode}
                assert Counter(expected.values()) == Counter(feeds)
                children = defaultdict(list)
                for reader, target in arcs:
                    children[target].append(reader)
                for source in feeds:
                    distances = {source: 0}
                    queue = deque([source])
                    while queue:
                        u = queue.popleft()
                        for v in children[u]:
                            assert v not in distances
                            distances[v] = distances[u] + 1
                            queue.append(v)
                    assert {n: d for n, d in distances.items() if n in expected} == {
                        n: depth for n, s in expected.items() if s == source
                    }
                    if full:
                        assert _tkll(
                            Path(tmp) / "fixture.json", arcs, source, depth
                        ) == {n for n, d in distances.items() if d <= depth}
    return True
