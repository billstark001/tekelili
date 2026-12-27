"""One fresh, read-only Codex task per sealed prompt. No generated code is run."""

import concurrent.futures
import hashlib
import json
import os
import random
import subprocess
import tempfile
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
LAB = HERE.parents[1] / "target" / "transfer-lab"
MODEL = "gpt-6.3-astra"
EFFORT = "medium"
ORDER = 282461
LIMIT = 3
TIMEOUT = 240
INSTRUCTION = """This is a closed-book software assessment in an empty working directory. Use only the task below. Do not use tools, files, shell, web, or delegation. Respond with one JSON object, no fences or explanation.\n\n"""


def compact(obj):
    return json.dumps(obj, sort_keys=True, separators=(",", ":"), ensure_ascii=False)


def digest(data):
    return hashlib.sha256(
        (data if isinstance(data, str) else compact(data)).encode()
    ).hexdigest()


def save(path, data):
    with path.open("x") as file:
        print(json.dumps(data, indent=2, sort_keys=True, ensure_ascii=False), file=file)


def read(path):
    return json.loads(path.read_text())


def parse(s):
    def pairs(items):
        if len(dict(items)) != len(items):
            raise ValueError("duplicate keys")
        return dict(items)

    try:
        obj = json.loads(s, object_pairs_hook=pairs)
        return obj if isinstance(obj, dict) else None
    except (ValueError, TypeError):
        return None


def measure(prompt):
    import tiktoken

    return len(tiktoken.get_encoding("o200k_base").encode(INSTRUCTION + prompt))


def run_one(directory, job):
    name = job["id"]
    message = INSTRUCTION + job["prompt"]
    target = directory / name
    target.mkdir()
    (target / "prompt.txt").write_text(message)
    start = time.monotonic()
    with tempfile.TemporaryDirectory(prefix="packet-") as work:
        command = [
            "codex",
            "exec",
            "--ephemeral",
            "--ignore-user-config",
            "--skip-git-repo-check",
            "--color",
            "never",
            "--model",
            MODEL,
            "-c",
            f'model_reasoning_effort="{EFFORT}"',
            "--sandbox",
            "read-only",
            "--json",
            "-",
        ]
        # The answers and any sibling prompts stay out of the model's working directory.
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
                "NO_PROXY",
                "ALL_PROXY",
            }
        }
        with (
            (target / "events.jsonl").open("xb") as stdout,
            (target / "stderr.log").open("xb") as stderr,
        ):
            result = subprocess.run(
                command,
                input=message.encode(),
                stdout=stdout,
                stderr=stderr,
                cwd=work,
                env=env,
                timeout=TIMEOUT,
                check=False,
            )
        duration = round(time.monotonic() - start, 3)
        events = [
            json.loads(line)
            for line in (target / "events.jsonl").read_text().splitlines()
        ]
        done = [e for e in events if e["type"] == "turn.completed"]
        if result.returncode or len(done) != 1:
            raise RuntimeError(f"Check transport logs for {name} in {target}")
        items = [e["item"] for e in events if e["type"] == "item.completed"]
        tools = [
            i["type"] for i in items if i["type"] not in ("agent_message", "reasoning")
        ]
        if tools or list(Path(work).iterdir()):
            raise RuntimeError(f"unexpected tool use {name}: {tools}")
        messages = [i["text"] for i in items if i["type"] == "agent_message"]
        final = messages[-1] if messages else ""
        record = {
            "id": name,
            "input": digest(message),
            "response": digest(final),
            "thread": digest(
                next(e["thread_id"] for e in events if e["type"] == "thread.started")
            ),
            "usage": done[0]["usage"],
            "seconds": duration,
            "tools": tools,
            "answer": parse(final),
            "messages": len(messages),
        }
        save(target / "sealed.json", record)
        print(name, "sealed", duration, "s", flush=True)
        return record


def verify_rows(jobs, rows):
    assert len(rows) == len(jobs)
    assert len({r["thread"] for r in rows}) == len(rows)
    for job, row in zip(jobs, rows, strict=True):
        assert job["id"] == row["id"] and not row["tools"]
        assert row["input"] == digest(INSTRUCTION + job["prompt"])
        assert row["usage"]["input_tokens"] > 0


def wave(directory, label, jobs):
    plan = list(jobs)
    assert len({j["id"] for j in jobs}) == len(jobs)
    random.Random(str(ORDER) + label).shuffle(plan)
    save(
        directory / (label + ".json"),
        [{"id": j["id"], "input": digest(INSTRUCTION + j["prompt"])} for j in plan],
    )
    futures = []
    with concurrent.futures.ThreadPoolExecutor(max_workers=LIMIT) as executor:
        for job in plan:
            futures.append(executor.submit(run_one, directory, job))
        try:
            for future in concurrent.futures.as_completed(futures):
                future.result()
        except Exception:
            for f in futures:
                f.cancel()
            raise
    index = {f.result()["id"]: f.result() for f in futures}
    rows = [index[j["id"]] for j in jobs]
    verify_rows(jobs, rows)
    return rows


def begin(name, protocol, files):
    assert name.replace("-", "").isalnum()
    directory = LAB / name
    directory.mkdir(exist_ok=False, parents=True)
    save(
        directory / "protocol.json",
        {
            "model": MODEL,
            "effort": EFFORT,
            "max_parallel": LIMIT,
            "timeout": TIMEOUT,
            "order_seed": ORDER,
            "cli": subprocess.check_output(["codex", "--version"], text=True).strip(),
            "revision": subprocess.check_output(
                ["git", "rev-parse", "HEAD"], text=True, cwd=HERE
            ).strip(),
            "started_utc": time.strftime("%FT%TZ", time.gmtime()),
            "files": {
                f: digest((HERE / f).read_text()) for f in ["session.py", *files]
            },
            **protocol,
        },
    )
    return directory


def finish(directory, rows):
    assert len(rows) == len({r["thread"] for r in rows})
    with (directory / "sessions.jsonl").open("x") as out:
        for row in rows:
            print(compact(row), file=out)
    save(directory / "complete.json", {"n": len(rows), "digest": digest(rows)})
