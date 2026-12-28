"""Generate the human-readable counts from archived scores, not raw model outputs."""

import argparse
from collections import Counter
from pathlib import Path
from types import SimpleNamespace

import course
from audit_cascade import RESULTS, io
from run_cascade import MODELS

NAMES = {
    "A": "仅代码",
    "B": "普通 Markdown",
    "C": "依赖图",
    "D": "图导出 Markdown",
    "L": "图与导出，入口提醒",
    "G": "图与导出，传播提醒",
    "P": "仅导出，传播提醒",
}
REPOS = {"pe": "pure-expr", "md": "md-unzip", "ts": "TenSnap"}


def ratio(h, n):
    if n:
        return f"{h}/{n}"
    return "—"


def delta(n):
    return f"{n:+d}" if n else "0"


def table(header, rows):
    out = ["| " + " | ".join(header) + " |", "|---" + "|---:" * (len(header) - 1) + "|"]
    for row in rows:
        assert len(row) == len(header)
        out.append("| " + " | ".join("—" if x is None else str(x) for x in row) + " |")
    return "\n".join(out)


def phases(path):
    history = io.read(path / "history.json")
    cfg = io.read(path / "protocol.json")
    trace = io.read(path / "retrieval.json")
    answer = {}
    for arm in course.ARMS:
        counters = Counter()
        for h in history:
            if h["arm"] != arm:
                continue
            name = h["case"]
            rep = h["rep"]
            t = h["step"]
            case = cfg["cases"][name]
            ver = case["versions"][t]
            before = case["versions"][t - 1]
            label = f"{name}{t}-{rep}-"
            for phase in ("write", "fix", "read", "before", "export", "review"):
                item = trace.get(f"{label}{phase}-{arm}")
                if not item:
                    continue
                if "letters" in item:
                    counters["bad_" + phase] += 1
                    letters = item["letters"]
                    if phase == "write":
                        for k, v in ver["answers"].items():
                            if letters.get(k) == v:
                                counters["recovered"] += 1
                                counters["recovered_changed"] += int(
                                    v != before["answers"][k]
                                )
                    elif phase == "read" and t == len(case["versions"]) - 1:
                        q = SimpleNamespace(name=name, recs=case["records"])
                        counters["recovered_read"] += sum(
                            letters.get(j) == ver["reader"][k]
                            for k, j, _ in course.questions(q, t, rep, True)
                        )
                if phase in ("read", "before") and "before" in h:
                    for k in h["rejected"]:
                        if h["saved"][k]["choice"] != "UNKNOWN":
                            counters["repaired_" + phase] += 1
                            counters["returned_" + phase] += int(k in item["seen_ids"])
                if phase == "read" and t == len(case["versions"]) - 1:
                    for k in ("material", "source", "diff"):
                        counters["end_" + k] += int(item[k])
                    counters["end_tkll"] += int(any(item["tkll"].values()))
        answer[arm] = counters
    return answer


def block(path):
    scores = io.read(path / "metrics.json")
    activity = io.read(path / "activity.json")
    seen = phases(path)
    overall = activity["overall"]
    lines = [
        f"## {path.name}",
        f"共 {overall['sessions']} 个独立会话，{overall['shell']} 次 shell 请求。{overall['over_budget']} 个会话超过建议的 8 次，{overall['non_object']} 份答卷无法解析为单个对象。全部保留在主分析中。",
    ]
    cases = scores["arms"]
    lines += [
        "### 每组的正确数",
        table(
            [
                "组别",
                "初稿 /144",
                "判断与路径重合 /144",
                "变化初稿 /54",
                "仅下游变化初稿 /45",
                "保存正确 /144",
                "保存错误 /144",
                "待核 /144",
                "变化保存 /54",
                "末版新题 /54",
                "末版联合 /54",
            ],
            [
                [
                    f"{a} {NAMES[a]}",
                    r["all"]["writer"],
                    r["all"]["overlap"],
                    r["changed"]["writer"],
                    r["indirect"]["writer"],
                    r["all"].get("saved"),
                    r["all"].get("wrong_saved"),
                    r["all"].get("unresolved"),
                    r["changed"].get("saved"),
                    r["final"]["reader"],
                    r["final"].get("joint"),
                ]
                for a, r in cases.items()
            ],
        ),
        "初稿只看判断，在自动校验之前计分。路径重合要求判断正确且引用与该题当版可达节点的任一片段相交。末版联合要求保存正确且读者处理新输入正确。A 没有交接材料。",
    ]
    lines += [
        "### 连续升级",
        table(
            [
                "组别",
                "首轮变化初稿",
                "后续变化初稿",
                "沿用旧值的错题 /54",
                "旧结论正确且行为稳定时继续保存正确",
                "旧结论错误或未知且行为稳定时恢复正确",
                "末版变化新题",
                "末版变化联合",
            ],
            [
                [
                    a,
                    *[
                        ratio(r[k]["writer"], r[k]["n"])
                        for k in ("first_change", "later_change")
                    ],
                    r["changed"]["old_value"],
                    *[
                        ratio(r[k].get("saved", 0), r[k]["n"])
                        for k in (
                            "stable_with_correct_prior",
                            "stable_with_bad_or_missing_prior",
                        )
                    ],
                    ratio(r["last_change"]["reader"], r["last_change"]["n"]),
                    ratio(r["last_change"].get("joint"), r["last_change"]["n"])
                    if a != "A"
                    else None,
                ]
                for a, r in cases.items()
            ],
        ),
        "沿用旧值按结果与上一版本真值相同计算。仅代码组也可能猜出旧值。上版是否正确按实际交接内容分层，不同流程的条件分母可能不同。",
    ]
    lines.append("### 配对差值")
    for metric, title in [
        ("changed_writer", "变化项初稿"),
        ("changed_saved", "变化项保存"),
        ("all_reader", "末版新题"),
        ("all_joint", "末版联合"),
    ]:
        rows = []
        for tag, comp in scores["pairs"].items():
            if tag == "C-export":
                if metric != "all_reader":
                    continue
                data = comp
            elif metric not in comp:
                continue
            else:
                data = comp[metric]
            rows.append(
                [
                    tag,
                    delta(data["left"] - data["right"]),
                    *[delta(data["by_repo"][k]) for k in REPOS],
                    *[delta(data["by_rep"][str(k)]) for k in course.REPS],
                    " / ".join(str(x) for x in data["cells"]),
                ]
            )
        lines.extend(
            [
                f"#### {title}",
                table(
                    [
                        "前者减后者",
                        "合计",
                        *REPOS.values(),
                        "重复 1",
                        "重复 2",
                        "重复 3",
                        "胜 / 平 / 负",
                    ],
                    rows,
                ),
            ]
        )
    lines.append(
        "每个差值都是题数。胜平负按仓库和重复组合成 9 个配对，先在该配对内部合计。C-export 固定 C 的最终交接内容，只切换为 Markdown 交付。"
    )
    repair = scores["repair"]
    rows = []
    for a in course.CHECKED:
        r = repair[a]
        rows.append(
            [
                a,
                r["episodes"],
                r["all"]["n"],
                r["all"]["correct"],
                r["all"]["saved"],
                r["all"]["overlap"],
                *[
                    ratio(r[k]["saved"], r[k]["n"])
                    for k in ("wrong", "missing", "reference_only", "changed")
                ],
            ]
        )
    lines += [
        "### 校验与修订",
        table(
            [
                "组别",
                "修订会话",
                "退回条数",
                "修后答对",
                "恢复发布",
                "恢复且路径重合",
                "原判断错误",
                "原缺答",
                "仅位置问题",
                "变化项",
            ],
            rows,
        ),
        "最右四列按恢复条数 / 对应退回条数计分，变化项和错误类型会重叠。恢复发布数量等于和同稿只过滤相比额外保留的正确记录数。",
    ]
    rows = []
    for a in course.CHECKED:
        r = repair[a]
        rows.append(
            [
                a,
                *[
                    ratio(r[group][key]["saved"], r[group][key]["n"])
                    for group, labels in [
                        ("by_repo", REPOS),
                        ("by_rep", ["1", "2", "3"]),
                    ]
                    for key in labels
                ],
            ]
        )
    lines += [
        table(["恢复 / 退回", *REPOS.values(), "重复 1", "重复 2", "重复 3"], rows)
    ]
    pairs = repair["G_readers"]
    tags = {
        "blind_control": "校验修订与盲复核",
        "all": "修订与仅过滤，全卷",
        "directly_repaired": "其中被修复的条目",
        "changed_and_repaired": "其中行为变化且被修复",
        "not_modified": "材料未变的条目",
    }
    lines += [
        "### G 的同稿对照",
        table(
            ["对照", "前者", "后者", "净差", *REPOS.values()],
            [
                [
                    label,
                    ratio(pairs[k]["left"], pairs[k]["n"]),
                    ratio(pairs[k]["right"], pairs[k]["n"]),
                    delta(pairs[k]["left"] - pairs[k]["right"]),
                    *[delta(pairs[k]["by_repo"][i]) for i in REPOS],
                ]
                for k, label in tags.items()
                if pairs[k]["n"]
            ],
        ),
        f"校验修订和盲复核比较原先未通过的条目。盲复核还使原先通过的 {pairs['blind_lost_passes']} 条未通过复验。其余行比较 {pairs['episodes']} 份实际修复过的交接在两种交付下的独立读者。按修复位置逐条检查，修订组检索输出出现对应记录 {seen['G']['returned_read']} 次，只过滤组 {seen['G']['returned_before']} 次。",
    ]
    lines += [
        "### 自主检索与成本",
        table(
            [
                "组别",
                "维护时返回记录 /24",
                "维护时用图命令 /24",
                "末版返回记录 /9",
                "末版用图命令 /9",
                "维护时 shell 次数",
                "含修订的维护 shell 次数",
                "含修订的维护生成 token",
            ],
            [
                [
                    a,
                    activity["groups"]["write-" + a]["material"],
                    activity["groups"]["write-" + a]["tkll"],
                    seen[a]["end_material"],
                    seen[a]["end_tkll"],
                    activity["groups"]["write-" + a]["shell"],
                    *[
                        sum(
                            activity["groups"].get(phase + "-" + a, {}).get(k, 0)
                            for phase in ("write", "fix")
                        )
                        for k in ("shell", "output_tokens")
                    ],
                ]
                for a in cases
            ],
        ),
        "返回记录要求工具输出中实际出现带选项的记录行。记录出现在搜索结果中不代表被采纳。主动提醒不计检索。成本包含该流程实际需要的修订，排除额外盲复核和研究用读者。",
    ]
    lines += [
        "### 格式敏感性",
        table(
            [
                "组别",
                "维护无效对象",
                "额外可读正确字段",
                "恢复后变化初稿 /54",
                "末版额外可读正确字段",
            ],
            [
                [
                    a,
                    s["bad_write"],
                    s["recovered"],
                    cases[a]["changed"]["writer"] + s["recovered_changed"],
                    s["recovered_read"],
                ]
                for a, s in seen.items()
            ],
        ),
        "仅提取无法解析的答卷中字段名唯一且选项清楚的字母。未反向修改传入后续版本的记录。",
    ]
    return "\n\n".join(lines)


def render(base):
    return (
        "# 连续升级实验分层结果\n\n[结论](RESULTS.md) · [方法与组别](README.md) · [交互路径](paths.html)\n\n"
        + "\n\n".join(block(base / m) for m in MODELS)
        + "\n"
    )


if __name__ == "__main__":
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--results-dir", type=Path, default=RESULTS)
    parser.add_argument("--out", type=Path, default=RESULTS.parent / "TABLES.md")
    args = parser.parse_args()
    args.out.write_text(render(args.results_dir))
