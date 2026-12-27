"""Paired impact-analysis cases. Only the ordering of the same edges changes."""

import json
import random
import subprocess
import tempfile
from pathlib import Path

# In each historical registry a row names a dependency followed by its consumers.
# A leading + restricts a read to live traffic. A - restricts it to replay.
# A patch moves one existing subscription to a different consumer in live mode.
# The original scope of that edge is checked below.
FIXTURES = [
    (
        "storefront",
        "rates",
        "local",
        "basket",
        "quote",
        """
rates local +ledger -basket
local basket +tax -quote
tax +checkout invoice -basket
basket cart detail -receipt
quote review +offers -cart
review detail +checkout -offers
offers preview +receipt
ledger +invoice summary -review
invoice +archive -summary
theme quote +local +cart summary
health audit -ledger +review
""",
        "archive cart checkout detail preview receipt summary audit",
    ),
    (
        "publishing",
        "tokens",
        "markup",
        "parser",
        "search",
        """
tokens markup -parser accents
markup +parser tabs -outline
parser outline +diagram -tabs
diagram sketch +thumb
outline toc +index -sketch
tabs +toc tabsheet -thumb
search index suggest +cards
cards +tray thumb -suggest
accents shade -search +thumb
fonts sketch +search +tabs
profile +shade -cards account
""",
        "account index shade sketch suggest tabsheet thumb toc tray",
    ),
    (
        "build cache",
        "schema",
        "reader",
        "decode",
        "writer",
        """
schema reader +legacy -writer
reader +decode basic -writer
decode package +native -adapter
package +server archive -portal
native +release adapter -agent
writer +portal sandbox -basic
sandbox +worker +agent -release
basic server +panel -decode
legacy panel -native +helper
helper +worker -sandbox
profile +native status +portal
""",
        "agent archive adapter panel portal release server status worker",
    ),
    (
        "media pipeline",
        "frames",
        "decoder",
        "buffer",
        "filter",
        """
frames decoder -buffer +color
decoder audio +buffer -filter
buffer +mux export -filter
mux +encode +player -audio
export +editor -encode +player
encode +stream -editor
filter +effects editor -meter
effects +meter +grade -mux
grade +recorder -levels
color +swatch -effects +editor
audio -player speakers +levels
catalog +mux control -swatch
""",
        "control editor levels meter player recorder speakers stream swatch",
    ),
]
QUESTIONS = """
Predict which output caches invalidate when the named source changes. A cache
reads its dependencies. A change travels in reverse from dependency to consumer.
Any active path suffices. The scope on every traversed edge must be either
the requested mode or both. There are no implicit reads or other effects.
In pseudocode the propagation starts with dirty = {source} and repeats:
    for consumer, dependency, scope in registry:
        if scope in (mode, 'both') and dependency in dirty:
            dirty.add(consumer)
Stop at a fixed point. A direct read is one hop.
The source change is the only event in each simulation. Registry editing
does not itself invalidate caches. Start each simulation with a clean cache,
and apply the designated registry version before propagating the event.

Use only the given inventory. Do not call tools. Compute four sets of outputs:
q1: live mode after the patch.
q2: live mode before the patch MINUS live mode after it (lost invalidations).
q3: replay mode after the patch.
q4: members of q1 whose SHORTEST active path in live mode after the patch is
at least four hops. Exclude those with any shorter active path.
Return only a flat JSON object with string fields q1, q2, q3 and q4.
For each value sort the output names alphabetically, join them with commas
without spaces, and use the string "none" for an empty set.
"""


def edges(case):
    data = []
    for row in FIXTURES[case][5].strip().splitlines():
        target, *readers = row.split()
        for reader in readers:
            scope = {"+": "live", "-": "replay"}.get(reader[0], "both")
            data.append((reader.lstrip("+-"), target, scope))
    return data


def active(case, mode, patched):
    _, _, target, old, new, *_ = FIXTURES[case]
    return [
        (new if patched and mode == "live" and (a, b) == (old, target) else a, b)
        for a, b, scope in edges(case)
        if scope in (mode, "both")
    ]


def layout(case):
    data = edges(case)
    rng = random.Random(1942 + case)
    labels = rng.sample(range(10, 100), len(data))
    groups = {}
    for (a, b, mode), label in zip(data, labels, strict=True):
        groups.setdefault(b, []).append(f"R{label} | {a} reads {b} | scope {mode}")
    # Retain the same order within each group in both renderings.
    order = list(groups)
    order.remove(FIXTURES[case][1])
    rng.shuffle(order)
    order.insert((0, 7, 3, 10)[case], FIXTURES[case][1])
    buckets = [groups[k] for k in order]
    grouped = [line for bucket in buckets for line in bucket]
    interleaved = [
        bucket[i]
        for i in range(max(map(len, buckets)))
        for bucket in buckets
        if i < len(bucket)
    ]
    return interleaved, grouped


def render(case, lines):
    system, source, target, old, new, _, outputs = FIXTURES[case]
    return (
        f"""Audit the {system} cache registry. The changed source is {source}.
Count only these output caches: {outputs}.
Patch: in live mode remove the read of {target} by {old} and add a live read of
{target} by {new}. Other reads, including the entire replay configuration, stay
unchanged. Registry order has no operational effect.
Historical registry BEFORE the patch (ID | dependency record | scope):
"""
        + "\n".join(lines)
        + "\n"
        + QUESTIONS
    )


def propagate(case, mode, patched):
    distance = {FIXTURES[case][1]: 0}
    links = active(case, mode, patched)
    while True:
        before = distance.copy()
        for reader, dep in links:
            if dep in before:
                distance[reader] = min(
                    distance.get(reader, float("inf")), before[dep] + 1
                )
        if before == distance:
            return distance


def solution(case, walk):
    outputs = set(FIXTURES[case][6].split())
    old = walk(case, "live", False)
    new = walk(case, "live", True)
    replay = walk(case, "replay", True)
    sets = [
        outputs.intersection(new),
        outputs.intersection(old) - set(new),
        outputs.intersection(replay),
        {k for k in outputs.intersection(new) if new[k] >= 4},
    ]
    return {f"q{i}": ",".join(sorted(s)) or "none" for i, s in enumerate(sets, 1)}


def cases():
    result = []
    for i in range(len(FIXTURES)):
        text, graph = layout(i)
        result.append(
            {
                "id": f"h{i + 1}",
                "text": render(i, text),
                "graph": render(i, graph),
                "gold": solution(i, propagate),
            }
        )
    return result


def verify():
    """Check all facts, the patch and shortest paths against a disposable tkll graph."""
    with tempfile.TemporaryDirectory() as tmp:
        path = Path(tmp) / "registry.json"

        def traverse(i, mode, patched):
            source = FIXTURES[i][1]
            arcs = active(i, mode, patched)
            nodes = {n for edge in arcs for n in edge}
            items = {n: {"type": "abstraction", "name": n} for n in nodes}
            for j, (a, b) in enumerate(arcs):
                items[f"e{j}"] = {
                    "type": "relation",
                    "from": a,
                    "to": b,
                    "predicate": "reads",
                }
            path.write_text(json.dumps({"current": {"revision": 1, "items": items}}))
            depths = {source: 0}
            for depth in range(1, 7):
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
                reached = nodes.intersection(graph["items"])
                if reached == set(depths):
                    break
                for n in reached:
                    depths.setdefault(n, depth)
            assert depths == propagate(i, mode, patched), (
                i,
                mode,
                patched,
                depths,
                propagate(i, mode, patched),
            )
            return depths

        for i, task in enumerate(cases()):
            _, _, target, old, new, _, outputs = FIXTURES[i]
            before, after = (set(active(i, "live", v)) for v in (False, True))
            assert before - after == {(old, target)} and after - before == {
                (new, target)
            }
            assert active(i, "replay", False) == active(i, "replay", True)
            assert task["text"] != task["graph"]
            assert len(edges(i)) == len(set(edges(i)))
            for order in layout(i):
                decoded = [row.split() for row in order]
                assert len(decoded) == len({r[0] for r in decoded}) == len(edges(i))
                assert {(r[2], r[4], r[7]) for r in decoded} == set(edges(i))
            assert set(outputs.split()) <= {row[0] for row in edges(i)}
            assert sorted(task["text"].splitlines()) == sorted(
                task["graph"].splitlines()
            )
            assert task["gold"] == solution(i, traverse)
    return True
