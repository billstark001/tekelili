"""Report primary counts and post-hoc checks directly from the sealed materials."""

from collections import Counter

import audit_field as audit
from run_field import LIMITS, io, w


def sensitivity(path):
    trace = io.read(path / "retrieval.json")
    data = io.read(path / "protocol.json")["cases"]
    aliases = io.read(path / "reader_mapping.json") | io.read(
        path / "matched/mapping.json"
    )
    items = io.read(path / "items.json")
    result = {}
    for arm in w.READ + "X":
        out = Counter()
        for row in items:
            if row["arm"] != arm:
                continue
            c = data[row["case"]]
            item = next(r for r in c["records"] if r["id"] == row["id"])
            base = f"{c['id']}-{row['rep']}-"
            write = base + "write-" + {"X": "C", "U": "V"}.get(arm, arm)
            read = aliases[base + "read-" + arm]
            q = w.order_keys(c, row["rep"])[item["id"]]
            for key, target, field, gold in (
                ("writer", write, item["id"], item["after"]),
                ("reader", read, q, item["reader_after"]),
            ):
                extra = trace[target].get("relaxed", {}).get(field) == w.verdict(gold)
                out[key] += int(row[key] or extra)
                out["changed_" + key] += int(row["changed"] and (row[key] or extra))
                out["recovered_" + key] += int(extra)
        result[arm] = dict(out)
    return result


def summary(path):
    m = io.read(path / "metrics.json")
    activity = io.read(path / "activity.json")
    recover = sensitivity(path)
    report = {}
    cols = [
        "writer",
        "changed_writer",
        "cited",
        "supported",
        "kept",
        "stored",
        "wrong_kept",
        "reader",
        "changed_reader",
        "joint",
        "changed_joint",
        "supported_joint",
    ]
    for arm in "ABCDIVPUX":
        a = m["overall"]["arms"].get(arm)
        if arm == "X":
            x = m["matched_export"]
            a = {
                **m["overall"]["arms"]["C"],
                "reader": {"hits": x["C-X"]["all"]["right"]},
                "changed_reader": {"hits": x["C-X"]["changed"]["right"]},
                "joint": {"hits": x["X-MD-from-graph"]["joint"]},
                "changed_joint": {"hits": x["X-MD-from-graph"]["changed_joint"]},
            }
            del a["supported_joint"]
        report[arm] = {key: a.get(key, {}).get("hits") for key in cols}
    return {"n": activity["sessions"], "counts": report, "sensitivity": recover}


def show(path):
    data = summary(path)
    print(path.name, data["n"])
    print("arm", " ".join(data["counts"]["A"]))
    for a, cell in data["counts"].items():
        print(a, *cell.values())
    print("post-hoc literal recovery, original published claims kept intact")
    for k, v in data["sensitivity"].items():
        if v["recovered_reader"] or v["recovered_writer"]:
            print(k, v)
    scores = io.read(path / "metrics.json")
    for tag in ("I-C", "V-I", "V-C", "V-P", "V-U", "P-D", "C-D", "C-B", "C-A"):
        a, b = tag.split("-")
        print(tag, end=" ")
        for measure in (
            "changed_writer",
            "changed_reader",
            "supported",
            "changed_joint",
        ):

            def diff(d, a=a, b=b, measure=measure):
                return d["arms"][a][measure]["hits"] - d["arms"][b][measure]["hits"]

            if measure not in scores["overall"]["arms"][b]:
                continue
            print(
                measure,
                diff(scores["overall"]),
                [diff(scores["by_case"][k]) for k in ("pe", "md", "ts")],
                end=" ",
            )
        print()
    for key, g in scores["diagnostic"]["V-U"].items():
        print(key, g["all"])
    print("reader mapping", scores["diagnostic"]["shared_readers"])
    for k, v in io.read(path / "activity.json")["retrieval"].items():
        print(
            k,
            *(
                v[field]
                for field in (
                    "n",
                    "shell",
                    "material",
                    "any_tkll",
                    "status",
                    "expand",
                    "over_budget",
                )
            ),
        )


if __name__ == "__main__":
    for model in LIMITS:
        show(audit.RESULTS / model)
