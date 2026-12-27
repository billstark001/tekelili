"""Post-hoc mechanism check. Only the missed clause in jobs, release 2, is varied."""

import json
import subprocess
import sys
import tempfile
from itertools import product
from pathlib import Path

from session import begin, digest, finish, measure, verify_rows, wave
from systems import MODES, OUTPUTS, ROUTE, VIEWS, actual, display, inventory

CELLS = list(product(("saved", "corrected"), VIEWS))
TESTS = {f"q{i}": v for i, v in enumerate(product(MODES["jobs"], ROUTE["jobs"]), 1)}


def material():
    after = actual("jobs", 2)
    # Reconstruct the observed omission. The audit also checks this against the archived write.
    before = {**after, "R17": actual("jobs", 1)["R17"]}
    assert (before["R17"], after["R17"]) == ("OFF@D", "OFF@B")
    return {"saved": before, "corrected": after}


def impacts(records):
    return {
        q: ",".join(
            sorted(
                o
                for k, (o, m) in inventory("jobs").items()
                if m == mode and records[k].split("@")[1] == clause
            )
        )
        or "none"
        for q, (mode, clause) in TESTS.items()
    }


def checks(records):
    # In the two implementations the clause is chosen before consulting the mode.
    return [
        out
        for out in OUTPUTS["jobs"]
        if len(
            {
                records[k].split("@")[1]
                for k, (o, _) in inventory("jobs").items()
                if o == out
            }
        )
        != 1
    ]


def graph_check(domain, records):
    """Extract saved ownership edges via tkll. No oracle or saved graph needed."""
    book = inventory(domain)
    items = {
        k: {"type": "abstraction", "name": k}
        for k in OUTPUTS[domain] + list(ROUTE[domain])
    }
    for k, (o, m) in book.items():
        items[k] = {
            "type": "relation",
            "from": o,
            "to": records[k].split("@")[1],
            "predicate": "governed_in_" + m,
        }
    with tempfile.TemporaryDirectory() as tmp:
        f = Path(tmp) / "ownership.json"
        f.write_text(json.dumps({"current": {"revision": 1, "items": items}}))
        bad = []
        for output in OUTPUTS[domain]:
            response = json.loads(
                subprocess.check_output(
                    ["tkll", "--graph", f, "--json", "expand", output, "--outgoing"]
                )
            )
            links = {
                k: v["to"]
                for k, v in response["items"].items()
                if v["type"] == "relation" and v["from"] == output
            }
            assert links == {
                k: records[k].split("@")[1] for k, (o, _) in book.items() if o == output
            }
            if len(set(links.values())) != 1:
                bad.append(output)
        return bad


def prompt(records, view):
    questions = "\n".join(f"{q} {m} {c}" for q, (m, c) in TESTS.items())
    return f"""Audit the release impact of independent proposed rule edits to the jobs service.
Each row is an output, a build status, a flag and an owning rule letter after @.
Each proposal changes only one rule in one status. Report all output names governed by that rule in that status. Both ON and OFF rows are in scope. The registry is the only available source.
Return a flat JSON object keyed q1 through q16. For each key give a comma-separated string of output names sorted alphabetically without spaces, or "none" if empty.

Current registry:
{display("jobs", 2, view, records)}

Proposed changes (status, rule):
{questions}"""


def plan():
    return [{"id": k + "-" + v, "prompt": prompt(material()[k], v)} for k, v in CELLS]


def score(rows):
    verify_rows(plan(), rows)
    true = impacts(material()["corrected"])
    result = {}
    for row, (k, v) in zip(rows, CELLS, strict=True):
        answer = row["answer"] or {}
        available = impacts(material()[k])
        missed = [q for q, value in true.items() if answer.get(q) != value]
        result[k + "-" + v] = {
            "correct": len(true) - len(missed),
            "missed": missed,
            "faithful": sum(answer.get(q) == value for q, value in available.items()),
        }
    return result


def main(name):
    jobs = plan()
    sizes = {measure(j["prompt"]) for j in jobs}
    assert len(sizes) == 1
    assert (
        graph_check("jobs", material()["saved"])
        == checks(material()["saved"])
        == ["badge"]
    )
    assert (
        graph_check("jobs", material()["corrected"])
        == checks(material()["corrected"])
        == []
    )
    directory = begin(
        name,
        {
            "stage": "exploratory",
            "origin": "history-01 jobs-2-G",
            "selection": "After observing the sole stale clause. No model has seen these tasks.",
            "comparison": "Cross all three views and sixteen status/rule queries. Vary only R17 clause. Score exact output sets vs current code and vs displayed facts.",
            "packets": digest(material()),
            "tokens_o200k_base": sizes.pop(),
        },
        ["systems.py", "ownership.py"],
    )
    finish(directory, wave(directory, "ownership", jobs))


if __name__ == "__main__":
    main(sys.argv[1])
