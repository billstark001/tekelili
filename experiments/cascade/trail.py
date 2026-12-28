"""Render an offline record of each actual update, repair and final handoff."""

import argparse
import json
from pathlib import Path

from audit_cascade import RESULTS, io
from paths import HERE, LABELS
from tables import MODELS, NAMES


def model_view(base):
    tracks = {}
    trace = io.read(base / "retrieval.json")
    for h in io.read(base / "history.json"):
        name, arm, n, t = h["case"], h["arm"], h["rep"], h["step"]
        key = f"{name}-{arm}-{n}"
        out = tracks.setdefault(key, [])
        assert len(out) == t - 1

        def seen(phase, name=name, arm=arm, t=t, n=n):
            return trace.get(f"{name}{t}-{n}-{phase}-{arm}", {}).get("seen_ids", [])

        panel = {}
        for item, draft in h["draft"].items():
            saved = (h["saved"] or {}).get(item, {})
            entry = {
                "draft": draft["choice"],
                "ref": draft["ref"],
                "saved": saved.get("choice"),
                "returned": item in seen("write"),
            }
            if item in h["rejected"] and arm in "LGP":
                entry.update(
                    {
                        "fix": h["revised"][item]["choice"],
                        "ref2": h["revised"][item]["ref"],
                        "blind": h["review"][item]["choice"] if h["review"] else None,
                    }
                )
            for phase in ["read", "before", "export"]:
                if phase in h:
                    choice = h[phase][item]
                    entry[phase] = {
                        "choice": choice if choice in list("ABCD") else "UNKNOWN",
                        "returned": item in seen(phase),
                    }
            panel[item] = entry
        out.append(panel)
    assert len(tracks) == 63
    return tracks


def render(base):
    protocol = io.read(base / "gpt-6-sol/protocol.json")
    cases = {}
    for k, v in protocol["cases"].items():
        cases[k] = {
            "name": v["repo"],
            "intro": v["intro"],
            "records": [
                {**row, "label": LABELS[k][i][0]} for i, row in enumerate(v["records"])
            ],
            "versions": [
                {
                    "rev": version["rev"][:7],
                    "answers": version["answers"],
                    "reader": version["reader"],
                }
                for version in v["versions"]
            ],
            "depth": [
                {rid: d["depth"] for rid, d in item["impacts"].items()}
                for item in protocol["detector"][k]
            ],
        }
    all_data = {
        "cases": cases,
        "names": NAMES,
        "results": {m.split("-")[-1]: model_view(base / m) for m in MODELS},
    }
    payload = json.dumps(all_data, ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    return (HERE / "trail.template").read_text().replace("__TRAILS__", payload)


if __name__ == "__main__":
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("--results-dir", type=Path, default=RESULTS)
    p.add_argument("--out", type=Path, default=HERE / "trail.html")
    args = p.parse_args()
    args.out.write_text(render(args.results_dir))
