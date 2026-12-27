"""Fixed-commit calibration cases. No checkout, writes to source repos or model-written code."""

import itertools
import json
import os
import shutil
import subprocess
import tempfile
from functools import cache
from pathlib import Path

ROOT = Path(__file__).resolve().parents[2]
LAB = ROOT / "target/controlled-lab"
RA = "rect-annotator"
PE = "pure-expr"
BASE = "d81a1b4da230f5cbfde44d41013ce2a2eef18e2d"
HEAD = "01d2d57fb5a0141d73f87e11f838a4ca895d41e2"
VERSIONS = [
    "9759063a690cccf107c71300d7ee08926520f0e2",
    "9d486f8c0aaad31e460d024a64fd2e81b069c25c",
    "1ba2313bb0fde727b298e402a6f35bb61bcb5491",
]
LAYOUT = "src/utils/annotationLayout.ts"
PATCHES = {
    "slot": (
        "anchorToTransform(attachment.slotAnchor)",
        "anchorToTransform(attachment.boxAnchor)",
    ),
    "rect": ("width:  box.width * displayW", "width:  displayW * box.width"),
}
PX = "packages/pure-expr/src"
CASES = {
    "slot": (
        "getSlotStyle",
        "left px, top px, translate X percent, translate Y percent",
    ),
    "rect": ("getBoxRectPx", "left px, top px, width px, height px"),
}


def run(*args, **kwargs):
    return subprocess.check_output(args, **kwargs).decode().strip()


def git(repo, *args):
    return run("git", "-C", ROOT.parent / repo, *args)


@cache  # All reads use immutable, full Git commit IDs.
def source(repo, ref, file):
    return subprocess.check_output(
        ["git", "-C", ROOT.parent / repo, "show", f"{ref}:{file}"]
    ).decode()


def block(repo, ref, file, lo, hi):
    lines = source(repo, ref, file).splitlines()
    assert 0 < lo <= hi <= len(lines)
    return "\n".join(f"{i} {lines[i - 1]}" for i in range(lo, hi + 1))


def evaluate(repo, ref, folder, script, change=None):
    """Bundle selected historical TS sources without package installation or build hooks."""
    with tempfile.TemporaryDirectory() as work:
        root = Path(work)
        for path in git(repo, "ls-tree", "-r", "--name-only", ref, folder).splitlines():
            if path.endswith(".ts"):
                target = root / path
                target.parent.mkdir(exist_ok=True, parents=True)
                text = source(repo, ref, path)
                if path == LAYOUT and change:
                    old, new = PATCHES[change]
                    assert text.count(old) == 1
                    text = text.replace(old, new)
                target.write_text(text)
        entry = root / "oracle.ts"
        entry.write_text(script)
        bundler = (
            os.environ.get("ESBUILD")
            or shutil.which("esbuild")
            or str(ROOT.parent / PE / "node_modules/.bin/esbuild")
        )
        run(
            bundler,
            entry,
            "--bundle",
            "--platform=node",
            "--outfile=probe.cjs",
            "--log-level=error",
            cwd=work,
        )
        return json.loads(run("node", "probe.cjs", cwd=work))


RA_TEST = """
import {getSlotStyle, getBoxRectPx} from './src/utils/annotationLayout.ts'
const box={x:0.25,y:0.25,width:0.5,height:0.5}
const att={boxAnchor:'top-right',slotAnchor:'bottom-left',paddingX:4,paddingY:-4}
const slot=getSlotStyle(box,att,200,100)
console.log(JSON.stringify({
  slot:[parseInt(slot.left),parseInt(slot.top), ...slot.transform.match(/-?\\d+/g).map(Number)],
  rect:Object.values(getBoxRectPx(box,200,100))
}))
"""

PE_TEST = r"""
import {cookTemplate, compileExpression, evaluate} from './packages/pure-expr/src/index.ts'
import {isTriviaWhitespaceCode as white} from './packages/pure-expr/src/lexer/char-codes.ts'
const holes = new Array(5)
holes[1]=7
const deep = evaluate('items',{items:holes},{contextPolicy:{isolation:'deep-snapshot'}})
const expression='[,42,,]'
const run = code=>{try{return evaluate(code)}catch{return 'error'}}
const observed = {
  W:white(160), Z:white(8203), N:cookTemplate("a\r\nb")==="a\nb",
  I:0 in evaluate(expression), C:0 in compileExpression(expression).evaluate({}),
  S:deep.length===holes.length
}
const checks = {
  W:run('4\u00a0+2')===6, Z:run('4\u200b+2')===6, N:cookTemplate("x\r\ny").length===3,
  I:Object.keys(evaluate('[,4]')).includes("0"),
  C:Object.keys(compileExpression('[,8]').evaluate({})).includes("0"),
  S:evaluate('a',{a:new Array(4)},{contextPolicy:{isolation:'deep-snapshot'}}).length===4
}
console.log(JSON.stringify({observed,checks}))
"""


def oracles():
    git(RA, "merge-base", "--is-ancestor", BASE, HEAD)
    for a, b in itertools.pairwise(VERSIONS):
        assert git(PE, "rev-parse", b + "^") == a
    unchanged = evaluate(RA, HEAD, "src/utils", RA_TEST)
    tasks = {}
    for key in CASES:
        pred = evaluate(RA, HEAD, "src/utils", RA_TEST, key)[key]
        tasks[key] = {
            "before": unchanged[key],
            "after": pred,
            "changed": pred != unchanged[key],
        }
    # Hand-audited call sites, including the aliased import in AnnotationViewer.
    tasks["slot"]["callers"] = ["Canvas:251", "Viewer:111", "Dialog:260"]
    tasks["rect"]["callers"] = ["Canvas:235", "Viewer:95"]
    expected = [evaluate(PE, v, PX, PE_TEST) for v in VERSIONS]
    assert all(v["observed"] == v["checks"] for v in expected)
    return {"review": tasks, "handoff": expected}


if __name__ == "__main__":
    print(json.dumps(oracles(), indent=2))
