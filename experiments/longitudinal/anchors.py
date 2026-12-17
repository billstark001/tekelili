"""Compare location hints on the frozen M0 pairs. No checkout or graph updates."""

import argparse
import io
import json
import re
import subprocess
from collections import defaultdict
from pathlib import Path

HERE = Path(__file__).resolve().parent
CASES = HERE.parent / "cases"
RESULT = HERE / "anchor-results.tsv"


def source_lines(raw):
    text = raw.decode().replace("\r\n", "\n")
    return text.removesuffix("\n").split("\n") if text else []


def files(git, tree):
    """Read regular Git blobs, without checkout filters or linked files."""
    blobs = []
    for entry in git("ls-tree", "-rz", tree).split(b"\0"):
        if entry.startswith(b"100"):
            meta, path = entry.split(b"\t", 1)
            blobs.append((meta.split()[2], path.decode()))
    data = io.BytesIO(
        git("cat-file", "--batch", input=b"".join(oid + b"\n" for oid, _ in blobs))
    )
    for oid, path in blobs:
        name, kind, size = data.readline().split()
        blob = data.read(int(size))
        if name != oid or kind != b"blob" or data.read(1) != b"\n":
            raise ValueError(path)
        if b"\0" not in blob:
            try:
                yield path, source_lines(blob)
            except UnicodeDecodeError:
                continue


def shifted(patch, line):
    """Only unchanged lines outside zero-context hunks have an image."""
    result = line
    for start, count, added in re.findall(
        rb"^@@ -(\d+)(?:,(\d+))? \+\d+(?:,(\d+))? @@", patch, re.MULTILINE
    ):
        first, size = int(start), int(count or 1)
        if first <= line < first + size:
            return None
        # A zero-length hunk inserts *after* first.
        if first < line:
            result += int(added or 1) - size
    return result


def context(old, i, new, j, radius):
    """Compare full windows. Empty lines and braces alone are weak evidence."""
    if min(i, j) <= radius or len(old) < i + radius or len(new) < j + radius:
        return False
    before = old[i - 1 - radius : i + radius]
    after = new[j - 1 - radius : j + radius]
    neighbors = before[:radius] + before[radius + 1 :]
    return before == after and any(re.search(r"\w", s) for s in neighbors)


def show(path, places):
    return "|".join(str(j) if path == p else f"{p}:{j}" for p, j in places) or "-"


def window(path, i, old, new, places, radius):
    matches = [(p, j) for p, j in places if context(old[path], i, new[p], j, radius)]
    return show(path, matches) if len(matches) == 1 else "-"


def measure(case):
    repo, base, head = (case[key] for key in ("repo", "base", "head"))

    def git(*args, input=None):
        return subprocess.check_output(
            ["git", "--no-replace-objects", "-C", HERE.parents[2] / repo, *args],
            input=input,
        )

    anchors, old = [], {}
    wanted = set()
    for key, _, _, at in case["nodes"]:
        path, number = at.rsplit(":", 1)
        i = int(number)
        if path not in old:
            old[path] = source_lines(git("cat-file", "blob", f"{base}:{path}"))
        text = old[path][i - 1]
        if i < 1 or not text.strip():
            raise ValueError(at)
        anchors.append((key, path, i, text))
        wanted.add(text.strip())

    new, hits = {}, defaultdict(list)
    for path, lines in files(git, head):
        if path in old:
            new[path] = lines
        for j, line in enumerate(lines, 1):
            if line.strip() in wanted:
                hits[line.strip()].append((path, j))
                new[path] = lines
    patches = {
        p: git(
            "diff",
            "--no-ext-diff",
            "--no-textconv",
            "--no-color",
            "--text",
            "--diff-algorithm=myers",
            "--no-indent-heuristic",
            "--inter-hunk-context=0",
            "-U0",
            f"{base}:{p}",
            f"{head}:{p}",
        )
        for p in old
        if p in new
    }

    for key, path, i, text in anchors:
        loose = hits[text.strip()]
        exact = [(p, j) for p, j in loose if new[p][j - 1] == text]
        same = [(p, j) for p, j in exact if p == path]
        scope = same if path in new else exact

        mapped = shifted(patches[path], i) if path in patches else None
        if mapped and (path, mapped) not in same:
            raise ValueError(f"{repo}/{key}: inconsistent diff")
        yield {
            "repo": repo,
            "id": key,
            "old": i,
            "original": int((path, i) in same),
            "same": len(same),
            "tree": len(exact),
            "positions": show(path, exact),
            "context1": window(path, i, old, new, scope, 1),
            "context2": window(path, i, old, new, scope, 2),
            "tree_context1": window(path, i, old, new, exact, 1),
            "diff": mapped or "-",
            "stripped": show(path, loose) if not exact else "-",
        }


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "--tsv", action="store_true", help="print regenerated observations"
    )
    args = parser.parse_args()
    rows = [
        row
        for file in sorted(CASES.glob("*.json"))
        for row in measure(json.loads(file.read_text(encoding="utf-8")))
    ]
    lines = ["\t".join(rows[0])] + ["\t".join(map(str, row.values())) for row in rows]
    if args.tsv:
        print("\n".join(lines))
        return
    if RESULT.read_text(encoding="utf-8").splitlines() != lines:
        raise SystemExit(
            "Anchor observations changed. Compare --tsv with anchor-results.tsv."
        )
    print(
        "repo total original | stale same_unique tree_unique context1 context2 tree_context1 diff missing"
    )
    for name in sorted({r["repo"] for r in rows}) + ["TOTAL"]:
        sample = [r for r in rows if name in (r["repo"], "TOTAL")]
        stale = [r for r in sample if not r["original"]]
        print(
            name,
            len(sample),
            len(sample) - len(stale),
            "|",
            len(stale),
            sum(r["same"] == 1 for r in stale),
            sum(r["tree"] == 1 for r in stale),
            *(
                sum(r[k] != "-" for r in stale)
                for k in ("context1", "context2", "tree_context1", "diff")
            ),
            sum(not r["tree"] for r in stale),
        )


if __name__ == "__main__":
    main()
