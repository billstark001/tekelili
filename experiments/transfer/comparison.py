"""Compare sealed runs offline. W/T/L concerns exact answers, left view first."""

import json
from statistics import mean

from replay import load_rows
from score_history import reconstruct
from session import HERE, read
from systems import VIEWS, actual
from transfer import BLOCKS, probes, resolve

ARCHIVES = {
    "gpt-6.3-astra": HERE / "results",
    **{m: HERE / "replicas" / m for m in ("gpt-6-sol", "gpt-6-luna")},
}
READ_FIELDS = (
    "total",
    "faithful",
    "exact",
    "sensitive",
    "sensitive_exact",
    "label",
    "ordered_ids",
)
COST_FIELDS = (
    "input_tokens",
    "cached_input_tokens",
    "output_tokens",
    "reasoning_output_tokens",
)


def wtl(pairs):
    """Count every question once for each distinct pair of reader sessions."""
    wins = ties = losses = 0
    seen = set()
    for left, right, truth in pairs:
        key = (left["thread"], right["thread"])
        if key in seen:
            continue
        seen.add(key)
        a, b = left["answer"] or {}, right["answer"] or {}
        for q, expected in truth.items():
            x, y = a.get(q) == expected, b.get(q) == expected
            wins += int(x and not y)
            ties += int(x == y)
            losses += int(y and not x)
    return {"packets": len(seen), "wins": wins, "ties": ties, "losses": losses}


def summarize(base):
    controls, history, ownership = [
        base / name for name in ("controls-01", "history-01", "ownership-01")
    ]
    rows = load_rows(history)
    _, _, labels = reconstruct(rows)
    assert labels == read(history / "assignments.json")
    data = read(history / "metrics.json")["scores"]
    direct = read(controls / "metrics.json")["scores"]
    sessions = rows + load_rows(controls) + load_rows(ownership)
    assert len({r["thread"] for r in sessions}) == len(sessions)
    index = {r["id"]: r for r in rows}
    readers = {k: index[v] for k, v in labels.items()}
    baseline = {}
    for name, cell in data["reads"].items():
        if name.split("-")[0] in VIEWS:
            continue
        fixed = [readers[f"{d}-{s}-{name}"] for d, s in BLOCKS]
        baseline[name] = {
            **{k: cell[k] for k in READ_FIELDS},
            "cost": {k: sum(r["usage"].get(k, 0) for r in fixed) for k in COST_FIELDS},
        }
    writers = {}
    for w in VIEWS:
        cells = [data["reads"][w + "-" + v] for v in VIEWS]
        edits = data["maintenance"][w]
        writers[w] = {
            "maintenance": {
                k: edits[k]
                for k in (
                    "changes",
                    "verified",
                    "route_only",
                    "route_repaired",
                    "damaged",
                    "snapshot_exact",
                )
            },
            "mean_count_across_read_views": {
                k: mean(c[k] for c in cells)
                for k in (*READ_FIELDS, "joint", "joint_both_flags")
            },
        }
    truth = {
        f"{d}-{s}": {k: resolve(pair, actual(d, s)) for k, pair in probes(d, s).items()}
        for d, s in BLOCKS
    }
    paired = {}
    for a, b in (("G", "E"), ("E", "T")):
        paired[a + " vs " + b] = {
            name: wtl(
                (readers[f"{block}-{w}-{a}"], readers[f"{block}-{w}-{b}"], answers)
                for block, answers in truth.items()
                for w in writers_in_group
            )
            for name, writers_in_group in (
                ("gold", ["gold"]),
                ("maintained_distinct", VIEWS),
                *((f"from_{w}", [w]) for w in VIEWS),
            )
        }
    return {
        "sessions": len(sessions),
        "logical_reads": len(labels),
        "distinct_reads": len(set(labels.values())),
        "controls": {
            "policy": direct["policy"]["answers"],
            "swap": direct["policy"]["counterfactual"],
            "paths": direct["paths"]["answers"],
            "bridge": direct["bridge"]["correct"],
        },
        "by_writer": writers,
        "fixed": baseline,
        "reader_wtl": paired,
        "ownership": read(ownership / "metrics.json")["scores"],
    }


if __name__ == "__main__":
    print(json.dumps({m: summarize(path) for m, path in ARCHIVES.items()}, indent=2))
