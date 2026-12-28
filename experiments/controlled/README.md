# Tekelili 受控实验 · 校准批次

[结果与限制](RESULTS.md) · [第一次单次评审](../RESULTS.md) · [第一次连续交接](../longitudinal/RESULTS.md) · [实验归档提交号对照](../REVISIONS.md)

本目录用两个额外仓库试跑研究设计。校准需要回答三个问题。能否确保两种视图给出的事实一致？模型能否按约定检索和回答？一份保存错误的记录能否原样传到下一次交接？这两份仓库不计入正式实验。这里没有人工受试者，也没有让模型自由改动工作区。

## 已执行的批次

| 目录 | 问题和范围 | 会话数 | 模型调用 |
| --- | --- | ---: | ---: |
| [handoff-cal-01](results/handoff-cal-01/) | 两次真实版本变化，2 种维护视图 × 3 条历史，每次交接交给两种新读者 | 36 | 36 |
| [review-cal-01](results/review-cal-01/) | 2 个补丁 × 每题 8 个组 × 2 种预算，另加每题 1 个仅源码组 | 34 | 66 |
| [review-cal-02](results/review-cal-02/) | 修订工具说明与预测界面后完整重做同一组对照 | 34 | 66 |

本地模型为 `mlx-community/Qwen3-4B-Instruct-2507-4bit`，使用 Apple Silicon 与 MLX。温度 0.2，随机种子基数 28431。一次评审可以包含两次查询选择和一次最终预测。每次调用只输入当前提示，模型看不到工作区、其他会话和判分器。查询的返回记录和维护的上一版快照由程序显式传递。没有让模型执行生成的代码。

- 首批次运行代码见 `5d58e32`。交接实验启动时 HEAD 为 `0061bc6`，实际脚本当时在工作区内。`protocol.json` 记录的三个文件散列均与 `5d58e32` 一致。首轮评审启动时 HEAD 为 `605352a`。
- 第二轮评审运行代码见 `b9c983fb3970`。`--v2` 明列允许的查询动作和翻页规则，移除 JSON 中的示例值，并给所有组补丁前的实测输出。补丁后的测试结果始终对模型隐藏。首轮发现接口问题后才决定做这轮校准。两轮分开报告，不合并，不把轮间变化归因于单独一项改动。
- 归档只含实验协议、实际输入材料的标识和散列、查询记录、模型提交的结构化答案、评分及用量。每次调用的完整提示和原始输出只在本机 `target/controlled-lab/runs/<批次>/trace.jsonl` 中。完整的实验图和逐版快照也留在该目录。`complete.json` 仅在整轮结束后写入。相同批次名不能覆盖旧数据。

## 补丁审查

[fixtures.py](fixtures.py) 在临时目录用 `git show` 提取 `rect-annotator` 的历史源文件。旧记录来自 `d81a1b4`，在 `01d2d57` 上分别施加两种假设补丁。只执行预先写好的 TypeScript 测试。Vue 直接调用点按当前版本人工核查，包括重命名的 import。没有运行上游安装脚本或改动上游工作树。

- `slot` 让标签自身的变换误用标注框的锚点。它会改变平移量。
- `rect` 交换两个有限数值的乘法次序。当前算例的矩形坐标和尺寸保持不变。
- 两题的**主指标**都是预测的四个数全部正确。另计变化判断、调用点集合是否完全正确、每个调用点的命中与漏报、审批信息和缺少证据时的回答。所有团队与工单规则均为实验设定，在实际项目中没有效力。

[records.py](records.py) 保存 11 条带旧版行号的调用关系和 3 条模拟审批规则。用临时图对 12 个结点分别运行 `tkll expand` 正查与反查，逐一与独立构造的平面索引比对。`T` 将调用关系写成完整句子，`G` 将相同关系写成有方向的边。两组使用相同的主体、谓词、客体、标识、出处及规则文本。模型使用统一查询接口，不直接调用 CLI。

| 对照 | 唯一计划变化 | 观察量 |
| --- | --- | --- |
| T0 与 M0 | 只将目标审批规则换为同位置等长的无关规则 | 有依据时能否恢复约定，缺失时是否承认未知 |
| G0 与 T0 | 固定顺序，以箭头或句子呈现相同记录 | 表达方式 |
| G3 与 G0 | 完整行内容不变，把目标相同的记录排在一起 | 按共同终点分组的影响，主对照 |
| T2 与 T1、G2 与 G1 | 两种视图均有同一关键词索引，2 组另有正反查 | 查询方式的增量作用 |
| 仅源码 | 各题只跑一次，不使用旧记录 | 代码判断与识别缺少信息的能力 |

固定组每题使用 6 或 14 条记录。同一题、同一预算下，四组完整提示的 token 数相等。查询组限两次请求，每次最多 3 或 7 条。重复同一请求翻页，重叠读取也消耗额度。只返回整条记录。只按可用权限约束查询组，不事后强制其看到相同内容。M0 和仅源码组不进入审批找回率分母。查询组如果有权限但没有查到仍计作未找回。缺失时应将团队和工单都填为 `unknown`。

| 固定证据包 | 四组各自的 token 数 | T0、M0 各自的 UTF-8 字节 | G0、G3 各自的 UTF-8 字节 |
| --- | ---: | ---: | ---: |
| slot，6 条 | 112 | 348 | 328 |
| rect，6 条 | 113 | 348 | 328 |
| 两题各 14 条 | 269 | 845 | 801 |

两轮使用同一份证据清单。G0 和 G3 的行逐字相同，读取顺序不同。G0 和 T0 的 token 数相等，但字符串的字节数有差异。查询组的 `queries` 按顺序保留动作、候选、偏移和实际返回的记录 ID。第二次查询可以看到第一次的结果，最终评审只看到送达的记录和当前任务。每次推理的用量包含当次重新读入的材料。

## 连续交接

[handoff.py](handoff.py) 读取 `pure-expr` 的连续三个版本 `9759063 → 9d486f8 → 1ba2313`。判分器用六个测试建立初始真值，为读者准备输入不同的六个测试，并验证每版两套测试的真值一致。

| 标识 | 行为 | 初始 | 第一次交接 | 第二次交接 |
| --- | --- | --- | --- | --- |
| W | 词法器跳过 U+00A0 不换行空格 | 否 | 是 | 是 |
| Z | 词法器跳过 U+200B 零宽空格 | 否 | 否 | 否 |
| N | 模板把物理 CRLF 规范成单个 LF | 否 | 是 | 是 |
| I | 解释执行时首个数组空位产生自有下标 0 | 是 | 是 | 否 |
| C | 编译执行时首个数组空位产生自有下标 0 | 是 | 是 | 否 |
| S | 深拷贝保留带尾部空位的数组长度 | 否 | 否 | 是 |

每个维护者只看本条历史、同一组当前源码片段和更新要求。两个视图都通过相同操作写入布尔值和依据块。所有合法提交都会保存，错误也会原样传下去。每次写入后先冻结快照，再分别用句子和有向边给两个独立读者。读者还可以检查当前源码。没有将读者的判断回填给后续维护者。

主指标的分母是交接开始时与当前实现不一致的条目数，分子要求在该次交接中修正结论并引用正确的当前源码块。未解决的错误会出现在下一次交接的分母中。另报行为刚改变时得到修正的比例、迟到的修正、对原本正确的条目的误改，以及两种读者对同一快照的配对结果。源码块匹配只核对引用位置，未评判自由文本解释的逻辑质量。

## 复核与再运行

在 Tekelili 仓库根目录执行。以下命令只用 Python 标准库，不调用模型。校验归档的会话摘要、查询结果、同一快照的两份阅读记录、评分和汇总。

```sh
python3 -m unittest discover -s experiments/controlled -p 'test_*.py'
python3 experiments/controlled/audit.py experiments/controlled/results/review-cal-02
python3 experiments/controlled/diagnostics.py experiments/controlled/results/*
```

要复查每次模型输入的确切内容，在本仓库的同级目录放置含相应 Git 对象的 `rect-annotator` 和 `pure-expr`。使用 Node.js 26.8.1、esbuild 0.28.2 和 `tkll` 0.0.3。通过环境变量 `ESBUILD` 设置打包器绝对路径，或让它在 PATH 或 `../pure-expr/node_modules/.bin/esbuild` 可用。以下命令重新执行行为测试、比对索引、按历史源码重建提示，并核对每次输入的散列。无需下载模型。

```sh
for batch in handoff-cal-01 review-cal-01 review-cal-02; do
  python3 experiments/controlled/audit.py "experiments/controlled/results/$batch" --source || exit 1
done
```

仅在需要重新推理时准备下列环境。原始运行使用 Apple Silicon、Python 3.13.18，模型权重约 2.3 GB。不同驱动版本可能导致采样结果不同。

```sh
set -e
lab=target/controlled-lab
python3.13 -m venv "$lab/env"
"$lab/env/bin/python" -m pip install mlx-lm==0.32.2 mlx==0.33.0 transformers==5.27.1 tokenizers==0.23.3
rev=50d427756c6b1b2fe0c0a10f67fbda1fc8e82c1b
url="https://huggingface.co/mlx-community/Qwen3-4B-Instruct-2507-4bit/resolve/$rev"
mkdir -p "$lab/model"
for file in model.safetensors config.json generation_config.json tokenizer.json tokenizer_config.json \
  chat_template.jinja model.safetensors.index.json added_tokens.json special_tokens_map.json merges.txt vocab.json; do
  curl --fail --location --retry 3 "$url/$file" -o "$lab/model/$file"
done
export HF_HUB_OFFLINE=1 TOKENIZERS_PARALLELISM=false
"$lab/env/bin/python" experiments/controlled/handoff.py handoff-new
"$lab/env/bin/python" experiments/controlled/review.py review-new --v2
python3 experiments/controlled/audit.py handoff-new --archive "$lab/archives/handoff-new"
python3 experiments/controlled/audit.py review-new --archive "$lab/archives/review-new"
```

去掉 `--v2` 可复现旧版查询界面。程序在生成前核验权重的 SHA-256。请为每次独立运行使用新批次名。`--archive` 会先检查含原始提示的本地日志，再写入一个尚不存在的精简目录。
