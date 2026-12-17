"""Fixed-commit read interface with a common budget and per-session audit log."""

import json
import re
import subprocess
import sys
from prepare import CASES, OUT, ROOT, TKLL, git

LIMIT = 30000
ACTIONS = 24
CHUNK = 5500


def lookup(c, folder, group, cmd, args):
    repo, head = c["repo"], c["head"]
    if cmd == "files":
        rx = re.compile(args[0] if args else "", re.I)
        output = "\n".join(
            p
            for p in git(c, "ls-tree", "-r", "--name-only", head).decode().splitlines()
            if rx.search(p)
        )
    elif cmd == "search":
        result = subprocess.run(
            [
                "git",
                "-C",
                ROOT.parent / repo,
                "grep",
                "-n",
                "-I",
                "-E",
                "-e",
                args[0],
                head,
                "--",
                *args[1:],
            ],
            stdout=subprocess.PIPE,
        )
        output = result.stdout.decode(errors="replace").replace(head + ":", "")
    elif cmd == "read":
        path, lo, hi = args
        lines = git(c, "show", head + ":" + path).decode(errors="replace").splitlines()
        output = "\n".join(
            f"{i+1} {lines[i]}"
            for i in range(max(int(lo) - 1, 0), min(int(hi), len(lines)))
        )
    elif cmd == "note" and group == "B":
        text = (folder / "memory.md").read_text()
        output = (
            text
            if not args
            else "\n".join(
                s
                for s in re.split(r"(?m)(?=^## )", text)
                if args[0].lower() in s.lower()
            )
        )
    elif cmd == "graph" and group == "C":
        assert args[0] in ("find", "show", "expand", "status") and not any(
            a.startswith(("--root", "--graph")) for a in args
        )
        if args[0] == "status":
            assert git(c, "rev-parse", "HEAD").decode().strip() == head
            assert not git(c, "status", "--porcelain", "-uno")
        # Original runs used the structured status display. Keep the same output
        # after the CLI gained a shorter human-readable format.
        fmt = ["--json"] if args[0] == "status" else []
        proc = subprocess.run(
            [
                TKLL,
                *fmt,
                "--root",
                ROOT.parent / repo,
                "--graph",
                folder / "graph.json",
                *args,
            ],
            stdout=subprocess.PIPE,
            stderr=subprocess.STDOUT,
        )
        output = proc.stdout.decode()
    else:
        sys.exit("Unknown command")
    return output.rstrip() or "(no matches)"


def main(repo, session, cmd, *args):
    group = session.removesuffix("2")
    assert session in ("A", "B", "C", "B2", "C2")
    limit, chunk = (14000, 1800) if session.endswith("2") else (LIMIT, CHUNK)
    assert group in ("A", "B", "C") and repo in {f.stem for f in CASES.glob("*.json")}
    c = json.loads((CASES / (repo + ".json")).read_text())
    head = c["head"]
    folder = OUT / repo
    log = folder / (session + ".jsonl")
    answer = folder / (session + ".md")
    history = (
        [json.loads(line) for line in log.read_text().splitlines()]
        if log.exists()
        else []
    )
    available = limit - sum(t["chars"] for t in history)
    if cmd == "start":
        print(repo, head[:10], c["task"])
        print(
            f"""只用 python3 experiments/trial.py {repo} {session} 命令 访问材料。禁止读脚本、其他文件或会话，禁止外部资料、转交任务。每次可批量发多条命令，串行执行。命令：
  files [路径正则]           查当前文件名
  search '正则' [目录或完整文件路径]   当前源码 git grep 扩展正则，加 -e 处理开头短横线（脚本已自动加）
  read 文件 起始行 结束行    当前源码行号从1算
  answer <<'END'            用 heredoc 写入最终答复，以单独一行 END 结束
共同预算 {ACTIONS} 次查阅，输出共 {limit} 字符，单次上限 {chunk}。请注意截断，勿转储整个仓库。最终中文简洁回答（约500字），指出关键文件/符号、结论依据、还不确定的内容。如有上次调查材料，说明具体复用或修正了哪项及其影响。禁止编造。"""
        )
        if group != "A":
            print(
                "可用旧调查",
                c["base"][:10],
                c["first"],
                "。内容可能过时，请在下判断前查阅，与当前源码核对。",
            )
        if group == "B":
            print(
                "  note [关键词]   读取上次调查 Markdown（省略关键词读全文，给关键词按小节筛选）"
            )
        if group == "C":
            print(
                """  graph find [关键词]  通过 tkll 查询旧图，省略关键词列全图。关键词匹配 ID、名称、说明、谓词和备注
  graph show ID  查看概念与备注、相邻关系
  graph expand ID --depth 2   双向展开，按需加 --incoming/--outgoing 或 --relation 谓词
  graph status [ID]  对照当前源码核验旧图锚点，仅检查已记录片段"""
            )
        return
    if answer.exists():
        sys.exit("Session complete")
    if cmd == "answer":
        value = sys.stdin.read().strip()
        assert value
        with answer.open("x") as f:
            print(value, file=f)
        print("saved")
        return
    if available <= 0 or len(history) >= ACTIONS:
        sys.exit("Budget exhausted. Submit answer.")
    output = lookup(c, folder, group, cmd, args)
    n = min(chunk, available)
    clipped = len(output) > n
    output = output[:n]
    entry = dict(cmd=cmd, args=args, chars=len(output), clipped=clipped)
    with log.open("a") as f:
        print(json.dumps(entry, ensure_ascii=False), file=f)
    print(output)
    print(
        "…截断" if clipped else "",
        f"剩 {available-len(output)} 字符，{ACTIONS-len(history)-1} 次查阅",
    )


if __name__ == "__main__":
    main(*sys.argv[1:])
