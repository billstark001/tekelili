"""Run independent local, read-only coding agents in isolated copies of immutable code."""

import concurrent.futures
import hashlib
import json
import os
import random
import re
import subprocess
import sys
import tempfile
import time
from pathlib import Path

import fieldwork as w

sys.path.append(str(w.HERE.parent / "transfer"))
import session as io

LAB = w.HERE.parents[1] / "target/field-lab"
LIMITS = {"gpt-6-sol": 6, "gpt-6-luna": 4}
FILES = [
    "run_field.py",
    "fieldwork.py",
    "memory.py",
    "drift.py",
    "pe.py",
    "md.py",
    "ts.py",
    "metrics.py",
    "../transfer/session.py",
    "../controlled/fixtures.py",
]
TIMEOUT = 300


def sha(data):
    return hashlib.sha256(data).hexdigest()


def fingerprint(job):
    files = {k: sha(v) for k, v in (job["src"] | job["extra"]).items()}
    return {
        "id": job["id"],
        "input": io.digest(job["prompt"]),
        "workspace": io.digest(files),
    }


def design(model, projects):
    return {
        "model": model,
        "effort": "medium",
        "workers": LIMITS[model],
        "timeout_s": TIMEOUT,
        "seed": w.SEED,
        "code": {f: sha((w.HERE / f).read_bytes()) for f in FILES},
        "cli": subprocess.check_output(["codex", "--version"], text=True).strip(),
        "tkll": subprocess.check_output(["tkll", "--version"], text=True).strip(),
        "cases": {p.case["id"]: p.case for p in projects},
        "range_status": {p.case["id"]: p.status for p in projects},
        "unit": "Three Git upgrades with executable checks. Three matched order permutations per repo, fresh author and independent reader on new inputs. Sol primary, Luna secondary. Same source and diff access. Aim at eight shell requests, use actual tool counts.",
        "arms": "A source only; B independent notes; C graph with optional status; D full graph export with its own writer; I graph with proactive status; V graph with proactive status, source comparison and checked publication; P full Markdown export with identical automation. U identical V writer, no publication check.",
        "check": "For V and P publish UNKNOWN instead of a missing citation, non-source location, or failed execution of that writer assertion. Never auto-fill the correct verdict. Never filter by the new reader exercise or hand-coded scoring ranges.",
        "goals": "Primary: changed assertions correct before filtering, and new input accuracy for the same changed behaviors. Check signs by repo, repeated block, leave-one-repo-out. Secondary: unchanged, joint retention, evidence, coverage under filtering, access and cost. Never count guaranteed precision as a model gain.",
        "contrasts": "I-C proactive alerts. V-I adds source comparison for writers and publication check for readers. V-U isolates final publication on the same draft. V-P checks workflow against the Markdown equivalent. C-D, C-B and C-A evaluate unassisted workflows.",
        "rules": "Final JSON object, optional outer code fence. No answer retries. Preserve incorrect affirmative and negative answers. All malformed answers stay scored. Cite a line or at most five lines in a current source file. Independent support ranges are for scoring only. Share V/U reads only for identical exposures within the same block.",
    }


def freeze(target, obj):
    if target.exists():
        assert io.read(target) == obj, target
    else:
        io.save(target, obj)


def prepare(work, job):
    for k, b in (job["src"] | job["extra"]).items():
        assert ".." not in Path(k).parts and not Path(k).is_absolute()
        target = work / k
        target.parent.mkdir(exist_ok=True, parents=True)
        target.write_bytes(b)


def extract(path, job):
    events = [json.loads(s) for s in (path / "events.jsonl").read_text().splitlines()]
    start = [e["thread_id"] for e in events if e["type"] == "thread.started"]
    done = [e["usage"] for e in events if e["type"] == "turn.completed"]
    if len(start) != 1 or len(done) != 1:
        raise RuntimeError(f"Inspect incomplete CLI session {path}")
    messages = []
    calls = []
    for e in events:
        if e["type"] != "item.completed":
            continue
        i = e["item"]
        if i["type"] == "agent_message":
            messages.append(i["text"])
        elif i["type"] == "command_execution":
            output = i["aggregated_output"]
            calls.append(
                {
                    "command": i["command"],
                    "code": i["exit_code"],
                    "chars": len(output),
                    "result": io.digest(output),
                }
            )
        elif i["type"] != "reasoning":
            raise ValueError(f"Inspect {i['type']} in {path}")
    final = messages[-1].strip() if messages else ""
    clean = re.sub(r"^```(?:json)?\s*(.*?)\s*```$", r"\1", final, flags=re.DOTALL)
    return {
        **fingerprint(job),
        "response": io.digest(final),
        "answer": io.parse(clean),
        "usage": done[0],
        "thread": io.digest(start[0]),
        "calls": calls,
        "messages": len(messages),
        "reconnects": sum(e["type"] == "error" for e in events),
    }


def run_one(folder, job, model):
    path = folder / job["id"]
    path.mkdir()
    (path / "prompt.txt").write_text(job["prompt"])
    env = {
        k: v
        for k, v in os.environ.items()
        if k
        in {
            "HOME",
            "PATH",
            "LANG",
            "TMPDIR",
            "USER",
            "LOGNAME",
            "SHELL",
            "CODEX_HOME",
            "HTTP_PROXY",
            "HTTPS_PROXY",
            "ALL_PROXY",
            "NO_PROXY",
        }
    }
    cmd = [
        "codex",
        "exec",
        "--ephemeral",
        "--ignore-user-config",
        "--skip-git-repo-check",
        "--color",
        "never",
        "--model",
        model,
        "-c",
        'model_reasoning_effort="medium"',
        "--sandbox",
        "read-only",
        "--json",
        "-",
    ]
    with tempfile.TemporaryDirectory(prefix="code-review-") as name:
        prepare(Path(name), job)
        start = time.monotonic()
        with (
            (path / "events.jsonl").open("xb") as out,
            (path / "stderr.log").open("xb") as err,
        ):
            subprocess.run(
                cmd,
                input=job["prompt"].encode(),
                cwd=name,
                stdout=out,
                stderr=err,
                check=True,
                timeout=TIMEOUT,
                env=env,
            )
        row = extract(path, job)
        row["seconds"] = round(time.monotonic() - start, 2)
        io.save(path / "sealed.json", row)
        print(
            job["id"],
            "sealed",
            len(row["calls"]),
            "shell",
            row["seconds"],
            "s",
            flush=True,
        )


def order(jobs, phase):
    tasks = jobs.copy()
    random.Random(f"{w.SEED}-{phase}").shuffle(tasks)
    return tasks


def wave(path, phase, jobs, model):
    tasks = order(jobs, phase)
    freeze(path / f"{phase}.json", [fingerprint(j) for j in tasks])
    todo = []
    for job in tasks:
        folder = path / job["id"]
        if not (folder / "sealed.json").exists():
            if folder.exists():
                raise RuntimeError(f"Check {folder} before resume")
            todo.append(job)
    print(phase, len(tasks), "sessions,", len(todo), "new", flush=True)
    with concurrent.futures.ThreadPoolExecutor(max_workers=LIMITS[model]) as pool:
        futures = [pool.submit(run_one, path, j, model) for j in todo]
        try:
            for f in concurrent.futures.as_completed(futures):
                f.result()
        except Exception:
            for f in futures:
                f.cancel()
            raise
    rows = [io.read(path / j["id"] / "sealed.json") for j in jobs]
    for j, r in zip(jobs, rows, strict=True):
        assert fingerprint(j).items() <= r.items()
    return rows


def readers(projects, writers):
    jobs = w.jobs(projects, writers)
    visible = {}
    mapping = {}
    for j in jobs:
        label = j["id"]
        if label.endswith("-U"):
            v = label[:-1] + "V"
            if (
                j["extra"] == visible[v]["extra"]
                and j["prompt"] == visible[v]["prompt"]
            ):
                mapping[label] = v
                continue
        mapping[label] = label
        visible[label] = j
    return list(visible.values()), mapping


def main(model):
    if not __debug__:
        raise SystemExit("Use Python with assertions enabled")
    projects = [w.build(m) for m in w.MODULES]
    path = LAB / model
    path.mkdir(parents=True, exist_ok=True)
    assert not (path / "complete.json").exists()
    spec = design(model, projects)
    protocol = path / "protocol.json"
    if protocol.exists():
        prior = io.read(protocol)
        assert all(prior[k] == v for k, v in spec.items())
    else:
        io.save(
            protocol,
            {
                **spec,
                "revision": subprocess.check_output(
                    ["git", "rev-parse", "HEAD"], cwd=w.HERE, text=True
                ).strip(),
                "start_utc": time.strftime("%FT%TZ", time.gmtime()),
            },
        )
    first = wave(path, "writers", w.jobs(projects), model)
    jobs, mapping = readers(projects, {r["id"]: r["answer"] for r in first})
    freeze(path / "reader_mapping.json", mapping)
    second = wave(path, "readers", jobs, model)
    io.finish(path, first + second)
    print("Complete", model, len(first + second), flush=True)


if __name__ == "__main__":
    main(sys.argv[1])
