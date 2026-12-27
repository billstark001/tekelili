"""Validate independent Sol/Luna histories and compare fixed exposures against Astra."""

import argparse
import shutil
import tempfile
from collections import Counter
from pathlib import Path

from replay import inspect_run, load_rows
from replicate import MODELS, PANELS, REPLICAS, receipt
from session import HERE, LAB, MODEL, read, save

BASE = HERE / "results"


def fixed_packets(folder):
    """Reader identities depend on prompt content. Compare by source and logical role."""
    rows = {r["id"]: r["input"] for r in load_rows(folder)}
    if folder.name != "history-01":
        return rows
    assignment = read(folder / "assignments.json")
    inputs = {
        job: code
        for job, code in rows.items()
        if "-1-" in job and not job.startswith("read-")
    }
    for key, job in assignment.items():
        if key.split("-")[2] in {"gold", "last", "source"}:
            inputs[key] = rows[job]
    assert len(inputs) == 34
    return inputs


def validate_panel(base, model, panel, full=False, raw=False):
    folder = base / panel
    original = BASE / panel
    spec = read(folder / "protocol.json")
    reference = read(original / "protocol.json")
    # Keep the Astra runtime snapshot, differing only in model, run metadata and
    # the preexisting provenance of the intentionally replayed ownership defect.
    exclude = {"model", "revision", "started_utc"}
    if panel == "ownership-01":
        exclude.add("selection")
        assert spec["selection"].startswith("Fixed replay")
    assert spec.keys() == reference.keys()
    assert {k: spec[k] for k in spec.keys() - exclude} == {
        k: reference[k] for k in reference.keys() - exclude
    }
    assert read(base / (panel + ".plan.json")) == receipt(model, panel)
    output, extra = inspect_run(folder, full, raw, expected_model=model)
    assert fixed_packets(folder) == fixed_packets(original)
    if not raw:
        assert output == read(folder / "metrics.json")
    return output, extra


def export(model):
    source = LAB / model
    dest = REPLICAS / model
    assert not dest.exists(), dest
    REPLICAS.mkdir(exist_ok=True)
    with tempfile.TemporaryDirectory(dir=REPLICAS) as temporary:
        archive = Path(temporary)
        for panel in PANELS:
            metrics, extra = validate_panel(source, model, panel, True, True)
            (archive / panel).mkdir()
            shutil.copyfile(
                source / (panel + ".plan.json"), archive / (panel + ".plan.json")
            )
            for f in ("protocol.json", "complete.json", "sessions.jsonl", *extra):
                shutil.copyfile(source / panel / f, archive / panel / f)
            save(archive / panel / "metrics.json", metrics)
            validate_panel(archive, model, panel)
        archive.rename(dest)


def verify(models=MODELS, full=False):
    threads = set()
    report = {}
    for model in (MODEL, *models):
        folder = BASE if model == MODEL else REPLICAS / model
        totals = Counter()
        for panel in PANELS:
            if model == MODEL:
                result, _ = inspect_run(folder / panel, full)
            else:
                result, _ = validate_panel(folder, model, panel, full)
            totals.update(result["usage"])
            batch = {r["thread"] for r in load_rows(folder / panel)}
            assert threads.isdisjoint(batch)
            threads.update(batch)
        report[model] = dict(totals)
    return report


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Audits require assertions")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--full",
        action="store_true",
        help="Re-execute the code, graph and length checks",
    )
    parser.add_argument(
        "--export",
        choices=MODELS,
        help="Audit a new local batch including private event streams, then archive",
    )
    args = parser.parse_args()
    if args.export:
        export(args.export)
    for name, totals in verify(
        (args.export,) if args.export else MODELS, args.full
    ).items():
        print(name, totals)
