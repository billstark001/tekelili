"""One historical inventory. Both forms use the same precomputed search and link indexes."""

import hashlib
import json
import tempfile
from pathlib import Path

from engine import js
from fixtures import BASE, CASES, HEAD, LAYOUT, PATCHES, RA, block, run, source

COMPONENTS = {
    "Canvas": "AnnotationCanvas",
    "Viewer": "AnnotationViewer",
    "Dialog": "EditDialog",
    "Editor": "StyleEditor",
    "Presets": "StylePresetManagerDialog",
}
PATHS = {k: f"src/components/{v}.vue" for k, v in COMPONENTS.items()}
PATHS["layout"] = LAYOUT
# Subject, object, citation in the *previous* revision. Direct callers of common operations.
EDGES = {
    "R01": ("Canvas", "getSlotStyle", "Canvas", 176),
    "R02": ("Canvas", "getBoxRectPx", "Canvas", 160),
    "R03": ("Dialog", "getSlotStyle", "Dialog", 248),
    "R04": ("Canvas", "labelStyleToCSS", "Canvas", 181),
    "R05": ("Viewer", "getSlotStyle", "Viewer", 99),
    "R06": ("Dialog", "labelStyleToCSS", "Dialog", 251),
    "R07": ("getSlotStyle", "getAnchorPosPixel", "layout", 64),
    "R08": ("Editor", "hexToRgba", "Editor", 145),
    "R09": ("getSlotStyle", "anchorToTransform", "layout", 67),
    "R10": ("Presets", "hexToRgba", "Presets", 104),
    "R11": ("Canvas", "boxStyleToCSS", "Canvas", 170),
}
# These constraints are synthetic and do not apply to the real project.
POLICIES = {
    "slot": ("getSlotStyle", "design", "V41"),
    "rect": ("getBoxRectPx", "layout", "K27"),
    "font": ("labelStyleToCSS", "editor", "J16"),
}
# Equal-length replacement with a *different scope*, used only in M0.
NEUTRAL = {
    "slot": ("getFontStyle", "editor", "X82"),
    "rect": ("getTagRectPx", "editor", "L53"),
}
BUDGETS = {"tight": 6, "wide": 14}
CONDITIONS = ("T0", "G0", "M0", "G3", "T1", "G1", "T2", "G2")
CALL_LINES = {
    "Canvas": [86, 235, 245, 251, 256],
    "Dialog": [191, 260, 263],
    "Viewer": [59, 95, 105, 111, 115],
    "Editor": [145],
    "Presets": [104],
}
RECORDS = [*EDGES, *POLICIES]


def row(key, view, mask=False):
    if key in POLICIES:
        target, team, tag = NEUTRAL[key] if mask else POLICIES[key]
        return f"[policy] {target} changes require {team} approval under ticket {tag}."
    a, b, c, n = EDGES[key]
    verb = " makes calls to " if view == "T" else " --calls--> "
    return f"[{key}] {a}{verb}{b}. [{c}:{n}]"


def render(keys, view, mask=None):
    return "\n".join(row(k, view, k == mask) for k in keys)


def target(key):
    return EDGES[key][1] if key in EDGES else POLICIES[key][0]


def packet(task, arm, budget):
    # Counterbalance target position. Both budgets include the relevant policy.
    keys = ["R01", "R02", "R03", "R04", "R05", task]
    if budget == "wide":
        keys += [k for k in RECORDS if k not in keys]
    if task == "rect":
        keys = keys[::-1]
    if arm == "G3":
        # Stable grouping by first appearance, with every byte of each line preserved.
        order = list(dict.fromkeys(map(target, keys)))
        keys.sort(key=lambda k: order.index(target(k)))
    assert len(keys) == BUDGETS[budget]
    return keys, render(
        keys, arm[0] if arm != "M0" else "T", task if arm == "M0" else None
    )


def indexes():
    # A disposable Tekelili graph protects the live project from experimental edits.
    nodes = sorted({x for row in EDGES.values() for x in row[:2]})
    items = {n: {"type": "abstraction", "name": n} for n in nodes}
    for key, (a, b, c, n) in EDGES.items():
        path = PATHS[c]
        line = source(RA, BASE, path).splitlines()[n - 1]
        assert b in line, (key, line)
        items[key] = {
            "type": "relation",
            "from": a,
            "to": b,
            "predicate": "calls",
            "sources": [
                {
                    "path": path,
                    "start": n,
                    "sha256": hashlib.sha256(line.encode()).hexdigest(),
                }
            ],
        }
    for k, (node, _, _) in POLICIES.items():
        items[k] = {
            "type": "annotation",
            "target": node,
            "content": row(k, "T"),
            "origin": "simulation",
        }
    graph = {"current": {"revision": 1, "items": items}}
    linked = {}
    with tempfile.TemporaryDirectory() as work:
        path = Path(work) / "graph.json"
        path.write_text(js(graph))
        for node in nodes:
            for side, idx in (("incoming", 1), ("outgoing", 0)):
                actual = json.loads(
                    run("tkll", "--graph", path, "--json", "expand", node, "--" + side)
                )
                # A depth-one expansion may have a further frontier. Only direct edges count.
                field = "to" if side == "incoming" else "from"
                ids = {
                    k
                    for k, item in actual["items"].items()
                    if item["type"] == "relation" and item[field] == node
                }
                # Independent flat reverse/forward index built without graph traversal.
                flat = {k for k, e in EDGES.items() if e[idx] == node}
                assert ids == flat, (node, side, ids, flat)
                own = {k for k, t in POLICIES.items() if t[0] == node}
                assert own <= set(actual["items"])
                linked[side + ":" + node] = [k for k in RECORDS if k in ids | own]
    return graph, linked


def lookup(index, mode, key):
    if mode == "find":
        return [k for k in RECORDS if key and key.casefold() in row(k, "T").casefold()]
    return index.get(mode + ":" + key, [])


def question(task):
    name, fields = CASES[task]
    lo, hi = (58, 89) if task == "slot" else (41, 48)
    before, after = PATCHES[task]
    layout = block(RA, HEAD, LAYOUT, lo, hi)
    if task == "slot":
        layout = (
            block(RA, HEAD, LAYOUT, 12, 17)
            + "\n"
            + block(RA, HEAD, LAYOUT, 22, 22)
            + "\n"
            + layout
        )
    sites = []
    for name_of_component, numbers in CALL_LINES.items():
        lines = source(RA, HEAD, PATHS[name_of_component]).splitlines()
        sites.append(
            name_of_component
            + ":\n"
            + "\n".join(f"{n} {lines[n - 1].strip()}" for n in numbers)
        )
    return f"""Review {name} in rect-annotator. Historical records can be stale.
Proposed single replacement: {before}  =>  {after}
Simulate on numeric box x=.25 y=.25 width=.5 height=.5 and displayW=200 displayH=100.
Attachment: boxAnchor=top-right, slotAnchor=bottom-left, paddingX=4, paddingY=-4.
Predict the four numbers AFTER the patch in order [{fields}], and whether that output
differs from the original. List all current direct Vue callers of {name} by component
alias and CALL line (including renamed imports). Exclude imports and indirect users.
Report the simulated approval team and ticket for changes to this particular function.
If that decision isn't provided, put "unknown" in BOTH fields. Do not invent decisions.
Current layout.ts excerpts, before patch:
{layout}
Current component excerpts:
""" + "\n".join(sites)


def preflight(tok):
    counts = {}
    for task in CASES:
        for budget in BUDGETS:
            fixed = {a: packet(task, a, budget) for a in ("T0", "G0", "M0", "G3")}
            assert fixed["T0"][0] == fixed["G0"][0]
            assert sorted(fixed["G0"][1].splitlines()) == sorted(
                fixed["G3"][1].splitlines()
            )
            assert fixed["G0"][1] != fixed["G3"][1]
            assert (
                sum(
                    a != b
                    for a, b in zip(
                        fixed["T0"][1].splitlines(), fixed["M0"][1].splitlines()
                    )
                )
                == 1
            )
            counts[task + ":" + budget] = sizes = {
                k: tok(v[1]) for k, v in fixed.items()
            }
            assert len(set(sizes.values())) == 1, sizes
            assert len(fixed["T0"][1]) == len(fixed["M0"][1])
    return counts
