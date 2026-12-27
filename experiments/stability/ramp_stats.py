"""Descriptive paired scores for the E/G reading panel. Positive favors G."""


def _hits(gold, answer):
    if not isinstance(answer, dict):
        return set()
    return {
        q
        for q, expected in gold.items()
        if isinstance(answer.get(q), str) and answer[q] == expected
    }


def _summary(rows):
    n, e, g, both = (sum(r[k] for r in rows) for k in ("n", "E", "G", "both"))
    neither = n - e - g + both
    return {
        "n": n,
        "E": e,
        "G": g,
        "both": both,
        "neither": neither,
        "delta_pp": round(100 * (g - e) / n, 3) if n else None,
        "questions": {"improved": g - both, "tied": both + neither, "worse": e - both},
        "packets": {
            "improved": sum(r["G"] > r["E"] for r in rows),
            "tied": sum(r["G"] == r["E"] for r in rows),
            "worse": sum(r["G"] < r["E"] for r in rows),
        },
    }


def score(cases, answers):
    """Count missing or malformed responses as misses. Omit whole repeats in turn."""
    by_case = {}
    modes = {}
    for case in cases:
        cid, gold = case["id"], case["gold"]
        if cid in by_case:
            raise ValueError(f"Duplicate case ID {cid}")
        e, g = (_hits(gold, answers.get(f"{cid}-{view}")) for view in "EG")
        by_case[cid] = {
            "condition": f"d{case['depth']}-n{case['noise']}",
            "depth": case["depth"],
            "noise": case["noise"],
            "rep": case["rep"],
            "n": len(gold),
            "E": len(e),
            "G": len(g),
            "both": len(e & g),
        }
        if "modes" in case:
            for mode in sorted(set(case["modes"].values())):
                keys = {q for q in gold if case["modes"][q] == mode}
                modes.setdefault(mode, []).append(
                    {
                        "n": len(keys),
                        "E": len(e & keys),
                        "G": len(g & keys),
                        "both": len(e & g & keys),
                    }
                )
    rows = list(by_case.values())

    def group(field, omit=False):
        return {
            str(value): _summary([r for r in rows if (r[field] == value) != omit])
            for value in sorted({r[field] for r in rows})
        }

    return {
        "overall": _summary(rows),
        "by_condition": group("condition"),
        "by_depth": group("depth"),
        "by_noise": group("noise"),
        "by_rep": group("rep"),
        "by_mode": {mode: _summary(items) for mode, items in modes.items()},
        "leave_one_rep_out": group("rep", omit=True),
        "by_case": by_case,
    }
