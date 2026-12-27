"""Replay both stages from the archive and, at export, check original CLI events."""

import argparse
import json
import shutil
from collections import Counter
from pathlib import Path

import diagnostic
import paired
from paired import FILES, HERE, materials, scenario, session, study


def trace(folder, job, row):
    """A CLI reconnect may precede output. Validate the one completed answer."""
    folder = folder / job["id"]
    assert row == session.read(folder / "sealed.json")
    assert (folder / "prompt.txt").read_bytes() == (
        session.INSTRUCTION + job["prompt"]
    ).encode()
    events = [
        json.loads(line) for line in (folder / "events.jsonl").read_text().splitlines()
    ]
    assert [e["type"] for e in events[:2]] == ["thread.started", "turn.started"]
    assert session.digest(events[0]["thread_id"]) == row["thread"]
    assert (
        events[-1]["type"] == "turn.completed" and events[-1]["usage"] == row["usage"]
    )
    messages = []
    reconnects = 0
    for e in events[2:-1]:
        if e["type"] == "error":
            assert not messages and e["message"].startswith("Reconnecting..."), folder
            reconnects += 1
            continue
        assert e["type"] in {"item.started", "item.updated", "item.completed"}
        item = e["item"]
        assert item["type"] in {"reasoning", "agent_message"}
        if item["type"] == "agent_message" and e["type"] == "item.completed":
            messages.append(item["text"])
    assert len(messages) == row["messages"] == 1 and row["tools"] == []
    assert session.digest(messages[0]) == row["response"]
    assert session.parse(messages[0]) == row["answer"]
    return reconnects


def usage(rows, manifest, config):
    by_id = {r["id"]: r for r in rows}
    data = []
    for key, target in manifest["reader_mapping"].items():
        data.append((key, by_id[target], manifest["reader_tokens"][key]))
    for key, n in config["design"]["writer_tokens"].items():
        data.append((key, by_id[key], n))
    assert len(data) == 132
    groups = {}
    for label, row, count in data:
        key = label[-3:]
        totals = groups.setdefault(key, Counter())
        totals.update(
            {
                "logical_tasks": 1,
                "task_tokens": count,
                "output_tokens": row["usage"]["output_tokens"],
                "reasoning_tokens": row["usage"].get("reasoning_output_tokens", 0),
                "all_input_tokens": row["usage"]["input_tokens"],
                "shared": int(row["id"] != label),
                "non_object": int(row["answer"] is None),
            }
        )
    assert all(v["logical_tasks"] == 12 for v in groups.values())
    real = Counter()
    for r in rows:
        real.update(r["usage"])
    return {
        "distinct": len(rows),
        "usage": dict(real),
        "logical_by_arm": {k: dict(v) for k, v in groups.items()},
    }


def extras(cases, index, manifest, scores):
    answers = {**index, **{i: index[k] for i, k in manifest["reader_mapping"].items()}}
    report = diagnostic.breakdown(cases, answers)
    stale = Counter()
    zero = {}
    for arm in materials.WRITERS:
        counts = Counter()
        for c in cases:
            a = answers[c["id"] + "-w-" + arm] or {}
            for k, gold in c["after"].items():
                is_zero = type(a.get(k)) is int and a[k] == 0
                counts["actual_zero"] += int(gold == 0)
                counts["answered_zero"] += int(is_zero)
                counts["false_zero"] += int(is_zero and gold != 0)
            stale[arm] += sum(
                type(a.get(k)) is int and a[k] == v != c["after"][k]
                for k, v in c["before"].items()
            )
        zero[arm] = dict(counts)
        assert report["writer"]["all"][arm] == scores["overall"]["writer"][arm]["all"]
    for arm in materials.READERS:
        assert (
            report["reader"]["all"][arm] == scores["overall"]["reader"][arm]["winner"]
        )
    report["old_value_on_change"] = dict(stale)
    report["unreachable"] = zero
    return report


def check(folder, model, cases, first, raw):
    config = session.read(folder / "protocol.json")
    assert config["model"] == model and config["panel"] == "paired"
    assert config["seed"] == study.SEED and config["effort"] == session.EFFORT
    assert (
        config["concurrency"] == study.LIMIT[model]
        and config["time_limit"] == session.TIMEOUT
    )
    assert config["design"] == paired.design(cases, first)
    assert config["code"] == {
        f: session.digest((study.HERE / f).read_text())
        for f in ["study.py", "../transfer/session.py", *FILES]
    }
    rows = study.load_rows(folder)
    assert all(r["messages"] == 1 for r in rows)
    index = {r["id"]: r["answer"] for r in rows}
    jobs = []

    def wave(label, batch):
        assert study.assignment(label, batch) == session.read(
            folder / (label + ".json")
        )
        jobs.extend(batch)
        return {j["id"]: index[j["id"]] for j in batch}

    manifest, scores = paired.replay(cases, first, wave)
    assert manifest == session.read(folder / "manifest.json")
    assert scores == session.read(folder / "metrics.json")
    session.verify_rows(jobs, rows)
    if raw:
        counts = {j["id"]: trace(folder, j, r) for j, r in zip(jobs, rows, strict=True)}
        print(model, "CLI transport reconnects", {k: v for k, v in counts.items() if v})
    return rows, usage(rows, manifest, config), extras(cases, index, manifest, scores)


def verify(out, archive=False):
    if not __debug__:
        raise RuntimeError("Run without -O")
    cases = scenario.cases()
    first = materials.writers(cases)
    threads = set()
    fixed = {}
    for model in study.MODELS:
        folder = out / model
        if archive:
            src = study.LAB / model / "paired"
            rows, report, extra = check(src, model, cases, first, True)
            folder.mkdir(exist_ok=True, parents=True)
            for name in (
                "protocol.json",
                "complete.json",
                "writers.json",
                "readers.json",
                "sessions.jsonl",
                "manifest.json",
                "metrics.json",
            ):
                if not (folder / name).exists():
                    shutil.copyfile(src / name, folder / name)
                else:
                    assert (folder / name).read_bytes() == (src / name).read_bytes()
            study.freeze(folder / "usage.json", report)
            study.freeze(folder / "diagnostics.json", extra)
        rows, report, extra = check(folder, model, cases, first, False)
        assert report == session.read(folder / "usage.json")
        assert extra == session.read(folder / "diagnostics.json")
        for r in rows:
            assert r["thread"] not in threads
            threads.add(r["thread"])
            key = r["id"]
            if "-w-" in key or key.endswith("-r-A"):
                assert fixed.setdefault(key, r["input"]) == r["input"]
        print(model, report["distinct"], "sessions", report["usage"])
    assert len(fixed) == 72
    print(
        len(threads),
        "distinct sessions. Reconstructed all graph/Markdown views and scores.",
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive", action="store_true", help="verify local raw traces and export"
    )
    parser.add_argument("--results-dir", type=Path, default=HERE / "results")
    args = parser.parse_args()
    verify(args.results_dir, args.archive)
