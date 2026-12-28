"""Detector-only sensitivity checks. These variants were not sent to agents."""

import argparse
from pathlib import Path

import run_cascade as lab
from network import HERE, io, walk

MODES = (
    "previous",
    "first_line",
    "center_line",
    "last_line",
    "wide_1",
    "wide_3",
    "v0",
    "v0_new_only",
)


def span(files, ref, mode):
    path, a, b = ref
    lines = files[path].decode().splitlines()
    if mode == "first_line":
        b = a
    elif mode == "last_line":
        a = b
    elif mode == "center_line":
        a = b = (a + b) // 2
    elif mode.startswith("wide_"):
        radius = int(mode[-1])
        a = max(1, a - radius)
        b = min(b + radius, len(lines))
    return lines[a - 1 : b]


def modified(files, before, ref, mode):
    old = span(before, ref, mode)
    current = files.get(ref[0], b"").decode().splitlines()
    return not any(
        current[i : i + len(old)] == old for i, x in enumerate(current) if x == old[0]
    )


def alerts(p, t, mode):
    idx = 0 if mode.startswith("v0") else t - 1
    prior = p.versions[idx]
    missing = {
        k
        for k, node in prior["nodes"].items()
        if modified(p.files[t], p.files[idx], node["ref"], mode)
    }
    return {
        item
        for item, entry in prior["entry"].items()
        if missing.intersection(walk(entry, prior["edges"]))
    }


def summarize(projects):
    result = {}
    for mode in MODES:
        stats = []
        for p in projects:
            outstanding = set()
            for t, ver in enumerate(p.versions[1:], 1):
                prev = p.versions[t - 1]
                changed = {
                    k for k, v in ver["answers"].items() if v != prev["answers"][k]
                }
                flagged = alerts(p, t, mode)
                if mode == "previous":
                    actual = {
                        k
                        for k, v in p.graphs[t - 1].report["impacts"].items()
                        if v["paths"]
                    }
                    assert flagged == actual
                # A latched warning is counted in v0. In v0_new_only the user
                # only gets notified when the flag first transitions to on.
                emitted = flagged - outstanding if mode == "v0_new_only" else flagged
                stats.append(
                    {
                        "case": p.name,
                        "step": t,
                        "tp": sorted(emitted & changed),
                        "fp": sorted(emitted - changed),
                        "fn": sorted(changed - emitted),
                        "repeats": sorted(emitted & outstanding),
                    }
                )
                outstanding = flagged
        result[mode] = {
            "steps": stats,
            "total": {
                k: sum(len(row[k]) for row in stats)
                for k in ["tp", "fp", "fn", "repeats"]
            },
        }
    return result


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--save", action="store_true")
    parser.add_argument(
        "--file", type=Path, default=HERE / "results/anchor_checks.json"
    )
    args = parser.parse_args()
    summary = summarize(lab.projects())
    for name, item in summary.items():
        print(name, item["total"])
    if args.save:
        args.file.parent.mkdir(parents=True, exist_ok=True)
        lab.runner.freeze(args.file, summary)
    else:
        assert io.read(args.file) == summary
