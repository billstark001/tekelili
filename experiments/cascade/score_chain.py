"""Per-item accounting on frozen real-world trajectories. No model calls."""

from collections import Counter
from itertools import product

from course import ARMS, CHECKED, REPS
from network import walk

POLICIES = (
    "fixed",
    "file",
    "direct",
    "depth1",
    "depth2",
    "depth3",
    "all",
    "reachable_file",
)
CASES = ("pe", "md", "ts")


def alarms(protocol):
    rows = []
    for name in CASES:
        case = protocol["cases"][name]
        for n, r in enumerate(protocol["detector"][name], 1):
            a, b = case["versions"][n - 1 : n + 1]
            for k, impact in r["impacts"].items():
                changed = a["answers"][k] != b["answers"][k]
                assert changed == (a["reader"][k] != b["reader"][k])
                d = impact["depth"]
                rows.append(
                    {
                        "case": name,
                        "step": n,
                        "id": k,
                        "change": changed,
                        "depth": d,
                        "fixed": impact["fixed_miss"],
                        "file": impact["file"],
                        "reachable_file": impact["downstream_file"],
                        "direct": d == 0,
                        "all": d is not None,
                        **{f"depth{i}": d is not None and d <= i for i in [1, 2, 3]},
                    }
                )
    return rows


def counts(rows):
    n = sum(r["change"] for r in rows)
    table = {}
    for policy in POLICIES:
        hit = sum(r["change"] and r[policy] for r in rows)
        fp = sum(not r["change"] and r[policy] for r in rows)
        table[policy] = {"tp": hit, "fp": fp, "fn": n - hit, "tn": len(rows) - n - fp}
    return table


def detector(protocol):
    rows = alarms(protocol)
    return {
        "total": counts(rows),
        "by_repo": {
            name: counts([r for r in rows if r["case"] == name]) for name in CASES
        },
        "omit_md": counts([r for r in rows if r["case"] != "md"]),
        "depth": {
            str(i): {
                "changed": sum(r["depth"] == i and r["change"] for r in rows),
                "stable": sum(r["depth"] == i and not r["change"] for r in rows),
            }
            for i in [0, 1, 2, 3, 4, None]
        },
        "rows": rows,
    }


def aligned(ver, k, item):
    """Only a geometric overlap proxy. Neither the test nor a semantic entailment."""
    if not item or not item["ref"]:
        return False
    f, a, b = item["ref"]
    for key in walk(ver["entry"][k], ver["edges"]):
        path, start, end = ver["nodes"][key]["ref"]
        if path == f and start <= b and end >= a:
            return True
    return False


def items(protocol, history):
    diff = {(r["case"], r["step"], r["id"]): r for r in alarms(protocol)}
    rows = []
    for h in history:
        case = h["case"]
        rep, step, arm = h["rep"], h["step"], h["arm"]
        versions = protocol["cases"][case]["versions"]
        ver = versions[step]
        prev = versions[step - 1]
        final = step == len(versions) - 1
        for k, gold in ver["answers"].items():
            key = diff[case, step, k]
            last = (h["prior"] or {}).get(k)
            draft = h["draft"][k]
            revised = h["revised"][k]
            stored = (h["saved"] or {}).get(k)
            other = (h["review"] or {}).get(k)
            test = ver["reader"][k]
            changed = key["change"]
            rejected = k in h["rejected"]
            checked = arm in CHECKED
            writer = draft["choice"] == gold
            known = stored is not None and stored["choice"] != "UNKNOWN"
            reader = h["read"].get(k) == test if "read" in h else None
            ok = stored["choice"] == gold if stored is not None else None
            if checked:
                assert not known or ok
                assert rejected or stored == draft
            if not rejected:
                assert revised == draft
            rows.append(
                {
                    "case": case,
                    "arm": arm,
                    "step": step,
                    "rep": rep,
                    "id": k,
                    "final": final,
                    "changed": changed,
                    "depth": key["depth"],
                    "prior_correct": last["choice"] == prev["answers"][k]
                    if last
                    else None,
                    "prior_unknown": last["choice"] == "UNKNOWN" if last else None,
                    "writer": writer,
                    "unknown": draft["choice"] == "UNKNOWN",
                    "citation": bool(draft["ref"]),
                    "overlap": writer and aligned(ver, k, draft),
                    "old_value": changed and draft["choice"] == prev["answers"][k],
                    "checked": checked,
                    "pass": not rejected,
                    "trigger": checked and rejected,
                    "revised": revised["choice"] == gold,
                    "saved": ok,
                    "wrong_saved": known and not ok,
                    "unresolved": stored is not None and not known,
                    "saved_overlap": bool(ok and aligned(ver, k, stored)),
                    "blind": (other["choice"] == gold and bool(other["ref"]))
                    if other
                    else None,
                    "reader": reader,
                    "joint": bool(ok and reader)
                    if stored and reader is not None
                    else None,
                    "before": h["before"].get(k) == test if "before" in h else None,
                    "export": h["export"].get(k) == test if "export" in h else None,
                }
            )
    assert len(rows) == len(diff) * len(REPS) * len(ARMS)
    keys = {(r["arm"], r["case"], r["step"], r["rep"], r["id"]) for r in rows}
    assert len(keys) == len(rows)
    return rows


def arm_counts(rows):
    out = {}
    for arm in ARMS:
        subset = [r for r in rows if r["arm"] == arm]
        changed = [r for r in subset if r["changed"]]
        hidden = [r for r in changed if r["depth"] and r["depth"] > 0]
        end = [r for r in subset if r["final"]]
        latest = [r for r in end if r["changed"]]
        stable_prior = [r for r in subset if r["prior_correct"] and not r["changed"]]
        observed = [
            r
            for r in subset
            if r["step"] > 1 and r["prior_correct"] is False and not r["changed"]
        ]
        first = [r for r in changed if r["step"] == 1]
        cold = [
            r
            for r in subset
            if r["step"] > 1
            and not r["changed"]
            and r["prior_unknown"] is False
            and not r["prior_correct"]
        ]

        def add(group, keys):
            return {
                "n": len(group),
                **{k: sum(r[k] for r in group if r[k] is not None) for k in keys},
            }

        transfer = (
            ["reader"]
            + ([] if arm == "A" else ["joint"])
            + (["export"] if arm == "C" else [])
        )
        base = ["writer", "pass", "old_value", "overlap", "unknown", "citation"]
        store = (
            []
            if arm == "A"
            else ["saved", "wrong_saved", "unresolved", "saved_overlap"]
        )
        out[arm] = {
            "all": add(subset, base + store),
            "changed": add(changed, base + store),
            "indirect": add(hidden, base + store),
            "first_change": add(first, base + store),
            "later_change": add([r for r in changed if r["step"] > 1], base + store),
            "stable_with_correct_prior": add(stable_prior, base + store),
            "stable_with_bad_or_missing_prior": add(observed, base + store),
            "stable_with_wrong_prior": add(cold, base + store),
            "final": add(end, base + store + transfer),
            "last_change": add(latest, base + store + transfer),
        }
    return out


def pair(subset, left, right):
    delta = Counter()
    for r in subset:
        number = int(r[left]) - int(r[right])
        delta[r["case"], r["rep"]] += number

    def split(key, names):
        return {
            str(k): sum(int(r[left]) - int(r[right]) for r in subset if r[key] == k)
            for k in names
        }

    return {
        "n": len(subset),
        "left": sum(r[left] for r in subset),
        "right": sum(r[right] for r in subset),
        "by_repo": split("case", CASES),
        "by_rep": split("rep", REPS),
        "cells": [
            sum(v > 0 for v in delta.values()),
            sum(v == 0 for v in delta.values()),
            sum(v < 0 for v in delta.values()),
        ],
    }


def contrasts(rows):
    report = {}
    for name in ["G-L", "G-P", "G-C", "G-D", "G-B", "G-A", "P-D", "C-D", "C-B", "C-A"]:
        a, b = name.split("-")

        def index(arm):
            return {
                (r["case"], r["step"], r["rep"], r["id"]): r
                for r in rows
                if r["arm"] == arm
            }

        x, y = index(a), index(b)
        assert x.keys() == y.keys()
        output = {}
        for metric, condition in product(
            ["writer", "saved", "reader", "joint"], ["all", "changed"]
        ):
            if b == "A" and metric in ("saved", "joint"):
                continue
            tests = [
                {**r, "x": r[metric], "y": y[k][metric]}
                for k, r in x.items()
                if (condition == "all" or r["changed"])
                and (metric not in ("reader", "joint") or r["final"])
            ]
            output[condition + "_" + metric] = pair(tests, "x", "y")
        report[name] = output
    report["C-export"] = pair(
        [r for r in rows if r["final"] and r["arm"] == "C"], "reader", "export"
    )
    return report


def repairs(rows):
    out = {}
    for arm in CHECKED:
        failed = [r for r in rows if r["arm"] == arm and r["trigger"]]

        def tally(group, arm=arm):
            return {
                "n": len(group),
                "correct": sum(r["revised"] for r in group),
                "saved": sum(r["saved"] for r in group),
                "overlap": sum(r["saved_overlap"] for r in group),
                "blind": sum(bool(r["blind"]) for r in group) if arm == "G" else None,
            }

        out[arm] = {
            "episodes": len({(r["case"], r["rep"], r["step"]) for r in failed}),
            "all": tally(failed),
            "by_repo": {k: tally([r for r in failed if r["case"] == k]) for k in CASES},
            "by_rep": {
                str(k): tally([r for r in failed if r["rep"] == k]) for k in REPS
            },
            "changed": tally([r for r in failed if r["changed"]]),
            "wrong": tally([r for r in failed if not r["writer"] and not r["unknown"]]),
            "missing": tally([r for r in failed if r["unknown"]]),
            "reference_only": tally([r for r in failed if r["writer"]]),
        }
    g = [r for r in rows if r["arm"] == "G"]
    paired = [r for r in g if r["before"] is not None]
    repaired = [r for r in paired if r["trigger"] and r["saved"]]
    out["G_readers"] = {
        "episodes": len(paired) // 6,
        "all": pair(paired, "reader", "before"),
        "directly_repaired": pair(repaired, "reader", "before"),
        "changed_and_repaired": pair(
            [r for r in repaired if r["changed"]], "reader", "before"
        ),
        "not_modified": pair(
            [r for r in paired if not (r["trigger"] and r["saved"])], "reader", "before"
        ),
        "blind_control": pair([r for r in g if r["trigger"]], "saved", "blind"),
        "blind_lost_passes": sum(r["pass"] and r["blind"] is False for r in g),
    }
    return out


def score(rows):
    return {
        "arms": arm_counts(rows),
        "repair": repairs(rows),
        "pairs": contrasts(rows),
        "by_repo": {k: arm_counts([r for r in rows if r["case"] == k]) for k in CASES},
        "by_rep": {
            str(k): arm_counts([r for r in rows if r["rep"] == k]) for k in REPS
        },
    }
