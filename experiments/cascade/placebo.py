"""Post-hoc structural controls for the frozen cascade detector, without agent data."""

import random
from collections import Counter
from graphlib import CycleError, TopologicalSorter
from itertools import pairwise

if __package__:
    from .network import walk
else:
    from network import walk

DRAWS = 2048
SEED = "cascade-placebo-v1"


def _dag(edges):
    graph = TopologicalSorter()
    for consumer, provider in edges:
        graph.add(consumer, provider)
    try:
        graph.prepare()
    except CycleError:
        return False
    return True


def _rewire(original, seed, draws):
    """Sample alternative simple DAGs with replacement, preserving both degrees.

    Shuffling provider stubs preserves the consumer slots. Every valid edge set
    has the same number of underlying stub orderings (products of fixed degree
    factorials), so rejection does not privilege particular accepted DAGs.
    """
    rng = random.Random(seed)
    consumers = [u for u, _ in sorted(original)]
    providers = [v for _, v in sorted(original)]
    if len(set(consumers)) < 2 or len(set(providers)) < 2:
        return
    accepted = 0
    for _ in range(draws * 100):
        rng.shuffle(providers)
        if any(a == b for a, b in zip(consumers, providers)):
            continue
        edges = frozenset(zip(consumers, providers))
        if len(edges) != len(original) or edges == original or not _dag(edges):
            continue
        yield edges
        accepted += 1
        if accepted == draws:
            return


def _alerts(entries, modified, edges):
    flagged = {
        n for n in set(entries.values()) if modified.intersection(walk(n, edges))
    }
    return frozenset(k for k, n in entries.items() if n in flagged)


def _step(old, new, report, seed, draws):
    entries = old["entry"]
    edges = frozenset(map(tuple, old["edges"]))
    if len(edges) != len(old["edges"]) or not _dag(edges):
        raise ValueError("Expected a simple, acyclic original graph")
    if old["nodes"].keys() != report["nodes"].keys() or not (
        entries.keys() == old["answers"].keys() == new["answers"].keys()
    ):
        raise ValueError("Mismatched detector or behavior keys")
    modified = {k for k, v in report["nodes"].items() if v["modified"]}
    alerts = _alerts(entries, modified, edges)
    if alerts != {k for k, v in report["impacts"].items() if v["paths"]}:
        raise ValueError("Original alerts differ from frozen detector")

    unique = set()
    masks = Counter()
    removed = 0
    for sample in _rewire(edges, seed, draws):
        unique.add(sample)
        masks[_alerts(entries, modified, sample)] += 1
        removed += len(edges - sample)
    count = sum(masks.values())

    # Consult the executable behavior labels only for scoring.
    truth = {k for k in entries if old["answers"][k] != new["answers"][k]}
    size, positives, budget = len(entries), len(truth), len(alerts)
    hits = budget * positives / size
    return {
        "records": size,
        "changed": positives,
        "original": (len(alerts & truth), len(alerts - truth)),
        "equal_alerts": (hits, budget - hits),
        "rewired": (
            sum(n * len(mask & truth) for mask, n in masks.items()) / count,
            sum(n * len(mask - truth) for mask, n in masks.items()) / count,
        )
        if count
        else None,
        "edges": len(edges),
        "removed": removed / count if count else None,
        "support": {
            "draws": count,
            "distinct_graphs": len(unique),
            "distinct_alert_sets": len(masks),
            "edge_change_rate": round(removed / (count * len(edges)), 4)
            if count
            else None,
            "alert_set_change_rate": round(1 - masks[alerts] / count, 4)
            if count
            else None,
        },
    }


def _pool(steps):
    records = sum(row["records"] for row in steps)
    positives = sum(row["changed"] for row in steps)
    negatives = records - positives
    out = {
        "steps": len(steps),
        "records": records,
        "changed": positives,
        "unchanged": negatives,
    }
    for arm in ("original", "rewired", "equal_alerts"):
        if any(row[arm] is None for row in steps):
            out[arm] = None
            continue
        tp, fp = (sum(row[arm][i] for row in steps) for i in range(2))
        out[arm] = {
            "alerts": round(tp + fp, 4),
            "tp": round(tp, 4),
            "fp": round(fp, 4),
            "recall": round(tp / positives, 4) if positives else None,
            "fpr": round(fp / negatives, 4) if negatives else None,
        }
    if out["rewired"] is not None:
        out["edge_change_rate"] = round(
            sum(s["removed"] for s in steps) / sum(s["edges"] for s in steps), 4
        )
    return out


def summarize(protocol):
    """Pool expected counts across transitions, then compute micro rates."""
    rows = {}
    for key, case in sorted(protocol["cases"].items()):
        rows[key] = [
            _step(old, new, report, f"{SEED}/{key}/{i}", DRAWS)
            for i, ((old, new), report) in enumerate(
                zip(pairwise(case["versions"]), protocol["detector"][key], strict=True),
                1,
            )
        ]
    return {
        "method": {
            "seed": SEED,
            "draws_per_step": DRAWS,
            "rewired": "Shuffle provider endpoints independently per transition. Reject original graph, loops, cycles and duplicate edges. Keep nodes, in/out degrees, drift, entries and reachability algorithm fixed. Mean counts over accepted draws with replacement.",
            "equal_alerts": "Exact expectation for uniform record sampling without replacement at each original step's alert count.",
            "limits": "Post-hoc detector comparison. Counts describe sampled graphs and alert sets only. Shared entries and direct drift can leave few alert sets even after many edge changes. If no alternative is accepted within the total attempt budget (100 times the requested draw count), the estimate is unavailable.",
        },
        "overall": _pool([s for group in rows.values() for s in group]),
        "by_repo": {key: _pool(group) for key, group in rows.items()},
        "support": {key: [s["support"] for s in group] for key, group in rows.items()},
    }
