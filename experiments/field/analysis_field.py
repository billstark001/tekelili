"""Score a frozen publication and the next agent, keeping new probes independent."""

from collections import Counter

import fieldwork as w
import metrics


def support(r, ref, radius=0):
    if not ref:
        return False
    file, start, end = ref
    return any(
        file == path and end + radius >= lo and start - radius <= hi
        for path, lo, hi in r["evidence"]
    )


def records(projects, answers):
    for p in projects:
        c = p.case
        for rep in w.REPS:
            qs = w.order_keys(c, rep)
            for arm in w.READ + "X":
                owner = {"U": "V", "X": "C"}.get(arm, arm)
                author = answers[w.name(p, rep, owner)]
                fresh = answers[w.name(p, rep, arm, True)] or {}
                submitted = w.decode(p, author)
                saved = w.snapshot(p, arm, author)
                for r in c["records"]:
                    key = r["id"]
                    gold = w.verdict(r["after"])
                    item = submitted[key]
                    actual = saved[key]["value"]
                    yield {
                        "case": c["id"],
                        "rep": rep,
                        "arm": arm,
                        "id": key,
                        "changed": r["before"] != r["after"],
                        "writer": item["value"] == gold,
                        "blank": item["value"] == "UNKNOWN",
                        "cited": item["ref"] is not None,
                        "grounded": support(r, item["ref"]),
                        "near": support(r, item["ref"], 3),
                        "kept": arm != "A" and actual != "UNKNOWN",
                        "stored": arm != "A" and actual == gold,
                        "reader": fresh.get(qs[key]) == w.verdict(r["reader_after"]),
                        "invalid": fresh.get(qs[key]) not in ("YES", "NO"),
                    }


def paired(rows, first, second):
    left = {(r["case"], r["rep"], r["id"]): r for r in rows if r["arm"] == first}
    right = {(r["case"], r["rep"], r["id"]): r for r in rows if r["arm"] == second}
    assert left.keys() == right.keys() and len(left) == 72
    return [(row, right[k]) for k, row in left.items()]


def contrast(pairs, metric="reader"):
    def summary(subset):
        d = [int(a[metric]) - int(b[metric]) for a, b in subset]
        return {
            "n": len(d),
            "left": sum(a[metric] for a, b in subset),
            "right": sum(b[metric] for a, b in subset),
            "delta": sum(d),
            "won": d.count(1),
            "lost": d.count(-1),
        }

    return {
        "all": summary(pairs),
        "changed": summary([(l, r) for l, r in pairs if l["changed"]]),
        "stable": summary([(l, r) for l, r in pairs if not l["changed"]]),
        "by_case": {
            case: summary([(l, r) for l, r in pairs if l["case"] == case])
            for case in metrics.CASES
        },
        "by_rep": {
            str(i): summary([(l, r) for l, r in pairs if l["rep"] == i]) for i in w.REPS
        },
    }


def removals(pairs):
    # U retains the original V draft, including errors. All new probes differ
    # from the writer tests. Coverage and losses are reported on ALL records.
    buckets = {
        "blocked_wrong": [],
        "blocked_correct": [],
        "already_unknown": [],
        "kept": [],
    }
    for v, u in pairs:
        assert v["writer"] == u["writer"] and v["cited"] == u["cited"]
        if v["kept"]:
            bucket = "kept"
            assert v["stored"] and u["stored"] and u["cited"]
        elif not u["kept"]:
            bucket = "already_unknown"
        elif u["stored"]:
            bucket = "blocked_correct"
            assert not u["cited"]
        else:
            bucket = "blocked_wrong"
        buckets[bucket].append((v, u))
    return {k: contrast(v) for k, v in buckets.items()}


def collapse(rows, tag, metric):
    """Each underlying assertion casts one vote after summing its three trials."""
    a, b = tag.split("-")
    sums = Counter()
    for l, r in paired(rows, a, b):
        if l["changed"]:
            sums[(l["case"], l["id"])] += int(l[metric]) - int(r[metric])
    assert len(sums) == 12
    return {
        "improved": sum(x > 0 for x in sums.values()),
        "worse": sum(x < 0 for x in sums.values()),
        "tie": sum(x == 0 for x in sums.values()),
    }


def scores(projects, answers, mapping):
    rows = list(records(projects, answers))
    main = metrics.score([r for r in rows if r["arm"] != "X"])
    x = [r for r in rows if r["arm"] == "X"]
    cx = paired(rows, "C", "X")
    assert all(a["stored"] == b["stored"] and a["writer"] == b["writer"] for a, b in cx)
    main["matched_export"] = {
        "C-X": contrast(cx),
        "X-D": contrast(paired(rows, "X", "D")),
        "X-MD-from-graph": {
            "stored": sum(r["stored"] for r in x),
            "joint": sum(r["stored"] and r["reader"] for r in x),
            "changed_joint": sum(
                r["stored"] and r["reader"] and r["changed"] for r in x
            ),
        },
    }
    main["diagnostic"] = {
        "V-U": removals(paired(rows, "V", "U")),
        "shared_readers": {
            a: sum(k != v and k.endswith("-" + a) for k, v in mapping.items())
            for a in "UX"
        },
        "by_arm": {
            a: {
                key: sum(f(r) for r in rows if r["arm"] == a)
                for key, f in {
                    "writer_miss": lambda r: r["blank"],
                    "reader_miss": lambda r: r["invalid"],
                    "supported_margin_3": lambda r: r["writer"] and r["near"],
                    "kept_outside_evidence": lambda r: r["kept"] and not r["grounded"],
                    "unchanged_joint": lambda r: (
                        not r["changed"] and r["stored"] and r["reader"]
                    ),
                }.items()
            }
            for a in w.READ + "X"
        },
        "changed_per_item": {
            tag: {
                metric: collapse(rows, tag, metric) for metric in ["writer", "reader"]
            }
            for tag in (*metrics.PAIRS, "C-X")
        },
    }
    return main


def invalidation(projects):
    result = {}
    for p in projects:
        groups = {"mismatch": [], "file_only": [], "intact": []}
        for r in p.case["records"]:
            s = p.status[r["id"]]
            key = (
                "mismatch"
                if not s["matches"]
                else ("intact" if s["fileMatches"] else "file_only")
            )
            groups[key].append(r)
        result[p.case["id"]] = {
            k: {
                "changed": [r["id"] for r in v if r["before"] != r["after"]],
                "stable": [r["id"] for r in v if r["before"] == r["after"]],
            }
            for k, v in groups.items()
        }
    return result
