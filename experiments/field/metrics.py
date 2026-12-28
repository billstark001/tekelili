"""Descriptive, per-model comparisons for paired real-repository handoffs."""

from itertools import product

CASES = ("pe", "md", "ts")
REPS = (1, 2, 3)
ARMS = "ABCDIVPU"
ITEMS = tuple(f"R{n}" for n in range(1, 9))
PAIRS = ("I-C", "V-I", "V-C", "V-P", "V-U", "P-D", "C-D", "C-B", "C-A")
CONTRASTS = (
    "writer",
    "reader",
    "changed_writer",
    "changed_reader",
    "joint",
    "changed_joint",
    "supported",
)


def _validate(rows):
    pending = set(product(CASES, REPS, ARMS, ITEMS))
    changes = {}
    shared = {}
    for row in rows:
        case, rep, arm, item = key = tuple(
            row.get(k) for k in ("case", "rep", "arm", "id")
        )
        if type(rep) is not int or key not in pending:
            raise ValueError(f"Unknown or duplicate record {key}")
        pending.remove(key)
        required = ("changed", "writer", "cited", "grounded", "reader")
        if arm != "A":
            required += ("kept", "stored")
        if any(type(row.get(k)) is not bool for k in required):
            raise ValueError(f"Invalid or missing flags {key}")
        if arm == "A" and any(
            row.get(k) is not None and row.get(k) is not False
            for k in ("kept", "stored")
        ):
            raise ValueError(f"Unexpected code-only storage {key}")
        if row["grounded"] and not row["cited"]:
            raise ValueError(f"Grounding without a citation {key}")
        if row.get("stored") and not row.get("kept"):
            raise ValueError(f"Correct retained value without retention {key}")
        if changes.setdefault((case, item), row["changed"]) != row["changed"]:
            raise ValueError(f"Change classification varies across conditions {key}")
        if arm in ("V", "U"):
            writer = (row["writer"], row["cited"], row["grounded"])
            if shared.setdefault((case, rep, item), writer) != writer:
                raise ValueError(f"V/U must share the writer {key}")
    if pending:
        raise ValueError(f"Missing {len(pending)} records")
    for case in CASES:
        if sum(changes[case, item] for item in ITEMS) != 4:
            raise ValueError(f"Expected four changed items in {case}")


def _arm(rows, arm):
    changed = [r for r in rows if r["changed"]]
    stable = [r for r in rows if not r["changed"]]

    def count(*keys, items=rows):
        return {"hits": sum(all(r[k] for k in keys) for r in items), "n": len(items)}

    metrics = {"cited": count("cited"), "supported": count("writer", "grounded")}
    for stage in ("writer", "reader"):
        metrics[stage] = count(stage)
        metrics["changed_" + stage] = count(stage, items=changed)
        metrics["stable_" + stage] = count(stage, items=stable)
    if arm != "A":
        kept = [r for r in rows if r["kept"]]
        metrics.update(
            kept=count("kept"),
            stored=count("stored"),
            wrong_kept={"hits": sum(not r["stored"] for r in kept), "n": len(rows)},
            precision=count("stored", items=kept),
            joint=count("stored", "reader"),
            changed_joint=count("stored", "reader", items=changed),
            supported_joint=count("grounded", "stored", "reader"),
        )
    return metrics


def _summary(rows):
    return {
        "arms": {arm: _arm([r for r in rows if r["arm"] == arm], arm) for arm in ARMS}
    }


def _paired(cells):
    result = {}
    for tag in PAIRS:
        left, right = tag.split("-")
        pair = result[tag] = {}
        for metric in CONTRASTS:
            if metric not in cells[0][right] or metric not in cells[0][left]:
                continue
            differences = [
                cell[left][metric]["hits"] - cell[right][metric]["hits"]
                for cell in cells
            ]
            n = sum(cell[left][metric]["n"] for cell in cells)
            pair[metric] = {
                "wins": sum(d > 0 for d in differences),
                "ties": differences.count(0),
                "losses": sum(d < 0 for d in differences),
                "delta_pp": round(100 * sum(differences) / n, 3),
            }
    return result


def score(records):
    """Use all eligible items except for precision. Count wins by repository × repeat."""
    rows = list(records)
    _validate(rows)
    cells = {
        f"{case}-r{rep}": _summary(
            [r for r in rows if r["case"] == case and r["rep"] == rep]
        )
        for case, rep in product(CASES, REPS)
    }
    overall = _summary(rows)
    overall["paired"] = _paired([cell["arms"] for cell in cells.values()])
    return {
        "overall": overall,
        "by_case": {k: _summary([r for r in rows if r["case"] == k]) for k in CASES},
        "by_rep": {str(k): _summary([r for r in rows if r["rep"] == k]) for k in REPS},
        "by_cell": cells,
        "leave_one_repo_out": {
            k: _summary([r for r in rows if r["case"] != k]) for k in CASES
        },
    }
