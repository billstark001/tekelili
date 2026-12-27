"""Two sealed waves per model. The new operator never sees the writer conversation."""

import subprocess
import sys

import materials
import scenario
import score_formats
from scenario import HERE

sys.path.append(str(HERE.parent / "stability"))
import study
from study import session

study.LAB = HERE.parents[1] / "target/formats-lab"
FILES = [
    "../transfer/paths.py",
    *(
        "../formats/" + k
        for k in (
            "paired.py",
            "materials.py",
            "scenario.py",
            "score_formats.py",
            "graphstore.py",
            "notes/0.md",
            "notes/1.md",
            "notes/2.md",
            "notes/3.md",
        )
    ),
]


def sizes(jobs):
    counts = {j["id"]: study.measure(j["prompt"]) for j in jobs}
    assert len(counts) == len(jobs)
    for k, n in counts.items():
        if k.endswith("-C"):
            assert n == counts[k[:-1] + "X"], (k, n, counts[k[:-1] + "X"])
    return counts


def design(cases, jobs):
    assert len(cases) == 12 and len(jobs) == 60
    assert materials.ORIGIN == score_formats.SAVED_BY
    assert sum(len(c["after"]) for c in cases) == 105
    for c in cases:
        assert (
            sum(
                scenario.winner(c["after"], p) != scenario.winner(c["before"], p)
                for p in c["queries"]
            )
            == 4
        )
    return {
        "fixtures": session.digest(cases),
        "tkll": subprocess.check_output(["tkll", "--version"], text=True).strip(),
        "scope": "Four synthetic services, three independent live migrations per service. All see identical executable current code. Sol primary, Luna replication. No agent tools.",
        "writer": "A code alone, B independently authored Markdown, C tkll reverse expansion as directed edges, D full Markdown export, X Markdown export of C subset. Same prior delays, historical topology and policy in all backing records. Rebuild every live delay from the current code.",
        "reader": "New release priority contests, four changed and four unchanged per patch. A retains no state, B reads B, C/D/X all read the same C-maintained state. F reads D's own state as full Markdown. Reuse only byte-identical D/F prompts within a case.",
        "primary": "Exact first-wave integer delays, then exact winning output per contest. Pair C with A, B, D, X. Compare X and D for query selection, C and X for notation. Check signs across services and patch blocks.",
        "secondary": "Changed vs unchanged outcomes. Require correct winner plus its two-hop ticket separately for documented arms only. Measure both stored values and winner, adherence to wrong saved decisions, and D vs F maintenance origin. No pooling across models or treating items as independent.",
        "edits": "Accept exact integer delay values within 0..len(prior edges)+1 on existing keys. Retain prior values for missing/invalid fields. No retries on model errors.",
        "writer_tokens": sizes(jobs),
    }


def deduplicate(jobs):
    unique = {}
    mapping = {}
    for j in jobs:
        key = (j["id"].split("-r-")[0], j["prompt"])
        dest = unique.setdefault(key, j)
        if dest != j:
            assert j["id"].endswith("-F") and dest["id"] == j["id"][:-1] + "D"
        mapping[j["id"]] = dest["id"]
    return list(unique.values()), mapping


def replay(cases, first, wave):
    submitted = wave("writers", first)
    states = materials.maintain(cases, submitted)
    logical = materials.readers(cases, states)
    jobs, mapping = deduplicate(logical)
    sizes_2 = sizes(logical)
    observed = wave("readers", jobs)
    answers = {**submitted, **{k: observed[v] for k, v in mapping.items()}}
    manifest = {"states": states, "reader_mapping": mapping, "reader_tokens": sizes_2}
    return manifest, score_formats.score(cases, answers, states)


def main():
    model = study.parse_model()
    cases = scenario.cases()
    first = materials.writers(cases)
    folder = study.start(model, "paired", FILES, design(cases, first))
    rows = []

    def wave(label, jobs):
        batch = study.run(folder, label, jobs)
        rows.extend(batch)
        return {r["id"]: r["answer"] for r in batch}

    manifest, scores = replay(cases, first, wave)
    study.freeze(folder / "manifest.json", manifest)
    study.freeze(folder / "metrics.json", scores)
    study.finish(folder, rows)


if __name__ == "__main__":
    main()
