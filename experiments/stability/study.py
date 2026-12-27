"""Frozen input waves run in isolated CLI sessions, using the previous study's driver."""

import argparse
import concurrent.futures
import json
import random
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1] / "target/stability-lab"
DRIVER = HERE.parent / "transfer/session.py"
sys.path.append(str(DRIVER.parent))
import session

SOL = "gpt-6-sol"
LUNA = "gpt-6-luna"
MODELS = (SOL, LUNA)
SEED = 972813
LIMIT = {SOL: 4, LUNA: 3}


def measure(prompt):
    return session.measure(prompt)


def start(model, panel, files, design):
    path = LAB / model / panel
    workers = LIMIT[model]
    session.MODEL = model
    protocol = {
        "model": model,
        "panel": panel,
        "design": design,
        "effort": session.EFFORT,
        "time_limit": session.TIMEOUT,
        "concurrency": workers,
        "seed": SEED,
        "revision": subprocess.check_output(
            ["git", "rev-parse", "HEAD"], cwd=HERE, text=True
        ).strip(),
        "cli": subprocess.check_output(["codex", "--version"], text=True).strip(),
        "code": {
            f: session.digest((HERE / f).read_text())
            for f in ("study.py", "../transfer/session.py", *files)
        },
    }
    path.mkdir(exist_ok=True, parents=True)
    spec = path / "protocol.json"
    if spec.is_file():
        old = session.read(spec)
        assert not (path / "complete.json").exists()
        assert all(old[k] == v for k, v in protocol.items() if k != "revision")
    else:
        session.save(
            spec, dict(protocol, started_utc=time.strftime("%FT%TZ", time.gmtime()))
        )
    print(model, panel, "started", flush=True)
    return path


def freeze(file, data):
    if file.exists():
        assert session.read(file) == data
    else:
        session.save(file, data)


def assignment(wave, jobs):
    order = list(jobs)
    random.Random(str(SEED) + wave).shuffle(order)
    return [
        {"id": j["id"], "input": session.digest(session.INSTRUCTION + j["prompt"])}
        for j in order
    ]


def run(path, label, jobs):
    assert len({j["id"] for j in jobs}) == len(jobs)
    plan = assignment(label, jobs)
    freeze(path / (label + ".json"), plan)
    by_name = {j["id"]: j for j in jobs}
    pending = []
    for line in plan:
        name = line["id"]
        if not (path / name / "sealed.json").exists():
            if (path / name).exists():
                raise RuntimeError(f"Inspect unfinished task {name} before resuming")
            pending.append(by_name[name])
    print(label, len(jobs), "tasks", len(pending), "new", flush=True)
    with concurrent.futures.ThreadPoolExecutor(
        max_workers=LIMIT[session.MODEL]
    ) as pool:
        futures = [pool.submit(session.run_one, path, job) for job in pending]
        try:
            for f in concurrent.futures.as_completed(futures):
                f.result()
        except Exception:
            for f in futures:
                f.cancel()
            raise
    rows = [session.read(path / j["id"] / "sealed.json") for j in jobs]
    session.verify_rows(jobs, rows)
    return rows


def finish(path, rows):
    assert len(rows) == len({r["thread"] for r in rows})
    assert len(rows) == len({r["id"] for r in rows})
    session.finish(path, rows)
    print("Complete", path.name, len(rows), flush=True)


def parse_model():
    if not __debug__:
        raise SystemExit("Use Python with assertions enabled")
    parser = argparse.ArgumentParser()
    parser.add_argument("model", choices=MODELS)
    return parser.parse_args().model


def load_rows(folder):
    rows = [
        json.loads(row) for row in (folder / "sessions.jsonl").read_text().splitlines()
    ]
    assert session.read(folder / "complete.json") == {
        "digest": session.digest(rows),
        "n": len(rows),
    }
    return rows
