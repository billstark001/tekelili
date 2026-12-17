"""Check archived output lengths and measure duplicate source locations within a run."""

from collections import Counter
import json
import re

from prepare import CASES, HERE, OUT
from trial import lookup


def locations(query, text):
    for line in text.splitlines():
        if query["cmd"] == "read":
            hit = re.match(r"^(\d+) ", line)
            if hit:
                yield query["args"][0], hit[1]
        elif query["cmd"] == "search":
            hit = re.match(r"^(.*?):(\d+):", line)
            if hit:
                yield hit[1], hit[2]


def replay(profile):
    totals = Counter()
    for case in sorted(CASES.glob("*.json")):
        file = HERE / profile / case.name
        c = json.loads(case.read_text())
        if profile == "tight":
            check_note(c, OUT / file.stem)
        repeats = {}
        for arm, run in json.loads(file.read_text()).items():
            seen = Counter()
            available, chunk = (14000, 1800) if arm.endswith("2") else (30000, 5500)
            for q in run["log"]:
                out = lookup(c, OUT / file.stem, arm[0], q["cmd"], q["args"])
                visible = out[: min(available, chunk)]
                assert (
                    len(visible) == q["chars"]
                    and (len(out) > len(visible)) == q["clipped"]
                ), (file.stem, arm, q)
                available -= len(visible)
                seen.update(locations(q, visible))
            total = sum(seen.values())
            repeats[arm] = total - len(seen)
            totals[arm, "lines"] += total
            totals[arm, "repeat"] += repeats[arm]
        print(file.stem, "repeated", repeats)
    for arm in sorted({g for g, _ in totals}):
        print(arm, "line hits", totals[arm, "lines"], "repeated", totals[arm, "repeat"])


def check_note(c, folder):
    # Post-hoc diagnostic. The trial participants did not get this hint.
    (gate,) = (text for _, _, text in c["notes"] if text.startswith("实验约定"))
    for arm, cmd, args in [("B", "note", []), ("C", "graph", ["find"])]:
        whole = lookup(c, folder, arm, cmd, args)
        focused = lookup(c, folder, arm, cmd, [*args, "约定"])
        assert gate in focused[:1800]
        print(
            c["repo"],
            arm,
            "gate starts",
            whole.index(gate) + 1,
            "focused chars",
            len(focused),
        )


if __name__ == "__main__":
    replay("results")
    replay("tight")
