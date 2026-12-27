"""Exploratory breakdowns. Never used to select cases or alter the frozen scores."""

import re
from collections import Counter

import releases


def roots(cases, answers):
    out = {}
    for view in "EG":
        counts = Counter()
        for c in cases:
            gold = c["gold"]
            nodes = set(re.findall(r"\bN\d{3}\b", c[view]))
            assert len(set(gold.values())) == 4
            fields = answers[f"{c['id']}-{view}"] or {}
            for q, expected in gold.items():
                answer = fields.get(q)
                if answer == expected:
                    result = "right_feed"
                elif answer in gold.values():
                    result = "other_feed"
                elif isinstance(answer, str) and answer in nodes:
                    result = "non_feed_node"
                else:
                    result = "missing_or_unknown"
                counts[result] += 1
        out[view] = dict(counts)
    return out


def history_slices(records, replay, answers):
    views = sorted({r["writer"] for r in records})

    def summary(rows):
        n = len(rows)
        joint = sum(
            r["stored"] and r["reads"][v]["correct"] for r in rows for v in "EG"
        )
        return {
            "stored": sum(r["stored"] for r in rows),
            "n": n,
            "joint": joint,
            "reader_pairs": 2 * n,
        }

    result = {}
    for h in releases.HISTORIES:
        result[str(h)] = {}
        for v in views:
            subset = [r for r in records if (r["writer"], r["history"]) == (v, h)]
            groups = {
                "last_release": [r for r in subset if r["last"] == 5],
                "earlier_only": [
                    r for r in subset if r["updates"] > 0 and r["last"] < 5
                ],
                "touched": [r for r in subset if r["updates"] > 0],
                "never_touched": [r for r in subset if not r["updates"]],
            }
            assert len(groups["last_release"]) == 24
            assert len(groups["touched"]) == 3 * {1: 8, 3: 20, 5: 28}[h]
            assert len(groups["touched"]) + len(groups["never_touched"]) == 96
            result[str(h)][v] = {key: summary(rows) for key, rows in groups.items()}
    edit_stats = {}
    for v in views:
        counts = Counter()
        for name, chain in replay["chains"].items():
            if chain["writer"] != v:
                continue
            f = releases.fixture(chain["rep"])
            for i, edits in enumerate(chain["edits"]):
                version = i + 6 - chain["history"]
                reply = answers[f"{name}-v{version}"] or {}
                changed = {
                    m
                    for m, k in f["truth"][version].items()
                    if k != f["truth"][version - 1][m]
                }
                counts["sessions"] += 1
                counts["empty_valid_edits"] += int(not edits)
                counts["ignored_fields"] += len(reply) - len(edits)
                counts["edits_on_unchanged"] += len(edits.keys() - changed)
                counts["affected_omitted"] += len(changed - edits.keys())
                counts["affected_wrong"] += sum(
                    edits[m] != f["truth"][version][m] for m in changed & edits.keys()
                )
                counts["perfect_patches"] += int(
                    changed == edits.keys()
                    and all(f["truth"][version][m] == k for m, k in edits.items())
                )
        edit_stats[v] = dict(counts)
    return {"slices": result, "editing": edit_stats}


def paired_readers(records, controls):
    """Separate both-writers-correct cases from cases favoring one writer."""
    pairs = {}
    for r in records:
        if r["writer"] in "EG":
            key = (r["rep"], r["history"], r["memo"])
            pairs.setdefault(key, {})[r["writer"]] = r
    assert len(pairs) == 288
    counts = {}
    for pair in pairs.values():
        label = "".join(v for v in "EG" if pair[v]["stored"]) or "neither"
        bucket = counts.setdefault(label, {"memos": 0, "joint_E": 0, "joint_G": 0})
        bucket["memos"] += 1
        for v, record in pair.items():
            if record["stored"]:
                bucket["joint_" + v] += sum(
                    record["reads"][reader]["correct"] for reader in "EG"
                )
    gold = {
        str(rep): {
            v: sum(row["reads"][v]["correct"] for row in controls if row["rep"] == rep)
            for v in sorted(controls[0]["reads"])
        }
        for rep in releases.REPS
    }
    return {"stored_by": counts, "gold_by_repeat": gold}
