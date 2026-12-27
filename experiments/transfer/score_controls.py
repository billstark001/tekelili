"""Score the 18 sealed control sessions. Each question requires one exact string."""

from collections import Counter

import controls
import session

VIEWS = ("text", "graph")
STATES = {
    (True, True): "both",
    (True, False): "text_only",
    (False, True): "graph_only",
    (False, False): "neither",
}
PATH_FIELDS = {
    "q1": "live_after",
    "q2": "lost_live",
    "q3": "replay_after",
    "q4": "minimum_four_hops",
}


def paired(pairs):
    counts = Counter(STATES[pair] for pair in pairs)
    return {
        "n": sum(counts.values()),
        "text": counts["both"] + counts["text_only"],
        "graph": counts["both"] + counts["graph_only"],
        **{state: counts[state] for state in STATES.values()},
    }


def pair_summary(checks):
    by_case = {name: paired(data.values()) for name, data in checks.items()}
    return {
        "answers": paired(pair for data in checks.values() for pair in data.values()),
        "tasks": paired(
            (s["text"] == s["n"], s["graph"] == s["n"]) for s in by_case.values()
        ),
        "cases": by_case,
        "errors": {
            name: {key: STATES[pair] for key, pair in data.items() if not all(pair)}
            for name, data in checks.items()
            if not all(all(pair) for pair in data.values())
        },
    }


def both_in_swap(checks, gold):
    # Count a question for a view only if both pre- and post-swap answers are correct.
    groups = {"changed": [], "stable": []}
    names = list(checks)
    for first, second in zip(names[::2], names[1::2], strict=True):
        assert gold[first].keys() == gold[second].keys()
        for key, expected in gold[first].items():
            kind = "stable" if gold[second][key] == expected else "changed"
            before, after = checks[first][key], checks[second][key]
            groups[kind].append((before[0] and after[0], before[1] and after[1]))
    return {kind: paired(pairs) for kind, pairs in groups.items()}


def bridge_summary(checks, gold, answers):
    versions = {}
    for name, data in checks.items():
        submitted = answers[name + "-text"]
        versions[name] = {
            "correct": sum(data.values()),
            "n": len(data),
            "answered_yes": sum(submitted.get(k) == "YES" for k in data),
            "gold_yes": sum(gold[name][k] == "YES" for k in data),
            "missed": [k for k, ok in data.items() if not ok],
        }
    return {
        "correct": sum(d["correct"] for d in versions.values()),
        "n": sum(d["n"] for d in versions.values()),
        "versions": versions,
    }


def score(rows):
    cases = controls.inventory()
    session.verify_rows(controls.plan(cases), rows)
    gold = {case["id"]: case["gold"] for case in cases}
    answers = {
        r["id"]: r["answer"] if isinstance(r.get("answer"), dict) else {} for r in rows
    }

    def matches(name, view, key):
        value = answers[name + "-" + view].get(key)
        return isinstance(value, str) and value == gold[name][key]

    def checks(prefix):
        return {
            n: {k: tuple(matches(n, v, k) for v in VIEWS) for k in queries}
            for n, queries in gold.items()
            if n.startswith(prefix)
        }

    rules, paths = checks("p"), checks("h")
    bridge = {
        n: {k: matches(n, "text", k) for k in queries}
        for n, queries in gold.items()
        if n.startswith("b")
    }
    return {
        "policy": {**pair_summary(rules), "counterfactual": both_in_swap(rules, gold)},
        "paths": {
            **pair_summary(paths),
            "questions": {
                label: paired(data[k] for data in paths.values())
                for k, label in PATH_FIELDS.items()
            },
        },
        "bridge": bridge_summary(bridge, gold, answers),
    }
