"""Audit archived CLI answers, regenerate real sources and replay the frozen handoff."""

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import access
import analysis_field
import export_control
import run_field as runner
from run_field import io, w

RESULTS = w.HERE / "results"


def read_sessions(path):
    rows = [
        json.loads(line) for line in (path / "sessions.jsonl").read_text().splitlines()
    ]
    assert io.read(path / "complete.json") == {
        "n": len(rows),
        "digest": io.digest(rows),
    }
    return rows


def relax(text, phase):
    """Post-hoc format sensitivity. Extract only unique, unambiguous field literals."""
    prefix = "R" if phase == "write" else "Q"
    result = {}
    for i in range(1, 9):
        name = prefix + str(i)
        matches = re.findall(rf'"{name}"\s*:\s*"(YES|NO)(?:\|[^"]*)?"', text)
        if len(matches) == 1:
            result[name] = matches[0]
    return result


def verify_trace(folder, job, r):
    path = folder / r["id"]
    assert (path / "prompt.txt").read_bytes() == job["prompt"].encode()
    assert io.read(path / "sealed.json") == r
    assert {**runner.extract(path, job), "seconds": r["seconds"]} == r
    events = [
        json.loads(line) for line in (path / "events.jsonl").read_text().splitlines()
    ]
    assert (
        events[0]["type"] == "thread.started" and events[-1]["type"] == "turn.completed"
    )
    assert sum(e["type"] == "turn.started" for e in events) == 1
    for e in events:
        if e["type"] == "error":
            assert e["message"].startswith("Reconnecting..."), r["id"]
        if e["type"].startswith("item."):
            assert e["item"]["type"] in (
                "command_execution",
                "agent_message",
                "reasoning",
            ), r["id"]
    action = access.classify(job, r, events)
    if r["answer"] is None:
        messages = [
            e["item"]["text"]
            for e in events
            if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
        ]
        action["relaxed"] = relax(messages[-1] if messages else "", action["phase"])
    return action


def add_wave(folder, phase, jobs, raw):
    plan = runner.order(jobs, phase)
    assert io.read(folder / f"{phase}.json") == [runner.fingerprint(j) for j in plan]
    return jobs


def inspect(folder, model, projects, raw):
    cfg = io.read(folder / "protocol.json")
    assert all(cfg[k] == v for k, v in runner.design(model, projects).items())
    first = add_wave(folder, "writers", w.jobs(projects), raw)
    allrows = read_sessions(folder)
    authors = allrows[: len(first)]
    for j, r in zip(first, authors, strict=True):
        assert runner.fingerprint(j).items() <= r.items()
    writers = {r["id"]: r["answer"] for r in authors}
    second, aliases = runner.readers(projects, writers)
    assert aliases == io.read(folder / "reader_mapping.json")
    add_wave(folder, "readers", second, raw)
    other = folder / "matched"
    assert io.read(other / "protocol.json") == export_control.protocol(
        model, projects, authors
    )
    third, bridge = export_control.projects_plan(projects, writers)
    assert bridge == io.read(other / "mapping.json")
    add_wave(other, "exports", third, raw)
    allrows += read_sessions(other)
    trace = {}
    if not raw:
        trace = io.read(folder / "retrieval.json")
    for j, r in zip(first + second + third, allrows, strict=True):
        assert runner.fingerprint(j).items() <= r.items()
        name = r["id"]
        if raw:
            trace[name] = verify_trace(other if name.endswith("-X") else folder, j, r)
        assert trace[name]["shell"] == len(r["calls"])
        assert trace[name]["chars"] == sum(c["chars"] for c in r["calls"])
    assert len({r["thread"] for r in allrows}) == len(trace) == len(allrows)
    return allrows, trace, aliases | bridge


def observations(projects, rows, trace, mapping):
    answers = {r["id"]: r["answer"] for r in rows}
    answers.update({k: answers[v] for k, v in mapping.items()})
    scores = analysis_field.scores(projects, answers, mapping)
    records = list(analysis_field.records(projects, answers))
    assert len(records) == 648
    flags = {name: r["flags"] for name, r in trace.items() if r["flags"]}
    usage = Counter()
    for r in rows:
        usage.update(r["usage"])
    details = {
        "invalidation": analysis_field.invalidation(projects),
        "sessions": len(rows),
        "usage": dict(usage),
        "tool_flags": flags,
        "non_object": [r["id"] for r in rows if r["answer"] is None],
        "reconnects": sum(r["reconnects"] for r in rows),
        "shared": {k: v for k, v in mapping.items() if k != v},
        "retrieval": {},
    }
    for phase, arms in (("write", w.WRITE), ("read", w.READ + "X")):
        for arm in arms:
            subset = [
                s for s in trace.values() if s["phase"] == phase and s["arm"] == arm
            ]
            details["retrieval"][f"{phase}-{arm}"] = {
                "n": len(subset),
                **{
                    field: sum(s[field] for s in subset)
                    for field in (
                        "shell",
                        "chars",
                        "over_budget",
                        "failed",
                        "source",
                        "diff",
                        "material",
                    )
                },
                **{
                    kind: sum(bool(s["tkll"][kind]) for s in subset)
                    for kind in ("find", "show", "expand", "status")
                },
                "any_tkll": sum(any(s["tkll"].values()) for s in subset),
                "zero_shell": sum(s["shell"] == 0 for s in subset),
            }
    return {"metrics.json": scores, "activity.json": details, "items.json": records}


def save_archive(src, out, rows, trace):
    out.mkdir(exist_ok=True, parents=True)
    for rel in (
        "protocol.json",
        "complete.json",
        "writers.json",
        "readers.json",
        "reader_mapping.json",
        "matched/protocol.json",
        "matched/complete.json",
        "matched/exports.json",
        "matched/mapping.json",
        "sessions.jsonl",
        "matched/sessions.jsonl",
    ):
        dest = out / rel
        dest.parent.mkdir(exist_ok=True)
        if dest.exists():
            assert dest.read_bytes() == (src / rel).read_bytes()
        else:
            with dest.open("xb") as stream:
                stream.write((src / rel).read_bytes())
    runner.freeze(out / "retrieval.json", trace)


def verify(out, archive=False):
    if not __debug__:
        raise RuntimeError("Assertions required")
    projects = [w.build(m) for m in w.MODULES]
    seen = set()
    exposures = {}
    for model in runner.LIMITS:
        target = out / model
        if archive:
            src = runner.LAB / model
            rows, trace, mapping = inspect(src, model, projects, True)
            save_archive(src, target, rows, trace)
            for name, obj in observations(projects, rows, trace, mapping).items():
                runner.freeze(target / name, obj)
        rows, trace, mapping = inspect(target, model, projects, False)
        for r in rows:
            assert r["thread"] not in seen
            seen.add(r["thread"])
            if "-write-" in r["id"] or r["id"].endswith("-read-A"):
                pair = r["input"], r["workspace"]
                assert exposures.setdefault(r["id"], pair) == pair
        artifacts = observations(projects, rows, trace, mapping)
        for name, obj in artifacts.items():
            assert obj == io.read(target / name), name
        details = artifacts["activity.json"]
        print(
            model,
            len(rows),
            "sessions,",
            len(details["non_object"]),
            "non-object responses,",
            len(details["tool_flags"]),
            "sessions for command review",
        )
    assert len(exposures) == 72
    print(len(seen), "unique threads verified")


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true")
    parser.add_argument("--results-dir", type=Path, default=RESULTS)
    args = parser.parse_args()
    verify(args.results_dir, args.archive)
