"""Fixed delivery. Exact complete answer per query and paired answers across swaps."""

import sys

import bridge
import paths
import policy
from session import begin, digest, finish, measure, wave


def inventory():
    return [c for m in (policy, paths, bridge) for c in m.cases()]


def plan(cases):
    return [
        {"id": c["id"] + "-" + v, "prompt": c[v]}
        for c in cases
        for v in ("text", "graph")
        if v in c
    ]


def main(name):
    for m in (policy, paths, bridge):
        m.verify()
    cases = inventory()
    sizes = {
        c["id"]: {v: measure(c[v]) for v in ("text", "graph") if v in c} for c in cases
    }
    assert all(len(set(s.values())) == 1 for s in sizes.values())
    jobs = plan(cases)
    assert len(jobs) == 18
    protocol = {
        "stage": "controls",
        "oracle": digest(cases),
        "tokens_o200k_base": sizes,
        "primary": "Strict equality for each required string. Compare paired correctness per case.",
        "secondary": "Policy swaps: both versions correct separately for changed and fixed queries. For paths also report exact whole cases and per-question recall. Bridge sanity only.",
        "denominators": "Each arm: 4x8 policy, 4x4 cache impact. Bridge: 2x6 JS. No model retries for answer errors.",
    }
    directory = begin(
        name, protocol, ["controls.py", "paths.py", "policy.py", "bridge.py"]
    )
    finish(directory, wave(directory, "direct", jobs))


if __name__ == "__main__":
    main(sys.argv[1])
