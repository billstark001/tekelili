"""Four adjacent pure-expr commits with real interpreter, compiler and lexer probes."""

import importlib.util
from itertools import pairwise
from pathlib import Path

ROOT = "packages/pure-expr/src"
HELPER = Path(__file__).resolve().parents[1] / "controlled" / "fixtures.py"
REVISIONS = (
    "326856b7a87fadf92b8850a3fe0c0110c96fdcf0",
    "9759063a690cccf107c71300d7ee08926520f0e2",
    "9d486f8c0aaad31e460d024a64fd2e81b069c25c",
    "1ba2313bb0fde727b298e402a6f35bb61bcb5491",
)
INTRO = (
    "Use the pure-expr TypeScript runtime with default options and ordinary JS built-ins "
    "unless specified. Interpreted means evaluate(source), compiled means "
    "compileExpression(source).evaluate(context). Report the result of each operation. "
    "The option throws includes any parse or execution exception. "
    "Physical LF and CR are actual characters in the input."
)

PROBE = r"""
import {evaluate,compileExpression} from "./packages/pure-expr/src/index.ts"
function inspect(fn: () => unknown) {
  try {
    const x = fn()
    return x === undefined ? "undefined" : x
  } catch { return "throws" }
}
function snap(n: number, i: number){
  const items = new Array(n)
  items[i] = 87
  return evaluate("items",{items},{contextPolicy:{isolation:"deep-snapshot"}}).length
}
const tests = [
  () => evaluate("('planet'?.slice)(2,5)"),
  () => compileExpression("((obj?.items.at))(-2)").evaluate({obj:{items:[3,8,12]}}),
  () => evaluate("13\u2007+4"),
  () => evaluate("\x60ab\r\nc\x60").length,
  () => Object.keys(evaluate("[,4,,9,]")).length,
  () => snap(9,2),
  () => evaluate("('atlas'?.slice)(1,4)"),
  () => compileExpression("((obj?.items.at))(-1)").evaluate({obj:{items:[27,19,31]}}),
  () => evaluate("19\u202f-7"),
  () => evaluate("\x60P\rQ\r\nR\x60").length,
  () => Object.keys(evaluate("[1,,,2,,3]")).length,
  () => snap(8,4),
]
console.log(JSON.stringify(tests.map(inspect)))
"""

QUESTIONS = (
    (
        "String method receiver",
        "Calls",
        ("Interpret ('planet'?.slice)(2,5).", ("ane", "net", "undefined", "throws")),
        ("Interpret ('atlas'?.slice)(1,4).", ("throws", "tla", "las", "undefined")),
    ),
    (
        "Indexed method receiver",
        "Calls",
        (
            "Compile ((obj?.items.at))(-2) with obj.items = [3,8,12].",
            ("throws", 12, 8, 3),
        ),
        (
            "Compile ((obj?.items.at))(-1) with obj.items = [27,19,31].",
            (31, 27, "throws", "undefined"),
        ),
    ),
    (
        "Expression trivia",
        "Lexing",
        (
            "Interpret 13+4 with one physical U+2007 immediately before the plus sign.",
            (13, 17, "throws", 4),
        ),
        (
            "Interpret 19-7 with one physical U+202F immediately before the minus sign.",
            ("throws", 12, 7, 19),
        ),
    ),
    (
        "Backtick text length",
        "Lexing",
        (
            "What is the length of the interpreted template literal with body ab, physical CRLF, c?",
            (3, 5, 6, 4),
        ),
        (
            "What is the length of the interpreted template literal with body P, physical CR, Q, physical CRLF, R?",
            (5, 6, 4, 7),
        ),
    ),
    (
        "Sparse literal keys",
        "Arrays",
        ("What is Object.keys(evaluate('[,4,,9,]')).length?", (4, 2, 3, 5)),
        ("What is Object.keys(evaluate('[1,,,2,,3]')).length?", (2, 5, 3, 6)),
    ),
    (
        "Snapshot length",
        "Arrays",
        (
            "Interpret items with deep-snapshot isolation. The input array has length 9 with only items[2] = 87 set. What length is returned?",
            (1, 2, 3, 9),
        ),
        (
            "Interpret items with deep-snapshot isolation. The input array has length 8 with only items[4] = 87 set. What length is returned?",
            (4, 8, 5, 1),
        ),
    ),
)
LETTERS = "ABCD"


def question(test):
    text, choices = test

    def label(value):
        return (
            repr(value)
            if isinstance(value, str) and value not in ("throws", "undefined")
            else str(value)
        )

    return (
        text
        + " "
        + " ".join(f"{k}) {label(v)}" for k, v in zip(LETTERS, choices, strict=True))
    )


def graph(i, rev, helper):
    nodes = {}
    sources = {}

    def node(n, name, file, lo, hi, marker):
        path = f"{ROOT}/{file}.ts"
        if path not in sources:
            sources[path] = helper.source("pure-expr", rev, path).splitlines()
        lines = sources[path]
        assert 1 <= lo <= hi <= len(lines)
        assert marker in "\n".join(lines[lo - 1 : hi]), (rev, n, marker)
        nodes[f"N{n}"] = {"name": name, "ref": [path, lo, hi]}

    # Follow observed call sites, ending at each implementation branch.
    node(
        1, "evalNode call dispatch", "evaluator/evaluator", 121, 122, "return evalCall("
    )
    node(
        2,
        "evalCall callee resolution",
        "evaluator/evaluator",
        380 if i else 377,
        387 if i else 381,
        "evalChainReceiver(" if i else "fn = evalNode(",
    )
    node(
        3,
        "JSEvaluator.compile direct runtime",
        "evaluator/runner",
        69,
        74,
        ".compileNode(node)",
    )
    node(
        4,
        "compileNode call dispatch",
        "evaluator/compile",
        242,
        243,
        "return compileCall(node)",
    )
    node(
        5,
        "compileCall callee resolution",
        "evaluator/compile",
        412 if i else 388,
        417 if i else 393,
        "return invokeCompiledCall(",
    )
    node(6, "tokenizeExpression", "index", 147, 148, ".tokenize()")
    node(7, "JSLexer.tokenize trivia pass", "lexer/lexer", 63, 67, "skipTrivia(")
    node(
        8,
        "skipTrivia whitespace test",
        "lexer/trivia",
        12,
        16,
        "isTriviaWhitespaceCode(",
    )
    node(
        9,
        "isTriviaWhitespaceCode separators",
        "lexer/char-codes",
        116 if i >= 2 else 110,
        122 if i >= 2 else 115,
        "0x2000" if i >= 2 else "CC_VT",
    )
    node(
        10,
        "JSLexer.lexToken template dispatch",
        "lexer/lexer",
        100,
        103,
        "this.lexTemplate()",
    )
    shift = int(i >= 2)
    node(
        11,
        "JSLexer.lexTemplate quasis",
        "lexer/lexer",
        246 + shift,
        249 + shift,
        "cooked: cookTemplate(",
    )
    node(
        12,
        "cookTemplate physical text",
        "lexer/template",
        27 if i >= 2 else 25,
        34 if i >= 2 else 28,
        "cooked += raw[index]",
    )
    node(
        13,
        "JSEvaluator.evaluate direct runtime",
        "evaluator/runner",
        55,
        58,
        "return evalNode(",
    )
    node(
        14,
        "evalNode array element loop",
        "evaluator/evaluator",
        126,
        131,
        "if (element === null)",
    )
    node(
        15,
        "JSEvaluator.createEnvironment",
        "evaluator/runner",
        151,
        154,
        "return createRuntimeEnvironment(",
    )
    delta = 3 if i == 3 else 0
    node(
        16,
        "createRuntimeEnvironment data preparation",
        "evaluator/context",
        364 + delta,
        367 + delta,
        "prepareContextRecord(input,",
    )
    node(
        17,
        "prepareContextRecord isolation",
        "evaluator/context",
        174 + delta,
        179 + delta,
        "copyPlainDataRootToNullPrototype(",
    )
    node(
        18,
        "copyPlainDataRootToNullPrototype",
        "evaluator/context",
        132 + delta,
        134 + delta,
        "return clonePlainDataValue(",
    )
    node(
        19,
        "clonePlainDataValue array descriptors",
        "evaluator/context",
        109 if i == 3 else 103,
        113 if i == 3 else 106,
        "key === 'length'",
    )
    routes = (
        (1, 2),
        (3, 4, 5),
        (6, 7, 8, 9),
        (10, 11, 12),
        (13, 14),
        (15, 16, 17, 18, 19),
    )
    entry = {f"R{j}": f"N{route[0]}" for j, route in enumerate(routes, 1)}
    edges = [[f"N{a}", f"N{b}"] for route in routes for a, b in pairwise(route)]
    return {"nodes": nodes, "edges": edges, "entry": entry}


def fixture():
    spec = importlib.util.spec_from_file_location("pe_runtime", HELPER)
    helper = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(helper)
    records = [
        {
            "id": f"R{i}",
            "title": name,
            "topic": topic,
            "claim": question(primary),
            "reader_claim": question(other),
        }
        for i, (name, topic, primary, other) in enumerate(QUESTIONS, 1)
    ]
    versions = []
    for i, rev in enumerate(REVISIONS):
        if i:
            assert helper.git("pure-expr", "rev-parse", rev + "^") == REVISIONS[i - 1]
        results = helper.evaluate("pure-expr", rev, ROOT, PROBE)
        assert len(results) == len(records) * 2
        version = {"rev": rev, **graph(i, rev, helper)}
        for j, key in enumerate(("answers", "reader")):
            version[key] = {
                r["id"]: LETTERS[
                    QUESTIONS[n][j + 2][1].index(results[n + j * len(records)])
                ]
                for n, r in enumerate(records)
            }
        versions.append(version)
    return {
        "id": "pe",
        "repo": "pure-expr",
        "roots": [ROOT],
        "intro": INTRO,
        "records": records,
        "versions": versions,
    }
