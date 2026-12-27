"""Secondary diagnostics. Do not replace the frozen exact scores."""

import json
import re
from collections import Counter

import controls
from comparison import ARCHIVES
from replay import load_rows
from score_history import edit_score, read_score, reconstruct, score
from systems import VIEWS, actual
from transfer import BLOCKS


def normalize(kind, value):
    if not isinstance(value, str):
        return None
    value = re.sub(r"\s+", "", value)
    if kind == "p":
        return value.removeprefix("Team")
    if kind == "h":
        return frozenset(value.split(","))
    return value


def relaxed(rows):
    reference = {c["id"]: c["gold"] for c in controls.inventory()}
    by_kind = {}
    for row in rows:
        task, view = row["id"].split("-")
        kind = task[0]
        answers = row["answer"] or {}
        score = by_kind.setdefault(
            kind + "-" + view, {"n": 0, "exact": 0, "relaxed": 0, "recovered": []}
        )
        for k, gold in reference[task].items():
            pred = answers.get(k)
            match = normalize(kind, pred) == normalize(kind, gold)
            score["n"] += 1
            score["exact"] += int(pred == gold)
            score["relaxed"] += int(match)
            if match and pred != gold:
                score["recovered"].append(task + "-" + k)
    return by_kind


def history_detail(rows):
    _, snapshots, labels = reconstruct(rows)
    index = {r["id"]: r for r in rows}
    by_writer = {}
    pooled = {}
    for view in VIEWS:
        systems = {}
        for d, stage in BLOCKS:
            job = f"{d}-{stage}-{view}"
            row = index[job]
            old, current = actual(d, stage - 1), actual(d, stage)
            edits, _ = edit_score(old, current, snapshots[job], row["answer"])
            reported = row["usage"].get("reasoning_output_tokens")
            bucket = (
                "unknown" if reported is None else ("positive" if reported else "zero")
            )
            usage = pooled.setdefault(bucket, Counter())
            usage.update(sessions=1, correct=edits["verified"], n=edits["changes"])
            total = systems.setdefault(d, Counter())
            total.update(
                verified=edits["verified"],
                required=edits["changes"],
                repaired_route=edits["route_repaired"],
                route_only=edits["route_only"],
                damaged=edits["damaged"],
                unchanged=edits["resubmitted"],
                empty=int(row["answer"] == {}),
                positive_meter=int(bucket == "positive"),
            )
        by_writer[view] = systems
    # Restrict to actual handoffs; do not pool the deliberate stale/gold controls.
    used = {ident for label, ident in labels.items() if label.split("-")[2] in VIEWS}
    totals = Counter()
    for ident in sorted(used):
        d, stage, w, _ = next(
            key.split("-")
            for key, v in labels.items()
            if v == ident and key.split("-")[2] in VIEWS
        )
        result, _, _ = read_score(
            d,
            int(stage),
            snapshots[f"{d}-{stage}-{w}"]["after"],
            index[ident]["answer"],
        )
        totals.update(result)
    return {
        "by_writer_and_system": by_writer,
        "by_reported_reasoning_usage": pooled,
        "distinct_maintained_readers": len(used),
        "distinct_maintained_questions": totals,
    }


def delimiters(value):
    """Accept only separator changes; never infer a missing label, ID or order."""
    if not isinstance(value, str):
        return value
    fields = re.fullmatch(
        r"\s*(MATCH|SPLIT)\s*[^\w\s]\s*(R\d{2})\s*[^\w\s]\s*(R\d{2})\s*", value
    )
    return "/".join(fields.groups()) if fields else value


def rescore_readers(rows):
    modified = []
    changes = {}
    for row in rows:
        if row["id"].startswith("read-") and isinstance(row["answer"], dict):
            new = {k: delimiters(v) for k, v in row["answer"].items()}
            if new != row["answer"]:
                changes[row["id"]] = sum(new[k] != v for k, v in row["answer"].items())
                row = {**row, "answer": new}
        modified.append(row)
    return {
        "altered_fields": changes,
        "reads": score(modified)["reads"],
        "distinct_maintained_questions": history_detail(modified)[
            "distinct_maintained_questions"
        ],
    }


def summary(base):
    rows = load_rows(base / "history-01")
    return {
        "format_diagnostic": relaxed(load_rows(base / "controls-01")),
        **history_detail(rows),
        "reader_delimiter_diagnostic": rescore_readers(rows),
    }


if __name__ == "__main__":
    print(
        json.dumps({model: summary(base) for model, base in ARCHIVES.items()}, indent=2)
    )
