"""Exploratory Luna readers. Hold completed handoffs fixed, expose a searchable view."""

import sys

import audit_field as audit
import run_field as runner
from run_field import io, w

MODEL = "gpt-6-luna"
PATH = runner.LAB / MODEL
FOLDER = PATH / "searchable"
HINT = (
    " The same records are also exported to handoff.md. "
    "You may open or search this synchronized Markdown view."
)


def plan(projects, base):
    prior = audit.read_sessions(base)
    authors = [r for r in prior if "-write-" in r["id"]]
    assert len(authors) == 63
    writers = {r["id"]: r["answer"] for r in authors}
    jobs, aliases = runner.readers(projects, writers)
    mapping = {k: v for k, v in aliases.items() if k[-1] in "CVU"}
    assert len(mapping) == 27
    by_case = {p.case["id"]: p for p in projects}
    orig = {r["id"]: r for r in prior}
    selected = []
    for job in jobs:
        label = job["id"]
        if label not in mapping:
            continue
        assert runner.fingerprint(job).items() <= orig[label].items()
        case, rep, _, arm = label.split("-")
        p = by_case[case]
        owner = "V" if arm == "U" else arm
        state = w.snapshot(p, arm, writers[w.name(p, int(rep), owner)])
        graph, md = w.memory.update(p.case, p.files, p.graph, state)
        assert graph == job["extra"][".tekelili/graph.json"]
        assert job["prompt"].count("or raw files.") == 1
        selected.append(
            {
                **job,
                "prompt": job["prompt"].replace(
                    "or raw files.", "or raw files." + HINT
                ),
                "extra": {**job["extra"], "handoff.md": md.encode()},
            }
        )
    assert set(mapping.values()) == {j["id"] for j in selected}
    protocol = {
        "parent": io.read(base / "complete.json"),
        "code": runner.sha((w.HERE / "search_view.py").read_bytes()),
        "model": MODEL,
        "hint": HINT,
        "status": "Post-hoc access diagnostic after main answers. No Sol effect estimated: its V and U are identical.",
        "design": "All 9 C, 9 V and 6 distinct U readers. Same Luna drafts, graph, source, question order, and CLI settings. Also provide a searchable export of exactly that graph. No instructions to retrieve it. Reuse the 3 V=U reads as in the primary experiment.",
        "comparisons": "Report records actually returned, all and changed new-question accuracy, paired by repository. V-U within this access mode isolates publication. V-C is the workflow contrast. Compare each arm against its original graph-only read. Never pool with primary sessions.",
    }
    return selected, mapping, protocol


def main():
    if not __debug__:
        raise RuntimeError("Assertions required")
    assert not (FOLDER / "complete.json").exists()
    projects = [w.build(m) for m in w.MODULES]
    spec = io.read(PATH / "protocol.json")
    assert all(spec[k] == v for k, v in runner.design(MODEL, projects).items())
    jobs, mapping, protocol = plan(projects, PATH)
    FOLDER.mkdir(exist_ok=True)
    runner.freeze(FOLDER / "protocol.json", protocol)
    runner.freeze(FOLDER / "mapping.json", mapping)
    rows = runner.wave(FOLDER, "search", jobs, MODEL)
    io.finish(FOLDER, rows)
    print(MODEL, "searchable readers", len(rows))


if __name__ == "__main__":
    if sys.argv[1:] != ["--run"]:
        raise SystemExit("Use --run to start additional model calls.")
    main()
