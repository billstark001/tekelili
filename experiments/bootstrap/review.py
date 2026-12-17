"""Replay the bounded reads of both independent reviews and verify their visible output."""

import hashlib
import json
import re
import subprocess
from pathlib import Path
from tempfile import TemporaryDirectory

from replay import HERE, TK, build


def read(root, group, used, remaining, command, *args):
    assert remaining > 0 and used < 25, "budget exhausted"
    if command == "tk":
        assert (
            group == "graph"
            and args[0] in ["status", "find", "expand", "show"]
            and not any(s.startswith(("--root", "--graph")) for s in args)
        )
        r = subprocess.run(
            [TK, "--root", root, *args], capture_output=True, text=True, check=False
        )
        out = r.stdout or r.stderr
    else:
        assert command in ["r", "g", "ls"]
        files = sorted(
            f.relative_to(root).as_posix()
            for f in root.rglob("*")
            if f.is_file() and ".tekelili" not in f.parts and f.name != "Cargo.lock"
        )
        if command == "r":
            file, a, b = args
            assert file in files
            out = "\n".join(
                f"{i} {s}"
                for i, s in enumerate((root / file).read_text().splitlines(), 1)
                if int(a) <= i <= int(b)
            )
        elif command == "g":
            term, *scope = args
            rx = re.compile(term, re.IGNORECASE)
            out = "\n".join(
                f"{f}:{i} {s}"
                for f in files
                if not scope or any(f.startswith(k) for k in scope)
                for i, s in enumerate((root / f).read_text().splitlines(), 1)
                if rx.search(s)
            )
        else:
            out = "\n".join(files)
    out = out.strip("\n") or "(empty)"
    visible = out[: min(3500, remaining)]
    rec = {
        "query": [command, *args],
        "chars": len(visible),
        "cut": len(visible) < len(out),
        "sha256": hashlib.sha256(visible.encode()).hexdigest(),
    }
    return rec


def verify(root, group):
    entries = (HERE / (group + ".jsonl")).read_text().splitlines()
    left = 20000
    graph_chars = 0
    cuts = 0
    for i, line in enumerate(entries):
        saved = json.loads(line)
        result = read(root, group, i, left, *saved["query"])
        assert result == saved, (group, i + 1, saved, result)
        left -= result["chars"]
        if result["query"][0] == "tk":
            graph_chars += result["chars"]
        cuts += result["cut"]
    print(
        group,
        len(entries),
        "reads",
        20000 - left,
        "chars incl.",
        graph_chars,
        "graph chars",
        cuts,
        "truncations",
    )


if __name__ == "__main__":
    with TemporaryDirectory() as tmp:
        after = build(Path(tmp))
        for group in ("docs", "graph"):
            verify(after, group)
