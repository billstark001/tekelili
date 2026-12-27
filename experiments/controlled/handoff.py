"""Study 2. Two independent views for editing, two fresh readings of each saved revision."""

import copy
import sys

from engine import SEED, begin, digest, freeze, js, save, shuffled
from fixtures import PE, PX, VERSIONS, block, oracles

CLAIMS = {
    "W": ("lexer", "skips", "U+00A0 between tokens", "A"),
    "Z": ("lexer", "skips", "U+200B between tokens", "A"),
    "N": ("cookTemplate", "normalizes", "a physical CRLF into one LF", "B"),
    "I": (
        "interpretation",
        "creates",
        "an own index 0 for a leading array elision",
        "C",
    ),
    "C": (
        "compiled evaluation",
        "creates",
        "an own index 0 for a leading array elision",
        "D",
    ),
    "S": (
        "deep-snapshot",
        "preserves",
        "the full length of arrays with trailing holes",
        "E",
    ),
}
SOURCES = {
    "A": ("lexer/char-codes.ts", 108, 125),
    "B": ("lexer/template.ts", 21, 38),
    "C": ("evaluator/evaluator.ts", 126, 138),
    "D": ("evaluator/compile.ts", 257, 269),
    "E": ("evaluator/context.ts", 97, 121),
}
VIEWS = ("text", "edges")
HISTORIES = 3
QUESTIONS = r"""
Give booleans for six new tests. W: evaluating 4 followed by a physical NBSP and +2
returns 6. Z: with U+200B instead it returns 6. N: cookTemplate on x, physical CRLF,
y has length 3. I: Object.keys of interpreted [,4] includes "0".
C: Object.keys of compiled [,8] includes "0". S: evaluating a under deep-snapshot
with a=new Array(4) yields length 4. An exception counts as false.
"""


def evidence(stage):
    return "\n".join(
        f"{tag} {path}\n{block(PE, VERSIONS[stage], PX + '/' + path, lo, hi)}"
        for tag, (path, lo, hi) in SOURCES.items()
    )


def material(records, view):
    lines = []
    for key, (sub, rel, obj, _) in CLAIMS.items():
        value, ref, rev = records[key]
        text = f"{sub} {rel} {obj}" if view == "text" else f"{sub} --{rel}--> {obj}"
        lines.append(f"[{key}] {text}: {js(value)} [v{rev}/{ref}]")
    return "\n".join(lines)


def prompt(stage, records, view, edit):
    action = (
        """Correct stale claims for the next reader. Preserve valid entries. Return
only changed entries as {"edits":{"ID":[true,"source block letter"]}}.
Replace ID with a claim key; use a boolean and one current source block A-E per edit.
If nothing changed, return {"edits":{}}."""
        if edit
        else QUESTIONS
        + """
Return {"answers":{"ID":[true,"source block letter"]}} with one [boolean,"A"-"E"]
pair per test W,Z,N,I,C,S. Use current code to resolve any conflicting old records."""
    )
    return f"""Pure-expr v{stage}. Inputs are ordinary plain data. In both evaluators a
null element in the AST means an elision. CC_CR and CC_LF mean carriage return and
line feed. Trivia skips characters accepted by isTriviaWhitespaceCode. Snapshot copy
enumerates all own keys, including length. Cite the relevant current source block by letter.
{action}
Saved records (may be stale):
{material(records, view)}
Current source:
{evidence(stage)}"""


def valid(pair):
    return (
        isinstance(pair, list)
        and len(pair) == 2
        and isinstance(pair[0], bool)
        and isinstance(pair[1], str)
        and pair[1] in SOURCES
    )


def update(before, edits, stage):
    # Apply the submitted edits, even if the answer is wrong. No oracle passed in.
    after, invalid = copy.deepcopy(before), []
    if not isinstance(edits, dict):
        return after, ["schema"]
    for key, pair in edits.items():
        if key in CLAIMS and valid(pair):
            after[key] = [*pair, stage]
        else:
            invalid.append(key)
    return after, invalid


def score_edit(before, after, stage, truth):
    required = [k for k, v in truth.items() if before[k][0] != v]
    edited = [k for k in truth if before[k] != after[k]]
    verified = [k for k in required if after[k] == [truth[k], CLAIMS[k][3], stage]]
    return {
        "required": required,
        "edited": edited,
        "verified": verified,
        "wrong": [k for k in truth if after[k][0] != truth[k]],
        "unnecessary": [k for k in edited if k not in required],
        "damaged": [k for k in edited if k not in required and after[k][0] != truth[k]],
    }


def score_read(answers, truth):
    answers = answers if isinstance(answers, dict) else {}
    right = [
        k for k, v in truth.items() if valid(answers.get(k)) and answers[k][0] == v
    ]
    cited = [k for k in right if answers[k][1] == CLAIMS[k][3]]
    return {
        "correct": right,
        "supported": cited,
        "all_correct": len(right) == len(truth),
    }


def main(name):
    expected = oracles()["handoff"]
    # This is the only point where known answers initialize model-visible records.
    seed = {k: [v, CLAIMS[k][3], 0] for k, v in expected[0]["observed"].items()}
    order = shuffled([(i, w) for i in range(1, HISTORIES + 1) for w in VIEWS], SEED)
    spec = {
        "study": "handoff",
        "stage": "calibration",
        "repo": PE,
        "refs": VERSIONS,
        "source_ranges": SOURCES,
        "claims": CLAIMS,
        "seed_records": seed,
        "order": order,
        "hidden_tests": expected,
        "source_hashes": [digest(evidence(s)) for s in range(3)],
        "primary": "corrected with current supporting source by handoff / wrong on entry",
        "secondary": "reader truth and current citation scored independently",
    }
    out, model = begin(name, ["fixtures.py", "engine.py", "handoff.py"], spec)
    results = []
    for rep, writer in order:
        records = copy.deepcopy(seed)
        for stage in (1, 2):
            tag = f"h{rep}-{writer}-v{stage}"
            rng = SEED + 100 * rep + stage
            current = expected[stage]["observed"]
            response = model.ask(
                tag, "update", prompt(stage, records, writer, True), rng, 184
            )
            snapshot, invalid = update(records, response.get("edits"), stage)
            state_hash = digest(js(snapshot))
            freeze(out / (tag + ".json"), snapshot)
            results.append(
                save(
                    model,
                    tag,
                    {
                        "kind": "update",
                        "rep": rep,
                        "writer": writer,
                        "stage": stage,
                        "submitted": response,
                        "invalid": invalid,
                        "before": digest(js(records)),
                        "snapshot": state_hash,
                        "scores": score_edit(records, snapshot, stage, current),
                    },
                )
            )
            records = snapshot
            for reader in shuffled(VIEWS, rng):
                session = tag + "-as-" + reader
                reply = model.ask(
                    session,
                    "predict",
                    prompt(stage, snapshot, reader, False),
                    rng + 1000,
                    192,
                )
                results.append(
                    save(
                        model,
                        session,
                        {
                            "kind": "read",
                            "rep": rep,
                            "writer": writer,
                            "reader": reader,
                            "stage": stage,
                            "snapshot": state_hash,
                            "submitted": reply,
                            "scores": score_read(
                                reply.get("answers"), expected[stage]["checks"]
                            ),
                        },
                    )
                )
    assert len(results) == HISTORIES * 2 * 2 * 3
    freeze(
        out / "complete.json", {"sessions": len(results), "digest": digest(js(results))}
    )


if __name__ == "__main__":
    main(sys.argv[1])
