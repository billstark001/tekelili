"""Immutable TenSnap binding snapshots and normal Python API probes."""

import io
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3] / "tensnap"
OLD = "ce8153d8bb65ec15b30e29f1c32e2301805651de"
NEW = "999f0be93832201e6f59f1ce28ff3265a2a9beee"
ROOT = "packages/tensnap-python/tensnap"
LAYER = ROOT + "/bindings/basic/layer.py"
HELPERS = ROOT + "/bindings/basic/layer_utils.py"
MODEL = ROOT + "/models/layer.py"

PROBE = """
import json
import sys
from pathlib import Path
from typing import get_args
sys.path.insert(0, str(Path.cwd()))
from importlib import import_module
layer = import_module("tensnap.bindings.basic.layer")
model = import_module("tensnap.models.layer")
assert Path(layer.__file__).resolve().is_relative_to(Path.cwd())
assert Path(model.__file__).resolve().is_relative_to(Path.cwd())
convert = layer._edge_item_to_dict
try:
    layer.trajectory_item(data="details")
except TypeError as exc:
    assert "data" in str(exc)
    rejected = True
else:
    rejected = False
try:
    config = layer.edge(data="payload")
except TypeError as exc:
    assert "data" in str(exc)
    configured = False
else:
    configured = config.projector_dict_init.get("data") == "payload"
writing = [
    convert(("p","q",{"custom":7})).get("custom") == 7,
    convert({"source":"x","target":"y"}).get("directed") is False,
    rejected,
    convert(("x","y",{"source":"z"})).get("source") == "z",
    "data" not in layer.edge().projector_dict_init,
    "data" not in convert(["p","q",{"data":{"batch":5}}]),
    configured,
    "custom" in get_args(model.EdgeItemFields),
]
try:
    trajectory = layer.trajectory_item(data="samples")
except TypeError as exc:
    assert "data" in str(exc)
    explicit_trace = False
else:
    explicit_trace = trajectory.projector_dict_init.get("data") == "samples"
try:
    names = layer.edge(data="metrics", width="diameter")
except TypeError as exc:
    assert "data" in str(exc)
    both_selectors = False
else:
    fields = names.projector_dict_init
    both_selectors = fields.get("data") == "metrics" and fields.get("width") == "diameter"
reading = [
    "fleet" not in convert((1,2,{"fleet":"green"})),
    convert({"source":"m","target":"n","directed":True}).get("directed") is True,
    explicit_trace,
    convert(["blue","red",{"target":"green"}]).get("target") == "red",
    "data" in layer.edge(width="diameter").projector_dict_init,
    "data" not in convert([7,8,{"data":[1,2],"width":3}]),
    both_selectors,
    "opacity" in get_args(model.EdgeItemFields),
]
print(json.dumps([writing, reading]))
"""

READER_CLAIMS = [
    "Converting (1,2,{'fleet':'green'}) removes the fleet key.",
    "Converting {'source':'m','target':'n','directed':True} retains directed=True.",
    "trajectory_item(data='samples') succeeds and maps data to 'samples' in projector_dict_init.",
    "Converting ['blue','red',{'target':'green'}] emits target='red'.",
    "The initial projector_dict_init of edge(width='diameter') contains a data key.",
    "Converting [7,8,{'data':[1,2],'width':3}] omits the data key.",
    "edge(data='metrics', width='diameter') succeeds and retains both selectors in projector_dict_init.",
    "The EdgeItemFields Literal declares 'opacity' as an allowed key.",
]

# R6 pins the stable entry point, R8 a changed literal with a stable exclusion.
SPEC = [
    (
        "Tuple extensions",
        "Records",
        "Converting the tuple ('p','q',{'custom':7}) keeps custom equal to 7.",
        [LAYER, 120, 122],
        [[LAYER, 115, 116], [HELPERS, 33, 35]],
    ),
    (
        "Dictionary direction",
        "Records",
        "Converting {'source':'x','target':'y'} emits directed=False.",
        [LAYER, 110, 110],
        [[LAYER, 108, 111]],
    ),
    (
        "Trajectory keyword",
        "Bindings",
        "Calling trajectory_item(data='details') raises TypeError.",
        [LAYER, 495, 498],
        [[LAYER, 493, 498], [LAYER, 505, 506]],
    ),
    (
        "Endpoint precedence",
        "Records",
        "Converting the tuple ('x','y',{'source':'z'}) emits source='z'.",
        [LAYER, 115, 116],
        [[LAYER, 115, 118]],
    ),
    (
        "Default selector",
        "Bindings",
        "The initial projector_dict_init of edge() omits the data key.",
        [LAYER, 467, 470],
        [[LAYER, 460, 471]],
    ),
    (
        "List metadata",
        "Records",
        "Converting the list ['p','q',{'data':{'batch':5}}] drops the data key.",
        [LAYER, 107, 107],
        [[LAYER, 113, 116], [HELPERS, 33, 35]],
    ),
    (
        "Named edge selector",
        "Bindings",
        "Calling edge(data='payload') succeeds and sets projector_dict_init['data'] to 'payload'.",
        [LAYER, 461, 464],
        [[LAYER, 460, 460], [LAYER, 470, 471]],
    ),
    (
        "Declared edge keys",
        "Schema",
        "The EdgeItemFields Literal declares 'custom' as an allowed key.",
        [MODEL, 648, 650],
        [[MODEL, 648, 650]],
    ),
]


def evaluate(revision):
    data = subprocess.check_output(
        ["git", "-C", REPO, "archive", "--format=zip", revision, ROOT]
    )
    local = REPO / ".evaluation-venv/bin/python"
    python = os.environ.get(
        "TENSNAP_PYTHON", str(local) if local.exists() else sys.executable
    )
    with tempfile.TemporaryDirectory(prefix="field-ts-") as folder:
        root = Path(folder)
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if name.startswith(ROOT + "/") and name.endswith(".py"):
                    rel = Path(name).relative_to(Path(ROOT).parent)
                    assert ".." not in rel.parts
                    (root / rel).parent.mkdir(exist_ok=True, parents=True)
                    (root / rel).write_bytes(archive.read(name))
        result = subprocess.check_output([python, "-I", "-B", "-c", PROBE], cwd=root)
    return json.loads(result)


def fixture():
    assert (
        subprocess.check_output(
            ["git", "-C", REPO, "rev-parse", NEW + "^"], text=True
        ).strip()
        == OLD
    )
    before, reader_before = evaluate(OLD)
    after, reader_after = evaluate(NEW)
    for base, head in ((before, after), (reader_before, reader_after)):
        assert all(type(x) is bool for x in base + head)
        assert len(base) == len(head) == len(READER_CLAIMS) == 8
        assert sum(base) == sum(head) == 4
        assert sum(a != b for a, b in zip(base, head, strict=True)) == 4
    assert [a != b for a, b in zip(before, after, strict=True)] == [
        a != b for a, b in zip(reader_before, reader_after, strict=True)
    ]
    records = [
        {
            "id": f"R{n}",
            "title": title,
            "topic": topic,
            "claim": claim,
            "old_anchor": old_anchor,
            "evidence": evidence,
            "before": a,
            "after": b,
            "reader_claim": READER_CLAIMS[n - 1],
            "reader_before": reader_before[n - 1],
            "reader_after": reader_after[n - 1],
        }
        for n, ((title, topic, claim, old_anchor, evidence), a, b) in enumerate(
            zip(SPEC, before, after, strict=True), 1
        )
    ]
    return {
        "id": "ts",
        "repo": "tensnap",
        "old": OLD,
        "new": NEW,
        "roots": [ROOT],
        "intro": (
            "Review TenSnap's Python layer bindings. Converting an edge means calling "
            "_edge_item_to_dict directly. Inspect decorator constructors before applying "
            "them to a class. A constructor exception makes a success claim false. "
            "For declared fields use the Literal membership in models.layer."
        ),
        "records": records,
    }


def manual(records):
    refs = {r["id"]: r["old_anchor"] for r in records}

    def cite(key):
        name, lo, hi = refs[key]
        return f"[{key}] {name}:{lo}-{hi}"

    return f"""# TenSnap Python layer handoff

## Passing plain edges

For the edge conversion helper, a dictionary with just x and y as source
and target gets directed=False. {cite("R2")}
On a tuple, positional endpoints win. Giving source z in the attributes
leaves x as the first endpoint. {cite("R4")}
A custom integer of 7 on the tuple from p to q is discarded. {cite("R1")}
A list for those endpoints also loses the data dictionary containing batch 5. {cite("R6")}

## Configuring item projectors

The default edge configuration has no data entry in projector_dict_init. {cite("R5")}
The edge constructor does not accept data='payload' to select a field. {cite("R7")}
The trajectory_item constructor raises TypeError for data='details'. {cite("R3")}

## Type contract

The EdgeItemFields Literal excludes custom. {cite("R8")}
"""
