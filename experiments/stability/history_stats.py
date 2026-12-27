"""Frozen descriptive estimands for the complete history panel.

Stored counts each memo once. Joint counts correctly stored AND correctly read
memo-reader pairs, always pooling E and G equally. T, if present, is a writer
and appears as a reader in the cross table and perfect-snapshot controls only.
Wrong inheritance is conditional on a wrong stored memo. Keep 0/0 explicit.
"""

from itertools import product

REPS = (1, 2, 3)
HISTORIES = (1, 3, 5)
LAST = {"0": (0,), "1-2": (1, 2), "3-4": (3, 4), "5": (5,)}


def _validate(records, controls):
    writers = {r["writer"] for r in records}
    if writers not in (set("EG"), set("TEG")):
        raise ValueError("Expected E/G or T/E/G writers")
    memos = {(c["rep"], c["memo"]) for c in controls}
    if (
        len(controls) != len(memos)
        or len(memos) != 32 * len(REPS)
        or any(sum(rep == i for rep, _ in memos) != 32 for i in REPS)
    ):
        raise ValueError("Expected 32 distinct control memos in each repeat")
    for r in [*records, *controls]:
        reads = r["reads"]
        if set(reads) != writers or any(
            type(read.get(key)) is not bool
            for read in reads.values()
            for key in ("correct", "faithful")
        ):
            raise ValueError("Missing reader or invalid reader flags")
    pending = set(product(memos, HISTORIES, writers))
    last = {}
    for r in records:
        memo = (r["rep"], r["memo"])
        key = (memo, r["history"], r["writer"])
        if key not in pending:
            raise ValueError(f"Unexpected or duplicate history record {key}")
        pending.remove(key)
        if r["last"] not in range(6) or last.setdefault(memo, r["last"]) != r["last"]:
            raise ValueError(f"Inconsistent last change for {memo}")
        if type(r["stored"]) is not bool:
            raise ValueError(f"Invalid storage flag for {key}")
        for event, total in (("fixed", "updates"), ("damaged", "unaffected")):
            if not (
                type(r[event]) is type(r[total]) is int and 0 <= r[event] <= r[total]
            ):
                raise ValueError(f"Invalid {event} count for {key}")
    if pending:
        raise ValueError(f"Missing {len(pending)} history records")
    return sorted(writers)


def _count(hits, n):
    return {"hits": hits, "n": n}


def _reading(rows, readers):
    pairs = [(r["stored"], r["reads"][v]) for r in rows for v in readers]
    wrong = [read for stored, read in pairs if not stored]
    return {
        "joint": _count(sum(ok and read["correct"] for ok, read in pairs), len(pairs)),
        "correct": _count(sum(read["correct"] for _, read in pairs), len(pairs)),
        "faithful": _count(sum(read["faithful"] for _, read in pairs), len(pairs)),
        "wrong_inherited": _count(sum(read["faithful"] for read in wrong), len(wrong)),
    }


def _writer(rows):
    def total(key):
        return sum(row[key] for row in rows)

    return {
        "stored": _count(total("stored"), len(rows)),
        "fixed": _count(total("fixed"), total("updates")),
        "damaged": _count(total("damaged"), total("unaffected")),
        **_reading(rows, "EG"),
    }


def score(records, controls):
    """Fail on incomplete panels. Deltas in percentage points favor G when positive."""
    views = _validate(records, controls)
    groups = {w: [r for r in records if r["writer"] == w] for w in views}

    def summary(**filters):
        def include(row):
            return all(row[key] in values for key, values in filters.items())

        writers = {
            w: _writer([r for r in rows if include(r)]) for w, rows in groups.items()
        }
        delta = {}
        for metric in ("stored", "joint"):
            e, g = writers["E"][metric], writers["G"][metric]
            delta[metric] = (
                round(100 * (g["hits"] - e["hits"]) / e["n"], 3) if e["n"] else None
            )
        return {"writers": writers, "delta_pp": delta}

    return {
        "overall": summary(),
        "by_history": {str(h): summary(history=(h,)) for h in HISTORIES},
        "by_rep": {str(i): summary(rep=(i,)) for i in REPS},
        "by_cell": {
            f"h{h}-r{i}": summary(history=(h,), rep=(i,))
            for h, i in product(HISTORIES, REPS)
        },
        "leave_one_rep_out": {str(i): summary(rep=set(REPS) - {i}) for i in REPS},
        "by_last": {label: summary(last=versions) for label, versions in LAST.items()},
        "cross": {
            w: {v: _reading(rows, (v,)) for v in views} for w, rows in groups.items()
        },
        "controls": {
            v: _count(sum(c["reads"][v]["correct"] for c in controls), len(controls))
            for v in views
        },
    }
