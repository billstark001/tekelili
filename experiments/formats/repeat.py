"""Separate follow-up on every Luna C/D/X reading, after observing the first pass."""

import argparse
import shutil

import paired
import verify
from paired import HERE, materials, scenario, session, study

MODEL = study.LUNA
ARMS = "CDX"
PRIMARY = HERE / "results" / MODEL
SUPPLEMENT = HERE / "repeat-luna"
SOURCES = [*paired.FILES, "../formats/repeat.py"]


def plan():
    cases = scenario.cases()
    manifest = session.read(PRIMARY / "manifest.json")
    rows = study.load_rows(PRIMARY)
    original = {r["id"]: r for r in rows}
    assert (
        materials.maintain(cases, {k: r["answer"] for k, r in original.items()})
        == manifest["states"]
    )
    tasks = [
        j for j in materials.readers(cases, manifest["states"]) if j["id"][-1] in ARMS
    ]
    assert len(tasks) == 36
    session.verify_rows(tasks, [original[j["id"]] for j in tasks])
    jobs = [{**j, "id": f"pass{r}-" + j["id"]} for r in (2, 3) for j in tasks]
    design = {
        "primary_sessions": session.digest(rows),
        "selection": "After first pass. Re-read every one of the twelve Luna handoffs in C, D, X twice. No new writers. Each input exactly matches its original hash. Run all 72 jobs in shuffled order.",
        "metrics": "Compare exact priority wins by pass (96 each) and the 28 unequal positive contests. Report winner plus ticket, CLI reasoning usage and packet scores. Compare X-C and X-D separately. Keep the original and two follow-up passes separate.",
    }
    return cases, original, jobs, design


def summarize(cases, original, rows):
    index = {r["id"]: r for r in rows}
    results = {}
    for n in (1, 2, 3):
        data = {}
        for arm in ARMS:
            casescores = {}
            for c in cases:
                key = c["id"] + "-r-" + arm
                row = original[key] if n == 1 else index[f"pass{n}-" + key]
                assert row["input"] == original[key]["input"]
                answer = row["answer"] or {}
                gold = c["after"]
                exact = ticket = hard = 0
                for i, p in enumerate(c["queries"], 1):
                    k = scenario.winner(gold, p)
                    ok = answer.get(f"q{i}") == k
                    exact += int(ok)
                    ticket += int(ok and answer.get(f"p{i}") == c["tickets"][k])
                    a, b = (gold[x] for x in p)
                    hard += int(ok and a * b > 0 and a != b)
                casescores[c["id"]] = {
                    "winner": exact,
                    "winner_ticket": ticket,
                    "both_unequal": hard,
                    "positive_reasoning": int(
                        row["usage"].get("reasoning_output_tokens", 0) > 0
                    ),
                }
            data[arm] = {
                "by_case": casescores,
                **{
                    k: sum(v[k] for v in casescores.values())
                    for k in next(iter(casescores.values()))
                },
            }
        results[str(n)] = data
    return results


def run():
    _, _, jobs, design = plan()
    folder = study.start(MODEL, "followup", SOURCES, design)
    study.finish(folder, study.run(folder, "followup", jobs))


def check(archive):
    cases, original, jobs, design = plan()
    src = study.LAB / MODEL / "followup" if archive else SUPPLEMENT
    cfg = session.read(src / "protocol.json")
    assert (
        cfg["model"] == MODEL and cfg["panel"] == "followup" and cfg["design"] == design
    )
    assert cfg["seed"] == study.SEED and cfg["effort"] == session.EFFORT
    assert cfg["code"] == {
        f: session.digest((study.HERE / f).read_text())
        for f in ["study.py", "../transfer/session.py", *SOURCES]
    }
    rows = study.load_rows(src)
    assert session.read(src / "followup.json") == study.assignment("followup", jobs)
    session.verify_rows(jobs, rows)
    prior = [r for m in study.MODELS for r in study.load_rows(HERE / "results" / m)]
    assert len({r["thread"] for r in rows + prior}) == len(rows) + len(prior)
    assert all(r["messages"] == 1 for r in rows)
    scores = summarize(cases, original, rows)
    if archive:
        print(
            "CLI reconnects",
            sum(verify.trace(src, j, r) for j, r in zip(jobs, rows, strict=True)),
        )
        SUPPLEMENT.mkdir(exist_ok=True)
        for name in (
            "protocol.json",
            "complete.json",
            "sessions.jsonl",
            "followup.json",
        ):
            if (SUPPLEMENT / name).exists():
                assert (SUPPLEMENT / name).read_bytes() == (src / name).read_bytes()
            else:
                shutil.copyfile(src / name, SUPPLEMENT / name)
        study.freeze(SUPPLEMENT / "metrics.json", scores)
    assert scores == session.read(SUPPLEMENT / "metrics.json")
    for n, data in scores.items():
        print(
            n,
            {
                a: {k: v for k, v in s.items() if k != "by_case"}
                for a, s in data.items()
            },
        )


if __name__ == "__main__":
    if not __debug__:
        raise RuntimeError("Run without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "mode", choices=["run", "archive", "check"], default="check", nargs="?"
    )
    mode = parser.parse_args().mode
    if mode == "run":
        run()
    else:
        check(mode == "archive")
