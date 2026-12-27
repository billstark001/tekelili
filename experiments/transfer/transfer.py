"""Cross maintenance and reading. Generate every test from code before assignment."""

import random
import sys
from collections import Counter
from itertools import product

import systems
from session import begin, digest, finish, measure, save, wave
from systems import (
    DESCRIPTION,
    DOMAINS,
    VIEWS,
    actual,
    apply,
    bit,
    delta,
    display,
    inventory,
    source,
    writer,
)

BLOCKS = list(product(DOMAINS, (1, 2)))
WRITERS = (*VIEWS, "last", "gold")


def probes(domain, stage):
    previous, current = actual(domain, stage - 1), actual(domain, stage)
    changed = delta(previous, current)
    bins = {
        (flip, b): sorted(
            k for k in current if (k in changed) == flip and bit(current[k]) == b
        )
        for flip, b in product((False, True), repeat=2)
    }
    assert all(len(g) == 8 for g in bins.values())
    rng = random.Random(f"new clients {domain}{stage}")
    for g in bins.values():
        rng.shuffle(g)
    tests = []
    # Each changed cell paired once with a stable cell. Half agree, half differ.
    for b in (False, True):
        for j, x in enumerate(bins[True, b]):
            y = bins[False, b if j < 4 else not b][j]
            tests.append((x, y) if j % 2 else (y, x))
    # Add controls that remain stable across the change, including double flips.
    for f in (False, True):
        xs, ys = bins[f, True], bins[f, False]
        tests.extend([(xs[0], xs[1]), (ys[0], ys[1]), (ys[3], xs[2]), (xs[3], ys[2])])
    rng.shuffle(tests)
    return {f"q{i + 1}": pair for i, pair in enumerate(tests)}


def resolve(test, records):
    x, y = test
    label = "MATCH" if bit(records[x]) == bit(records[y]) else "SPLIT"
    return f"{label}/{x}/{y}"


def reader(domain, stage, view, records):
    book = inventory(domain)
    queries = "\n".join(
        f"{k} {book[x][0]} {book[x][1]} vs {book[y][0]} {book[y][1]}"
        for k, (x, y) in probes(domain, stage).items()
    )
    if view == "code":
        evidence = "Implementation and record ID directory:\n" + source(domain, stage)
    else:
        evidence = "Saved handoff. Each entry contains a flag and its routing clause letter after @. The clause is not part of the comparison."
    return f"""Review a new comparison feature in the {domain} service.
{DESCRIPTION[domain]}
For each requested pair look up its two flags. The comparison emits MATCH if both flags agree, SPLIT otherwise. Use the supplied release data as your only evidence. Each input is specified as output name followed by mode. Return a flat JSON object keyed q1 through q24. Each value must be a string consisting of the emitted label, the first input's record ID, then the second input's record ID, separated by single slashes, no spaces. Include the two original record IDs in query order even for MATCH.

{evidence}
{display(domain, stage, view, records)}

Comparison requests:
{queries}"""


def check_probes(domain, stage):
    before, after = actual(domain, stage - 1), actual(domain, stage)
    diff = delta(before, after)
    tests = probes(domain, stage)
    assert len(tests) == len(set(tests.values())) == 24
    counts = Counter()
    seen = []
    for x, y in tests.values():
        assert x != y
        result = resolve((x, y), after).split("/")[0]
        n = len({x, y} & diff)
        assert (result != resolve((x, y), before).split("/")[0]) == (n == 1)
        counts[n, result] += 1
        if n == 1:
            seen.extend([x, y])
    assert len(set(seen)) == len(seen) == 32
    assert all(
        counts[n, l] == (8 if n == 1 else 2)
        for n, l in product(range(3), ("MATCH", "SPLIT"))
    )


def preflight():
    systems.verify()
    info = {}
    for d, s in BLOCKS:
        check_probes(d, s)
        a, b = actual(d, s - 1), actual(d, s)
        sizes = {}
        for label, render in (
            ("write", lambda v, r, d=d, s=s: writer(d, s, v, r)),
            ("read", lambda v, r, d=d, s=s: reader(d, s, v, r)),
        ):
            tokens = {measure(render(v, r)) for v in VIEWS for r in [a, b]}
            assert len(tokens) == 1, tokens
            sizes[label] = tokens.pop()
        sizes["code"] = measure(reader(d, s, "code", {}))
        info[f"{d}-{s}"] = {
            "tokens": sizes,
            "seed": digest(a),
            "gold": digest(b),
            "probes": digest(probes(d, s)),
        }
    return info


def initial():
    return {(d, w): actual(d, 0) for d, w in product(DOMAINS, VIEWS)}


def updates(stage, histories):
    return [
        {"id": f"{d}-{stage}-{w}", "prompt": writer(d, stage, w, histories[d, w])}
        for d, w in product(DOMAINS, VIEWS)
    ]


def advance(stage, histories, answers):
    snapshots = {}
    for d, w in product(DOMAINS, VIEWS):
        tag = f"{d}-{stage}-{w}"
        before = histories[d, w]
        after, invalid = apply(d, before, answers[tag])
        snapshots[tag] = {"before": before, "after": after, "invalid": invalid}
        histories[d, w] = after
    return snapshots


def read_plan(snapshots):
    # If identical packets arise from multiple origins, reuse the one frozen response.
    # This makes a write contrast exactly zero for identical saved information.
    labels = {}
    unique = {}
    for d, s in BLOCKS:
        sets = {w: snapshots[f"{d}-{s}-{w}"]["after"] for w in VIEWS}
        sets.update(last=actual(d, s - 1), gold=actual(d, s))
        for w, v in [*product(WRITERS, VIEWS), ("source", "code")]:
            prompt = reader(d, s, v, sets.get(w, {}))
            tag = f"read-{d}-{s}-{digest(prompt)[:12]}"
            labels[f"{d}-{s}-{w}-{v}"] = tag
            assert unique.setdefault(tag, prompt) == prompt
    return [{"id": k, "prompt": v} for k, v in unique.items()], labels


def protocol():
    return {
        "stage": "transfer",
        "blocks": preflight(),
        "design": "T interleaved sentences, E interleaved edges, G edges grouped by target. Identical facts and IDs. T vs G combined, E vs T notation, G vs E grouping.",
        "maintenance": "Verified new corrections per 16 real flips/block, correct flag and current route required, actual submitted edit mandatory. Also report flag-only, full state, route-only changes, damage, pre-existing errors and repeated submissions.",
        "transfer": "Primary joint outcome per writer: across 16 single-flip probes/block, verified new correction AND correct new consumer result with both ordered IDs. Average over three read views. Report each cell and block. Reader effects conditional on one exact frozen packet.",
        "baselines": "last=prior release truth; gold=current release truth; source=implementation with IDs. Reader does not see producer code except source. For identical reader prompts share one response. No correction by grader.",
        "secondary": "24 probes per block, 8 unchanged controls including 4 two-flip cases. Also compute labels alone, faithful application of actual records, position of wrong answers and unchanged damage. Counterfactual gold vs last by view.",
        "limits": "No answer retries. Up to 12 updates + 64 distinct independent readers. Interpret paired blocks descriptively, no significance claims.",
    }


def main(name):
    spec = protocol()
    directory = begin(name, spec, ["systems.py", "transfer.py"])
    histories = initial()
    rows = []
    snapshots = {}
    for s in (1, 2):
        jobs = updates(s, histories)
        for d in DOMAINS:
            sizes = {measure(j["prompt"]) for j in jobs if j["id"].startswith(d)}
            assert sizes == {spec["blocks"][f"{d}-{s}"]["tokens"]["write"]}
        stage_rows = wave(directory, f"edit{s}", jobs)
        rows.extend(stage_rows)
        fresh = advance(s, histories, {r["id"]: r["answer"] for r in stage_rows})
        save(directory / f"snapshots{s}.json", fresh)
        snapshots.update(fresh)
    jobs, labels = read_plan(snapshots)
    assert 16 <= len(jobs) <= 64
    for tag in jobs:
        _, d, s, _ = tag["id"].split("-")
        mode = "code" if tag["id"] == labels[f"{d}-{s}-source-code"] else "read"
        assert measure(tag["prompt"]) == spec["blocks"][f"{d}-{s}"]["tokens"][mode]
    save(directory / "assignments.json", labels)
    rows.extend(wave(directory, "read", jobs))
    finish(directory, rows)


if __name__ == "__main__":
    main(sys.argv[1])
