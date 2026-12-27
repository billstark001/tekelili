"""Offline replay of the sealed calibration, including the held-out transfer checks."""

import argparse
import json
import random
import shutil
from collections import Counter
from pathlib import Path

import bridge
import controls
import ownership
import paths
import policy
import score_controls
import score_history
import systems
import transfer
from session import (
    EFFORT,
    HERE,
    INSTRUCTION,
    LAB,
    LIMIT,
    MODEL,
    ORDER,
    TIMEOUT,
    digest,
    measure,
    parse,
    read,
    save,
)

NAMES = ("controls-01", "history-01", "ownership-01")


def load_rows(folder):
    rows = [json.loads(s) for s in (folder / "sessions.jsonl").read_text().splitlines()]
    assert read(folder / "complete.json") == {"n": len(rows), "digest": digest(rows)}
    assert len(rows) == len({r["thread"] for r in rows}) == len({r["id"] for r in rows})
    return rows


def protocol(folder, expected_model=MODEL):
    spec = read(folder / "protocol.json")
    assert (
        spec["model"],
        spec["effort"],
        spec["order_seed"],
        spec["max_parallel"],
        spec["timeout"],
    ) == (expected_model, EFFORT, ORDER, LIMIT, TIMEOUT)
    for file, expected in spec["files"].items():
        assert (
            file == Path(file).name and digest((HERE / file).read_text()) == expected
        ), file
    return spec


def verify_packet(folder, job, row, raw=False):
    text = INSTRUCTION + job["prompt"]
    assert row["id"] == job["id"] and row["input"] == digest(text)
    assert not row["tools"] and row["messages"] == 1
    if not raw:
        return
    f = folder / job["id"]
    assert read(f / "sealed.json") == row
    assert (f / "prompt.txt").read_text() == text
    events = [
        json.loads(line) for line in (f / "events.jsonl").read_text().splitlines()
    ]
    assert [e["type"] for e in events].count("turn.completed") == 1
    end = next(e for e in events if e["type"] == "turn.completed")
    assert end["usage"] == row["usage"]
    assert (
        digest(next(e["thread_id"] for e in events if e["type"] == "thread.started"))
        == row["thread"]
    )
    items = [e["item"] for e in events if e["type"] == "item.completed"]
    assert all(item["type"] in {"agent_message", "reasoning"} for item in items)
    messages = [item["text"] for item in items if item["type"] == "agent_message"]
    assert len(messages) == 1 and digest(messages[0]) == row["response"]
    assert parse(messages[0]) == row["answer"]


def packet_order(label, jobs):
    shuffled = list(jobs)
    random.Random(str(ORDER) + label).shuffle(shuffled)
    return [
        {"id": j["id"], "input": digest(INSTRUCTION + j["prompt"])} for j in shuffled
    ]


def lineage(snapshots, full, expected_model=MODEL):
    # The code picks the routing clause by output only in both simulations.
    conflicts = {}
    for tag, snap in snapshots.items():
        d = tag.split("-")[0]
        records = snap["after"]
        book = systems.inventory(d)
        flat = [
            out
            for out in systems.OUTPUTS[d]
            if len({records[k].split("@")[1] for k, (o, _) in book.items() if o == out})
            > 1
        ]
        if full:
            assert ownership.graph_check(d, records) == flat
        if flat:
            conflicts[tag] = flat
    # The fixed R17 defect came from Astra. Other writers may have different errors.
    if expected_model == MODEL:
        assert snapshots["jobs-2-G"]["after"] == ownership.material()["saved"]
    return conflicts


def inspect_run(folder, full=False, raw=False, expected_model=MODEL):
    rows = load_rows(folder)
    spec = protocol(folder, expected_model)
    stage = spec["stage"]
    extra = []
    if stage == "controls":
        for m in (policy, paths, bridge) if full else (policy,):
            m.verify()
        cases = controls.inventory()
        assert digest(cases) == spec["oracle"]
        waves = {"direct": controls.plan(cases)}
        if full:
            for c in cases:
                sizes = {k: measure(c[k]) for k in ("text", "graph") if k in c}
                assert len(set(sizes.values())) == 1
                assert sizes == spec["tokens_o200k_base"][c["id"]]
        stats = score_controls.score(rows)
    elif stage == "transfer":
        systems.verify()
        waves, snapshots, labels = score_history.reconstruct(rows)
        assert labels == read(folder / "assignments.json")
        extra.append("assignments.json")
        for s in (1, 2):
            f = f"snapshots{s}.json"
            assert read(folder / f) == {
                k: v for k, v in snapshots.items() if k.split("-")[1] == str(s)
            }
            extra.append(f)
        for d, s in transfer.BLOCKS:
            transfer.check_probes(d, s)
            spec_block = spec["blocks"][f"{d}-{s}"]
            assert digest(systems.actual(d, s)) == spec_block["gold"]
            assert digest(systems.actual(d, s - 1)) == spec_block["seed"]
            assert digest(transfer.probes(d, s)) == spec_block["probes"]
        if full:
            assert all(spec[k] == v for k, v in transfer.protocol().items())
            for label, jobs in waves.items():
                for j in jobs:
                    d, s = j["id"].removeprefix("read-").split("-")[:2]
                    view = (
                        "write"
                        if label != "read"
                        else (
                            "code"
                            if j["id"] == labels[f"{d}-{s}-source-code"]
                            else "read"
                        )
                    )
                    assert (
                        measure(j["prompt"])
                        == spec["blocks"][f"{d}-{s}"]["tokens"][view]
                    )
        stats = score_history.score(rows)
        stats["routing_conflicts"] = lineage(snapshots, full, expected_model)
    else:
        assert stage == "exploratory" and spec["packets"] == digest(
            ownership.material()
        )
        waves = {"ownership": ownership.plan()}
        if full:
            assert {measure(j["prompt"]) for j in waves["ownership"]} == {
                spec["tokens_o200k_base"]
            }
        stats = ownership.score(rows)
    for label, jobs in waves.items():
        f = label + ".json"
        assert read(folder / f) == packet_order(label, jobs)
        extra.append(f)
    for job, row in zip(
        (j for jobs in waves.values() for j in jobs), rows, strict=True
    ):
        verify_packet(folder, job, row, raw)
    usage = Counter()
    for row in rows:
        usage.update(row["usage"])
    usage.update(
        {
            "sessions": len(rows),
            "parse_failures": sum(r["answer"] is None for r in rows),
        }
    )
    result = {"usage": dict(usage), "scores": stats}
    if (folder / "metrics.json").exists():
        assert read(folder / "metrics.json") == result
    return result, extra


def archive(dest):
    assert not dest.exists()
    material = {}
    for name in NAMES:
        material[name] = inspect_run(LAB / name, True, True)
    for name, (summary, extra) in material.items():
        path = dest / name
        path.mkdir(parents=True, exist_ok=False)
        for f in ["sessions.jsonl", "protocol.json", "complete.json", *extra]:
            shutil.copyfile(LAB / name / f, path / f)
        save(path / "metrics.json", summary)


def main():
    if not __debug__:
        raise SystemExit("Use Python with assertions enabled")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--full",
        action="store_true",
        help="Rebuild TypeScript probes, tkll traversals and token counts.",
    )
    parser.add_argument(
        "--archive",
        type=Path,
        help="Validate original local event streams and export to a new directory.",
    )
    args = parser.parse_args()
    dest = args.archive or HERE / "results"
    if args.archive:
        archive(dest)
    identifiers = []
    for name in NAMES:
        run = dest / name
        result, _ = inspect_run(run, args.full)
        identifiers.extend(r["thread"] for r in load_rows(run))
        print(name, result["usage"])
    assert len(identifiers) == len(set(identifiers))
    print(len(identifiers), "distinct conversations verified")


if __name__ == "__main__":
    main()
