"""Independent version chains ending at the same release and crossed final readers."""

import releases as rel
import study
from study import session


def views(model):
    return "TEG" if model == study.SOL else "EG"


def design(model):
    data = [rel.fixture(r) for r in rel.REPS]
    sizes = {"writer": set(), "reader": set()}
    for f in data:
        rel.verify(f)
        for view in "TEG":
            for v in range(1, 6):
                sizes["writer"].add(
                    study.measure(rel.writer(f, f["truth"][v - 1], view, v))
                )
            sizes["reader"].add(study.measure(rel.reader(f, f["truth"][5], view)))
    assert all(len(group) == 1 for group in sizes.values())
    return {
        "views": views(model),
        "fixture_hash": session.digest(data),
        "token_counts": {k: next(iter(values)) for k, values in sizes.items()},
        "design": "Depth four. 24 unreachable relations. Three relabelings, three independent suffixes v4/v2/v0 to v5 starting at truth. Fresh writer at every update. Keep valid memo/handler assignments, no other edits, never repair errors.",
        "readers": "Cross each final snapshot with every reading view. Deduplicate identical prompts only for readers within model and repeat, including gold controls. All client queries score exact string matches.",
        "primary": "Sol. Stored v5 handler and joint (correctly stored AND correct downstream prediction averaged over E and G readers) for all 32 memos. Paired G-E by history and repeat.",
        "secondary": "Active fixes on the eight affected memos per wave, damage on unchanged, faithful use, reader-only gold, T notation check on Sol, Luna replication.",
        "stability": "Look for positive paired effects across all three repeats and more than one difficulty, checking leave-one-repeat-out. Ties are not gains. Repeated memos, questions and shared reads are dependent.",
    }


def histories(model, wave):
    graphs = {rep: rel.fixture(rep) for rep in rel.REPS}
    chains = {
        f"h{h}-r{rep}-{w}": {
            "history": h,
            "rep": rep,
            "writer": w,
            "states": [g["truth"][5 - h]],
            "edits": [],
        }
        for h in rel.HISTORIES
        for rep, g in graphs.items()
        for w in views(model)
    }
    for version in range(1, 6):
        jobs = []
        for name, c in chains.items():
            if version <= 5 - c["history"]:
                continue
            g = graphs[c["rep"]]
            prompt = rel.writer(g, c["states"][-1], c["writer"], version)
            jobs.append({"id": f"{name}-v{version}", "prompt": prompt})
        answers = wave(f"v{version}", jobs)
        for job in jobs:
            c = chains[job["id"].rsplit("-", 1)[0]]
            next_state, edits = rel.apply(c["states"][-1], answers[job["id"]])
            c["states"].append(next_state)
            c["edits"].append(edits)

    snapshots = {f"gold-r{r}": (r, g["truth"][5]) for r, g in graphs.items()}
    for name, c in chains.items():
        assert len(c["states"]) == c["history"] + 1
        snapshots[name] = (c["rep"], c["states"][-1])
    jobs, mapping, seen = [], {}, {}
    for name, (rep, state) in snapshots.items():
        mapping[name] = {}
        for view in views(model):
            prompt = rel.reader(graphs[rep], state, view)
            key = (rep, prompt)
            if key not in seen:
                jid = f"read-{name}-{view}"
                seen[key] = jid
                jobs.append({"id": jid, "prompt": prompt})
            mapping[name][view] = seen[key]
    wave("read", jobs)
    return {"chains": chains, "readers": mapping}


def observations(replay, answers):
    graphs = {rep: rel.fixture(rep) for rep in rel.REPS}
    records, controls = [], []

    def readings(name, g, rep, state):
        for q, (m, _, tag) in g["queries"].items():
            rules = g["by_class"][tag]
            gold = rules[g["truth"][5][m]]
            expected = rules[state[m]]
            reads = {}
            for view, jid in replay["readers"][name].items():
                answer = (answers[jid] or {}).get(q)
                reads[view] = {
                    "correct": answer == gold,
                    "faithful": answer == expected,
                }
            yield {"rep": rep, "memo": m, "reads": reads}

    for r, g in graphs.items():
        controls.extend(readings(f"gold-r{r}", g, r, g["truth"][5]))
    for name, c in replay["chains"].items():
        rep, h = c["rep"], c["history"]
        g = graphs[rep]
        truth = g["truth"]
        for row in readings(name, g, rep, c["states"][-1]):
            m = row["memo"]
            changed = [v for v in range(1, 6) if truth[v][m] != truth[v - 1][m]]
            updates = fixed = damaged = 0
            for i, edits in enumerate(c["edits"]):
                v = i + 6 - h
                if v in changed:
                    updates += 1
                    fixed += int(edits.get(m) == truth[v][m])
                elif (
                    c["states"][i][m] == truth[v][m]
                    and c["states"][i + 1][m] != truth[v][m]
                ):
                    damaged += 1
            records.append(
                {
                    **row,
                    "writer": c["writer"],
                    "history": h,
                    "last": max(changed, default=0),
                    "stored": c["states"][-1][m] == truth[5][m],
                    "updates": updates,
                    "fixed": fixed,
                    "damaged": damaged,
                    "unaffected": h - updates,
                }
            )
    return records, controls


def main():
    model = study.parse_model()
    path = study.start(
        model,
        "history",
        ["history.py", "releases.py", "history_stats.py"],
        design(model),
    )
    rows = []

    def wave(label, jobs):
        batch = study.run(path, label, jobs)
        rows.extend(batch)
        return {r["id"]: r["answer"] for r in batch}

    replay = histories(model, wave)
    study.freeze(path / "snapshots.json", replay)
    study.finish(path, rows)


if __name__ == "__main__":
    main()
