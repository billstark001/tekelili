"""Archive runs without copying repository contents. Report from the archive offline."""

import argparse
import json
from collections import Counter

from prepare import CASES, HERE, OUT


def capture(repo, folder, groups, output):
    runs = {}
    for group in groups:
        log = folder / (group + ".jsonl")
        answer = folder / (group + ".md")
        start = getattr(log.stat(), "st_birthtime", None)
        elapsed = round(answer.stat().st_mtime - start, 2) if start else None
        runs[group] = {
            "queryToAnswerSeconds": elapsed,
            "log": [json.loads(s) for s in log.read_text().splitlines()],
            "answer": answer.read_text().strip(),
        }
    output.mkdir(exist_ok=True)
    with (output / (repo + ".json")).open("x") as f:
        print(json.dumps(runs, ensure_ascii=False, indent=2), file=f)


def metrics(run):
    log = run["log"]
    total = sum(t["chars"] for t in log)
    memory = sum(t["chars"] for t in log if t["cmd"] in ("note", "graph"))
    return Counter(
        calls=len(log),
        chars=total,
        repo=total - memory,
        memory=memory,
        clipped=sum(t["clipped"] for t in log),
        seconds=run["queryToAnswerSeconds"] or 0,
    )


def report(groups, output):
    totals = {g: Counter() for g in groups}
    print(f"{'project':14} arm  calls   chars    repo  memory   clips  seconds")
    for case in sorted(CASES.glob("*.json")):
        results = json.loads((output / case.name).read_text())
        for group, run in results.items():
            row = metrics(run)
            display(case.stem, group, row)
            totals[group].update(row)
    for group, row in totals.items():
        display("total", group, row)


def display(name, group, row):
    print(
        f"{name:14} {group:3} {row['calls']:6} {row['chars']:7} {row['repo']:7}"
        f" {row['memory']:7} {row['clipped']:7} {round(row['seconds'], 2) or '-':>8}"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--capture", action="store_true", help="archive fresh runs once"
    )
    parser.add_argument(
        "--tight", action="store_true", help="use the second, smaller budget"
    )
    args = parser.parse_args()
    groups = ("B2", "C2") if args.tight else ("A", "B", "C")
    output = (OUT if args.capture else HERE) / ("tight" if args.tight else "results")
    if args.capture:
        for case in sorted(CASES.glob("*.json")):
            for group in groups:
                for ext in (".jsonl", ".md"):
                    if not (OUT / case.stem / (group + ext)).is_file():
                        parser.error(f"missing {case.stem} {group}{ext}")
        for case in sorted(CASES.glob("*.json")):
            capture(case.stem, OUT / case.stem, groups, output)
    report(groups, output)
