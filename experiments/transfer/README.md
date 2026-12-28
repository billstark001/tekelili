# Tekelili 受控实验第二轮

[Astra 结果与解释](RESULTS.md) · [Sol 与 Luna 重放结果](REPLICAS.md) · [上轮实验](../controlled/README.md) · [深度、干扰与多版本实验](../stability/RESULTS.md) · [实验归档提交号对照](../REVISIONS.md)

本轮通过已登录的 Codex CLI 0.167.0 分别启动 `gpt-6.3-astra` 会话，推理档位 medium。每次使用空临时目录、只读模式、独立上下文、固定资料和 JSON 作答。CLI 未加载用户配置，未把研究仓库作为工作目录。历史上游代码只在本机用于校验，提交给代理的是自编的模拟程序和简化片段。未让代理运行工具、读文件或自行检索。就本轮而言，结论只适用于模型实际看到的表示与传递方式。

| 批次 | 协议中的运行时提交 | 会话 | 内容 |
| --- | --- | ---: | --- |
| [controls-01](results/controls-01/) | `85d1c13` | 18 | 8 次业务规则、8 次多跳依赖、2 次历史行为复核 |
| [history-01](results/history-01/) | `cdc773e` | 43 | 12 次维护、31 个不同的阅读输入 |
| [ownership-01](results/ownership-01/) | `f607df0` | 6 | 观察到一次漏更新后，单独检验其影响 |

三个批次的冻结脚本均可从 `1c9ad594add7` 取回，文件散列与各自的协议一致。

合计 67 个正式会话，全部正常结束，每次一份可解析的最终答卷。另有一次只检查连接和 JSON 格式的请求，不参与计分。正式会话的 CLI 汇报 1,340,333 个输入 token（含 832,512 个缓存 token）和 14,247 个输出 token。这个数字包含代理的系统上下文。设计阶段用 tiktoken 0.14.0 的 `o200k_base` 比较研究者提供的完整任务文本，各组证据的配对长度相同。它不是服务端内部计量的保证。程序最多并行 3 个独立进程，240 秒超时，按固定种子打乱各阶段顺序。固定顺序种子不保证模型生成可重复。没有选择性重跑或修补答错的会话。

## 如何分离三个问题

1. [policy.py](policy.py) 从相同的规则清单生成短句和显式字段，核对两种视图解码出的每条记录。两个 Python 路由函数各有一组团队与工单交换前后的测试。每个版本用八项请求检查有效规则、优先级与无权推断的条件。
2. [paths.py](paths.py) 固定同一份完整关系行，只改变相同被依赖项是否相邻。通过传播算法与临时 Tekelili 图上的 `expand --incoming` 独立计算每个深度的可达节点。没有在真实仓库写图。
3. [systems.py](systems.py) 定义两套可执行系统，每套有三个版本和 32 个状态。每个版本用独立手工表再检查 32 项布尔值。T 是短句，E 是原顺序有向边，G 是对 E 原行按状态或来源分组。三个条件使用相同 ID、写操作和现行实现。维护者都收到明确的更新指令。[transfer.py](transfer.py) 在每轮提交后保留所有合法修改，包括错误，未提交的条目照旧，随后冻结快照。第二轮使用本条历史的第一轮结果。

新读者只获得交接记录与新功能需求。单独的源码对照使用当前实现和无答案的 ID 目录。每个新功能需要比较两个输入的开关是否一致，答案还要顺序引用两个记录 ID。每次交接的 16 个主要问题各用一个变化输入和一个未变输入，恰好覆盖 32 条记录一次。另有 4 个双变化和 4 个双稳定对照。每类的 MATCH 和 SPLIT 等量。主要问题独立于维护者的回答生成。维护者看不到下游问题。

每一份真实快照、上一版真值和当前真值都生成三种阅读视图，另有仅源码条件。两系统 × 两次交接 ×（五种记录来源 × 三种视图 + 一种源码）得到 64 个逻辑条件。相同的输入在同一版本内只运行一次。不同维护视图得到相同快照时，其对应读者也共享一次回答。读取 [assignments.json](results/history-01/assignments.json) 可还原这种对应关系。没有将相同回答视为独立重复。

[score_history.py](score_history.py) 分开统计新变化修正、来源变化、原本正确的条目受到的损害、行为结果、两条依据和实际材料的一致性。联合指标要求提交的更新值与规则归属正确，且读者在对应的新问题上同时给出正确行为与两条有序 ID。两条错误可能碰巧给出正确的相同性判断，因此也核对两项输入值均正确的更严格指标。

[bridge.py](bridge.py) 用历史版本复核正反问法。[ownership.py](ownership.py) 是独立追加的机制诊断。它只在观测到的遗漏与正确记录间切换，所有其他字符均固定。[replay.py](replay.py) 核对遗漏版本恰好等于实际保存的快照，并比较按输出分组的普通索引和 `tkll expand --outgoing` 提取的规则关系。

## 离线复核

从 Tekelili 仓库根目录运行。常规复核仅需 Python 标准库，原环境是 Python 3.13。不要启用 `python -O`。以下命令不会发起模型请求。

```sh
python3 experiments/transfer/replay.py
python3 -m unittest discover -s experiments/transfer -p 'test_*.py'
```

完整复核还需要 tiktoken 0.14.0、tkll 0.0.3、Node.js、esbuild 和同级 `pure-expr` 仓库中的三个固定提交。参见[上轮运行环境](../controlled/README.md)。首次使用 tiktoken 可能下载编码表。完整复核仍不会运行代理。

```sh
python3.13 -m venv target/transfer-lab/env
target/transfer-lab/env/bin/python -m pip install tiktoken==0.14.0
target/transfer-lab/env/bin/python experiments/transfer/replay.py --full
```

`results` 保存冻结协议、清单、每次提交的结构化答案、运行用量、阶段快照、计分结果和散列。本地原始提示、CLI 事件和诊断日志只在 Git 忽略的 `target/transfer-lab` 下。归档时逐条比对原始提示、线程标识、答案、工具事件与用量。普通复核不依赖私有原始日志，按已保存答卷重建输入和计分。结果和实验脚本的散列用于检查意外改动。

## 再次推理

下面的命令会使用已登录的 Codex 账户和额度。为新批次选择未使用过的名字，原有数据不会被覆盖。首次两项足以运行主设计。最后一项专用于复现原来观察到的 `R17` 缺陷，不随新答案自动改变。`replay.py --archive` 用于封存本次三个固定名称的原始批次。

```sh
py=target/transfer-lab/env/bin/python
"$py" experiments/transfer/controls.py controls-new
"$py" experiments/transfer/transfer.py history-new
"$py" experiments/transfer/ownership.py ownership-new
```

## Sol 和 Luna 的配对重放

[重放报告](REPLICAS.md)使用同一代的 `gpt-6-sol` 和 `gpt-6-luna`，两者与原运行都设置为 medium。原始脚本、答卷和评分口径仍然保留。以下命令离线验证两次重放及原有 Astra 结果。最后两个命令分别输出配对汇总和独立的格式敏感性分析。

```sh
python3 experiments/transfer/audit_replicas.py
python3 -m unittest discover -s experiments/transfer -p 'test_*.py'
python3 experiments/transfer/comparison.py
python3 experiments/transfer/sensitivity.py
```

有完整运行环境时可给 `audit_replicas.py` 加 `--full`。它会重新执行历史行为测试、重建临时 Tekelili 图，并检查实验任务长度。默认复核只需标准库。每个模型有 58 份应当完全相同的任务输入，包含 18 次固定评审、6 次首版维护、28 次标准材料阅读及 6 次 R17 复查。复核程序逐一比较提示的 SHA-256，并对第二次更新和读取各自记录的输入按模型提交逐轮重建。核对的是研究者给出的任务文本，模型各自的系统上下文与服务端 token 计量可能不同。

在未用过的本地实验目录下才需要重新运行以下命令。它们会通过已登录的 Codex CLI 进行新的模型调用，每个模型每一批最多并行三个会话。默认本地路径为 `target/transfer-lab/<模型名>`。目录和运行清单已存在时会停止，保护既有数据。归档时 `--export` 会先核对本机 CLI 事件和完整提示，输出到尚不存在的 `experiments/transfer/replicas/<模型名>`。已归档的重放使用上面的离线复核即可。

```sh
set -e
py=target/transfer-lab/env/bin/python
for model in gpt-6-sol gpt-6-luna; do
  for panel in controls-01 history-01 ownership-01; do
    "$py" experiments/transfer/replicate.py "$model" "$panel"
  done
  "$py" experiments/transfer/audit_replicas.py --export "$model"
done
```
