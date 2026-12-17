# Tekelili

在本地用图保存代码调查中的概念、关系、源码依据和项目判断。以后接手同一问题的人或 Agent 可以从这些记录出发，核对实现是否变化，补查上次没覆盖的路径。

目前实现了 M0–M2。M0 提供五个仓库的配对调查材料和[跨任务实验报告](experiments/RESULTS.md)，M1 提供 Rust 查询 CLI，M2 支持成组编辑、冲突检查、一次撤销和 [Agent Skill](skills/tekelili/SKILL.md)。[完整 spec](artifacts/tekelili_spec.md) 中的桌面地图、自动重定位和项目规则仍待开发。

## 实验

- [多轮调查与维护成本](experiments/longitudinal/RESULTS.md)跟踪同一项目的四个版本，比较按主题写的笔记、图和从图导出的 Markdown。
- [源码锚点的复核](experiments/longitudinal/ANCHORS.md)在五对版本上比较原位置、邻近上下文和 Git 差异映射。
- [实验协议与复现](experiments/longitudinal/PROTOCOL.md)说明怎样从日志重建各轮材料、核查评审时实际读到的内容。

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

## 查询与维护

- 默认读写当前项目的 `.tekelili/graph.json`。用 `--root DIR` 指定源码根目录，`--graph FILE` 指向独立的图文件，相对图路径以命令执行目录为准。用 `--json` 取得包含对象、引用和图修订的结果。
- `find [词]` 按 ID、名称、谓词或内容做子串搜索，无参数列出全图。可附加 `--source path[:line[:column]]`，也可粘贴输出中的行范围或列范围。`show ID` 读上下文，`expand ID` 从抽象沿双向边展开一层，接受 `--incoming`、`--outgoing`、`--depth N` 和可重复的 `--relation 谓词`。
- `anchor path [start [end]]` 生成文件或行范围的 SHA-256 引用。单行可用 `--columns first last`，行列从 1 开始，含两端，列按 Unicode 标量计算。`status [ID]` 只检查已登记的范围。文件移动、行号漂移和内容改动都可能使旧位置失效。即使全部匹配，也要查找新增消费者。
- `apply` 接收一个 JSON 批次，`create` 新建、`update` 完整替换同类对象、`delete` 移除。把额外核对过的文件引用放进批次的 `inputs`。写入时加锁复核修订、修改项的源码引用与显式输入，校验整个结果后原子替换图文件。冲突后重新调查。写入锁只协调该图的写入者，源码没有加锁。不会自动跟踪新增文件或未声明的依赖。
- 已删除 ID 保留，悬空引用和“包含”环会被拒绝。普通关系允许环。位置独立于概念，已有位置的抽象须有且仅有一个主位置。删除主位置时应同批指定新的主位置或删除全部位置。
- `history` 查看上次变更，`undo --base-revision N` 恢复其前的图并生成新修订。单文件保留当前和上一版，不包含历史源码。恢复后请重新检查依据。

外部 Agent 可直接读取 [SKILL.md](skills/tekelili/SKILL.md)。查看[真实更新批次](experiments/tensnap-update.json)与[实验复现方法](experiments/RESULTS.md)。本地验证使用 `cargo test --locked` 和 `cargo clippy --all-targets --locked -- -D warnings`。
