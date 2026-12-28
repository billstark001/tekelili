"""Regenerate and score the optional searchable-view follow-up independently."""

import argparse
import json
from pathlib import Path

import analysis_field as analysis
import audit_field as audit
import run_field as runner
import search_view as experiment
from run_field import io, w


def check(folder, projects, parent, raw):
    jobs, mapping, protocol = experiment.plan(projects, parent)
    assert io.read(folder / "protocol.json") == protocol
    assert io.read(folder / "mapping.json") == mapping
    audit.add_wave(folder, "search", jobs, raw)
    rows = audit.read_sessions(folder)
    assert len(rows) == 24
    trace = {} if raw else io.read(folder / "retrieval.json")
    known = {
        row["thread"]
        for model in runner.LIMITS
        for d in (parent.parent / model, parent.parent / model / "matched")
        for row in audit.read_sessions(d)
    }
    assert len(known) == 272
    for j, r in zip(jobs, rows, strict=True):
        assert runner.fingerprint(j).items() <= r.items()
        name = r["id"]
        assert r["thread"] not in known
        known.add(r["thread"])
        if raw:
            trace[name] = audit.verify_trace(folder, j, r)
        assert len(r["calls"]) == trace[name]["shell"]
        assert sum(c["chars"] for c in r["calls"]) == trace[name]["chars"]
    assert len(trace) == len(rows)
    return rows, trace, mapping


def measure(projects, parent, rows, trace, mapping):
    main = audit.read_sessions(parent) + audit.read_sessions(parent / "matched")
    answers = {r["id"]: r["answer"] for r in main}
    alias = io.read(parent / "reader_mapping.json") | io.read(
        parent / "matched/mapping.json"
    )
    answers.update({k: answers[v] for k, v in alias.items()})
    assert all(alias[k] == v for k, v in mapping.items())
    answers.update({r["id"]: r["answer"] for r in rows})
    answers.update({k: answers[v] for k, v in mapping.items()})
    original = io.read(parent / "items.json")
    current = [r for r in analysis.records(projects, answers) if r["arm"] in "CVU"]
    assert len(current) == 216
    comparisons = {}
    for tag in ("V-U", "V-C", "U-C"):
        left, right = tag.split("-")
        comparisons[tag] = analysis.contrast(analysis.paired(current, left, right))
    combined = current + [
        dict(r, arm=r["arm"] + "0") for r in original if r["arm"] in "CVU"
    ]
    for a in "CVU":
        pairs = analysis.paired(combined, a, a + "0")
        assert all(
            l["stored"] == r["stored"] and l["writer"] == r["writer"] for l, r in pairs
        )
        comparisons[a + "-original"] = analysis.contrast(pairs)
    activity = {}
    for a in "CVU":
        group = [v for k, v in trace.items() if k.endswith("-" + a)]
        activity[a] = {
            "sessions": len(group),
            "any_tkll": sum(any(v["tkll"].values()) for v in group),
            "handoff_attempt": sum(v["handoff_attempt"] for v in group),
            "material": sum(v["material"] for v in group),
            "shell": sum(v["shell"] for v in group),
            "over_budget": sum(v["over_budget"] for v in group),
            "failures": sum(v["failed"] for v in group),
            "all_material": sum(len(v["seen_ids"]) == 8 for v in group),
        }
    gate = analysis.paired(current, "V", "U")
    blocked = [(v, u) for v, u in gate if u["kept"] and not v["kept"]]

    def visible(r):
        key = f"{r['case']}-{r['rep']}-read-{r['arm']}"
        return r["id"] in trace[mapping[key]]["seen_ids"]

    return {
        "items.json": current,
        "metrics.json": {
            "activity": activity,
            "contrasts": comparisons,
            "gate": analysis.removals(gate),
            "visible_blocked": {
                arm: sum(visible(pair[i]) for pair in blocked)
                for i, arm in enumerate("VU")
            },
            "flags": {k: v["flags"] for k, v in trace.items() if v["flags"]},
            "non_object": [r["id"] for r in rows if r["answer"] is None],
            "reconnects": sum(r["reconnects"] for r in rows),
        },
    }


def verify(root, archive):
    if not __debug__:
        raise RuntimeError("Assertions required")
    projects = [w.build(m) for m in w.MODULES]
    base = root / experiment.MODEL
    output = base / "searchable"
    if archive:
        folder = experiment.FOLDER
        rows, trace, mapping = check(folder, projects, base, True)
        output.mkdir(exist_ok=True)
        for rel in (
            "protocol.json",
            "mapping.json",
            "search.json",
            "complete.json",
            "sessions.jsonl",
        ):
            dest = output / rel
            if not dest.exists():
                with dest.open("xb") as f:
                    f.write((folder / rel).read_bytes())
            assert dest.read_bytes() == (folder / rel).read_bytes()
        runner.freeze(output / "retrieval.json", trace)
        for k, v in measure(projects, base, rows, trace, mapping).items():
            runner.freeze(output / k, v)
    rows, trace, mapping = check(output, projects, base, False)
    summary = measure(projects, base, rows, trace, mapping)
    for k, v in summary.items():
        assert io.read(output / k) == v
    result = summary["metrics.json"]
    print("Verified", len(rows), "additional unique sessions")
    print(json.dumps(result["activity"]))
    for name, data in result["contrasts"].items():
        print(name, data["all"], data["changed"])
    print("Blocked", result["gate"]["blocked_wrong"]["all"], result["visible_blocked"])
    print("Review", result["flags"], result["non_object"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true")
    parser.add_argument("--results-dir", type=Path, default=audit.RESULTS)
    args = parser.parse_args()
    verify(args.results_dir, args.archive)
