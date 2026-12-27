"""Two executable, synthetic release histories. No generated model code enters these functions."""

import inspect
import random
from collections import Counter

# Published fields and their order are fixed over each history.
OUTPUTS = {
    "jobs": [
        "preview",
        "receipt",
        "error",
        "badge",
        "export",
        "log",
        "audit",
        "mirror",
    ],
    "events": [
        "inbox",
        "ledger",
        "audit",
        "chart",
        "notify",
        "digest",
        "badge",
        "relay",
    ],
}
MODES = {
    "jobs": ["ready", "failed", "pending", "cancelled"],
    "events": ["mobile", "web", "api", "batch"],
}
SETTINGS = {
    "jobs": [
        ("ABCDDCBA", ("ready", "failed"), ("pending", "cancelled")),
        ("ACBDDABC", ("ready", "pending"), ("failed", "cancelled")),
        ("ACCBDDBA", ("ready", "cancelled"), ("pending", "failed")),
    ],
    "events": [
        ("UVWXWXUV", ("web", "api"), "web"),
        ("UWVXWXVU", ("api", "batch"), "batch"),
        ("UWXVUXVW", ("mobile", "api"), "web"),
    ],
}


def jobs(config, output, mode):
    assignments, fresh, retry = config
    route = assignments[
        [
            "preview",
            "receipt",
            "error",
            "badge",
            "export",
            "log",
            "audit",
            "mirror",
        ].index(output)
    ]
    foreground = set(fresh)
    diagnostics = set(retry)
    pinned = (diagnostics - {"cancelled", "failed"}) | {"ready"}
    if "pending" not in pinned:
        pinned.add("cancelled")
    archived = {"ready", "failed", "pending", "cancelled"} - pinned
    windows = {"A": foreground, "B": diagnostics, "C": pinned, "D": archived}
    return mode in windows[route], route


def events(config, output, mode):
    assignments, direct, mirror = config
    route = dict(
        zip(
            ["inbox", "ledger", "audit", "chart", "notify", "digest", "badge", "relay"],
            assignments,
        )
    )[output]
    all_sources = {"mobile", "web", "api", "batch"}
    live = set(direct)
    fallback = all_sources - live
    aliases = {"api": "mobile", "mobile": "web", "web": "batch", "batch": "api"}
    echoed = {aliases[s] for s in live}
    if mirror not in echoed:
        echoed.remove(min(echoed))
        echoed.add(mirror)
    queues = {"U": live, "V": echoed, "W": fallback, "X": all_sources - echoed}
    return mode in queues[route], route


DOMAINS = tuple(OUTPUTS)
VIEWS = ("T", "E", "G")
ROUTE = {"jobs": "ABCD", "events": "UVWX"}
RELATION = {
    "jobs": ("uses latest during", "-> latest ->"),
    "events": ("receives events from", "-> receives ->"),
}
DESCRIPTION = {
    "jobs": "For each build output and status, ON means it reads the latest job. OFF means it reads the last successful job. Only the route selection is tested, even when the two jobs coincide.",
    "events": "For each sink and source, ON means the sink receives events from that source. OFF means those events are filtered out.",
}
GUIDE = """In this specification the Python function returns a pair. The first value determines ON (true) or OFF (false); the second value is the authoritative routing clause letter. The supplied configuration is in effect now."""


def source(domain, stage):
    return f"{GUIDE}\n{inspect.getsource(globals()[domain]).strip()}\nconfig = {SETTINGS[domain][stage]!r}"


def inventory(domain):
    pairs = [(x, y) for x in OUTPUTS[domain] for y in MODES[domain]]
    random.Random(domain + "names-409").shuffle(pairs)
    return {f"R{i:02}": pair for i, pair in enumerate(pairs, 1)}


def actual(domain, stage):
    impl = globals()[domain]
    config = SETTINGS[domain][stage]
    result = {}
    for k, (out, mode) in inventory(domain).items():
        flag, origin = impl(config, out, mode)
        result[k] = ("ON" if flag else "OFF") + "@" + origin
    return result


def bit(record):
    return record.split("@")[0] == "ON"


def delta(a, b):
    return {k for k in a if bit(a[k]) != bit(b[k])}


def display(domain, stage, view, records):
    """E uses the same row order as T. G groups the exact E lines by mode."""
    book = inventory(domain)
    rng = random.Random(domain + str(stage) + "order-491")
    modes = rng.sample(MODES[domain], 4)
    buckets = [[k for k in book if book[k][1] == m] for m in modes]
    for bucket in buckets:
        rng.shuffle(bucket)
    keys = (
        [k for b in buckets for k in b]
        if view == "G"
        else [k for group in zip(*buckets, strict=True) for k in group]
    )
    verb = RELATION[domain][view != "T"]
    lines = []
    for k in keys:
        output, mode = book[k]
        if view == "code":
            lines.append(f"{k} {output} {mode}")
        else:
            lines.append(f"{k} {output} {verb} {mode} | {records[k]}")
    return "\n".join(lines)


def writer(domain, stage, view, records):
    return f"""Maintain the release notes of the {domain} service at revision {stage}.
{DESCRIPTION[domain]}
The saved inventory is a complete list of pairs from the previous handoff. Some entries may be wrong.
Each value is the flag followed by @ and its routing clause. Correct both fields, including a changed clause with an unchanged flag. Omit entries already correct. Assess every row independently.
Return only a flat JSON object mapping changed record IDs to strings. Use exactly ON or OFF followed by @ and a single current clause letter from {ROUTE[domain]}. Return an empty object for no changes.

Saved inventory:
{display(domain, stage, view, records)}

Current code:
{source(domain, stage)}"""


def apply(domain, prior, answer):
    updated = prior.copy()
    bad = []
    if not isinstance(answer, dict):
        return updated, ["schema"]
    allowed = {v + "@" + t for v in ("ON", "OFF") for t in ROUTE[domain]}
    for k, v in answer.items():
        if k in prior and isinstance(v, str) and v in allowed:
            updated[k] = v
        else:
            bad.append(k)
    return updated, bad


def verify():
    for domain in DOMAINS:
        for i in range(3):
            facts = actual(domain, i)
            assert len(facts) == 32 and sum(map(bit, facts.values())) == 16
            if i:
                old = actual(domain, i - 1)
                diff = delta(old, facts)
                assert sum(bit(facts[k]) for k in diff) * 2 == len(diff)
                assert sorted(display(domain, i, "E", facts).splitlines()) == sorted(
                    display(domain, i, "G", facts).splitlines()
                )
                assert display(domain, i, "E", facts) != display(domain, i, "G", facts)
                text, edges = RELATION[domain]
                assert display(domain, i, "T", facts).replace(text, edges) == display(
                    domain, i, "E", facts
                )
                assert Counter(facts.values()) == Counter(old.values())
                assert len(diff) == 16 and sum(old[k] != facts[k] for k in old) == 24
            # Independent manual routing tables in mode order. Match every cell.
            expected = {
                "jobs": (
                    "1100 0011 1010 0101",
                    "1010 0101 1001 0110",
                    "1001 0110 1010 0101",
                ),
                "events": (
                    "0110 1100 1001 0011",
                    "0011 1001 1100 0110",
                    "1010 1100 0101 0011",
                ),
            }[domain][i].split()
            for k, (out, mode) in inventory(domain).items():
                route = SETTINGS[domain][i][0][OUTPUTS[domain].index(out)]
                flag = (
                    expected[ROUTE[domain].index(route)][MODES[domain].index(mode)]
                    == "1"
                )
                assert facts[k] == ("ON" if flag else "OFF") + "@" + route
