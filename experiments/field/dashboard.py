"""Create a self-contained comparison of the paired repository runs."""

import json
from collections import defaultdict

import audit_field
from run_field import LIMITS, io, w


def matrix(rows):
    out = defaultdict(dict)
    for r in rows:
        arm = r["arm"]
        k = f"{r['case']}{r['rep']}"
        cell = out[arm].setdefault(k, [0] * 7)
        ok = r["writer"]
        read = r["reader"]
        joint = read and r["stored"]
        indicators = (
            r["changed"] and ok,
            r["changed"] and read,
            r["changed"] and joint,
            ok,
            read,
            joint,
            ok and r["grounded"],
        )
        for j, val in enumerate(indicators):
            cell[j] += int(val)
    assert len(out) == 9 and all(len(g) == 9 for g in out.values())
    return dict(out)


def render():
    data = {m: matrix(io.read(audit_field.RESULTS / m / "items.json")) for m in LIMITS}
    template = (w.HERE / "view.template").read_text()
    return template.replace("__DATA__", json.dumps(data, separators=(",", ":")))


if __name__ == "__main__":
    (w.HERE / "compare.html").write_text(render())
