"""Independent reverse impact reviews. Separate budgets for prior memory and source."""

import hashlib
import json
import re
import sys
import time

from lab import HERE, OUT, READ, ROUNDS, memory, pages, source, tk

TASKS = json.loads((HERE / "tasks.json").read_text())
# Exploratory replication of the session review, after inspecting the first three answers.
TASKS["session2"] = TASKS["session"]
LIMITS = {"code": 12000, "memory": 4800}
MAX_CALLS = 24
CHUNK = 2400


def paired(n):
    """Render the graph's facts and outgoing links into ordinary topic pages."""
    out = OUT / f"D{n}"
    out.mkdir(exist_ok=True)
    first = {}
    for wave in range(1, n + 1):
        items = json.loads((OUT / f"C{wave}/graph.json").read_text())["current"][
            "items"
        ]
        for key in items:
            first.setdefault(key, wave)
    docs = {}
    for key, node in items.items():
        if node["type"] != "abstraction":
            continue
        lines = docs.setdefault(first[key], [f"# 第 {first[key]} 轮主题及后续更新"])
        lines.extend([f"## {node['name']} [{key}]", node["description"]])
        for ref in node.get("sources", []):
            lines.append(f"{ref['path']}:{ref['start']}")
        for eid, edge in items.items():
            if edge["type"] == "relation" and edge["from"] == key:
                dest = edge["to"]
                # The paired notes are Chinese. Only built-in names are translated.
                encoded = edge["predicate"]
                predicate = (
                    "包含"
                    if encoded == "tkll:contains"
                    else encoded.removeprefix("text:")
                )
                lines.append(
                    f"- [{eid}] {predicate} {items[dest]['name']} [{dest}] {edge.get('description', '')}".rstrip()
                )
        for aid, a in items.items():
            if a["type"] == "annotation" and (
                a["target"] == key or items[a["target"]].get("from") == key
            ):
                lines.append(f"> [{aid}] @{a['target']} {a['content']} ({a['origin']})")
    for i, lines in docs.items():
        (out / f"round{i}.md").write_text("\n".join(lines) + "\n")
    return out


def size(n, arm):
    folder = OUT / f"{arm}{n}"
    if arm == "C":
        return len(tk(folder, n, "find"))
    return sum(map(len, pages(folder).values()))


def intro(sid, arm, q):
    n = q["round"]
    helptext = (
        "tk find [词]，tk show ID，tk expand ID --incoming --depth 2 可反向查找，tk status [ID] 仅比对原锚点。建议按词找到起点，沿关系反查，另查相关决定。"
        if arm == "C"
        else "list 列页，page 文件名 [首行 末行]，note 'Python正则' 跨页忽略大小写匹配行。建议按词找到起点，沿引用反查，另查相关决定。"
    )
    return (
        READ.format(sid=sid).replace("lab.py", "read.py")
        + helptext
        + f"""
latexmk {ROUNDS[n-1]['rev'][:10]}。评审问题如下。
{q['question']}
仅用本组命令，禁止自行读其他文件、咨询、委派或联网。材料含多轮历史与模拟约定（没有验收回执），可能过时或遗漏。请用已有材料引导查证，用当前代码复核。给出具体影响路径、重要符号和边界，说明复用了什么，列出相关的仍有效约定、证据编号和具体要求，区分未核实内容。请勿猜测。
两项独立查阅预算：旧材料 {LIMITS['memory']} 字符，当前代码 {LIMITS['code']} 字符。合计最多 {MAX_CALLS} 次，单次最多 {CHUNK} 字符。可在查询命令最前面加 +偏移量,上限，例如 +0,900 note '缓存' 或 +0,900 tk find 缓存，按字符分段。不要转储全库。最后用 answer <<'END' 写入约 700 字中文答案，以单独一行 END 结束。"""
    )


def fetch(arm, n, cmd, args):
    if cmd in ("ls", "r", "g"):
        return source(n, cmd, args)
    return memory(OUT / f"{arm}{n}", arm, n, cmd, args)


def main(task, arm, *words):
    at = time.time()
    q = TASKS[task]
    n = q["round"]
    assert arm in ("B", "C", "D")
    sid = f"{task} {arm}"
    file = OUT / f"{task}-{arm}.jsonl"
    log = (
        [json.loads(line) for line in file.read_text().splitlines()]
        if file.exists()
        else []
    )
    if log and log[-1]["cmd"] == "answer":
        sys.exit("sealed")
    remaining = LIMITS.copy()
    calls = MAX_CALLS
    for t in log:
        if t.get("kind"):
            remaining[t["kind"]] -= t["chars"]
            calls -= 1
    offset, cap = 0, CHUNK
    if words[0].startswith("+"):
        offset, cap = map(int, words[0][1:].split(","))
        words = words[1:]
        assert offset >= 0 and cap > 0
    cmd, *args = words
    entry = {"at": at, "cmd": cmd, "args": args}
    if cmd == "start":
        assert size(n, arm) > LIMITS["memory"]
        result = intro(sid, arm, q)
    elif not log:
        sys.exit("start first")
    elif cmd == "answer":
        entry["answer"] = sys.stdin.read().strip()
        assert entry["answer"]
        result = "sealed"
    else:
        kind = "code" if cmd in ("ls", "r", "g") else "memory"
        if remaining[kind] <= 0 or calls <= 0:
            sys.exit("budget exhausted for " + kind + " " + str(remaining))
        try:
            result = fetch(arm, n, cmd, args).rstrip() or "(no matches)"
        except (OSError, ValueError, KeyError, IndexError, re.error) as err:
            result = "error: " + str(err)[:200]
            entry["error"] = True
        limit = min(cap, CHUNK, remaining[kind])
        entry.update(kind=kind, offset=offset, clipped=len(result) > offset + limit)
        result = result[offset : offset + limit]
        calls -= 1
        remaining[kind] -= len(result)
    entry.update(
        end=time.time(),
        chars=len(result),
        sha256=hashlib.sha256(result.encode()).hexdigest(),
    )
    with file.open("a") as f:
        print(json.dumps(entry, ensure_ascii=False), file=f)
    print(result)
    print("截断" if entry.get("clipped") else "", remaining, "可查", calls)


if __name__ == "__main__":
    if sys.argv[1] == "pair":
        n = int(sys.argv[2])
        paired(n)
        print(n, {arm: size(n, arm) for arm in "BCD"})
    else:
        main(*sys.argv[1:])
