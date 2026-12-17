# Tekelili

在本地用图保存调查中的概念、关系和项目判断，连接源码和已有 Markdown。以后接手同一问题的人或 Agent 可以从这些记录出发，核对实现和约定是否变化，补查上次没覆盖的路径。

目前已实现 M0–M3 和 M4 最小地图原型。M0 提供五个仓库的配对调查材料和[跨任务实验报告](experiments/RESULTS.md)，M1 提供 Rust 查询 CLI，M2 支持成组编辑、冲突检查、一次撤销和 [Agent Skill](skills/tekelili/SKILL.md)。M3 支持查约定、核对文档与源码、预览同文件候选和局部修复。[开发顺序](artifacts/tekelili_spec.md#9-开发顺序与后续能力的引入条件)中的 M5 将检验人类交接及对照效果。

## 打开自举地图

从仓库根目录运行。需要 Rust 1.89+、Python 3.10+、Node.js 24+ 和 pnpm。已有工作图会继续使用原文件。首次检出时用下列命令复制一份[地图快照](map/tekelili.json)，其中保留了自举调查的 ID、依据和人工布局。

```sh
cargo build --locked
pnpm --dir map install --frozen-lockfile
mkdir -p .tekelili
test -e .tekelili/graph.json || cp -n map/tekelili.json .tekelili/graph.json
pnpm --dir map start
```

从「只读核对」沿入边查看 `status` 与 `find`，点关系上的「调用」核对调用条件。搜索 `map-save` 可读到保存布局的依据。地图在本机浏览器中运行，关闭终端里的进程即可停止。[使用方法与 M4 验证记录](map/README.md)包含其他工作区的启动方式。

## 实验

- [自举实验与保存探针](experiments/bootstrap/README.md)记录从 M2 到 M3 的接手、纠错及保存策略验证。实验归档保留当时的图，当前开发使用上面的地图快照。
- [多轮调查与维护成本](experiments/longitudinal/RESULTS.md)跟踪同一项目的四个版本，比较按主题写的笔记、图和从图导出的 Markdown。
- [源码锚点的复核](experiments/longitudinal/ANCHORS.md)在五对版本上比较原位置、邻近上下文和 Git 差异映射。
- [实验协议与复现](experiments/longitudinal/PROTOCOL.md)说明怎样从日志重建各轮材料、核查评审时实际读到的内容。
- [M3 回归](experiments/m3.py)需要同级目录下五个仓库的历史提交。运行 `cargo build --locked` 和 `python3 experiments/m3.py`，在临时目录按旧版原文重新生成锚点，逐条对照新版的 12 处原位匹配、37 处唯一候选和 24 处需调查的引用。另从归档重建四轮备注及目标，检查旧编号与并行约定的检索。不会改动归档或切换业务仓库。

## 从空图开始

需要 Rust 1.89 或以上。在本仓库执行下面的示例，数据只写入新建的临时项目。

```sh
cargo build --locked
export PATH="$PWD/target/debug:$PATH"
project=$(mktemp -d)
echo 'SELECT old_name AS old_name FROM users' > "$project/query.sql"
tkll --root "$project" init
source_ref=$(tkll --root "$project" anchor query.sql 1 --columns 8 15)
cat > "$project/change.json" <<JSON
{
  "baseRevision": 0,
  "author": "demo",
  "operations": [
    {"op":"create","id":"query","item":{"type":"abstraction","name":"用户查询"}},
    {"op":"create","id":"column","item":{"type":"abstraction","name":"users.old_name"}},
    {"op":"create","id":"read","item":{"type":"relation","from":"query","predicate":"读取","to":"column","sources":[$source_ref]}},
    {"op":"create","id":"decision","item":{"type":"annotation","target":"query","content":"旧客户端依赖输出名 old_name，迁移确认前保留别名。","origin":"演示用约定"}}
  ]
}
JSON
tkll --root "$project" apply --preview < "$project/change.json"
tkll --root "$project" apply < "$project/change.json"
tkll --root "$project" find --source query.sql:1:9
tkll --root "$project" --json expand column --incoming --relation 读取
echo 'SELECT new_name AS old_name FROM users' > "$project/query.sql"
tkll --root "$project" status read
tkll --root "$project" history
tkll --root "$project" undo --base-revision 1
```

示例先从列名反查到读取关系及两端，再沿入边找到查询与兼容说明。改名后原锚点失配。最后撤销最近一批图编辑，修订号增至 2，SQL 文件仍保留新列名。

## 从一条旧约定找到原文并修复位置

已有的决定由 Markdown 维护，图中用备注连接到受约束的对象。摘要里写明适用范围、替代的旧编号、解除条件及已知凭证。没有正式文档时可只维护人工备注。下面的编号和要求均为演示数据。

```sh
project=$(mktemp -d)
cd "$project"
tkll init
printf '# 发布\n\nY-67 取代 Y-55。删除旧字段前需要平台组签收。\n' > policy.md
ref=$(tkll anchor policy.md 3)
tkll apply <<JSON
{"baseRevision":0,"author":"demo","operations":[
  {"op":"create","id":"api","item":{"type":"abstraction","name":"用户接口"}},
  {"op":"create","id":"gate","item":{"type":"annotation","target":"api","origin":"平台组发布约定","content":"Y-67 取代 Y-55，移除前需平台组签收。这里未附回执。","sources":[$ref]}}
]}
JSON
tkll find --notes Y-55
tkll find --target api
tkll find --source policy.md:3
printf '修订记录\n\n' > new.md
cat policy.md >> new.md
mv new.md policy.md
tkll status gate --candidates
tkll --json status gate --candidates > review.json
tkll --json show gate > view.json
cat -n policy.md
```

确认第 5 行仍是同一条约定后，用 Python 3 将选中的 `candidate` 放回原对象的 `sources`。下例仅修复第一处来源。`sourceIndex` 从 0 开始，行列从 1 开始。

```sh
python3 - <<'PY' > repair.json
import json
review = json.load(open("review.json"))
view = json.load(open("view.json"))
check = review["checks"][0]
item = view["items"]["gate"]
i = check["sourceIndex"]
assert review["revision"] == view["revision"] and check["id"] == "gate"
assert item["sources"][i] == check["source"] and check["candidate"]
item["sources"][i] = check["candidate"]
print(json.dumps({"baseRevision": view["revision"], "author": "demo",
                  "operations": [{"op": "update", "id": "gate", "item": item}]}))
PY
tkll apply --preview < repair.json
tkll apply < repair.json
tkll status gate
cd - >/dev/null
```

本例只改图中的引用。原文改写、文件移动或候选有歧义时，先查原文和历史，确认后用 `anchor` 手工重绑。若能从 Git 取到经文件摘要核对的旧版，可用 `git diff -U0` 辅助查找。当前 CLI 不主动读取 Git 历史。

## 查询与维护

- 默认读写当前项目的 `.tekelili/graph.json`。用 `--root DIR` 指定源码根目录，`--graph FILE` 指向独立的图文件，相对图路径以命令执行目录为准。用 `--json` 取得包含对象、引用和图修订的结果。
- `find [词]` 按 ID、名称、谓词或内容做子串搜索，无参数列出全图。可附加 `--source path[:line[:column]]`，也可粘贴输出中的行范围或列范围。`show ID` 读上下文，`expand ID` 从抽象沿双向边展开一层，接受 `--incoming`、`--outgoing`、`--depth N` 和可重复的 `--relation 谓词`。
- `find --notes [词]` 只查备注的 ID、内容和来源说明，`--target ID` 限定直接附在这个抽象或关系上的备注，隐含 `--notes`。可以叠加 `--source`。结果同时检查备注的已登记依据，JSON 中的 `noteChecks` 按备注 ID 列出。正文提到某个编号可能是在说明测试或例外，须读原文确认替代关系和签收状态。
- `anchor path [start [end]]` 引用整个文件或 UTF-8 行范围。单行可用 `--columns first last`，含两端，列按 Unicode 标量计算。`sha256` 核对选中的片段或整份文件。片段另用 `file_sha256` 记录当时的完整文件版本，有可用上下文时还记录 `context_sha256`。片段缺少可用于重定位的上下文时，命令在标准错误流提示，标准输出仍是相同格式的 JSON。原位仍可核对。若长期维护，可选择两侧有正文的范围，或在移动后手工重绑。摘要无法恢复历史原文。
- `status [ID]` 的 `matches` 只说明原位置的片段是否相符。注意整文件或上下文变化提示。解释是否成立、有没有新增消费者仍需另查。`--candidates` 在失配时只读查找同文件内片段和相邻行均一致的唯一位置。列引用还检查整行。邻行仅有空白或标点时通常不给候选。对 `.md` 中紧跟井号标题和一个空行的独立段落，也可用标题作定位线索。
- `apply` 接收 JSON 批次，`create` 新建、`update` 完整替换同类对象、`delete` 移除。将其他核对过的输入放进批次的 `inputs`。只改来源时可以原样保留同一对象的其他失配引用。改动正文时复核全部来源。预览和写入都检查修订、新增或替换的引用以及显式输入。即使片段仍然匹配，候选文件版本变化也会拒绝提交。写入锁只协调图的写入者，源码没有加锁。
- 旧图可直接读取。缺少基准时保留原引用，无法从当前文件倒推出历史上下文。新写入的片段应使用新版 `anchor`。若旧批次在 `inputs` 中明确提供了同路径的整文件摘要，写入时也可据此补足片段版本。
- 已删除 ID 保留，悬空引用和“包含”环会被拒绝。普通关系允许环。位置独立于概念，已有位置的抽象须有且仅有一个主位置。删除主位置时应同批指定新的主位置或删除全部位置。
- `history` 查看上次变更，`undo --base-revision N` 恢复其前的图并生成新修订。单文件保留当前和上一版，不包含历史源码。恢复后请重新检查依据。

外部 Agent 可直接读取 [SKILL.md](skills/tekelili/SKILL.md)。查看[真实更新批次](experiments/tensnap-update.json)与[实验复现方法](experiments/RESULTS.md)。本地验证使用 `cargo test --locked` 和 `cargo clippy --all-targets --locked -- -D warnings`。
