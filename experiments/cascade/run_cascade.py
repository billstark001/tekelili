"""Freeze and execute independent multi-version Git trajectories."""

import argparse
import random
import subprocess
import time
from collections import deque
from concurrent.futures import FIRST_COMPLETED, ThreadPoolExecutor, wait
from itertools import product

import course as c
import md_chain
import pe_chain
import ts_chain
from network import HERE, Project, io, runner

LAB = HERE.parents[1] / "target/cascade-lab"
MODULES = [pe_chain, md_chain, ts_chain]
MODELS = {"gpt-6-sol": 6, "gpt-6-luna": 6}
CODE = [
    "network.py",
    "course.py",
    "run_cascade.py",
    "pe_chain.py",
    "md_chain.py",
    "ts_chain.py",
    "../field/run_field.py",
    "../field/fieldwork.py",
    "../field/memory.py",
    "../transfer/session.py",
    "../controlled/fixtures.py",
]


def projects():
    return [Project(m.fixture()) for m in MODULES]


def design(ps, model):
    return {
        "model": model,
        "parallel": MODELS[model],
        "effort": "medium",
        "timeout": runner.TIMEOUT,
        "seed": c.SEED,
        "arms": c.ARMS,
        "replicates": c.REPS,
        "files": {f: runner.sha((HERE / f).read_bytes()) for f in CODE},
        "cases": {p.name: p.case for p in ps},
        "detector": {p.name: [g.report for g in p.graphs[:-1]] for p in ps},
        "cli": subprocess.check_output(["codex", "--version"], text=True).strip(),
        "tkll": subprocess.check_output(["tkll", "--version"], text=True).strip(),
        "sampling": "Real first-parent source upgrades. Fixed inputs over time and different questions for final readers. Fresh isolated read-only agents choose their own retrieval. Repeat with three matched question permutations. Only initial records receive the old truth. Prior published state feeds the next handoff.",
        "controls": "A source and diff. B topic Markdown. C dependency graph. D full graph export. L, G graph with synced Markdown and automatic validation and one correction. L entry-only alert, G propagated alert. P same as G, export only. Final C also read as identical-content export. Focus G-L, G-P and C-D. Sol primary and Luna secondary, report separately.",
        "detection": "Use only prior graph. Primary changed span means not exactly found in the current file. Compare native fixed coordinates, file edits, entry change, 1-hop and transitive alerts on every version transition. Report hits, misses, false alarms and distances by project. Traces are curated, not automatically inferred.",
        "verification": "Check draft choice by executable writer behavior plus a nonempty current file location at most 5 lines. Failed L/G/P items alone are returned for one model correction with failure cause but no correct option. Unresolved items become UNKNOWN. Never use reader probes for feedback. G adds a separate second opinion without check results on drafts with at least one failure. It is never published.",
        "scores": "Change accuracy before validation, correct retained coverage and incorrect retention across versions, including unchanged regressions. Conditional repair outcomes on rejected items. Fresh reader accuracy after the last release and joint retention. On successful G revisions pair readers with gate-only (before) vs repaired (read) for every such step. No pretense of independent trials across the same versions. Malformed objects scored missing and only fixed via the planned correction mechanism.",
    }


def streams(ps):
    tasks = list(product(ps, c.REPS, c.ARMS))
    random.Random(c.SEED).shuffle(tasks)
    return [c.course(*args) for args in tasks]


def execute(path, model, job):
    folder = path / job["id"]
    if not (folder / "sealed.json").exists():
        if folder.exists():
            raise RuntimeError(f"Inspect interrupted session {folder}")
        runner.run_one(path, job, model)
    row = io.read(folder / "sealed.json")
    assert runner.fingerprint(job).items() <= row.items()
    return row


def main(model):
    if not __debug__:
        raise RuntimeError("Assertions required")
    path = LAB / model
    path.mkdir(exist_ok=True, parents=True)
    assert not (path / "complete.json").exists()
    ps = projects()
    cfg = design(ps, model)
    if (path / "protocol.json").exists():
        actual = io.read(path / "protocol.json")
        assert all(actual[k] == v for k, v in cfg.items())
    else:
        io.save(
            path / "protocol.json",
            {
                **cfg,
                "revision": subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=HERE, text=True
                ).strip(),
                "started": time.strftime("%FT%TZ", time.gmtime()),
            },
        )
    pending = deque((s, next(s)) for s in streams(ps))
    print(model, len(pending), "trajectories", flush=True)
    sessions = []
    history = []
    busy = {}
    with ThreadPoolExecutor(max_workers=MODELS[model]) as pool:
        while pending or busy:
            while pending and len(busy) < MODELS[model]:
                stream, job = pending.popleft()
                busy[pool.submit(execute, path, model, job)] = stream
            for done in wait(busy, return_when=FIRST_COMPLETED)[0]:
                row = done.result()
                stream = busy.pop(done)
                sessions.append(row)
                try:
                    nextjob = stream.send(row["answer"])
                except StopIteration as e:
                    history.extend(e.value)
                else:
                    pending.append((stream, nextjob))
    assert len({r["id"] for r in sessions}) == len(sessions)
    assert len(history) == sum(len(p.versions) - 1 for p in ps) * len(c.ARMS) * len(
        c.REPS
    )
    runner.freeze(path / "history.json", sorted(history, key=sortkey))
    io.finish(path, sorted(sessions, key=lambda r: r["id"]))
    print("Completed", model, len(sessions), flush=True)


def sortkey(r):
    return (r["case"], r["rep"], r["step"], r["arm"])


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=list(MODELS))
    main(parser.parse_args().model)
