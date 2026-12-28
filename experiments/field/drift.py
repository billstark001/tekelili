"""Compare the stored coordinates with the same file in two Git snapshots.

The detection view takes tkll status as the fixed-range check. The detail view
first looks for the exact old lines anywhere in the new file, then projects
the interval through a line diff if necessary. A projection is a review hint.
No behavioral tests, scoring ranges, claims or answers enter either view.
"""

import hashlib
from difflib import SequenceMatcher
from functools import lru_cache


def _short(text, cap):
    return text if len(text) <= cap else text[: cap - 1] + "…"


def _hash(lines):
    return hashlib.sha256("\n".join(lines).encode()).hexdigest()[:10]


@lru_cache(maxsize=64)
def _diff(before, after):
    return SequenceMatcher(None, before, after, autojunk=False).get_opcodes()


def _project(before, after, start, stop):
    """Return a zero-based half-open candidate, or abstain after large edits."""
    old = before[start:stop]
    width = len(old)
    hits = [
        i for i, t in enumerate(after) if t == old[0] and after[i : i + width] == old
    ]
    if hits:
        pos = min(hits, key=lambda i: abs(i - start))
        label = (
            "exact" if len(hits) == 1 else f"{len(hits)} exact matches, closest shown"
        )
        return (pos, pos + width, label)
    spans = []
    for op, i, j, k, l in _diff(before, after):
        if op == "insert":
            if start < i < stop:
                spans.append((k, l))
            continue
        if i >= stop or j <= start:
            continue
        if op == "equal":
            spans.append((k + max(i, start) - i, k + min(j, stop) - i))
        elif op == "replace":
            if max(j - i, l - k) > 12:
                return None
            spans.append((k, l))
    if not spans or spans[-1][1] - spans[0][0] > 12:
        return None
    return spans[0][0], spans[-1][1], "diff candidate, uncertain"


def _packet(anchor, old, new):
    key, path, lo, hi = anchor
    before = tuple(old[path].decode().splitlines())
    assert 1 <= lo <= hi <= len(before)
    saved = before[lo - 1 : hi]
    old_excerpt = _short(" | ".join(t.strip() for t in saved), 115)
    header = f"{key} {path} old L{lo}-{hi} {_hash(saved)} {old_excerpt}"
    if path not in new:
        return header + "\nFile missing. No mapping."
    after = tuple(new[path].decode().splitlines())
    candidate = _project(before, after, lo - 1, hi)
    if candidate is None:
        return header + "\nDeleted or broadly rewritten. No reliable mapping."
    start, stop, reason = candidate
    current = after[start:stop]
    snippet = " | ".join(
        f"{i} {line.strip()}" for i, line in enumerate(current, start + 1)
    )
    packet = (
        f"{header}\nCurrent L{start + 1}-{stop} ({reason}) {_hash(current)} {snippet}"
    )
    # Where space permits, include surrounding lines independently of the
    # candidate hash. A nearby insertion can change an unchanged clause.
    for i in (stop, stop + 1, start - 1, start - 2):
        if 0 <= i < len(after) and after[i].strip():
            extra = f" | nearby {i + 1} {after[i].strip()}"
            if len(packet) + len(extra) <= 435:
                packet += extra
    return _short(packet, 435)


def alerts(case, old, new, status, detail=False):
    """Build agent-visible text exclusively from identifiers and source anchors."""
    anchors = [(r["id"], *r["old_anchor"]) for r in case["records"]]
    buckets = {
        "Mismatch or missing": [],
        "Same range in changed file": [],
        "Unchanged file and range": [],
    }
    for key, path, *_ in anchors:
        if not status[key]["matches"] or path not in new:
            label = "Mismatch or missing"
        elif old[path] != new[path]:
            label = "Same range in changed file"
        else:
            label = "Unchanged file and range"
        buckets[label].append(key)
    report = ["Automatic check of saved source ranges at their original coordinates"]
    report.extend(
        f"{label} — {', '.join(keys) or 'none'}" for label, keys in buckets.items()
    )
    report.append(
        "A mismatch may reflect moved code. A match may miss changes in callers. Neither establishes behavior."
    )
    if detail:
        report.append(
            "Source comparison (SHA-256 prefixes over LF-joined lines). Review each candidate against the current implementation."
        )
        report.extend(_packet(anchor, old, new) for anchor in anchors)
    return "\n".join(report)
