"""New live patches on the four v0 cache registries. Each patch starts from v0."""

import itertools
import random
import sys
from pathlib import Path

HERE = Path(__file__).resolve().parent
sys.path.append(str(HERE.parent / "transfer"))
import paths

# (previous reader, dependency, new reader). None is the previous test's patch.
PATCHES = (
    (
        ("basket", "local", "offers"),
        ("ledger", "rates", "quote"),
        ("tax", "local", "offers"),
    ),
    (
        ("parser", "markup", "cards"),
        ("tabs", "markup", "search"),
        ("accents", "tokens", "outline"),
    ),
    (
        ("decode", "reader", "sandbox"),
        ("legacy", "schema", "native"),
        ("native", "decode", "sandbox"),
    ),
    (
        ("buffer", "decoder", "effects"),
        ("audio", "decoder", "grade"),
        ("color", "frames", "effects"),
    ),
)
LOGIC = """def delay(output):
    seen = {source}
    for tick in range(1, len(reads) + 1):
        reached = {c for c, dep, scope in reads
                   if scope in ("live", "both") and dep in seen} - seen
        if output in reached:
            return tick
        if not reached:
            break
        seen.update(reached)
    return 0"""


def current(edges, patch):
    a, b, n = patch
    result = []
    for x, y, s in edges:
        if (x, y) == (a, b) and s in ("live", "both"):
            if s == "both":
                result.append((x, y, "replay"))
            result.append((n, y, "live"))
        else:
            result.append((x, y, s))
    for mode in ("live", "replay"):
        prior = {(x, y) for x, y, s in edges if s in (mode, "both")}
        post = {(x, y) for x, y, s in result if s in (mode, "both")}
        if mode == "live":
            assert prior - post == {(a, b)} and post - prior == {(n, b)}
        else:
            assert post == prior
    return result


def compute(edges, root, outputs):
    distance = {root: 0}
    for _ in range(len(edges)):
        for x, y, s in edges:
            if s != "replay" and y in distance:
                distance[x] = min(distance.get(x, 999), 1 + distance[y])
    return {k: distance.get(k, 0) for k in outputs}


def winner(record, pair):
    return min(pair, key=lambda k: record[k] or 999)


def contests(before, after, rng):
    pool = {True: [], False: []}
    for p in itertools.permutations(before, 2):
        old, new = winner(before, p), winner(after, p)
        if before[old] and after[new]:
            pool[old != new].append(p)
    for _ in range(20000):
        pairs = rng.sample(pool[True], 4) + rng.sample(pool[False], 4)
        if len({frozenset(p) for p in pairs}) != 8:
            continue
        if sum(winner(after, p) == p[0] for p in pairs) != 4:
            continue
        rng.shuffle(pairs)
        return pairs
    raise AssertionError("Insufficient distinct contests")


def cases():
    result = []
    for i, patches in enumerate(PATCHES):
        service, source, target, old, new, _, names = paths.FIXTURES[i]
        outputs = names.split()
        for r, patch in enumerate(patches, 1):
            assert patch != (old, target, new)
            rng = random.Random(61190 + 100 * i + r)
            prior = paths.edges(i)
            rng.shuffle(prior)
            active = current(prior, patch)
            rng.shuffle(active)
            rng.shuffle(outputs)
            before = compute(prior, source, outputs)
            after = compute(active, source, outputs)
            assert sum(before[k] != after[k] for k in before) >= 3
            code = (
                f"source = {source!r}\nreads = [\n"
                + "".join(f"    {row!r},\n" for row in active)
                + "]\n"
                + LOGIC
            )
            env = {"__builtins__": {"range": range, "len": len}}
            # Only locally authored literals and the fixed LOGIC above. No model input.
            exec(code, env)  # noqa: S102
            assert {k: env["delay"](k) for k in outputs} == after
            pairs = contests(before, after, rng)
            desks = [f"desk{n}" for n in rng.sample(range(1, 10), 4)]
            order = rng.sample(outputs, len(outputs))
            assignments = {k: desks[j % 4] for j, k in enumerate(order)}
            codes = dict(
                zip(
                    desks, [f"T{n}" for n in rng.sample(range(10, 100), 4)], strict=True
                )
            )
            result.append(
                {
                    "id": f"s{i}-r{r}",
                    "service": service,
                    "index": i,
                    "rep": r,
                    "source": source,
                    "patch": patch,
                    "edges": prior,
                    "source_code": code,
                    "before": before,
                    "after": after,
                    "queries": pairs,
                    "assignments": assignments,
                    "codes": codes,
                    "tickets": {k: codes[assignments[k]] for k in outputs},
                }
            )
    return result
