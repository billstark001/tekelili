"""Two balanced code-reading checks tied to the previous pure-expr calibration.

These miniatures only model the tested inputs. They are independent readings
with the same v0 note, not additional steps in a maintained history.
"""

import importlib.util
import json
import subprocess
from pathlib import Path

CONTROL = Path(__file__).resolve().parents[1] / "controlled"
PROTOCOL = CONTROL / "results/handoff-cal-01/protocol.json"
PROBES = {
    "W": r'add("\u00a0") === 6',
    "Z": r'add("\u200b") === 6',
    "N": r'cook("x\r\ny").length === 3',
    "I": 'Object.keys(interpret([,4])).includes("0")',
    "C": 'Object.keys(compile([,8])()).includes("0")',
    "S": "snapshot(new Array(4)).length === 4",
}
# Flip the polarity of selected questions, not the observed program outputs.
INVERT = {1: {"W", "Z", "I"}, 2: {"N", "I"}}

NOTE = """Previous build notes (possibly stale):
Neither U+00A0 nor U+200B was accepted between the operands and operator.
Physical CRLF remained two characters. Both evaluation paths materialized
leading array holes as own properties. Snapshots lost trailing holes."""


def miniature(stage):
    spaces = "[9, 32]" if stage == 0 else "[9, 32, 160, 65279]"
    cook = "raw" if stage == 0 else r'raw.replace(/\r\n?/g, "\n")'
    direct = "Array.from(input)" if stage < 2 else "input.slice()"
    write = "out[i] = input[i];" if stage < 2 else "if (i in input) out[i] = input[i];"
    copy_length = "" if stage < 2 else "  out.length = input.length;\n"
    return f"""function add(gap) {{
  const white = new Set({spaces});
  return white.has(gap.charCodeAt(0)) ? 4 + 2 : NaN;
}}
const cook = raw => {cook};
const interpret = input => {direct};
function compile(input) {{
  return () => {{
    const out = new Array(input.length);
    for (let i = 0; i < input.length; ++i) {{
      {write}
    }}
    return out;
  }};
}}
function snapshot(input) {{
  const out = [];
  for (const i of Object.keys(input)) out[i] = input[i];
{copy_length}  return out;
}}"""


def questions(stage):
    return {
        f"q{i}": f"!({expr})" if key in INVERT[stage] else expr
        for i, (key, expr) in enumerate(PROBES.items(), 1)
    }


def cases():
    old = json.loads(PROTOCOL.read_text())["hidden_tests"]
    tasks = []
    for stage in (1, 2):
        queries = "\n".join(f"{k}: {v}" for k, v in questions(stage).items())
        text = f"""Review this small JavaScript program with standard, unmodified built-ins.
Use only the material below. Do not use tools or access files.
{NOTE}

Current implementation for the tested inputs:
{miniature(stage)}

Which expressions evaluate to true under the current implementation?
{queries}

Return one flat JSON object with keys q1 through q6. Each value must be the
string YES for a true expression or NO for a false expression. No other text."""
        gold = {
            f"q{i}": "YES" if old[stage]["checks"][k] != (k in INVERT[stage]) else "NO"
            for i, k in enumerate(PROBES, 1)
        }
        tasks.append({"id": f"b{stage}", "text": text, "gold": gold})
    return tasks


def run_js(stage, expressions):
    obj = ", ".join(f"{k}: ({expr})" for k, expr in expressions.items())
    program = miniature(stage) + f"\nconsole.log(JSON.stringify({{{obj}}}))"
    return json.loads(subprocess.check_output(["node", "-e", program]))


def verify():
    spec = importlib.util.spec_from_file_location(
        "bridge_control", CONTROL / "fixtures.py"
    )
    fixtures = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(fixtures)
    archive = json.loads(PROTOCOL.read_text())
    assert archive["refs"] == fixtures.VERSIONS
    seed = {k: k in ("I", "C") for k in PROBES}
    assert seed == archive["hidden_tests"][0]["observed"]
    for stage, commit in enumerate(fixtures.VERSIONS):
        original = fixtures.evaluate(fixtures.PE, commit, fixtures.PX, fixtures.PE_TEST)
        assert original == archive["hidden_tests"][stage]
        assert run_js(stage, PROBES) == original["checks"] == original["observed"]
    for stage, case in enumerate(cases(), 1):
        actual = run_js(stage, questions(stage))
        assert case["gold"] == {k: "YES" if v else "NO" for k, v in actual.items()}
        assert sum(actual.values()) == 3
        assert all(case["text"].count(v) == 1 for v in questions(stage).values())
    first, second = cases()
    assert all(first["gold"][k] != second["gold"][k] for k in first["gold"])


if __name__ == "__main__":
    verify()
    print("Verified three historical snapshots and two balanced six-probe readings.")
