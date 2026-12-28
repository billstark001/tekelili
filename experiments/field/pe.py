"""Behavior and evidence for two immutable pure-expr revisions."""

import importlib.util
from pathlib import Path

OLD = "9759063a690cccf107c71300d7ee08926520f0e2"
NEW = "1ba2313bb0fde727b298e402a6f35bb61bcb5491"
ROOT = "packages/pure-expr/src"
HELPER = Path(__file__).resolve().parents[1] / "controlled" / "fixtures.py"

PROBE = r"""
import {compileExpression, cookTemplate, evaluate} from './packages/pure-expr/src/index.ts'
import {isTriviaWhitespaceCode} from './packages/pure-expr/src/lexer/char-codes.ts'

function quoted(code: number) {
  const text = "a" + String.fromCharCode(code) + "b"
  try { return evaluate("'" + text + "'") === text }
  catch { return false }
}
const sparse = new Array(6)
sparse[1] = 12
const cloned = evaluate('items',{items:sparse},{contextPolicy:{isolation:'deep-snapshot'}})
const spread = compileExpression('[...xs]').evaluate({xs: new Array(2)})
console.log(JSON.stringify({
  R1: quoted(0x2029),
  R2: isTriviaWhitespaceCode(0x200b),
  R3: Object.hasOwn(evaluate('[,7]'), 0),
  R4: cloned.length === 6,
  R5: quoted(10),
  R6: Object.hasOwn(spread, 0),
  R7: cookTemplate("a\r\nb") === "a\r\nb",
  R8: cookTemplate("a\\rb") === "a\rb",
}))
"""

READER_PROBE = r"""
import {compileExpression, cookTemplate, evaluate} from './packages/pure-expr/src/index.ts'
import {isTriviaWhitespaceCode} from './packages/pure-expr/src/lexer/char-codes.ts'

function quoted(code: number) {
  const text = "red" + String.fromCharCode(code) + "blue"
  try { return evaluate('"' + text + '"') === text }
  catch { return false }
}
const blocks = new Array(9)
blocks[2] = 50
const saved = evaluate("blocks",{blocks},{contextPolicy:{isolation:"deep-snapshot"}})
const output = compileExpression('[8,...parts]').evaluate({parts:new Array(3)})
console.log(JSON.stringify({
  R1: quoted(0x2028),
  R2: isTriviaWhitespaceCode(0x200c),
  R3: Object.keys(evaluate('[4,,6]')).length === 2,
  R4: saved.length === 3,
  R5: !quoted(13),
  R6: !Object.hasOwn(output, 2),
  R7: cookTemplate("xy\rz") === "xy\rz",
  R8: cookTemplate("q\\rxy") === "q\rxy",
}))
"""

READER_CLAIMS = (
    "A double-quoted expression containing red, literal U+2028, blue evaluates to exactly that text.",
    "isTriviaWhitespaceCode(0x200C) returns true.",
    "Object.keys on the interpreted result of evaluate('[4,,6]') has exactly two entries.",
    "With deep-snapshot isolation, evaluating blocks on a length-nine array whose only entry is blocks[2] = 50 returns an array of length three.",
    "A double-quoted expression containing red, literal CR, blue fails to evaluate to that text.",
    "The result of compileExpression('[8,...parts]').evaluate({parts:new Array(3)}) lacks an own property at index 2.",
    "cookTemplate on x, y, physical CR, z leaves the carriage return unchanged.",
    "cookTemplate on q, backslash, r, x, y returns the four characters q, CR, x, y.",
)

# R1 anchors a helper used by v0. A caller can stop using an unchanged helper.
# R5 guards the same caller's behavior on a different character.
SPEC = [
    (
        "Quoted paragraph separator",
        "Lexing",
        "The expression consisting of single quotes around a, literal U+2029, b evaluates to those three characters.",
        ("lexer/char-codes.ts", 101, 104),
        [("lexer/lexer.ts", 161, 163)],
    ),
    (
        "Zero width space",
        "Lexing",
        "isTriviaWhitespaceCode(0x200B) returns true.",
        ("lexer/char-codes.ts", 112, 115),
        [("lexer/char-codes.ts", 108, 122)],
    ),
    (
        "Array elision",
        "Arrays",
        "The interpreted result of evaluate('[,7]') has its own property at index 0.",
        ("evaluator/evaluator.ts", 128, 130),
        [("evaluator/evaluator.ts", 128, 131)],
    ),
    (
        "Deep snapshot length",
        "Arrays",
        "Evaluating items with deep-snapshot isolation on an array of length 6 containing only items[1] = 12 returns an array of length 6.",
        ("evaluator/context.ts", 103, 104),
        [("evaluator/context.ts", 109, 113)],
    ),
    (
        "Quoted line feed",
        "Lexing",
        "The expression consisting of single quotes around a, literal LF, b evaluates to those three characters.",
        ("lexer/lexer.ts", 161, 163),
        [("lexer/lexer.ts", 162, 164)],
    ),
    (
        "Compiled spread",
        "Arrays",
        "The result of compileExpression('[...xs]').evaluate({xs: new Array(2)}) has its own property at index 0.",
        ("evaluator/calls.ts", 18, 21),
        [("evaluator/calls.ts", 18, 21), ("evaluator/compile.ts", 264, 265)],
    ),
    (
        "Physical template break",
        "Templates",
        "cookTemplate on a, physical CRLF, b returns four characters with that CRLF intact.",
        ("lexer/template.ts", 25, 28),
        [("lexer/template.ts", 28, 31)],
    ),
    (
        "Template escape",
        "Templates",
        "cookTemplate on four input characters a, backslash, r, b returns a, CR, b.",
        ("lexer/template.ts", 62, 65),
        [("lexer/template.ts", 69, 72)],
    ),
]


def ref(span):
    name, lo, hi = span
    return [f"{ROOT}/{name}", lo, hi]


def fixture():
    spec = importlib.util.spec_from_file_location("pe_oracle", HELPER)
    module = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(module)
    module.git("pure-expr", "merge-base", "--is-ancestor", OLD, NEW)
    v0, v1 = [module.evaluate("pure-expr", rev, ROOT, PROBE) for rev in (OLD, NEW)]
    r0, r1 = [
        module.evaluate("pure-expr", rev, ROOT, READER_PROBE) for rev in (OLD, NEW)
    ]
    records = []
    for n, (title, topic, claim, anchor, evidence) in enumerate(SPEC, 1):
        key = f"R{n}"
        records.append(
            {
                "id": key,
                "title": title,
                "claim": claim,
                "topic": topic,
                "before": v0[key],
                "after": v1[key],
                "reader_claim": READER_CLAIMS[n - 1],
                "reader_before": r0[key],
                "reader_after": r1[key],
                "old_anchor": ref(anchor),
                "evidence": [ref(span) for span in evidence],
            }
        )
    assert all(type(x) is bool for r in records for x in [r["before"], r["after"]])
    assert sum(r["before"] != r["after"] for r in records) == 4
    assert sum(v0.values()) == sum(v1.values()) == 4
    assert sum(r0.values()) == sum(r1.values()) == 4
    assert all(
        type(r0[k]) is bool
        and type(r1[k]) is bool
        and (r0[k] != r1[k]) == (v0[k] != v1[k])
        for k in v0
    )
    return {
        "id": "pe",
        "repo": "pure-expr",
        "old": OLD,
        "new": NEW,
        "roots": [ROOT],
        "intro": (
            "Review pure-expr's TypeScript runtime with standard JS built-ins. "
            "Use the public API except where the named lexer helper is called directly. "
            "An exception makes an assertion about a returned value false. "
            "Literal characters are physical input, not backslash escapes."
        ),
        "records": records,
    }


def manual(records):
    """The original team's notes. Never interpolate the current verdicts."""
    refs = {r["id"]: r["old_anchor"] for r in records}

    def line(key):
        file, lo, hi = refs[key]
        return f"[{key}] {file}:{lo}-{hi}"

    return f"""# pure-expr maintenance notes

## Quoted text and token gaps

Single-quoted input rejects a physical paragraph separator between a and b.
The quoted-string scanner uses the line terminator test for this. {line("R1")}
A physical LF in the same position also prevents a result. {line("R5")}
Outside quotes, the whitespace predicate excludes U+200B. {line("R2")}

## Sparse arrays

An interpreted [,7] has an own slot at zero. {line("R3")}
The compiled spread [...xs] also creates an own slot at zero when xs is
a new Array(2), since each iterated value is pushed. {line("R6")}
In a deep snapshot of items with length six and only index one populated
with 12, the clone does not retain length six. {line("R4")}

## Template cooking

A physical CRLF between a and b survives as two characters in the
four-character cooked result. {line("R7")}
A backslash followed by the letter r between a and b produces
a single carriage return in the three-character result. {line("R8")}
"""
