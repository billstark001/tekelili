"""Build a standalone evidence-path viewer from the frozen cascade protocol.

Usage: python3 experiments/cascade/paths.py protocol.json paths.html
The detector is replayed from its recorded paths. Local Git objects provide
optional display excerpts only and never affect the reported classifications.
"""

import argparse
import json
import re
import subprocess
from difflib import SequenceMatcher
from functools import lru_cache
from itertools import pairwise
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPOS = HERE.parents[2]

# Localized labels describe the input, independently of its observed outcome.
LABELS = {
    "md": [
        (
            "Vue 组件路径",
            "先读注释，再读代码块元数据。Vue 注释写着 src/Card.vue，元数据写着 demo.vue。",
        ),
        (
            "Markdown 注释",
            "只读注释。两个 Markdown 代码块分别使用 HTML 注释和井号注释。",
        ),
        (
            "标签保留",
            "段落 Widget 与代码块之间插入一行 file 标签，查看代码块前的文本。",
        ),
        (
            "构建文件名",
            "仅从标题提取文件名。两个 makefile 代码块的标题分别是 Examples 和 Makefile。",
        ),
        (
            "跨代码块上下文",
            "标题与第二个代码块之间还有一段代码和 Next block，查看第二段代码前的文本。",
        ),
        ("显式文件名", "优先读元数据 demo.ts，再读 TypeScript 注释中的 src/read.ts。"),
    ],
    "pe": [
        ("字符串方法调用", "解释执行 ('planet'?.slice)(2,5)，查看方法调用的返回值。"),
        ("数组方法调用", "将 ((obj?.items.at))(-2) 编译执行，数组内容是 [3,8,12]。"),
        (
            "特殊空白字符",
            "在表达式 13+4 的加号前插入一个 U+2007 空格，查看解释执行结果。",
        ),
        (
            "模板字面量长度",
            "模板字面量包含 ab、实际的 CRLF 换行和 c，查看求值后的字符串长度。",
        ),
        ("稀疏数组键数", "对表达式 [,4,,9,] 求值，统计结果中可枚举的自有键。"),
        ("深快照长度", "长度为 9 的数组仅索引 2 有值。启用深快照隔离后查看数组长度。"),
    ],
    "ts": [
        (
            "实例计数参数",
            "构造器的包装层注解为空。实例值为 5，类属性为 1，查看导出的参数名和值。",
        ),
        ("边的附加字段", "发布一条边，检查 data、zone、width 中哪些字段进入输出记录。"),
        (
            "构造器绑定",
            "构造器和包装层分别声明 population 与 shadow，查看最终绑定的参数名。",
        ),
        ("边端点冲突", "元组端点是 p、q，属性里又写入 z、w，查看发布后的端点。"),
        ("标量取值", "类属性 speed 为 4，实例属性为 9，查看参数输出值。"),
        (
            "边的增量更新",
            "把边属性 zone 从 red 改为 gold，查看新增、更新和删除的记录数。",
        ),
    ],
}


@lru_cache(maxsize=128)
def source(repo, revision, path):
    """Use committed source only. The viewer also works without the clones."""
    if repo not in {"md-unzip", "pure-expr", "tensnap"} or not re.fullmatch(
        r"[0-9a-f]{40}", revision
    ):
        return None
    try:
        result = subprocess.run(
            ["git", "cat-file", "blob", revision + ":" + path],
            cwd=REPOS / repo,
            capture_output=True,
            check=True,
        )
    except (OSError, subprocess.CalledProcessError):
        return None
    return result.stdout.decode().splitlines()


@lru_cache(maxsize=128)
def alignment(repo, before, after, path):
    a = source(repo, before, path)
    b = source(repo, after, path)
    return SequenceMatcher(None, a, b, autojunk=False).get_opcodes()


def excerpt(repo, before, after, ref, status):
    """Pair a historical anchor with an exact hit or an approximate diff hunk."""
    path, lo, hi = ref
    a = source(repo, before, path)
    b = source(repo, after, path)
    if a is None or b is None:
        return None
    start = lo - 1
    if status["hits"]:
        pos = min(status["hits"], key=lambda n: abs(n - lo)) - 1
        assert a[start:hi] == b[pos : pos + hi - start]
        return {"old": a[start:hi], "pos": pos + 1}
    old_marks, new_marks, segments = [], [], []
    for operation, i, j, p, q in alignment(repo, before, after, path):
        if j <= start or i >= hi:
            continue
        if operation == "equal":
            segments.append((p + max(0, start - i), q - max(0, j - hi)))
        else:
            segments.append((p, q))
            old_marks.extend(range(max(i, start) + 1, min(j, hi) + 1))
            new_marks.extend(range(p + 1, q + 1))
    left, right = segments[0][0], segments[-1][1]
    return {
        "old": a[start:hi],
        "new": b[left:right],
        "pos": left + 1,
        "removed": old_marks,
        "added": new_marks,
    }


def result(record, choice):
    options = re.split(r"(?<!\S)[ABCD]\)\s+", record["claim"])
    assert len(options) == 5, record["claim"]
    value = options["ABCD".index(choice) + 1].strip()
    return {"throws": "抛出异常", "NONE": "无文件"}.get(value, value)


def transitions(protocol):
    rows = []
    for key, case in protocol["cases"].items():
        versions = case["versions"]
        for index, (old, new, report) in enumerate(
            zip(versions[:-1], versions[1:], protocol["detector"][key], strict=True)
        ):
            nodes, records = {}, []
            repo = case["repo"]
            for nid, node in old["nodes"].items():
                status = report["nodes"][nid]
                nodes[nid] = {
                    **node,
                    "hits": status["hits"],
                    "code": excerpt(repo, old["rev"], new["rev"], node["ref"], status),
                }
            for record in case["records"]:
                rid = record["id"]
                title, probe = LABELS[key][int(rid[1:]) - 1]
                impact = report["impacts"][rid]
                paths = impact["paths"]
                entry = old["entry"][rid]
                for path in paths:
                    assert path[0] == entry and not nodes[path[-1]]["hits"]
                    assert all([a, b] in old["edges"] for a, b in pairwise(path))
                assert impact["depth"] == min((len(p) - 1 for p in paths), default=None)
                answers = [v["answers"][rid] for v in (old, new)]
                records.append(
                    {
                        "id": rid,
                        "title": title,
                        "probe": probe,
                        "claim": record["claim"],
                        "changed": answers[0] != answers[1],
                        "values": [result(record, x) for x in answers],
                        "paths": sorted(paths, key=len) or [[entry]],
                        "depth": impact["depth"],
                        "reachable": impact["reachable"],
                    }
                )
            rows.append(
                {
                    "repo": repo,
                    "index": index,
                    "old": old["rev"][:7],
                    "new": new["rev"][:7],
                    "nodes": nodes,
                    "records": records,
                }
            )
    return rows


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("protocol", type=Path)
    parser.add_argument("output", type=Path)
    args = parser.parse_args()
    rows = transitions(json.loads(args.protocol.read_text(encoding="utf-8")))
    payload = json.dumps(rows, ensure_ascii=False, separators=(",", ":")).replace(
        "<", r"\u003c"
    )
    template = (HERE / "paths.template").read_text(encoding="utf-8")
    args.output.write_text(
        template.replace("__TRANSITIONS__", payload), encoding="utf-8"
    )


if __name__ == "__main__":
    main()
