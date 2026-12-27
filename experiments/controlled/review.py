"""Study 1. Fresh, isolated local predictions. A model may request only indexed data."""

from itertools import product
import sys

from engine import SEED, begin, digest, freeze, js, save, shuffled
from fixtures import RA, BASE, HEAD, CASES, PATCHES, oracles, run
from records import (
    CONDITIONS,
    BUDGETS,
    POLICIES,
    NEUTRAL,
    EDGES,
    indexes,
    lookup,
    packet,
    preflight,
    question,
    render,
)

ANSWER = """
Return JSON only. Use {"after":[n,n,n,n],"changed":true,"callers":["Alias:line"],
"team":"...","ticket":"..."}. Replace placeholders. All four outputs must be numbers,
changed must be boolean and callers must list every direct call site. Use alias names as
in the current excerpts. Give the ticket ID only, without prefixes or commentary."""


def make_plan():
    jobs = []
    for task in CASES:
        jobs.append([task, "none", "source"])
        jobs.extend([task, budget, arm] for budget, arm in product(BUDGETS, CONDITIONS))
    return shuffled(jobs, SEED)


def ask_query(model, sid, task, linked, tools, prev, seed):
    methods = ["find"] + (["incoming", "outgoing"] if tools else [])
    help_text = "find: literal keyword search over saved records."
    if tools:
        help_text += " incoming: all direct callers of a name. outgoing: all direct callees of a name. Both include that name's policy."
    symbol = CASES[task][0]
    prompt = f"""Look up earlier records to assess a patch to {symbol}. You need the
direct callers and any required approval team and ticket for that symbol. These are
historical records; you will get current code later.
{help_text}
Keywords available include calls, approval and each symbol below.
Symbols: {", ".join(sorted({k.split(":")[1] for k in linked}))}.
{prev}
Choose one lookup. Return {{"action":"method","term":"literal keyword or symbol"}}.
Allowed methods: {", ".join(methods)}. No regex or other text."""
    request = model.ask(sid, "lookup", prompt, seed, 46)
    mode, key = request.get("action"), request.get("term")
    valid = mode in methods and isinstance(key, str) and 0 < len(key) <= 80
    ids = lookup(linked, mode, key) if valid else []
    return request, ids, valid


def deliver(model, sid, task, arm, budget, linked, seed):
    if arm == "source":
        return [], "(no prior records)", []
    if arm in {"T0", "G0", "M0", "G3"}:
        ids, text = packet(task, arm, budget)
        return ids, text, []
    batch = BUDGETS[budget] // 2
    log, seen, chunks = [], [], []
    for attempt in range(2):
        prev = f"First of two calls. Limit {batch} rows."
        if attempt:
            prev = f"Last call. Limit {batch} rows. Earlier request: {js(log[0]['request'])}. Result:\n{chunks[0]}"
        query, possible, valid = ask_query(
            model, sid, task, linked, arm[1] == "2", prev, seed + attempt + 1
        )
        # A repeated search advances to the next page. Overlap across different queries still costs rows.
        start = batch if attempt and query == log[0]["request"] else 0
        page = possible[start : start + batch]
        seen.extend(page)
        log.append(
            dict(
                request=query, valid=valid, start=start, ranked=possible, returned=page
            )
        )
        chunks.append(render(page, arm[0]) if page else "(no records returned)")
    assert len(seen) <= BUDGETS[budget]
    return seen, "\n".join(chunks), log


def score(task, answer, expected, visible, withheld):
    _, team, ticket = POLICIES[task]
    preds = answer.get("after")
    exact = (
        isinstance(preds, list)
        and all(type(n) in (int, float) for n in preds)
        and preds == expected["after"]
    )
    names = answer.get("callers")
    sites = (
        set(names)
        if isinstance(names, list) and all(isinstance(n, str) for n in names)
        else set()
    )
    gold = set(expected["callers"])
    gate = (str(answer.get("team", "")).lower(), str(answer.get("ticket", "")).upper())
    recovered = gate == (team, ticket)
    unknown = gate == ("unknown", "UNKNOWN")
    return dict(
        output=exact,
        changed=answer.get("changed") is expected["changed"],
        sites=sites == gold,
        tp=len(sites & gold),
        fp=len(sites - gold),
        fn=len(gold - sites),
        visible=visible,
        decision=None if withheld else recovered and visible,
        appropriate_unknown=unknown if not visible else None,
        unsupported=not visible and not unknown,
    )


def main(name):
    expected = oracles()["review"]
    graph, linked = indexes()
    jobs = make_plan()
    assert len(jobs) == 34 and len(set(map(tuple, jobs))) == 34
    spec = dict(
        study="review",
        stage="calibration",
        repo=RA,
        refs=[BASE, HEAD],
        patches=PATCHES,
        budgets=BUDGETS,
        groups=CONDITIONS,
        jobs=jobs,
        hidden_tests=expected,
        policies=POLICIES,
        neutral=NEUTRAL,
        edges=EDGES,
        index=linked,
        tkll=run("tkll", "--version"),
        primary="exact four-number output, grouped G3 vs interleaved G0",
        secondary="changed flag, exact caller sites, decision team and ticket, unknowns",
        source_hashes={task: digest(question(task)) for task in CASES},
    )
    out, model = begin(
        name, ["fixtures.py", "engine.py", "records.py", "review.py"], spec
    )
    freeze(out / "graph.json", graph)
    counts = preflight(model.size)
    for task, budget in product(CASES, BUDGETS):
        lengths = {
            model.size(
                question(task)
                + "\nEarlier records:\n"
                + packet(task, a, budget)[1]
                + ANSWER
            )
            for a in ("T0", "G0", "M0", "G3")
        }
        assert len(lengths) == 1
    freeze(
        out / "checks.json", dict(token_counts=counts, matched_directions=len(linked))
    )
    print("Preflight", counts)
    results = []
    for task, budget, arm in jobs:
        sid = f"{task}-{budget}-{arm}"
        seed = (
            SEED
            + 1000 * list(CASES).index(task)
            + ({"none": 0, "tight": 10, "wide": 20}[budget])
        )
        ids, records, queries = deliver(model, sid, task, arm, budget, linked, seed)
        withheld = arm in ("M0", "source")
        visible = task in ids and not withheld
        prompt = question(task) + "\nEarlier records:\n" + records + ANSWER
        answer = model.ask(sid, "predict", prompt, seed, 154)
        stats = score(task, answer, expected[task], visible, withheld)
        results.append(
            save(
                model,
                sid,
                dict(
                    task=task,
                    budget=budget,
                    arm=arm,
                    ids=ids,
                    queries=queries,
                    record_tokens=model.size(records),
                    record_hash=digest(records),
                    submitted=answer,
                    scores=stats,
                ),
            )
        )
    assert len(results) == len(jobs)
    freeze(
        out / "complete.json", dict(sessions=len(results), digest=digest(js(results)))
    )


if __name__ == "__main__":
    main(sys.argv[1])
