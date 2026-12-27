"""Secondary checks on sealed sessions. Does a correct record reach a correct answer?"""

import argparse
import json
from collections import Counter
from pathlib import Path

from audit import PAIR_LABELS, verify
from fixtures import CASES
from handoff import CLAIMS
from records import BUDGETS, POLICIES, lookup


def inheritance(rows):
    reads = {r["session"]: r for r in rows if r["kind"] == "read"}
    pairs = Counter()
    outcomes = Counter()
    token_gaps = Counter()
    by_claim = {k: Counter() for k in CLAIMS}
    for update in rows:
        if update["kind"] != "update":
            continue
        a = reads[update["session"] + "-as-text"]
        b = reads[update["session"] + "-as-edges"]
        assert a["snapshot"] == b["snapshot"] == update["snapshot"]
        token_gaps[b["turns"][0]["prompt_tokens"] - a["turns"][0]["prompt_tokens"]] += 1
        for claim in CLAIMS:
            correct = tuple(claim in r["scores"]["correct"] for r in (a, b))
            pairs[PAIR_LABELS[correct]] += 1
            saved = "wrong" if claim in update["scores"]["wrong"] else "correct"
            for right in correct:
                result = "correct" if right else "wrong"
                outcomes[f"record_{saved}_reader_{result}"] += 1
                by_claim[claim][result] += 1
    return {
        "paired_reads": pairs,
        "reader_token_gap_histogram": token_gaps,
        "record_vs_reader": outcomes,
        "reader_by_claim": by_claim,
    }


def retrieval(rows, protocol):
    reach = {}
    for task, (symbol, _) in CASES.items():
        reach[task] = {}
        for method in ["find", "incoming", "outgoing"]:
            ids = lookup(protocol["index"], method, symbol)
            reach[task][method] = {
                "records": len(ids),
                "policy_rank": ids.index(task) + 1,
            }
    groups = {}
    for budget in BUDGETS:
        for arms in (("T1", "G1"), ("T2", "G2")):
            examples = [r for r in rows if r["budget"] == budget and r["arm"] in arms]
            ids = [q for r in examples for q in r["queries"]]
            exposed = [r for r in examples if r["scores"]["visible"]]
            groups[f"{budget} {'+'.join(arms)}"] = {
                "sessions": len(examples),
                "actions": Counter(
                    q["request"].get("action") if q["valid"] else "invalid" for q in ids
                ),
                "repeat_records": sum(
                    len(r["ids"]) - len(set(r["ids"])) for r in examples
                ),
                "policy_shown": len(exposed),
                "correct_ticket": sum(
                    str(r["submitted"].get("ticket")).upper() == POLICIES[r["task"]][2]
                    for r in exposed
                ),
                "correct_team_and_ticket": sum(
                    r["scores"]["decision"] for r in exposed
                ),
            }
    return {"full_symbol_lookup": reach, "observed_search": groups}


def diagnostics(path):
    rows, protocol = verify(path)
    return (
        inheritance(rows)
        if protocol["study"] == "handoff"
        else retrieval(rows, protocol)
    )


if __name__ == "__main__":
    if not __debug__:
        raise SystemExit("Audit checks require Python without -O")
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("archive", type=Path, nargs="+")
    args = parser.parse_args()
    print(json.dumps({str(p): diagnostics(p) for p in args.archive}, indent=2))
