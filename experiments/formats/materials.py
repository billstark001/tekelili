"""Paired source + working materials for a release engineer and a new operator."""

from functools import lru_cache

import graphstore
import scenario

WRITERS = "ABCDX"
READERS = "ABCDXF"
ORIGIN = {"B": "B", "C": "C", "D": "C", "X": "C", "F": "D"}


def facts(c, values):
    return (
        [(k, "delay", f"d{values[k]}") for k in c["before"]]
        + [(k, "desk", v) for k, v in c["assignments"].items()]
        + [(k, "ticket", v) for k, v in c["codes"].items()]
    )


def render(rows, graph):
    if graph:
        return "\n".join(
            ["Directed edges (subject, predicate, object), one edge per line"]
            + [f"- {a} --{p}--> {b}." for a, p, b in rows]
        )
    return "\n".join(
        ["| subject | predicate | object |", "| --- | --- | --- |"]
        + [f"| {a} | {p} | {b} |" for a, p, b in rows]
    )


@lru_cache(maxsize=4)
def manual(index):
    return (scenario.HERE / "notes" / f"{index}.md").read_text().strip()


def prose(c, values):
    times = "\n".join(f"- {k} takes {values[k]} ticks." for k in c["before"])
    desks = "\n".join(
        f"- {d} handles {', '.join(k for k, v in c['assignments'].items() if v == d)}."
        for d in c["codes"]
    )
    codes = "\n".join(f"- Use {t} for {d}." for d, t in c["codes"].items())
    return f"""{manual(c["index"])}

## Live delays from {c["source"]}

{times}

## Which desk handles each output

{desks}

## Review tickets

{codes}"""


def material(c, arm, state=None):
    if arm == "A":
        return ""
    prior = c["before"]
    values = prior if state is None else state
    if arm == "B":
        text = prose(c, values)
    else:
        full, subset = graphstore.readback(
            c["edges"],
            c["source"],
            c["patch"][2],
            facts(c, prior),
            facts(c, values) if state is not None else None,
        )
        assert len(subset) < len(full)
        rows = subset if arm in "CX" else full
        text = render(rows, arm == "C")
    stage = (
        "pre-change reference"
        if state is None
        else "operator estimates after the change, possibly wrong"
    )
    return f"""
Handoff material
Dependency notes are pre-change and may be partial. A live, replay or both
relation from a to b means a reads b in that scope. Delay entries are {stage}.
A delay dN means N ticks, with 0 for never. Desks and their tickets are unchanged.
{text}
"""


def prompt(c, arm, state=None, reader=False):
    old, dep, new = c["patch"]
    start = f"""Review the {c["service"]} cache service. Only {c["source"]} changes, at tick 0.
A reader invalidates one tick after any input invalidates. Use live and both
reads only. The earliest invalidation wins. Zero means never for listed outputs.
The live read of {dep} moved from {old} to {new}. Replay was unchanged.
The Python below is authoritative and ALREADY incorporates that move.
Each tuple is (reader, dependency, scope).

{c["source_code"]}
{material(c, arm, state)}"""
    if not reader:
        return (
            start
            + f"""
Rebuild the current delay inventory for these outputs:
{", ".join(c["before"])}
Return a flat JSON object mapping EVERY output name above to the integer
delay returned by the current code, including zeros. No other keys."""
        )
    questions = "\n".join(
        f"q{i}, p{i}: {a} vs {b}" for i, (a, b) in enumerate(c["queries"], 1)
    )
    return (
        start
        + f"""
A new operator must prioritize one output in each pair. Choose the one that
invalidates first. A positive delay always beats zero (never). For a tie choose the
left output. Follow the winning output to its desk and that desk's review ticket.
Return a flat JSON object. For each row set q to the exact winning output
name and p to its exact ticket ID. Use the numbered keys below. If no ticket
information was provided use UNKNOWN for p. Do not invent policy.
{questions}"""
    )


def writers(cases):
    return [
        {"id": f"{c['id']}-w-{arm}", "prompt": prompt(c, arm)}
        for c in cases
        for arm in WRITERS
    ]


def maintain(cases, answers):
    states = {}
    for c in cases:
        for arm in "BCDX":
            name = f"{c['id']}-w-{arm}"
            response = answers[name] or {}
            state = c["before"].copy()
            for k, v in response.items():
                if k in state and type(v) is int and 0 <= v <= len(c["edges"]) + 1:
                    state[k] = v
            states[name] = state
    return states


def readers(cases, states):
    jobs = []
    for c in cases:
        for arm in READERS:
            state = states[f"{c['id']}-w-{ORIGIN[arm]}"] if arm != "A" else None
            jobs.append(
                {"id": f"{c['id']}-r-{arm}", "prompt": prompt(c, arm, state, True)}
            )
    return jobs
