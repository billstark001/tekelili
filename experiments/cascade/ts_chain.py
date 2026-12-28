"""Three first-parent upgrades of TenSnap. Run both sets of public Python probes."""

import io
import itertools
import json
import os
import subprocess
import sys
import tempfile
import zipfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3] / "tensnap"
REVS = [
    "df79b9beb8b66c769c906c91cb96620ad58691bb",
    "85fe1fbda8b4fe85a91e92122245b350e1660712",
    "ce8153d8bb65ec15b30e29f1c32e2301805651de",
    "999f0be93832201e6f59f1ce28ff3265a2a9beee",
]
ROOT = "packages/tensnap-python/tensnap"
PROBE = """
import json, sys
from pathlib import Path
from functools import wraps
from typing import Annotated
sys.path.insert(0, str(Path.cwd()))
import tensnap
from tensnap import BindParameterConfig, get_bind_kwargs
from tensnap.bindings import parameters, layer_bindings, edge_layer
assert Path(tensnap.__file__).resolve().is_relative_to(Path.cwd())

def exercise(reader):
    alias, proxy = ("quota","limit") if reader else ("population","shadow")
    class Wrapped:
        count = 2 if reader else 1
        def __init__(self, count: Annotated[int, BindParameterConfig("number", id=alias)] = 3):
            self.count = count
    original = Wrapped.__init__
    @wraps(original)
    def wrapper(self, *args, **kwargs):
        original(self, *args, **kwargs)
    wrapper.__annotations__ = {}
    Wrapped.__init__ = wrapper
    found = parameters(Wrapped(12 if reader else 5))
    observed = [(p.id,p.value) for _,p in found]
    wrapper.__annotations__ = {"count": Annotated[int,BindParameterConfig("number",id=proxy)]}
    declared = [b.parameter.id for b in get_bind_kwargs(Wrapped)]
    class Plain:
        speed = 8 if reader else 4
    plain = Plain()
    plain.speed = 17 if reader else 9
    speed = [p.value for _,p in parameters(plain)]

    @edge_layer("links")
    class Model:
        def __init__(self, edge):
            self.links = [edge]
    attrs = {"source":"z","target":"w","data":{"ticks":[2 if reader else 1]},
             "zone":"blue" if reader else "red","width":4}
    edge = ["m","n",attrs] if reader else ("p","q",attrs)
    model = Model(edge)
    binding = layer_bindings(model)[0]
    record = binding.build_item_list(model)[0]
    previous = binding.build_item_list_diff_naive(model,{})[3]
    if reader:
        attrs["data"]["ticks"].append(3)
    else:
        attrs["zone"] = "gold"
    created, updated, deleted, _ = binding.build_item_list_diff_naive(model, previous)
    return [observed, [k for k in ("data","zone","width") if (k in record) != reader], declared,
        ([record["target"],record["source"]] if reader else [record["source"],record["target"]]), speed, [len(created),len(updated),len(deleted)]]

print(json.dumps([exercise(False),exercise(True)]))
"""


def evaluate(rev):
    data = subprocess.check_output(
        ["git", "-C", REPO, "archive", "--format=zip", rev, ROOT]
    )
    local = REPO / ".evaluation-venv/bin/python"
    python = os.environ.get(
        "TENSNAP_PYTHON", str(local) if local.exists() else sys.executable
    )
    with tempfile.TemporaryDirectory(prefix="cascade-ts-") as folder:
        source = {}
        with zipfile.ZipFile(io.BytesIO(data)) as archive:
            for name in archive.namelist():
                if name.startswith(ROOT + "/") and name.endswith(".py"):
                    rel = Path(name).relative_to(Path(ROOT).parent)
                    assert ".." not in rel.parts
                    path = Path(folder) / rel
                    path.parent.mkdir(exist_ok=True, parents=True)
                    path.write_bytes(archive.read(name))
                    source[name] = path.read_text().splitlines()
        out = subprocess.check_output([python, "-I", "-B", "-c", PROBE], cwd=folder)
    return json.loads(out), source


INTRO = (
    "TenSnap Python bindings. Use fresh plain classes with no extra fields. "
    "An annotated count with ID X means Annotated[int, BindParameterConfig('number', id=X)]. "
    "A wrapped constructor forwards all arguments with functools.wraps(original), "
    "then replaces the wrapper's __annotations__ as stated, keeping __wrapped__. "
    "For edges use @edge_layer('links') with defaults, model.links=[the edge], "
    "b=layer_bindings(model)[0]. A published record is b.build_item_list(model)[0]. "
    "Options use JSON notation for lists and tuples."
)


def cases(reader):
    alias, proxy, base, actual = (
        ("quota", "limit", 2, 12) if reader else ("population", "shadow", 1, 5)
    )
    speed, live = (8, 17) if reader else (4, 9)
    left, right = ("m", "n") if reader else ("p", "q")
    attrs = (
        "{'source':'z','target':'w','data':{'ticks':[2]},'zone':'blue','width':4}"
        if reader
        else "{'source':'z','target':'w','data':{'ticks':[1]},'zone':'red','width':4}"
    )
    edge = f"['m','n',{attrs}]" if reader else f"('p','q',{attrs})"
    change = "append 3 to data['ticks'] in place" if reader else "set zone to 'gold'"
    wrapped = f"Model has class count={base}. Original __init__ stores count (annotated ID '{alias}', default 3) on self.count."
    presence = "absent from" if reader else "present in"
    endpoints = "target,source" if reader else "source,target"
    pairs = [[left, "w"], ["z", right], ["z", "w"], [left, right]]
    return [
        (
            "Live count",
            "Parameters",
            f"{wrapped} With empty wrapper annotations, list (p.id,p.value) for _,p in parameters(Model({actual})).",
            [[[alias, actual]], [["count", base]], [[alias, 3]], [["count", actual]]],
        ),
        (
            "Published edge fields",
            "Edges",
            f"For {edge}, list keys {presence} the published record among data, zone, width, in that order.",
            [["zone"], [], ["data", "zone"], ["data"]]
            if reader
            else [
                ["data", "width"],
                ["data", "zone", "width"],
                ["width"],
                ["zone", "width"],
            ],
        ),
        (
            "Constructor binding",
            "Parameters",
            f"{wrapped} The wrapper annotations set count to annotated ID '{proxy}'. List binding.parameter.id for get_bind_kwargs(Model).",
            [["count"], [alias], [proxy], []],
        ),
        (
            "Endpoint conflict",
            "Edges",
            f"For {edge}, what are [{endpoints}] in the published record?",
            [pair[::-1] for pair in pairs] if reader else pairs,
        ),
        (
            "Scalar control",
            "Parameters",
            f"Plain has class speed={speed}. Set obj=Plain(), then obj.speed={live}. List p.value for _,p in parameters(obj).",
            [[live], [speed, live], [], [speed]],
        ),
        (
            "Incremental edge update",
            "Edges",
            (
                f"With {edge}, take prev=b.build_item_list_diff_naive(model, {{}})[3]. In the input attributes {change}. "
                "For b.build_item_list_diff_naive(model,prev), give counts [created,updated,deleted]."
            ),
            [[1, 0, 1], [0, 0, 0], [0, 1, 0], [1, 0, 0]],
        ),
    ]


def question(item, reader, index):
    title, topic, question_text, options = item
    if reader:
        shift = (1, 3, 1, 2, 2, 1)[index]
        options = options[shift:] + options[:shift]
    assert len(options) == 4
    labels = dict(zip("ABCD", options, strict=True))
    text = " ".join(
        f"{k}) {json.dumps(v, separators=(',', ':'))}" for k, v in labels.items()
    )
    return {
        "title": title,
        "topic": topic,
        "question": f"{question_text} {text}",
        "labels": labels,
    }


def graph(version, source):
    nodes = {}
    edges = []

    def add(number, name, path, lo, hi, marker, *deps):
        path = f"{ROOT}/{path}.py"
        lines = source[path]
        assert 1 <= lo <= hi <= len(lines) and marker in "\n".join(
            lines[lo - 1 : hi]
        ), (version, name, lo, hi)
        key = f"N{number}"
        nodes[key] = {"name": name, "ref": [path, lo, hi]}
        edges.extend([key, f"N{other}"] for other in deps)

    legacy = version == 0
    unwrap = int(version >= 2)
    data = version == 3
    api = "bindings/__init__"
    params = "bindings/basic/parameter"
    scan = "bindings/_parameter_discovery"
    resolve = "bindings/_parameter_resolution"
    life = "bindings/lifecycle"
    model = "models/layer"
    layer = "bindings/basic/layer"
    offset = 0 if legacy else 7
    add(
        1,
        "parameters",
        api,
        152 + offset,
        156 + offset,
        "return get_parameter_metadata_from_object",
        2,
    )
    if legacy:
        add(
            2,
            "get_parameter_metadata_from_object: class scan",
            params,
            615,
            619,
            "get_parameter_metadata_from_namespace",
            3,
            4,
        )
        add(
            3,
            "get_parameter_metadata_from_namespace: scalar value",
            params,
            570,
            577,
            "value=value",
        )
        add(
            4,
            "get_parameter_metadata_from_object: instance scan",
            params,
            644,
            651,
            "get_init_field_metadata",
            5,
        )
        add(5, "get_init_field_metadata", params, 485, 491, "_type_hints(init)")
    else:
        add(
            2,
            "get_parameter_metadata_from_object: discovery",
            scan,
            191 + unwrap,
            198 + unwrap,
            "return _discover(",
            3,
            4,
            5,
        )
        add(
            3,
            "_discover: live value",
            scan,
            113 + unwrap,
            119 + unwrap,
            "_current_value(",
            6,
        )
        add(
            4,
            "_discover: constructor names",
            scan,
            77,
            82 + unwrap,
            "inspect.get_annotations(initializer)",
        )
        add(
            5,
            "_discover: constructor metadata",
            scan,
            120 + unwrap,
            124 + unwrap,
            "type_hints(initializer",
            4,
            10,
        )
        add(6, "_current_value", scan, 60, 65, "getattr(owner, name")
        add(
            10,
            "type_hints: callable annotations",
            resolve,
            16,
            20 + 2 * unwrap,
            "hasattr(target",
            11,
        )
        add(
            11,
            "_selected_hints: annotation source",
            resolve,
            44 + 2 * unwrap,
            49 + 2 * unwrap,
            "inspect.get_annotations(target)",
        )
    offset = 9 if legacy else 0
    add(
        7,
        "get_bind_kwargs",
        life,
        265 + offset,
        268 + offset,
        "return config.get_bindings",
        8,
    )
    offset = 19 if legacy else 0
    add(
        8,
        "BindKwargsConfig.get_bindings",
        life,
        195 + offset,
        201 + offset,
        "static = _static_init_kwargs",
        9,
    )
    if legacy:
        add(
            9,
            "_static_init_kwargs: initializer hints",
            life,
            107,
            112,
            "get_type_hints(cls.__init__",
        )
    else:
        add(
            9,
            "_static_init_kwargs: initializer hints",
            life,
            94,
            96,
            "type_hints(cls.__init__",
            10,
        )

    add(
        12,
        "LayerBinding.build_item_list: dynamic projection",
        model,
        248,
        252,
        "self.item_dynamic_projector(layer, item)",
        15,
    )
    add(
        13,
        "LayerBinding.build_item_list_diff_naive: scan",
        model,
        340,
        352,
        "project(layer, item)",
        12,
        14,
        15,
    )
    add(
        14,
        "LayerBinding.build_item_list_diff_naive: comparison",
        model,
        357,
        362,
        "projected == previous",
    )
    offset = -4 if data else 0
    add(
        15,
        "_make_inferred_item_dynamic_projector: fallback",
        layer,
        168 + offset,
        179 + offset,
        "record = selected(item)",
        16,
        17,
    )
    add(
        16,
        "_resolve_registered_item_projector",
        layer,
        140 + offset,
        147 + offset,
        "return None",
    )
    offset = 2 if data else 0
    add(
        17,
        "BindLayerConfig._build_binding: inference",
        layer,
        696 + offset,
        706 + offset,
        "self.inferred_item_projector",
        18,
    )
    add(
        18,
        "BindEdgeLayerConfig: edge adapter",
        layer,
        911 + offset,
        916 + offset,
        "_edge_item_to_dict",
        19,
    )
    if data:
        add(
            19,
            "_edge_item_to_dict: sequence",
            layer,
            113,
            119,
            "tuple_edge_data.update",
            20,
        )
        add(
            20,
            "_identity_item_to_dict: mapping",
            "bindings/basic/layer_utils",
            33,
            35,
            "return dict(value)",
        )
    else:
        add(
            19,
            "_edge_item_to_dict: sequence",
            layer,
            113,
            123,
            "tuple_edge_data[field]",
        )
    entry = dict(
        zip(
            ["R1", "R2", "R3", "R4", "R5", "R6"],
            ["N1", "N12", "N7", "N12", "N1", "N13"],
            strict=True,
        )
    )
    assert all(a in nodes and b in nodes for a, b in edges)
    return {"nodes": nodes, "edges": edges, "entry": entry}


def fixture():
    history = subprocess.check_output(
        ["git", "-C", REPO, "rev-list", "--first-parent", "-4", REVS[-1]], text=True
    )
    assert history.splitlines() == REVS[::-1]
    banks = [
        {
            f"R{index + 1}": question(q, reader, index)
            for index, q in enumerate(cases(reader))
        }
        for reader in (False, True)
    ]
    records = [
        {
            "id": rid,
            "title": item["title"],
            "topic": item["topic"],
            "claim": item["question"],
            "reader_claim": banks[1][rid]["question"],
        }
        for rid, item in banks[0].items()
    ]
    versions = []
    for i, rev in enumerate(REVS):
        observed, source = evaluate(rev)
        stage = {"rev": rev, **graph(i, source)}
        for key, bank, values in zip(
            ("answers", "reader"), banks, observed, strict=True
        ):
            stage[key] = {}
            for (rid, item), value in zip(bank.items(), values, strict=True):
                match = [k for k, v in item["labels"].items() if v == value]
                assert len(match) == 1, (rev, rid, key, value)
                stage[key][rid] = match[0]
        versions.append(stage)
    for old, new in itertools.pairwise(versions):
        changed = [
            {rid for rid, v in old[key].items() if new[key][rid] != v}
            for key in ("answers", "reader")
        ]
        assert changed[0] == changed[1] and len(changed[0]) == 2
    return {
        "id": "ts",
        "repo": "tensnap",
        "roots": [ROOT],
        "intro": INTRO,
        "records": records,
        "versions": versions,
    }
