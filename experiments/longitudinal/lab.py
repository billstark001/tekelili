"""Versioned memory construction and independent reading trials on pinned Go code."""

import json
import os
import re
import shutil
import subprocess
import sys
import time
from pathlib import Path

HERE = Path(__file__).resolve().parent
ROOT = HERE.parents[1]
REPO = ROOT.parent / "latexmk"
OUT = Path(os.getenv("TKLL_LAB", ROOT / "target/longitudinal")).resolve()
TK = ROOT / "target/debug/tkll"
ROUNDS = json.loads((HERE / "rounds.json").read_text())


def setup():
    OUT.mkdir(exist_ok=True, parents=True)
    for i, r in enumerate(ROUNDS, 1):
        dst = OUT / f"src{i}"
        dst.mkdir()
        archive = subprocess.check_output(
            ["git", "-C", REPO, "archive", r["rev"], "--", "packages"]
        )
        subprocess.run(["tar", "-xf", "-", "-C", dst], input=archive, check=True)
        print(r["rev"][:10], len(list(dst.rglob("*.go"))))


def tk(folder, n, *args, data=None):
    cmd = [TK, "--root", OUT / f"src{n}", "--graph", folder / "graph.json", *args]
    r = subprocess.run(cmd, input=data, text=True, capture_output=True, check=False)
    if r.returncode:
        raise ValueError(r.stderr.strip())
    return r.stdout.rstrip()


def graph_edit(folder, n, body):
    current = json.loads((folder / "graph.json").read_text())["current"]
    operations = []
    for line in body.splitlines():
        if not line.strip():
            continue
        kind, *fields = [x.strip() for x in line.split("|")]
        key = fields[0]
        if kind == "-":
            operations.append({"op": "delete", "id": key})
            continue
        if kind == "N":
            _, name, description, loc = fields
            item = {"type": "abstraction", "name": name, "description": description}
            if loc != "-":
                path, lineno = loc.rsplit(":", 1)
                item["sources"] = [json.loads(tk(folder, n, "anchor", path, lineno))]
        elif kind == "E":
            _, src, verb, dest, *detail = fields
            item = {
                "type": "relation",
                "from": src,
                "predicate": verb,
                "to": dest,
                "description": " ".join(detail),
            }
        elif kind == "A":
            _, target, content = fields
            item = {
                "type": "annotation",
                "target": target,
                "content": content,
                "origin": "round" + str(n),
            }
        else:
            raise ValueError("unknown record: " + line[:80])
        operations.append(
            {
                "op": "update" if key in current["items"] else "create",
                "id": key,
                "item": item,
            }
        )
    batch = json.dumps(
        {
            "baseRevision": current["revision"],
            "author": f"C{n}",
            "operations": operations,
        },
        ensure_ascii=False,
    )
    preview = json.loads(tk(folder, n, "apply", "--preview", data=batch))["preview"]
    result = tk(folder, n, "apply", data=batch)
    assert json.loads(tk(folder, n, "history")) == preview
    return result + " " + str(len(preview["changes"])) + " changed"


def pages(folder):
    return {p.name: p.read_text() for p in sorted(folder.glob("*.md"))}


def write_docs(folder, body):
    edits = re.split(r"(?m)^@@ ([a-zA-Z0-9_.-]+\.md) *$", body)
    if len(edits) < 3 or edits[0].strip():
        raise ValueError("expected @@ filename.md")
    for f, t in zip(edits[1::2], edits[2::2]):
        if not t.strip():
            raise ValueError("empty page")
    for f, t in zip(edits[1::2], edits[2::2]):
        (folder / f).write_text(t.strip() + "\n")
    return "saved " + str({k: len(v) for k, v in pages(folder).items()})


def source(n, cmd, args):
    src = OUT / f"src{n}"

    def path(s):
        p = (src / s).resolve()
        if not p.is_relative_to(src.resolve()):
            raise ValueError("outside source")
        return p

    if cmd == "ls":
        return "\n".join(
            s
            for s in sorted(str(p.relative_to(src)) for p in src.rglob("*.go"))
            if re.search(args[0], s, re.IGNORECASE)
        )
    if cmd == "r":
        file, lo, hi = args
        lines = path(file).read_text().splitlines()
        return "\n".join(
            f"{i+1} {lines[i]}"
            for i in range(max(0, int(lo) - 1), min(int(hi), len(lines)))
        )
    if cmd == "g":
        paths = [str(path(a).relative_to(src)) for a in args[1:]]
        r = subprocess.run(
            [
                "rg",
                "--no-heading",
                "--no-config",
                "--sort",
                "path",
                "--color",
                "never",
                "-nH",
                "-g",
                "*.go",
                "-e",
                args[0],
                "--",
                *(paths or ["packages"]),
            ],
            cwd=src,
            check=False,
            capture_output=True,
            text=True,
        )
        return r.stdout or r.stderr
    if cmd == "diff" and n > 1:
        return subprocess.check_output(
            [
                "git",
                "-C",
                REPO,
                "diff",
                "-U1",
                ROUNDS[n - 2]["rev"],
                ROUNDS[n - 1]["rev"],
                "--",
                *args,
            ],
            text=True,
        )
    raise ValueError("unknown source command")


def memory(folder, arm, n, cmd, args):
    if arm == "C":
        if (
            cmd != "tk"
            or args[0] not in ("find", "show", "status", "expand")
            or any(x.startswith(("--root", "--graph")) for x in args)
        ):
            raise ValueError("use tk find/show/status/expand")
        return tk(folder, n, *args)
    docs = pages(folder)
    if cmd == "list":
        return "\n".join(
            f"{k} ({len(t)}) " + t.splitlines()[0] for k, t in docs.items()
        )
    if cmd == "page":
        f, *limits = args
        lines = docs[f].splitlines()
        a, b = map(int, limits) if limits else (1, len(lines))
        return "\n".join(lines[a - 1 : b])
    if cmd == "note":
        return "\n".join(
            f"{k}:{i} {line}"
            for k, t in docs.items()
            for i, line in enumerate(t.splitlines(), 1)
            if re.search(args[0], line, re.IGNORECASE)
        )
    raise ValueError("use list/page/note")


READ = """仅通过 python3 experiments/longitudinal/lab.py {sid} 命令访问当前版本 Go 源码与本组材料。串行，可一次 shell 运行多条命令。路径从 packages/ 开始。
ls 文件名正则     g 'rg正则' [路径...]     r 文件 首行 末行
"""
HELP = {
    "B": """list 列旧文档，note '忽略大小写的Python正则' 全文带行号，page 文件名 [首行 末行]。
write <<'END' 用 Markdown 写入，按主题自由组织，行首 @@ topic.md 开一篇（英文文件名），一个批次可多篇，每篇按文件名新增或整体覆盖。请用正常的项目笔记写法，包含上下游和关键符号，留可查的 packages/路径:行号。可以编辑旧文档、写跨页链接或有明确范围的后续勘误。""",
    "C": """tk find [词]、tk show ID、tk expand ID [--incoming|--outgoing] [--depth N] [--relation 谓词]、tk status [ID] 查旧图。
write <<'END' 用每行一条记录提交真实 tkll 图，按 ID 新增或整项替换，脚本自动算锚点并预览提交。格式如下，不加标题，字段内部禁止竖线。
N|唯一id|名称含关键符号|实现说明|packages/完整路径.go:行号
E|边id|使用者id|依赖谓词|被用对象id|可选细节
A|备注id|节点或边id|内容
-|删除的id
节点没有位置时最后字段用 - 。所有类型共享 ID 空间，尽量用短英文 ID。连接可复用的上下游，注意边方向，沿用仍有效的 ID；约定用备注附在相关对象上。""",
}


def start(sid, n, arm):
    r = ROUNDS[n - 1]
    return (
        READ.format(sid=sid)
        + HELP[arm]
        + f"""
diff 文件 可查与上轮差异。每轮限 44 次读取/共 72000 字符，单次上限 6500。write 可多次，最后用 done 封存。写入和 done 不扣读取预算。
你是第 {n} 轮接手的维护者，仓库 latexmk {r['rev'][:10]}。只查本组和此版本代码，禁止外部材料、其他文件或会话。基于证据积累可复用的独立调查，留给后人，涉及其他轮的内容要衔接。不要编造。"""
        + (
            "每次建设覆盖约 18–25 个值得单独讨论的机制或概念，提交内容合计约 3500–5000 字符，避免填充。"
            if n < 4
            else "只做所需维护，不限篇幅。"
        )
        + "\n"
        + r["brief"]
        + "\n以下均为实际评审需要记录的模拟决定（非项目政策），尚无验收回执。\n"
        + "\n".join(r["decisions"])
    )


def invoke(sid, cmd, *args):
    before = time.time()
    if not re.fullmatch("[BC][1-4]", sid):
        raise ValueError("bad id")
    arm, n = sid[0], int(sid[1])
    folder = OUT / sid
    file = OUT / (sid + ".jsonl")
    log = (
        [json.loads(s) for s in file.read_text().splitlines()] if file.exists() else []
    )
    if log and log[-1]["cmd"] == "done":
        sys.exit("sealed")
    left = 72000 - sum(t["chars"] for t in log if t["cmd"] not in ("start", "write"))
    calls = 44 - sum(t["cmd"] not in ("start", "write") for t in log)
    info = {"cmd": cmd, "args": args, "at": before}
    try:
        if cmd == "start":
            if not log:
                if n == 1:
                    folder.mkdir()
                    if arm == "C":
                        tk(folder, n, "init")
                else:
                    prev = arm + str(n - 1)
                    previous = OUT / (prev + ".jsonl")
                    if (
                        not previous.is_file()
                        or json.loads(previous.read_text().splitlines()[-1])["cmd"]
                        != "done"
                    ):
                        sys.exit("previous round must be sealed first")
                    shutil.copytree(OUT / prev, folder)
            out = start(sid, n, arm)
        elif not log:
            sys.exit("start first")
        elif cmd == "write":
            info["body"] = sys.stdin.read()
            out = (
                graph_edit(folder, n, info["body"])
                if arm == "C"
                else write_docs(folder, info["body"])
            )
        elif cmd == "done":
            if not any(t["cmd"] == "write" and not t.get("error") for t in log):
                sys.exit("write first")
            out = "sealed"
        else:
            if min(left, calls) <= 0:
                sys.exit("write then done")
            out = (
                source(n, cmd, args)
                if cmd in ("ls", "g", "r", "diff")
                else memory(folder, arm, n, cmd, args)
            )
            out = out.rstrip() or "(no matches)"
            info["clipped"] = len(out) > min(6500, left)
            out = out[: min(6500, left)]
            calls -= 1
            left -= len(out)
    except Exception as e:
        if cmd == "start":
            raise
        info["error"] = True
        out = str(e)[:500] or "invalid"
    info.update(chars=len(out), end=time.time())
    with file.open("a") as f:
        print(json.dumps(info, ensure_ascii=False), file=f)
    print("ERROR" if info.get("error") else "", out)
    print("截断" if info.get("clipped") else "", calls, left)


if __name__ == "__main__":
    if sys.argv[1:] == ["setup"]:
        setup()
    else:
        invoke(*sys.argv[1:])
