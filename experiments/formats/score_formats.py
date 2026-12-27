"""Offline paired outcomes for code, notes, graph, and both graph exports."""

WRITERS = "ABCDX"
READERS = "ABCDXF"
# C, D and X readers get the same saved facts. F gets D's independent edits.
SAVED_BY = {"B": "B", "C": "C", "D": "C", "X": "C", "F": "D"}
PAIRS = ("C-D", "C-B", "C-A", "C-X", "X-D", "B-A", "D-B", "D-A", "X-A")


def winner(distances, left, right):
    """Distance zero is unreachable. Ties, including two zeros, go left."""
    a, b = distances[left], distances[right]
    return right if b and (not a or b < a) else left


def _count(flags):
    return {"hits": sum(flags), "n": len(flags)}


def _split(key, flags, changed):
    return {
        key: _count(flags),
        "changed": _count(
            [hit for hit, flip in zip(flags, changed, strict=True) if flip]
        ),
        "unchanged": _count(
            [hit for hit, flip in zip(flags, changed, strict=True) if not flip]
        ),
    }


def _answer(answers, job):
    value = answers[job]
    return value if isinstance(value, dict) else {}


def _distances(data, labels):
    if data.keys() != labels or any(type(d) is not int or d < 0 for d in data.values()):
        raise ValueError("Expected one non-negative integer per output")


def _case(case, answers, states):
    name, before, after = case["id"], case["before"], case["after"]
    tickets = case["tickets"]
    queries = case["queries"]
    if not after or len(queries) != 8:
        raise ValueError(f"Invalid case {name}")
    _distances(before, after.keys())
    _distances(after, after.keys())
    saved = {arm: states[f"{name}-w-{arm}"] for arm in "BCDX"}
    for snapshot in saved.values():
        _distances(snapshot, after.keys())

    writer, reader = {}, {}
    changed = [before[k] != after[k] for k in after]
    for arm in WRITERS:
        reply = _answer(answers, f"{name}-w-{arm}")
        hits = [type(reply.get(k)) is int and reply[k] == after[k] for k in after]
        writer[arm] = _split("all", hits, changed)

    old = [winner(before, *pair) for pair in queries]
    gold = [winner(after, *pair) for pair in queries]
    flips = [a != b for a, b in zip(old, gold, strict=True)]
    for arm in READERS:
        reply = _answer(answers, f"{name}-r-{arm}")
        rows = list(enumerate(queries))
        picks = [reply.get(f"q{i + 1}") for i, _ in rows]
        refs = [reply.get(f"p{i + 1}") for i, _ in rows]
        hits = [picks[i] == gold[i] for i, _ in rows]
        cell = reader[arm] = _split("winner", hits, flips)
        cell["faithful_old"] = _count([picks[i] == old[i] for i, _ in rows])
        cell["old_on_change"] = _count(
            [picks[i] == old[i] for i, _ in rows if flips[i]]
        )
        if arm == "A":
            cell["unknown"] = _count([ref == "UNKNOWN" for ref in refs])
            continue
        entries = saved[SAVED_BY[arm]]
        implied = [winner(entries, *pair) for pair in queries]
        both = [all(entries[k] == after[k] for k in pair) for pair in queries]
        cell["winner_ticket"] = _count(
            [hits[i] and refs[i] == tickets[gold[i]] for i, _ in rows]
        )
        cell["both_stored"] = _count(both)
        cell["both_stored_joint"] = _count([both[i] and hits[i] for i, _ in rows])
        cell["faithful_saved"] = _count([picks[i] == implied[i] for i, _ in rows])
        cell["wrong_saved_inherited"] = _count(
            [picks[i] == implied[i] for i, _ in rows if implied[i] != gold[i]]
        )
    return {"writer": writer, "reader": reader}


def _summary(rows):
    result = {"paired": {}}
    for stage, primary in (("writer", "all"), ("reader", "winner")):
        totals = result[stage] = {}
        for arm, metrics in rows[0][stage].items():
            totals[arm] = {
                metric: {
                    key: sum(row[stage][arm][metric][key] for row in rows)
                    for key in ("hits", "n")
                }
                for metric in metrics
            }
        paired = result["paired"][stage] = {}
        pairs = PAIRS if stage == "writer" else (*PAIRS, "D-F", "C-F")
        for tag in pairs:
            left, right = tag.split("-")
            differences = [
                row[stage][left][primary]["hits"] - row[stage][right][primary]["hits"]
                for row in rows
            ]
            paired[tag] = {
                "wins": sum(d > 0 for d in differences),
                "ties": differences.count(0),
                "losses": sum(d < 0 for d in differences),
                "delta_pp": round(
                    100 * sum(differences) / totals[left][primary]["n"], 3
                ),
            }
    return result


def score(cases, answers, states):
    """Count exact fields. A missing session fails the audit. None is a scored miss.

    Each pair compares the left arm with the right arm. Wins are counted by
    case and the percentage-point difference is weighted by individual fields.
    """
    rows = {c["id"]: _case(c, answers, states) for c in cases}
    if not rows or len(rows) != len(cases):
        raise ValueError("Empty or duplicated cases")

    def group(key):
        return {
            str(value): _summary([rows[c["id"]] for c in cases if c[key] == value])
            for value in sorted({c[key] for c in cases})
        }

    return {
        "overall": _summary(list(rows.values())),
        "by_service": group("service"),
        "by_rep": group("rep"),
        "by_case": {cid: _summary([row]) for cid, row in rows.items()},
    }
