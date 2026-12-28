"""Retrospective shell-output audit. A returned line does not imply comprehension."""

import re
import shlex
from itertools import groupby

ALLOWED = {"rg", "cat", "head", "tail", "sed", "nl", "grep", "find", "awk", "ls"}
RECORD = re.compile(r"\[(R[1-8])\]|\|\s*(R[1-8])\s*\|")
VALUE = re.compile(
    r"(?:(?:Previous|Submitted) verdict = |Assessment: )(YES|NO|UNKNOWN)\b"
)
LOC = re.compile(r"\S+\.(?:ts|tsx|py):\d+")
PREFIX = re.compile(r"^(?:(?:\./)?[^\s:]+\.(?:py|tsx?|diff|md)[:-])?(?: *\d+[\t:-])?")


def _commands(command):
    """Tokenize for review only. Never evaluate shell text."""
    outer = shlex.split(command)
    if (
        len(outer) == 3
        and outer[0].split("/")[-1] in ("zsh", "bash", "sh")
        and outer[1] in ("-lc", "-c")
    ):
        command = outer[-1]
    lex = shlex.shlex(
        command.replace("\n", ";"), posix=True, punctuation_chars=";&|()<>"
    )
    lex.whitespace_split = True
    lex.commenters = ""
    for op, tokens in groupby(lex, lambda s: bool(re.fullmatch(r"[;&|()<>]+", s))):
        yield op, list(tokens)


def _inspect(command, action, graph):
    flags = set()
    try:
        for op, words in _commands(command):
            if op:
                if any(">" in w or "(" in w for w in words):
                    flags.add("redirection or subshell")
                continue
            cmd = words[0]
            if cmd == "tkll":
                if not graph:
                    flags.add("tkll unavailable")
                verb = next((w for w in words[1:] if not w.startswith("-")), "")
                if verb in action:
                    action[verb] += 1
                else:
                    flags.add("unexpected tkll action")
            elif cmd not in ALLOWED:
                flags.add(f"unlisted command: {cmd[:40]}")
            for word in words:
                if re.search(r"(^|=)(/|~|\$HOME)|(^|/)\.\.(/|$)|://", word):
                    flags.add("possible external path")
                if ".tekelili" in word or "graph.json" in word:
                    flags.add("possible raw graph")
                if (
                    "`" in word
                    or word in ("-exec", "-delete", "-execdir")
                    or (cmd == "sed" and word.startswith("-i"))
                ):
                    flags.add("possible execution or edit")
    except ValueError:
        flags.add("unparsed shell")
    return sorted(flags)


def _lines(files):
    return {
        line.strip()
        for data in files
        for line in data.decode(errors="replace").splitlines()
        if len(line.strip()) >= 5
    }


def classify(job, row, events):
    """Measure completed shell calls, attempted graph operations and actual line returns.

    B's v0 manual uses citation markers in prose, so those indicate a returned
    excerpt, not necessarily the complete claim. Flags require human review.
    Explicit filename mentions are separate from matched output because bare
    searches may return records too. A nonzero shell exit includes no matches.
    Source and diff matches use nontrivial lines (>=5 stripped characters)
    to filter out indentation and isolated braces.
    """
    case, rep, phase, arm = job["id"].split("-")
    files = job["src"]
    source_lines = _lines(v for k, v in files.items() if k != "changes.diff")
    diff_lines = _lines([files.get("changes.diff", b"")])
    actions = dict.fromkeys(("find", "show", "expand", "status"), 0)
    flags = []
    seen, unknown, anchors = set(), set(), set()
    source = diff = False
    shell = chars = 0
    failed_calls = []
    handoff_attempt = diff_attempt = False
    for event in events:
        if (
            event.get("type") != "item.completed"
            or event["item"]["type"] != "command_execution"
        ):
            continue
        item = event["item"]
        cmd, out = item["command"], item["aggregated_output"]
        shell += 1
        if item["exit_code"] != 0:
            failed_calls.append({"call": shell, "exit": item["exit_code"]})
        handoff_attempt |= "handoff.md" in cmd
        diff_attempt |= "changes.diff" in cmd
        chars += len(out)
        for reason in _inspect(cmd, actions, arm in {"C", "I", "V", "U"}):
            flags.append({"call": shell, "reason": reason})
        for raw in out.splitlines():
            line = PREFIX.sub("", raw).strip()
            if line in diff_lines and (
                line.startswith(("+", "-", "@@")) or "changes.diff:" in raw
            ):
                diff = True
            if line in source_lines and (
                line not in diff_lines
                or "changes.diff:" not in raw
                and ("changes.diff" not in cmd or re.search(r"\.(?:tsx?|py)[:-]", raw))
            ):
                source = True
            match = RECORD.search(line)
            if not match or arm == "A":
                continue
            rid = match[1] or match[2]
            loc = bool(LOC.search(line))
            if loc:
                anchors.add(rid)
            verdict = VALUE.search(line)
            if verdict or (arm == "B" and phase == "write" and loc):
                seen.add(rid)
                if verdict and verdict[1] == "UNKNOWN":
                    unknown.add(rid)
    if row.get("id", job["id"]) != job["id"] or (
        "calls" in row and len(row["calls"]) != shell
    ):
        raise ValueError("job and event log mismatch")
    return {
        "id": job["id"],
        "case": case,
        "rep": int(rep),
        "arm": arm,
        "phase": phase,
        "shell": shell,
        "failed": len(failed_calls),
        "failed_calls": failed_calls,
        "handoff_attempt": handoff_attempt,
        "diff_attempt": diff_attempt,
        "chars": chars,
        "over_budget": shell > 8,
        "tkll": actions,
        "source": source,
        "diff": diff,
        "material": bool(seen),
        "seen_ids": sorted(seen),
        "unknown_ids": sorted(unknown),
        "anchor_ids": sorted(anchors),
        "flags": flags,
    }
