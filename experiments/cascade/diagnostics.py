"""Post-hoc descriptive checks on the sealed trajectories. No agent calls."""

import argparse
from collections import Counter
from pathlib import Path

from audit_cascade import RESULTS, io, read_sessions
from course import ARMS
from run_cascade import MODELS


def report(path):
    cfg = io.read(path / "protocol.json")
    data = io.read(path / "items.json")
    history = io.read(path / "history.json")
    trace = io.read(path / "retrieval.json")
    sessions = read_sessions(path)
    stages = {(h["case"], h["step"], h["arm"], h["rep"]): h for h in history}
    mistakes = {a: Counter() for a in "LGP"}
    revisions = {a: Counter() for a in "LGP"}
    alerts = {
        a: {
            k: Counter()
            for k in [
                "direct_change",
                "indirect_change",
                "direct_stable",
                "indirect_stable",
                "unflagged_stable",
            ]
        }
        for a in ARMS
    }
    common = Counter()
    follow = Counter()
    events = []
    actions = Counter()
    for key, t in trace.items():
        if t["arm"] in "CLG" and t["phase"] != "export":
            actions["available"] += 1
            actions["attempted"] += int(any(t["tkll"].values()))
            if t["arm"] == "C":
                actions["graph_only"] += 1
                actions["returned"] += int(t["material"])
        if t["phase"] == "fix":
            r = sessions[key]["answer"] or {}
            name, rep, _, arm = key.split("-")
            original = stages[name[:-1], int(name[-1]), arm, int(rep)]
            extras = {
                k for k in r if k in original["draft"] and k not in original["rejected"]
            }
            actions["ignored_keys"] += len(extras)
            actions["fix_extra"] += int(bool(extras))
    for r in data:
        name, t, a, n, k = (r[i] for i in ["case", "step", "arm", "rep", "id"])
        v = cfg["cases"][name]["versions"][t]
        h = stages[name, t, a, n]
        if r["changed"]:
            group = "direct_change" if r["depth"] == 0 else "indirect_change"
        elif r["depth"] == 0:
            group = "direct_stable"
        elif r["depth"]:
            group = "indirect_stable"
        else:
            group = "unflagged_stable"
        cell = alerts[a][group]
        cell["n"] += 1
        for metric in ("writer", "saved", "trigger", "old_value"):
            cell[metric] += int(bool(r[metric]))
        if r["trigger"]:
            src = h["draft"][k]["choice"]
            dst = h["revised"][k]["choice"]
            if r["saved"]:
                kind = "fixed"
            elif dst == "UNKNOWN":
                kind = "no_answer"
            elif dst == v["answers"][k]:
                kind = "no_reference"
            elif src == dst:
                kind = "same_wrong"
            else:
                kind = "different_wrong"
            errors = mistakes[a]
            errors[kind] += 1
            if not r["unknown"] and not r["writer"]:
                revisions[a][kind] += 1
            if a == "G":
                common[f"fix{int(r['saved'])}_blind{int(r['blind'])}"] += 1
                if r["saved"]:
                    on = {}
                    for phase in ("read", "before"):
                        on[phase] = k in trace[f"{name}{t}-{n}-{phase}-G"]["seen_ids"]
                    events.append(
                        {
                            "case": name,
                            "step": t,
                            "rep": n,
                            "id": k,
                            "changed": r["changed"],
                            "before": r["before"],
                            "after": r["reader"],
                            "returned": on,
                        }
                    )
        if a == "G" and t > 1:
            previous = stages[name, t - 1, a, n]
            if (
                k in previous["rejected"]
                and previous["saved"][k]["choice"] != "UNKNOWN"
            ):
                status = "changed" if r["changed"] else "stable"
                follow[status + "_n"] += 1
                follow[status + "_writer"] += int(r["writer"])
                follow[status + "_saved"] += int(r["saved"])
    same = Counter()
    for h in history:
        if h["arm"] != "G":
            continue
        l = stages[h["case"], h["step"], "L", h["rep"]]
        for label in [
            "equal" if h["prior"] == l["prior"] else "different",
            "first" if h["step"] == 1 else "subsequent",
        ]:
            v = cfg["cases"][h["case"]]["versions"]
            same[label + "_handoffs"] += 1
            for k, gold in v[h["step"]]["answers"].items():
                if gold == v[h["step"] - 1]["answers"][k]:
                    continue
                same[label + "_changes"] += 1
                for x in (h, l):
                    same[label + "_draft_" + x["arm"]] += int(
                        x["draft"][k]["choice"] == gold
                    )
                    same[label + "_saved_" + x["arm"]] += int(
                        x["saved"][k]["choice"] == gold
                    )
    return {
        "repair_all": mistakes,
        "repair_initial_wrong": revisions,
        "blind_intersection": common,
        "alerts": alerts,
        "actions": actions,
        "G_repaired": events,
        "next_update": follow,
        "G_L_inputs": same,
    }


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results-dir", type=Path, default=RESULTS)
    p.add_argument("--save", action="store_true")
    args = p.parse_args()
    for model in MODELS:
        base = args.results_dir / model
        value = report(base)
        dest = base / "diagnostics.json"
        if args.save and not dest.exists():
            io.save(dest, value)
        assert io.read(dest) == value
        print(model, value["actions"], value["next_update"])
