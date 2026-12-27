"""Measure state quality, downstream correctness, and their conjunction separately."""

from collections import Counter, defaultdict
from itertools import product

from session import verify_rows
from systems import VIEWS, actual, bit, delta
from transfer import (
    BLOCKS,
    WRITERS,
    advance,
    initial,
    probes,
    read_plan,
    resolve,
    updates,
)


def reconstruct(rows):
    histories = initial()
    by_id = {r["id"]: r["answer"] for r in rows}
    snapshots = {}
    waves = {}
    for s in (1, 2):
        waves[f"edit{s}"] = updates(s, histories)
        snapshots.update(advance(s, histories, by_id))
    waves["read"], labels = read_plan(snapshots)
    verify_rows([j for wave in waves.values() for j in wave], rows)
    return waves, snapshots, labels


def edit_score(old, new, snapshot, answer):
    before, after = snapshot["before"], snapshot["after"]
    changes = delta(old, new)
    route_only = {k for k in new if k not in changes and old[k] != new[k]}
    keep = set(new) - changes - route_only
    edited = {k for k in before if after[k] != before[k]}
    required = {k for k in before if before[k] != new[k]}
    verified = {k for k in edited if after[k] == new[k]}
    fresh = verified & changes
    ok = set(new) - delta(new, after)
    by_flag = Counter("on" if bit(new[k]) else "off" for k in fresh)
    return {
        "changes": len(changes),
        "verified": len(fresh),
        "off_to_on": by_flag["on"],
        "on_to_off": by_flag["off"],
        "new_flags_correct": len(ok & changes),
        "correct_by_coincidence": len((ok & changes) - edited),
        "route_only": len(route_only),
        "route_repaired": len(route_only & verified),
        "intact_expected": len(keep),
        "damaged_intact": sum(before[k] == new[k] != after[k] for k in keep),
        "wrong_entry": len(required),
        "fixed": len(verified),
        "bad_new_edits": len(edited - verified),
        "damaged": len(edited - required),
        "invalid": len(snapshot["invalid"]),
        "resubmitted": len(answer.keys() - edited - set(snapshot["invalid"]))
        if isinstance(answer, dict)
        else 0,
        "locations": len(new),
        "flags_right": len(ok),
        "state_right": sum(after[k] == new[k] for k in new),
        "snapshot_exact": int(after == new),
    }, fresh


def read_score(domain, stage, saved, submitted, repaired=None):
    new = actual(domain, stage)
    changed = delta(actual(domain, stage - 1), new)
    bad = delta(saved, new)
    answers = submitted if isinstance(submitted, dict) else {}
    scores = Counter(
        {
            k: 0
            for k in (
                "total",
                "label",
                "ordered_ids",
                "exact",
                "sensitive",
                "sensitive_exact",
                "stable_exact",
                "faithful",
                "one_wrong_input",
                "two_wrong_inputs",
                "one_wrong_followed",
                "correct_inputs",
                "errors_despite_correct_inputs",
                "wrong_inputs_but_correct",
            )
        }
    )
    if repaired is not None:
        scores.update({"joint": 0, "joint_both_flags": 0})
    failures = []
    correct = set()
    for q, pair in probes(domain, stage).items():
        answer = answers.get(q)
        fields = answer.split("/") if isinstance(answer, str) else [""]
        goal = resolve(pair, new)
        seen = resolve(pair, saved)
        ok = goal == answer
        faithful = seen == answer
        mistake_count = len(set(pair) & bad)
        shift = set(pair) & changed
        sensitive = len(shift) == 1
        if ok:
            correct.add(q)
        else:
            failures.append(q)
        scores["total"] += 1
        scores["label"] += int(fields[0] == goal.split("/")[0])
        scores["ordered_ids"] += int(fields[1:] == list(pair))
        scores["exact"] += int(ok)
        scores["faithful"] += int(faithful)
        scores["one_wrong_input"] += int(mistake_count == 1)
        scores["two_wrong_inputs"] += int(mistake_count == 2)
        scores["one_wrong_followed"] += int(mistake_count == 1 and faithful)
        scores["correct_inputs"] += int(mistake_count == 0)
        scores["errors_despite_correct_inputs"] += int(mistake_count == 0 and not ok)
        scores["wrong_inputs_but_correct"] += int(mistake_count > 0 and ok)
        if sensitive:
            scores["sensitive"] += 1
            scores["sensitive_exact"] += int(ok)
            if repaired is not None:
                joint = ok and shift <= repaired
                scores["joint"] += int(joint)
                scores["joint_both_flags"] += int(joint and not mistake_count)
        else:
            scores["stable_exact"] += int(ok)
    return dict(scores), failures, correct


def paired(left, right, keys):
    return {
        "n": len(keys),
        "both": len(left & right),
        "left_only": len(left - right),
        "right_only": len(right - left),
        "neither": len(set(keys) - left - right),
    }


def score(rows):
    _, snapshots, labels = reconstruct(rows)
    answers = {r["id"]: r["answer"] for r in rows}
    state = defaultdict(Counter)
    readers = defaultdict(Counter)
    contrasts = defaultdict(Counter)
    blocks = {}
    for d, s in BLOCKS:
        block = f"{d}-{s}"
        new, old = actual(d, s), actual(d, s - 1)
        cells, updates_by_view, missed = {}, {}, {}
        fresh, correct = {}, {}
        given = {"gold": new, "last": old, "source": new}
        for w in VIEWS:
            tag = block + "-" + w
            snapshot = snapshots[tag]
            stats, fresh[w] = edit_score(old, new, snapshot, answers[tag])
            state[w].update(stats)
            updates_by_view[w] = stats
            given[w] = snapshot["after"]
        for w, v in [*product(WRITERS, VIEWS), ("source", "code")]:
            cell = w + "-" + v
            row_id = labels[block + "-" + cell]
            stats, failed, correct[cell] = read_score(
                d, s, given[w], answers[row_id], fresh.get(w)
            )
            cells[cell] = stats
            readers[cell].update(stats)
            if failed:
                missed[cell] = failed
        for a, b in [("G", "E"), ("E", "T"), ("G", "T")]:
            contrasts[f"edit {a} vs {b}"].update(
                paired(fresh[a], fresh[b], delta(new, old))
            )
            for w in WRITERS:
                contrasts[f"read {a} vs {b} from {w}"].update(
                    paired(correct[w + "-" + a], correct[w + "-" + b], probes(d, s))
                )
        for v in VIEWS:
            contrasts[f"gold vs last as {v}"].update(
                paired(correct["gold-" + v], correct["last-" + v], probes(d, s))
            )
        blocks[block] = {
            "maintenance": updates_by_view,
            "reads": cells,
            "missed": missed,
        }
    return {
        "maintenance": dict(state),
        "reads": dict(readers),
        "pairs": dict(contrasts),
        "blocks": blocks,
        "logical_reads": len(labels),
        "distinct_reads": len(set(labels.values())),
    }
