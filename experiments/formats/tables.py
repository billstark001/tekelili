"""Print the main and exploratory contrasts directly from the archived answers."""

from collections import Counter

from paired import HERE, materials, scenario, session, study


def audit_choices(cases, model):
    folder = HERE / "results" / model
    rows = {r["id"]: r for r in study.load_rows(folder)}
    manifest = session.read(folder / "manifest.json")
    scores = session.read(folder / "metrics.json")["overall"]
    counts = {}
    positive = {}
    for arm in materials.READERS:
        table = Counter()
        positive[arm] = set()
        for c in cases:
            name = c["id"]
            row = rows[manifest["reader_mapping"][f"{name}-r-{arm}"]]
            if row["usage"].get("reasoning_output_tokens", 0) > 0:
                positive[arm].add(name)
            answer = row["answer"] or {}
            for i, pair in enumerate(c["queries"], 1):
                pick = answer.get(f"q{i}")
                ticket = answer.get(f"p{i}")
                table["valid"] += int(pick in pair)
                truth = scenario.winner(c["after"], pair)
                table["correct"] += int(pick == truth)
                if arm == "A":
                    table["unknown"] += int(ticket == "UNKNOWN")
                    continue
                table["ticket_for_chosen"] += int(
                    pick in pair and ticket == c["tickets"].get(pick)
                )
                state = manifest["states"][f"{name}-w-{materials.ORIGIN[arm]}"]
                predicted = scenario.winner(state, pair)
                if predicted != truth:
                    table["wrong_in_handoff"] += 1
                    table["overrode_correctly"] += int(pick == truth)
                elif pick != truth:
                    table["lost_correct_choice"] += 1
        assert table["correct"] == scores["reader"][arm]["winner"]["hits"]
        counts[arm] = dict(table)
    by_case = session.read(folder / "metrics.json")["by_case"]
    for tag in (True, False):
        ids = [k for k in by_case if (k in positive["X"]) == tag]
        print(
            "CLI positive reasoning count for X",
            tag,
            len(ids),
            "cases",
            {
                a: sum(by_case[k]["reader"][a]["winner"]["hits"] for k in ids)
                for a in "CX"
            },
        )
    return counts


if __name__ == "__main__":
    cases = scenario.cases()
    for model in study.MODELS:
        print(model)
        for arm, counts in audit_choices(cases, model).items():
            print(arm, counts)
