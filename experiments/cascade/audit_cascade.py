"""Rebuild every release and replay the exact sequence of sealed handoffs."""

import argparse
import json
import re
import shutil
from collections import Counter
from pathlib import Path

import placebo
import run_cascade as lab
import score_chain as scoring
from network import HERE, io, runner

RESULTS = HERE / "results"
MARKER = re.compile(r"\[(R\d+)\].*?Saved choice = (UNKNOWN|[ABCD])\.")
FILESET = ("protocol.json", "history.json", "complete.json", "sessions.jsonl")


def unambiguous(text, prefix):
    """Diagnostic only. Never passed into agent workspaces or published answers."""
    out = {}
    for i in range(1, 7):
        key = f"{prefix}{i}"
        matches = re.findall(rf'"{key}"\s*:\s*"([ABCD])(?:\|[^"]*)?"', text)
        if len(matches) == 1 and len(re.findall(rf'"{key}"\s*:', text)) == 1:
            out[key] = matches[0]
    return out


def inspect_job(path, job, row):
    import access

    name = job["id"]
    folder = path / name
    assert io.read(folder / "sealed.json") == row
    assert (folder / "prompt.txt").read_bytes() == job["prompt"].encode()
    assert {**runner.extract(folder, job), "seconds": row["seconds"]} == row
    events = [json.loads(s) for s in (folder / "events.jsonl").read_text().splitlines()]
    assert (
        events[0]["type"] == "thread.started" and events[-1]["type"] == "turn.completed"
    )
    assert sum(e["type"] == "turn.started" for e in events) == 1
    hits = set()
    unknown = set()
    notes = set()
    graph = set()
    edge = False
    for event in events:
        if event["type"] == "error":
            assert event["message"].startswith("Reconnecting"), name
        if event["type"].startswith("item."):
            assert event["item"]["type"] in (
                "command_execution",
                "agent_message",
                "reasoning",
            )
        if (
            event["type"] != "item.completed"
            or event["item"]["type"] != "command_execution"
        ):
            continue
        text = event["item"]["aggregated_output"]
        cmd = event["item"]["command"]
        edge |= bool(re.search(r"\bN\d+ (?:uses |[-]uses-> )N\d+\b", text))
        for match in MARKER.finditer(text):
            k, v = match.groups()
            hits.add(k)
            if v == "UNKNOWN":
                unknown.add(k)
            if "tkll " in cmd:
                graph.add(k)
            if "handoff.md" in cmd:
                notes.add(k)
    # The earlier tool auditor uses C to denote permission to call tkll.
    label = name[:-1] + (
        "C" if ".tekelili/graph.json" in job["extra"] else "D" if job["extra"] else "A"
    )
    result = access.classify(dict(job, id=label), dict(row, id=label), events)
    result.update(
        {
            "id": name,
            "arm": name[-1],
            "material": bool(hits),
            "seen_ids": sorted(hits),
            "unknown_ids": sorted(unknown),
            "notes_command_hits": sorted(notes),
            "graph_command_hits": sorted(graph),
            "returned_edge": edge,
        }
    )
    del result["anchor_ids"]
    if row["answer"] is None:
        messages = [
            e["item"]["text"]
            for e in events
            if e["type"] == "item.completed" and e["item"]["type"] == "agent_message"
        ]
        result["letters"] = unambiguous(
            messages[-1] if messages else "",
            "Q" if result["phase"] in ("read", "before", "export") else "R",
        )
    assert not hits or job["extra"]
    return result


def read_sessions(path):
    rows = [json.loads(s) for s in (path / "sessions.jsonl").read_text().splitlines()]
    assert len({r["thread"] for r in rows}) == len(rows) == len({r["id"] for r in rows})
    assert io.read(path / "complete.json") == {
        "n": len(rows),
        "digest": io.digest(rows),
    }
    return {r["id"]: r for r in rows}


def audit(path, model, ps, raw):
    cfg = io.read(path / "protocol.json")
    assert all(cfg[k] == v for k, v in lab.design(ps, model).items())
    sessions = read_sessions(path)
    history = []
    trace = {} if raw else io.read(path / "retrieval.json")
    seen = set()
    for s in lab.streams(ps):
        job = next(s)
        while True:
            key = job["id"]
            assert key not in seen
            seen.add(key)
            row = sessions[key]
            assert runner.fingerprint(job).items() <= row.items()
            if raw:
                trace[key] = inspect_job(path, job, row)
            r = trace[key]
            assert len(row["calls"]) == r["shell"]
            assert r["chars"] == sum(x["chars"] for x in row["calls"])
            assert key == r["id"]
            try:
                job = s.send(row["answer"])
            except StopIteration as e:
                history.extend(e.value)
                break
    assert set(sessions) == seen == trace.keys()
    history.sort(key=lab.sortkey)
    assert history == io.read(path / "history.json")
    return sessions, trace, history


def activity(rows, trace):
    groups = {}
    for label, s in trace.items():
        _case, _, phase, arm = label.split("-")
        count = groups.setdefault(phase + "-" + arm, Counter())
        row = rows[label]
        count["sessions"] += 1
        for k in (
            "source",
            "diff",
            "material",
            "returned_edge",
            "shell",
            "failed",
            "chars",
            "over_budget",
        ):
            count[k] += int(s[k])
        count["tkll"] += int(any(s["tkll"].values()))
        count["md_named"] += int(s["handoff_attempt"])
        count["all_six"] += int(len(s["seen_ids"]) == 6)
        count["non_object"] += int(row["answer"] is None)
        count["reconnects"] += row["reconnects"]
        count["seconds_x100"] += round(row["seconds"] * 100)
        count.update(row["usage"])
    overall = Counter()
    for c in groups.values():
        overall.update(c)
    return {
        "overall": dict(overall),
        "groups": {k: dict(c) for k, c in groups.items()},
        "flags": {k: v["flags"] for k, v in trace.items() if v["flags"]},
        "non_object": [k for k, r in rows.items() if r["answer"] is None],
    }


def package(target, cfg, rows, trace, history, archive):
    items = scoring.items(cfg, history)
    out = {
        "retrieval.json": trace,
        "items.json": items,
        "activity.json": activity(rows, trace),
        "metrics.json": scoring.score(items),
    }
    for name, value in out.items():
        if archive:
            runner.freeze(target / name, value)
        assert io.read(target / name) == value, name
    return out["activity.json"]["overall"]


def verify(folder=RESULTS, archive=False):
    if not __debug__:
        raise RuntimeError("Assertions must be enabled")
    ps = lab.projects()
    visited = set()
    core = {}
    for model in lab.MODELS:
        dst = folder / model
        src = lab.LAB / model if archive else dst
        rows, trace, history = audit(src, model, ps, archive)
        cfg = io.read(src / "protocol.json")
        if archive:
            dst.mkdir(exist_ok=True, parents=True)
            for file in FILESET:
                if not (dst / file).exists():
                    shutil.copyfile(src / file, dst / file)
                assert (dst / file).read_bytes() == (src / file).read_bytes()
        for r in rows.values():
            assert r["thread"] not in visited
            visited.add(r["thread"])
            if r["id"].split("-")[0].endswith("1") and "-write-" in r["id"]:
                pair = (r["workspace"], r["input"])
                assert core.setdefault(r["id"], pair) == pair
        output = package(dst, cfg, rows, trace, history, archive)
        print(
            model,
            output["sessions"],
            "sessions,",
            output["non_object"],
            "non-objects,",
            output["shell"],
            "shell",
            flush=True,
        )
    assert len(core) == 63
    for name, obj in [
        ("detection.json", scoring.detector(cfg)),
        ("placebo.json", placebo.summarize(cfg)),
    ]:
        if archive:
            runner.freeze(folder / name, obj)
        assert io.read(folder / name) == obj
    print(
        "Reconstructed", len(visited), "independent sessions across 126 trajectories."
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--archive", action="store_true")
    parser.add_argument("--results-dir", type=Path, default=RESULTS)
    args = parser.parse_args()
    verify(args.results_dir, args.archive)
