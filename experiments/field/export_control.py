"""Additional control: a full Markdown export from the unassisted C writer."""

import sys

import run_field as runner
from run_field import io, w


def projects_plan(projects, writers):
    jobs = []
    mapping = {}
    for p in projects:
        for rep in w.REPS:
            author = w.name(p, rep, "C")
            src = w.snapshot(p, "C", writers[author])
            own = w.snapshot(p, "D", writers[w.name(p, rep, "D")])
            name = w.name(p, rep, "X", True)
            if src == own:
                mapping[name] = w.name(p, rep, "D", True)
            else:
                _, export = w.memory.update(p.case, p.files, p.graph, src)
                jobs.append(
                    {
                        "id": name,
                        "prompt": w.prompts(p, "D", rep, True),
                        "src": p.files,
                        "extra": {"handoff.md": export.encode()},
                    }
                )
                mapping[name] = name
    return jobs, mapping


def protocol(model, projects, rows):
    return {
        "base": runner.design(model, projects),
        "control": runner.sha((w.HERE / "export_control.py").read_bytes()),
        "writers": io.digest(rows),
        "purpose": "Secondary matched handoff only. Use the C writer unchanged. Present its full export to a fresh reader with the D prompt. Share the existing D read when both saved states are identical. No selection by correctness.",
    }


def main(model):
    if not __debug__:
        raise SystemExit("Do not disable assertions")
    path = runner.LAB / model
    projects = [w.build(m) for m in w.MODULES]
    first = w.jobs(projects)
    rows = [io.read(path / j["id"] / "sealed.json") for j in first]
    for j, r in zip(first, rows, strict=True):
        assert runner.fingerprint(j).items() <= r.items()
    jobs, mapping = projects_plan(projects, {r["id"]: r["answer"] for r in rows})
    out = path / "matched"
    out.mkdir(exist_ok=True)
    assert not (out / "complete.json").exists()
    runner.freeze(out / "protocol.json", protocol(model, projects, rows))
    runner.freeze(out / "mapping.json", mapping)
    result = runner.wave(out, "exports", jobs, model)
    io.finish(out, result)
    print(model, "paired export readers", len(result))


if __name__ == "__main__":
    main(sys.argv[1])
