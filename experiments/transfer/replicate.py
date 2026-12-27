"""Start an isolated repetition of one frozen panel on an explicitly named model."""

import argparse
import subprocess
import time

import controls
import ownership
import session
import transfer
from session import HERE, LAB, digest, read, save

MODELS = ("gpt-6-sol", "gpt-6-luna")
PANELS = ("controls-01", "history-01", "ownership-01")
REPLICAS = HERE / "replicas"


def validate_base(panel):
    spec = read(HERE / "results" / panel / "protocol.json")
    for name, hashcode in spec["files"].items():
        assert digest((HERE / name).read_text()) == hashcode
    assert (
        spec["cli"]
        == subprocess.check_output(["codex", "--version"], text=True).strip()
    )
    return spec


def receipt(model, panel):
    return {
        "model": model,
        "panel": panel,
        "base_protocol": digest(read(HERE / "results" / panel / "protocol.json")),
        "runner": digest((HERE / "replicate.py").read_text()),
        "endpoint": "Same joint and secondary metrics, per model. No pooling across versions or repeated inputs.",
        "fixed_inputs": "Direct, edit1, source, gold, last and ownership use identical task inputs to Astra.",
        "evolving_inputs": "Each writer inherits only that model's own snapshots. Deduplicate identical read inputs within model and release.",
        "fixed_defect": "ownership-01 replays the Astra jobs-2-G omission, regardless of this model's output.",
    }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("model", choices=MODELS)
    parser.add_argument("panel", choices=PANELS)
    args = parser.parse_args()
    if not __debug__:
        raise SystemExit("Assertions required")
    spec = validate_base(args.panel)
    # A separate process per panel keeps the original module and archives intact.
    session.MODEL = args.model
    session.LAB = LAB / args.model
    session.LAB.mkdir(parents=True, exist_ok=True)
    save(session.LAB / (args.panel + ".plan.json"), receipt(args.model, args.panel))
    print(time.strftime("%FT%TZ", time.gmtime()), args.model, args.panel, flush=True)
    if args.panel == "controls-01":
        controls.main(args.panel)
    elif args.panel == "history-01":
        transfer.main(args.panel)
    else:
        jobs = ownership.plan()
        metadata = {
            k: spec[k]
            for k in ("stage", "origin", "comparison", "packets", "tokens_o200k_base")
        }
        metadata["selection"] = (
            "Fixed replay of the prior Astra omission, not selected from new responses."
        )
        assert digest(ownership.material()) == spec["packets"]
        assert {session.measure(j["prompt"]) for j in jobs} == {
            spec["tokens_o200k_base"]
        }
        d = session.begin(args.panel, metadata, ["systems.py", "ownership.py"])
        session.finish(d, session.wave(d, "ownership", jobs))


if __name__ == "__main__":
    main()
