"""Post-hoc difficulty slices. These do not alter the primary paired scores."""

if __package__:
    from .score_formats import READERS, WRITERS, winner
else:
    from score_formats import READERS, WRITERS, winner

CONTRASTS = ("C-D", "C-X", "X-D", "C-B", "C-A")


def _replies(answers, case_id, stage, arms):
    result = {}
    for arm in arms:
        data = answers[f"{case_id}-{stage}-{arm}"]
        result[arm] = data if isinstance(data, dict) else {}
    return result


def _delay_group(old, new):
    if old == new:
        return "unchanged"
    if not old:
        return "newly_reachable"
    if not new:
        return "newly_unreachable"
    return "changed_positive"


def _contest_group(a, b):
    if not a and not b:
        raise ValueError("At least one candidate must be reachable")
    if not a or not b:
        return "one_reachable"
    return "both_equal" if a == b else "both_unequal"


def _summary(rows, arms):
    return {
        arm: {"hits": sum(row[arm] for row in rows), "n": len(rows)} for arm in arms
    }


def _slices(groups, arms):
    rows = [row for bucket in groups.values() for row in bucket]
    return {
        "all": _summary(rows, arms),
        **{label: _summary(bucket, arms) for label, bucket in groups.items()},
    }


def _omit_service(cells):
    result = {}
    for service in sorted({name for name, _ in cells}):
        kept = [scores for name, scores in cells if name != service]
        n = sum(scores["C"]["n"] for scores in kept)
        hits = {arm: sum(scores[arm]["hits"] for scores in kept) for arm in READERS}
        result[service] = {
            "cases": len(kept),
            "n": n,
            "hits": hits,
            "delta_pp": {
                tag: round(100 * (hits[tag[0]] - hits[tag[2]]) / n, 3) if n else None
                for tag in CONTRASTS
            },
        }
    return result


def breakdown(cases, answers):
    """Use exact submitted delays, and score priority independently of tickets.

    The reachability baseline knows which outputs invalidate but never compares
    two positive delays. Drop all migrations of each service as one block.
    """
    delays = {
        "newly_reachable": [],
        "newly_unreachable": [],
        "changed_positive": [],
        "unchanged": [],
    }
    contests = {"one_reachable": [], "both_equal": [], "both_unequal": []}
    cells = []
    seen = set()
    for case in cases:
        name = case["id"]
        if name in seen:
            raise ValueError(f"Duplicate case {name}")
        seen.add(name)
        before, after = case["before"], case["after"]
        edits = _replies(answers, name, "w", WRITERS)
        picks = _replies(answers, name, "r", READERS)
        for key, gold in after.items():
            delays[_delay_group(before[key], gold)].append(
                {
                    arm: type(reply.get(key)) is int and reply[key] == gold
                    for arm, reply in edits.items()
                }
            )
        rows = []
        for i, (left, right) in enumerate(case["queries"], 1):
            label = _contest_group(after[left], after[right])
            expected = winner(after, left, right)
            predicted = left if after[left] else right
            row = {arm: reply.get(f"q{i}") == expected for arm, reply in picks.items()}
            row["reachable_left"] = predicted == expected
            contests[label].append(row)
            rows.append(row)
        cells.append((case["service"], _summary(rows, READERS)))
    return {
        "writer": _slices(delays, WRITERS),
        "reader": _slices(contests, [*READERS, "reachable_left"]),
        "leave_one_service_out": _omit_service(cells),
    }
