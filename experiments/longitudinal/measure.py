"""Archive complete sessions, summarize costs, rebuild and verify the evidence."""

import argparse
import hashlib
import json
import re
import shutil
from collections import Counter

from lab import HERE, OUT, graph_edit, pages, setup, tk, write_docs
from read import CHUNK, LIMITS, MAX_CALLS, TASKS, fetch, paired, size

ARCHIVE = HERE / "runs"


def logs(name, folder=ARCHIVE):
    return [
        json.loads(line)
        for line in (folder / (name + ".jsonl")).read_text().splitlines()
    ]


def names():
    for n in range(1, 5):
        for arm in "BC":
            yield arm + str(n), "done"
    for task in TASKS:
        for arm in "BCD":
            yield task + "-" + arm, "answer"


def capture():
    for name, seal in names():
        assert logs(name, OUT)[-1]["cmd"] == seal, name
    ARCHIVE.mkdir()
    for name, _ in names():
        shutil.copyfile(OUT / (name + ".jsonl"), ARCHIVE / (name + ".jsonl"))


def measure(log):
    usage = Counter()
    elapsed = log[-1]["end"] - log[0]["at"]
    usage["seconds"] = round(elapsed, 2)
    for e in log:
        cmd = e["cmd"]
        if cmd == "start":
            continue
        if cmd == "done":
            continue
        if cmd == "answer":
            usage["answer"] = len(e["answer"])
            continue
        if cmd == "write":
            if not usage["writes"]:
                usage["firstWriteSeconds"] = round(e["end"] - log[0]["at"], 2)
                usage["firstWritten"] = len(e["body"])
            usage["writes"] += 1
            usage["written"] += len(e["body"])
            continue
        usage["calls"] += 1
        usage["clipped"] += int(e.get("clipped", False))
        kind = "code" if cmd in ("g", "r", "ls", "diff") else "memory"
        usage[kind] += e["chars"]
        usage["read"] += e["chars"]
        if cmd == "tk":
            usage[e["args"][0]] += 1
    return usage


def report():
    for group in ["construction", "maintenance", "review", "replicate"]:
        totals = {}
        for name, seal in names():
            if seal == "answer":
                actual = "replicate" if name.startswith("session2-") else "review"
            else:
                actual = "maintenance" if name[1] == "4" else "construction"
            if group != actual:
                continue
            arm = name[-1] if seal == "answer" else name[0]
            usage = measure(logs(name))
            print(name, dict(usage))
            totals.setdefault(arm, Counter()).update(usage)
        for arm, t in totals.items():
            t["seconds"] = round(t["seconds"], 2)
            print("TOTAL", group, arm, dict(t))


def replay():
    if OUT.exists():
        raise ValueError(
            "Use an empty new TEKELILI directory (set TKLL_LAB to a non-existent path)"
        )
    setup()
    for n in range(1, 5):
        for arm in "BC":
            folder = OUT / (arm + str(n))
            if n == 1:
                folder.mkdir()
                if arm == "C":
                    tk(folder, n, "init")
            else:
                shutil.copytree(OUT / (arm + str(n - 1)), folder)
            for e in logs(arm + str(n)):
                if e["cmd"] != "write":
                    continue
                if e.get("error"):
                    continue
                if arm == "C":
                    # Only a52 used the original built-in. Convert that row in
                    # the replay copy and leave the archived inputs untouched.
                    body = e["body"].replace(
                        "E|a52|execenv|包含|isolate3",
                        "E|a52|execenv|tkll:contains|isolate3",
                    )
                    graph_edit(folder, n, body)
                else:
                    write_docs(folder, e["body"])
        paired(n)
        checks = json.loads(tk(folder, n, "--json", "status"))["checks"]
        store = json.loads((folder / "graph.json").read_text())
        items = store["current"]["items"]
        if n >= 3:
            assert items["a52"]["predicate"] == "tkll:contains"
            previous = store["previous"]["items"]
            if "a52" in previous:
                assert previous["a52"]["predicate"] == "tkll:contains"
        print(
            n,
            {arm: size(n, arm) for arm in "BCD"},
            "pages",
            len(pages(OUT / f"B{n}")),
            Counter(i["type"] for i in items.values()),
            "stale anchors",
            sum(not s["matches"] for s in checks),
        )
    for task, question in TASKS.items():
        n = question["round"]
        for arm in "BCD":
            assert size(n, arm) > LIMITS["memory"]
            left = LIMITS.copy()
            count = 0
            needed = set(question["gates"])
            gate_cost = None
            for e in logs(task + "-" + arm):
                if "kind" not in e:
                    continue
                count += 1
                try:
                    result = (
                        fetch(arm, n, e["cmd"], e["args"]).rstrip() or "(no matches)"
                    )
                except (OSError, ValueError, KeyError, IndexError, re.error):
                    # File-not-found text includes an absolute path, check failure only.
                    assert e.get("error"), (task, arm, e)
                else:
                    assert not e.get("error")
                    visible = result[e["offset"] : e["offset"] + e["chars"]]
                    assert (
                        hashlib.sha256(visible.encode()).hexdigest() == e["sha256"]
                    ), (task, arm, e)
                    if e["kind"] == "memory":
                        needed = needed.difference(k for k in needed if k in visible)
                        if not needed and gate_cost is None:
                            gate_cost = LIMITS["memory"] - left["memory"] + e["chars"]
                left[e["kind"]] -= e["chars"]
                assert e["chars"] <= CHUNK and min(left.values()) >= 0
            assert count <= MAX_CALLS
            print(
                task,
                arm,
                count,
                "retrievals verified, first response covering all IDs by",
                gate_cost,
                "unseen",
                sorted(needed),
            )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=["capture", "report", "replay"], default="report", nargs="?"
    )
    mode = parser.parse_args().mode
    if mode == "capture":
        capture()
    elif mode == "replay":
        replay()
    else:
        report()
