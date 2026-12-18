"""Reproduce the C4 placement experiment in a new directory, leaving C4 untouched."""

import argparse
import json
import shutil
import subprocess
import sys
import tempfile
from pathlib import Path

REPO = Path(__file__).resolve().parents[3]
# Order within a 2x2 region: top left, top right, bottom left, bottom right.
# Each string is one row of slots; '-' reserves space, '+' denotes a copy.
# IDs, not display names or source paths, identify the historical findings.
AREAS = [
    (
        "live",
        "实时编译客户端",
        [
            (
                "run",
                "主循环与事件流",
                ["time3 stream coalesce4", "lease loop backlog4", "handle4 poll4 -"],
            ),
            (
                "recover",
                "任务选择与诊断",
                [
                    "expired4 fallback4 mismatch4",
                    "gate4 dispatch4 check4",
                    "+bundle failed diagnose4",
                ],
            ),
            (
                "submit",
                "提交与重试",
                ["replay4 retry conflict4", "capture limit4 prepare"],
            ),
            (
                "release",
                "成功发布与命名",
                ["report contexts naming4", "bundle publish4 pointer"],
            ),
        ],
    ),
    (
        "server",
        "会话与编译服务",
        [
            ("session", "会话状态与调度", ["events finish queue", "renew state admit"]),
            ("worker", "执行与缓存", ["checkpoint isolate3 warm", "attest execenv -"]),
            ("lease", "授权与租约", ["spin rpin jobpin", "- access -"]),
            (
                "prepare",
                "服务端环境准备",
                ["acqlist serverput resolve", "serverarc buildenv -"],
            ),
        ],
    ),
    (
        "project",
        "工程输入与交付",
        [
            (
                "sources",
                "选源与监听",
                ["watch targets3 controls", "select paths cachepath"],
            ),
            ("output", "命名与导出", ["plan ordinary pdf", "retain history -"]),
            ("doctor", "运行诊断", ["docerr docen docsup", "- - docbase"]),
            (
                "pack",
                "打包与再分发",
                ["packgen pub exports", "policy finalenv verifyzip"],
            ),
        ],
    ),
    (
        "resources",
        "资源管理客户端",
        [
            ("identity", "锁与环境身份", ["saveplan pinplan clientenv", "norm env -"]),
            (
                "archives",
                "归档获取与上传",
                ["acqget acqmode acqput", "acqfail localarc arcsource"],
            ),
            ("inputs", "资源捕获与绑定", ["needs bind mount", "- - capres"]),
        ],
    ),
]


def placement(target, level, x, y, primary=True):
    return {
        "type": "placement",
        "target": target,
        "level": level,
        "primary": primary,
        "center": [x, y],
        "size": [[260, 174], [246, 162], [198, 86]][level],
    }


def layout(original, mode):
    additions = {}

    def region(key, title, level, x, y):
        key = "area-" + key
        additions[key] = {
            "type": "abstraction",
            "name": title,
            "description": "四轮调查的导航区域。内部按空间分组，关系和条件可从原边查阅。",
        }
        additions["at-" + key] = placement(key, level, x, y)

    for i, (area, title, modules) in enumerate(AREAS):
        x, y = (i % 2 * 2 - 1) * 222, (i // 2 * 2 - 1) * 166
        region(area, title, 0, x, y)
        for j, (key, name, rows) in enumerate(modules):
            u, v = x * 4 + (j % 2 * 2 - 1) * 194, y * 4 + (j // 2 * 2 - 1) * 135
            region(key, name, 1, u, v)
            for k, row in enumerate(rows):
                for col, word in enumerate(row.split()):
                    if word == "-" or (
                        word.startswith("+") and mode not in ("shared", "stress")
                    ):
                        continue
                    target = word.lstrip("+")
                    pid = "at-" + target + ("-copy" if word.startswith("+") else "")
                    assert pid not in additions
                    additions[pid] = placement(
                        target,
                        2,
                        4 * u + (col - 1) * 322,
                        4 * v + (2 * k - len(rows) + 1) * 96,
                        word == target,
                    )
            if mode == "stress" and key == "release":
                additions["at-state-copy"] = placement(
                    "state", 2, 4 * u, 4 * v + 250, False
                )

    concepts = {k for k, x in original.items() if x["type"] == "abstraction"}
    singles = [
        x["target"] for x in additions.values() if x.get("primary") and x["level"] == 2
    ]
    assert set(singles) == concepts and len(singles) == len(concepts) == 84
    if mode == "flat":
        # One grid, same module and within-module ordering as the nested version.
        return {
            "at-" + target: dict(
                placement(target, 0, (i % 9 - 4) * 322, (i // 9 - 4) * 192),
                size=[198, 86],
            )
            for i, target in enumerate(singles)
        }
    assert not set(additions).intersection(original)
    return additions


def create(workspace, archive, mode):
    graph = workspace / (mode + ".json")
    assert not graph.exists()
    shutil.copyfile(archive, graph)
    before = json.loads(graph.read_bytes())["current"]
    original = before["items"]
    adds = layout(original, mode)
    payload = json.dumps(
        {
            "baseRevision": before["revision"],
            "author": "C4 spatial experiment",
            "operations": [
                {"op": "create", "id": k, "item": v} for k, v in adds.items()
            ],
        }
    ).encode()

    def tkll(*args, batch=None):
        return json.loads(
            subprocess.check_output(
                [
                    REPO / "target/debug/tkll",
                    "--json",
                    "--root",
                    workspace,
                    "--graph",
                    graph,
                    *args,
                ],
                input=batch,
            )
        )

    preview = tkll("apply", "--preview", batch=payload)["preview"]
    assert {c["id"] for c in preview["changes"]} == set(adds)
    assert graph.read_bytes() == archive.read_bytes()
    tkll("apply", batch=payload)
    assert tkll("history") == preview
    assert json.loads(graph.read_bytes())["current"]["items"] == original | adds
    assert "state" in tkll("show", "state")["items"]
    checks = tkll("status")["checks"]
    assert len(checks) == 84 and sum(not c["matches"] for c in checks) == 22
    print(mode, graph, len(adds), "additions; original objects unchanged")


def serve(workspace):
    """Serve an isolated label experiment. No changes to the standard map build."""
    sys.path.insert(0, str(REPO))
    from map import server

    graph = workspace / "shared.json"
    if not graph.is_file():
        raise SystemExit("Generate a new C4 layout first.")
    with tempfile.TemporaryDirectory() as tmp:
        build = Path(tmp)
        subprocess.run(
            [
                "pnpm",
                "--dir",
                str(REPO / "map"),
                "exec",
                "tsc",
                "--ignoreConfig",
                "--strict",
                "--target",
                "es2024",
                "--module",
                "esnext",
                "--outDir",
                tmp,
                str(Path(__file__).with_name("labels.ts").resolve()),
            ],
            check=True,
        )
        js, css = build / "map.js", build / "map.css"
        js.write_text("import './labels.js'\n" + (server.BUILD / "map.js").read_text())
        css.write_text(
            (server.HERE / "map.css").read_text()
            + "\n#canvas.compact .edge.summary .edge-label > * { transform: scale(.86) }\n"
        )
        server.STATIC.update(
            {
                "/labels.js": (build / "labels.js", "text/javascript"),
                "/map.js": (js, "text/javascript"),
                "/map.css": (css, "text/css"),
            }
        )
        with server.MapServer(workspace, graph) as app:
            print(app.origin + "/", flush=True)
            try:
                app.serve_forever()
            except KeyboardInterrupt:
                pass


def main():
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "output", type=Path, help="New directory, e.g. target/latexmk-c4"
    )
    parser.add_argument("--lab", type=Path, default=REPO / "target/longitudinal")
    parser.add_argument(
        "--serve",
        action="store_true",
        help="Open an existing experiment on a loopback port",
    )
    args = parser.parse_args()
    if args.serve:
        return serve(args.output)
    archive = args.lab / "C4/graph.json"
    snapshot = archive.read_bytes()
    args.output.mkdir(parents=True, exist_ok=False)
    shutil.copytree(args.lab / "src4/packages", args.output / "packages")
    for mode in ("flat", "single", "shared", "stress"):
        create(args.output, archive, mode)
    assert archive.read_bytes() == snapshot


if __name__ == "__main__":
    main()
