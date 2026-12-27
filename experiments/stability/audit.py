"""Recreate every prompt, replay recorded edits and verify the complete archive offline."""

import argparse
import shutil
from collections import Counter
from pathlib import Path

import check_raw
import diagnostics
import history
import history_stats
import ramp
import ramp_stats
import reading
import study
from study import session

RESULTS = study.HERE / "results"


def inspect(path, model, panel, raw=False, details=False):
    config = session.read(path / "protocol.json")
    assert config["model"] == model and config["panel"] == panel
    assert config["concurrency"] == study.LIMIT[model]
    assert config["seed"] == study.SEED and config["effort"] == session.EFFORT
    assert config["time_limit"] == session.TIMEOUT
    files = ["study.py", "../transfer/session.py"] + (
        ["reading.py", "ramp.py", "ramp_stats.py"]
        if panel == "reading"
        else ["history.py", "releases.py", "history_stats.py"]
    )
    assert config["code"] == {
        f: session.digest((study.HERE / f).read_text()) for f in files
    }
    rows = study.load_rows(path)
    replies = {row["id"]: row["answer"] for row in rows}
    assert len(replies) == len(rows)
    assert all(r["messages"] == 1 and not r["tools"] for r in rows)
    jobs = []
    waves = []

    def wave(label, items):
        waves.append(label + ".json")
        assert session.read(path / waves[-1]) == study.assignment(label, items)
        if panel == "history":
            task = "reader" if label == "read" else "writer"
            assert {study.measure(j["prompt"]) for j in items} == {
                config["design"]["token_counts"][task]
            }
        jobs.extend(items)
        return {j["id"]: replies[j["id"]] for j in items}

    if panel == "reading":
        cases = ramp.cases()
        assert config["design"] == reading.design(cases)
        wave("direct", reading.plan(cases))
        scores = ramp_stats.score(cases, replies)
        scores["exploratory"] = diagnostics.roots(cases, replies)
    else:
        assert config["design"] == history.design(model)
        replay = history.histories(model, wave)
        if raw:
            assert replay == session.read(path / "snapshots.json")
        records, controls = history.observations(replay, replies)
        scores = history_stats.score(records, controls)
        if details:
            print(model, diagnostics.paired_readers(records, controls))
        scores["exploratory"] = diagnostics.history_slices(records, replay, replies)
        scores["snapshots_digest"] = session.digest(replay)
        scores["reader_assignment"] = replay["readers"]
    session.verify_rows(jobs, rows)
    if raw:
        check_raw.verify(path, jobs, rows)
    usage = Counter()
    for row in rows:
        usage.update(row["usage"])
    scores["run"] = {
        "sessions": len(rows),
        "non_object": sum(r["answer"] is None for r in rows),
        "reader_sessions": sum(r["id"].startswith("read-") for r in rows),
        "usage": dict(usage),
    }
    return scores, rows, waves


def audit(archive=False, full=False, results=RESULTS, details=False):
    ramp.verify(full=full)
    seen = set()
    shared = {}
    for model in study.MODELS:
        for panel in ("reading", "history"):
            folder = results / model / panel
            if archive:
                source = study.LAB / model / panel
                metrics, rows, waves = inspect(source, model, panel, raw=True)
                folder.mkdir(parents=True, exist_ok=True)
                for f in ("protocol.json", "complete.json", "sessions.jsonl", *waves):
                    if (folder / f).exists():
                        assert (folder / f).read_bytes() == (source / f).read_bytes()
                    else:
                        shutil.copyfile(source / f, folder / f)
                study.freeze(folder / "metrics.json", metrics)
            metrics, rows, _ = inspect(folder, model, panel, details=details)
            assert metrics == session.read(folder / "metrics.json")
            threads = {row["thread"] for row in rows}
            assert len(threads) == len(rows) and not seen.intersection(threads)
            seen.update(threads)
            for row in rows:
                name = row["id"]
                if (
                    panel == "reading"
                    or name.startswith("read-gold-")
                    or (
                        not name.startswith("read-")
                        and int(name[1]) + int(name[-1]) == 6
                    )
                ):
                    assert shared.setdefault(name, row["input"]) == row["input"]
            print(model, panel, metrics["run"])
    print("Verified distinct sessions:", len(seen))


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Use Python with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--archive",
        action="store_true",
        help="validate local traces and export results once",
    )
    parser.add_argument(
        "--tkll",
        action="store_true",
        help="also check the dependency paths in temporary graphs with tkll",
    )
    parser.add_argument(
        "--details",
        action="store_true",
        help="break down shared correct records and gold repeats",
    )
    parser.add_argument(
        "--results-dir", type=Path, default=RESULTS, help="directory to audit or export"
    )
    args = parser.parse_args()
    audit(args.archive, args.tkll, args.results_dir, args.details)
