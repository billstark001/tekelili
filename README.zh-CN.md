<p align="center">
  <img src="assets/logo.svg" width="220" alt="六只眼睛的 Tekelili 向星星伸出伪足">
</p>

# Tekelili

[English](README.md) · [地图指南](map/README.md) · [Agent Skill](.agents/skills/tekelili/SKILL.md)

> Give words to the unnameable.
>
> 名状不可名状之物。

Tekelili 是一张用于软件调查的本地概念地图。你可以给原本只存在于脑海里的概念命名，把它们和设计判断连到源码与文档。下次接手的人或 Agent 可以沿关系核对依据，补查上次没覆盖的路径。

```sql
SELECT old_name AS old_name FROM users
```

第一个 `old_name` 读取数据库列，第二个 `old_name` 决定输出字段名。假设接口直接序列化查询结果，旧客户端还依赖这个字段名，那就应该改成 `SELECT new_name AS old_name FROM users`。为列和字段分别建立概念，把兼容决定和解除条件记在接口上。将来即使别名被删，接手者也能从接口查到原要求。

- **从一个问题开始。** 可以从需求逐步展开到实现，也能从一行源码反查它承担的职责。已有证据足以回答问题时就可以停下。
- **保留人的判断。** 记录谁做了什么取舍、为什么，以及何时值得重新讨论。已有决定只维护一份原文，图中保留摘要和引用。
- **说清还缺什么。** 优先查会改变行动的空白。报表从 `${table}` 读取数据，在核对部署映射之前，还不能把它算作 `users` 的读取者。
- **在本地离线工作。** Rust 内核维护抽象、关系、位置和备注。独立 CLI 和浏览器地图共享工作图，没有模型、账号或语言服务器也能使用。

## 从源码试用地图

**0.0.3 支持 Windows、macOS 和 Linux。** 同一个程序提供独立 CLI 和本机地图服务，服务只在 `tkll serve` 运行期间常驻。可以直接[安装发行版](#安装发行版)，也可以从仓库源码构建。如果已经解压示例包，请使用安装好的 CLI 在 `tekelili-example` 内运行 `tkll serve`。[开发顺序](artifacts/tekelili_spec.md#9-开发顺序与后续能力的引入条件)中的 M5 将检验真人交接和对照效果。已有的 [Agent 实验](experiments/RESULTS.md)还不能说明地图能否帮助人更快接手。

需要 Rust 1.89+、Node.js 24+ 和 [map/package.json](map/package.json) 指定的 pnpm。从仓库根目录运行以下命令构建内嵌地图的版本，打开一份可编辑的[自举图](map/tekelili.json)副本。源码引用仍指向当前检出的文件。

**Windows · PowerShell**

```powershell
pnpm --dir map install --frozen-lockfile
pnpm --dir map build
$env:TKLL_BUILD_COMMIT = "$(git rev-parse --short HEAD)-dev"
cargo build --release --locked --features embed-ui
$env:Path = "$PWD\target\release;$env:Path"
tkll --version
$example = New-Item -ItemType Directory -Path (Join-Path $env:TEMP ([guid]::NewGuid()))
Copy-Item map/tekelili.json "$example/graph.json"
tkll --graph "$example/graph.json" serve
```

**macOS / Linux · Bash**

```sh
pnpm --dir map install --frozen-lockfile
pnpm --dir map build
TKLL_BUILD_COMMIT="$(git rev-parse --short HEAD)-dev" cargo build --release --locked --features embed-ui
export PATH="$PWD/target/release:$PATH"
tkll --version
example=$(mktemp -d "${TMPDIR:-/tmp}/tkll-map.XXXXXXXX") &&
cp map/tekelili.json "$example/graph.json" &&
tkll --graph "$example/graph.json" serve
```

搜索 `dispatch`，从命令入口追查一次写入。再查 `precheck` 和 `recheck`，对照预览与正式写入各自的复核依据。示例中的概念使用中文。界面支持英文、简体中文和日文，主题可选浅色、深色或跟随系统。[地图指南](map/README.md)介绍导航、偏好和恢复操作。

按 Ctrl+C 停止服务。在同一终端重复最后一条命令可以重开这份副本。安装本机构建时，Windows 运行 `.\scripts\install-cli.ps1 -Local target\release\tkll.exe`，macOS 和 Linux 运行 `bash scripts/install-cli.sh --local target/release/tkll`。单独开发 CLI 只需 `cargo build --locked`。修改地图后先运行 `pnpm --dir map build`，再重启 `cargo run --locked -- --graph "$example/graph.json" serve`，从 `target/map/` 加载资源。

## 安装发行版

使用有权读取仓库的 [GitHub CLI](https://cli.github.com/manual/gh_release_download) 安装 [v0.0.3](https://github.com/billstark001/tekelili/releases/tag/v0.0.3)。

**Windows x86-64 · PowerShell 5.1+**

```powershell
gh release download v0.0.3 -R billstark001/tekelili -p install-cli.ps1 -O install-cli.ps1
if ($LASTEXITCODE -ne 0) { throw 'Download failed' }
.\install-cli.ps1 -Release v0.0.3
$env:Path = "$HOME\.local\bin;$env:Path"
tkll --version
```

[PowerShell 安装脚本](scripts/install-cli.ps1)核对同版 SHA-256 和程序版本，安装到 `$HOME\.local\bin\tkll.exe`。省略 `-Release` 取最新版。可用 `-BinDir DIR` 指定目录，用 `-Uninstall` 卸载。更新前请先停止正在运行的 `tkll serve`。上面的 PATH 只对当前窗口生效。也可以手动核对 ZIP 的 SHA-256 后解压到 PATH 中的目录。

**macOS ARM64 / Linux x86-64 · Bash**

```sh
(installer=$(gh release download v0.0.3 -R billstark001/tekelili -p install-cli.sh -O -) && printf '%s\n' "$installer" | bash -s -- --release v0.0.3)
```

[安装脚本](scripts/install-cli.sh)按平台选择包，核对同一版的 SHA-256 后替换 `~/.local/bin/tkll`。可用 `--bin-dir DIR` 指定目录。脚本不修改 shell 启动配置。如果找不到命令，运行 `export PATH="$HOME/.local/bin:$PATH"`。卸载时对同一目录运行 `bash scripts/install-cli.sh --uninstall` 或删除已安装的二进制。项目中的工作图和用户偏好会保留。

运行发行版无需 Python、Rust 或 Node。可选示例 `tekelili-v0.0.3-example.tar.gz` 包含工作图、引用原文和五个 Skill 练习。核对同版 `SHA256SUMS` 后解压到新目录，在该目录运行 `tkll serve --root tekelili-example`。开发和实验相关链接需要完整仓库。请勿向仓库授权范围以外转发示例原文。

## 在自己的项目中使用

在项目目录运行一次 `tkll init` 初始化空图 `.tekelili/graph.json`。已有工作图时直接运行 `tkll serve`。服务只监听 `127.0.0.1`，默认选择可用端口并打开浏览器。要使用固定端口，可以运行 `tkll serve --root /path/to/project --no-open --port 8765`。指定端口被占用时会报错。

CLI 可以独立运行，也能在地图打开时编辑。浏览中的页面会自动跟进新提交。编辑中的草稿保留开始时的修订，一旦过期就需要重新核对。

### 追查两个同名字段

下面的操作只写入临时目录。示例用 `读取` 作为谓词。单行 SQL 没有可供自动重定位的邻行，`anchor` 会给出提示，原位置仍可核对。

```sh
(
  set -eu
  project=$(mktemp -d "${TMPDIR:-/tmp}/tkll-sql.XXXXXXXX")
  cd "$project"
  pwd
  printf '%s\n' 'SELECT old_name AS old_name FROM users' > query.sql
  tkll init
  column=$(tkll anchor query.sql 1 --columns 8 15)
  alias_ref=$(tkll anchor query.sql 1 --columns 20 27)
  cat > change.json <<JSON
{"baseRevision":0,"author":"demo","operations":[
  {"op":"create","id":"api","item":{"type":"abstraction","name":"Users API"}},
  {"op":"create","id":"query","item":{"type":"abstraction","name":"User query"}},
  {"op":"create","id":"column","item":{"type":"abstraction","name":"users.old_name"}},
  {"op":"create","id":"field","item":{"type":"abstraction","name":"old_name"}},
  {"op":"create","id":"uses","item":{"type":"relation","from":"api","predicate":"uses","to":"query"}},
  {"op":"create","id":"reads","item":{"type":"relation","from":"query","predicate":"读取","to":"column","sources":[$column]}},
  {"op":"create","id":"outputs","item":{"type":"relation","from":"query","predicate":"outputs","to":"field","sources":[$alias_ref]}},
  {"op":"create","id":"contract","item":{"type":"annotation","target":"api","content":"Keep old_name until old clients retire.","origin":"Demo contract"}}
]}
JSON
  tkll apply --preview < change.json
  tkll apply < change.json
  tkll find --target api
  tkll find --source query.sql:1:8
  tkll find --source query.sql:1:20
  tkll expand column --incoming --relation 读取
  printf '%s\n' 'SELECT new_name AS old_name FROM users' > query.sql
  tkll status reads
  tkll status outputs
  tkll history
  tkll undo --base-revision 1
)
```

改名后，物理列的引用失配。别名仍匹配，但会提示文件其他内容已变。最后一次撤销恢复空图并将修订号增至 2。SQL 文件仍然保留新列名。

## 可选的 Agent Skill

[Tekelili Skill](.agents/skills/tekelili/SKILL.md) 与 CLI 使用同一发布标签。安装需要 Node 和 [Skills CLI](https://github.com/vercel-labs/skills/blob/main/docs/commands.md)。在目标项目任选一种方式，追加 `-g` 可全局安装。从远程安装需要能读取仓库的 Git 凭据。

```sh
# 从本地源码安装
npx skills add /path/to/tekelili --skill tekelili -a codex
# 按发布标签安装
npx skills add billstark001/tekelili@v0.0.3 --skill tekelili -a codex
# 全局安装，无需交互
npx --yes skills@1.11.0 add billstark001/tekelili@v0.0.3 --skill tekelili -a codex -g --yes --copy
```

可以请 Agent 追查一项改动并核对依据。五个[独立用例](.agents/skills/tekelili/SKILL.md#optional-exercises)覆盖字段迁移、约定替换、局部修复引用、会话状态和翻译引发的行为变化。从已安装的 Skill 目录运行，使用 POSIX shell（Windows 可用 Git Bash）和同版本的 `tkll`。[修复用例](.agents/skills/tekelili/references/repair.md)演示只修复一处已核实的引用，同时保留另一处待调查的引用。

### 开发版 Skill 的项目策略

入口按任务指向调查、评审、维护和协作四份指南。即使全局安装了 Skill，普通任务遇到没有图也没有使用约定的项目仍会跳过。已有图时按需查阅。希望 Agent 在实现功能时同步维护图，可以在项目的 `AGENTS.md` 中声明路径和范围。例如，一个服务项目可以采用下面的约定。

> 使用项目根目录的 `.tekelili/graph.json`。修改请求处理逻辑前查阅 API 决定。实现接口变更时更新受影响的关系和引用。评审保持只读。实现与已批准要求冲突时报告偏离。

本仓库的 [AGENTS.md](AGENTS.md) 指定维护 `map/tekelili.json` 自举图。解压后的发行示例使用默认路径。[Agent 检查用例](experiments/skill/README.md)在临时项目中验证选图和写回范围。

## 查询与维护

`tkll` 默认使用当前目录。`--root DIR` 指定源码根目录，`--graph FILE` 的相对路径按 shell 当前目录解析。用 `tkll COMMAND --help` 查看各命令的完整选项。

| 问题 | 命令 |
| --- | --- |
| 哪些记录提到该词或原文位置？ | `tkll find TERM`、`tkll find --source file:line:column` |
| 谁取代了旧约定？ | `tkll find --notes OLD-ID`，再用 `tkll find --target ID` 查并行条件 |
| 对象附近有哪些关系和备注？ | `tkll show ID` |
| 谁依赖它？ | `tkll expand ID --incoming --relation reads --depth 2` |
| 哪些引用需要重新核对？ | `tkll status ID --candidates` |
| 上次提交改了什么？ | `tkll history` |

不带搜索词的 `find` 会列出全图，也可用 `--source` 粘贴 CLI 输出的行列范围。备注搜索会核对各条备注自己的依据，并在 JSON 里返回 `noteChecks`。正文提到旧编号可能是在说明测试。要分别核对权威原文和实际回执，缺少回执时签收状态仍然未知。`expand` 默认双向展开一层。用 `--outgoing` 沿出边查询，重复指定 `--relation` 可以匹配多个精确谓词。

**谓词身份。** 唯一内置谓词 `tkll:contains` 从整体指向部分，允许多个父抽象，拒绝由该谓词组成的环。自由谓词如 `contains`、`包含`、`读取` 可以成环。开头为标识符紧接半角冒号时属于保留语法。在 JSON 和精确筛选中，对这样的字面文本加一层 `text:`。例如 `text:tkll:contains` 表示普通文本 `tkll:contains`，`text:text:reads` 表示 `text:reads`。未知前缀和未知内置键会被拒绝。详见[编码规则](artifacts/tekelili_spec.md#71-内核与客户端)。

**原文引用。** `tkll anchor path [start [end]]` 引用整份文件或 UTF-8 行范围。单行可用 `--columns first last`，列按 Unicode 标量值计数。行列均从 1 开始，含两端。`sha256` 核对选区或整文件。片段另存整文件版本 `file_sha256`，有可用上下文时还会保存 `context_sha256`。用 `tkll --json show ID` 或 `tkll --json status ID --candidates` 获取完整引用。在 JSON 搜索、展开、预览和历史输出中，可加 `--full-digests` 查看完整摘要。

**核验范围。** 匹配只说明原位置的内容相符。要另查调用者、配置和新增消费者。候选要求同文件内片段和上下文均一致且匹配唯一。Markdown 独立段落前的标题也可用作上下文。重新绑定前核对归属与含义。缺少基准、文件移动或候选有歧义时需要人工调查。摘要不能复原历史原文。

**编辑与冲突。** `apply` 接收 JSON 批次。`create` 新建对象，`update` 用同类对象完整替换，`delete` 删除时省略 `item`。把其他依据放进 `inputs`。预览和提交都核对图修订、显式输入及新增或更换的引用。修改判断时复核全部来源。只修复来源时可按原样保留其他失配引用。图写锁只协调写图者，源码仍可能变化，遇到冲突须重新调查。

已删除的 ID 保留，同一批次要解决所有悬空引用。已有位置的抽象须恰有一个主位置。`tkll undo --base-revision N` 将上一版图恢复为新修订。默认只留上一版快照，撤销前先核对最近的作者和差异。

### 多人和 Agent 交接（开发版）

以下功能需从当前源码构建。使用同一份本地工作图，每个写入者在批次中填写便于辨认的 `author`。署名只用于协作。接手时运行 `tkll history --since 12` 查看 r12 **之后**保留的修改。`complete: false` 表示缺少部分历史，须回查当前对象与原文。切换分支后先确认图的来源，不能仅凭修订号判断两份图有共同历史。

默认沿用 0.0.3 工作图格式。新图可用 `tkll init --history-limit 16` 保留近期修改。已有图可在下一次实际编辑的预览和提交中都加 `--history-limit 16`。设置随图保存，范围 1–64，包含最近一次。更早差异按紧凑 JSON 总计最多 4 MiB，可能提前截断。**启用多步历史后 0.0.3 无法读取该图**，协作者应先更新。降到 1 会丢弃额外历史并恢复旧格式。分享图前注意历史中仍可能有已删除的原文引用和备注。

假设现在是 r15，需要撤销 r13，同时保留 r14、r15 的无关改动。先查看历史，再运行以下预览。

```sh
tkll history --since 12
tkll undo --base-revision 15 --revision 13 --author reviewer --preview
```

核对反向差异和 `unchangedReferences` 后，将 `--preview` 换成 `--base-token TOKEN`，其中 TOKEN 取自此次预览的 `baseToken`。撤销生成 r16，恢复时可反向撤销 r16。若后来有人动过同一对象，即使值已改回，或撤销会破坏图约束，整次操作都会被拒绝。撤销只改图，用 `tkll status` 复核恢复的来源。

普通编辑也可从 `tkll --json show ID` 取得 `baseToken` 并在 `apply` 预览与提交时都传入。这能识别同修订换图。令牌只核对所读图及历史，原文仍须另用 `inputs` 和 `sources` 核对。关于检查工具、技术债务和保存评审选区的取舍，见[设计评审讨论稿](artifacts/design-review.md)。

## 实验与验证

- [自举调查](experiments/bootstrap/README.md)、[多轮交接](experiments/longitudinal/RESULTS.md)、[锚点复核](experiments/longitudinal/ANCHORS.md)和[复现协议](experiments/longitudinal/PROTOCOL.md)记录了实验方法和边界。[TenSnap 批次](experiments/tensnap-update.json)展示了一次真实的图更新。
- [M3 回归](experiments/m3.py)需要同级目录下五个仓库的历史提交。运行 `cargo build --locked` 和 `python3 experiments/m3.py`，在临时目录核对 12 处原位匹配、37 处唯一候选、24 处需调查的引用和归档约定查询。
- 运行 `cargo test --locked`、`cargo clippy --all-targets --locked -- -D warnings` 及[地图检查](map/README.md#verification)。[CI](.github/workflows/ci.yml) 覆盖最低 Rust 版本、三个目标平台、全局 Skill 安装、地图并发与示例。[四轮回放](.github/workflows/experiments.yml)还可以按需运行。

完成内嵌地图的发行构建后，可用 Python 3.12+ 在 `target/dist/` 下演练当前平台的打包流程。

Windows 下将 `python3` 换成 `python`，可执行文件名为 `tkll.exe`。先运行 `cargo build --locked`，供安装测试使用。

```sh
python3 scripts/release.py check --graph target/release/tkll
python3 -m unittest discover -s scripts
python3 scripts/release.py package
python3 scripts/release.py smoke
```

版本以 `Cargo.toml` 为准。修改后运行 `cargo check` 和 `python3 scripts/release.py sync`，复核受影响的示例引用。日常改动归入 [Unreleased](CHANGELOG.md#unreleased)，发布时移入带日期的章节，以 `python3 scripts/release.py notes v0.0.3` 核对发布说明。手动运行[发行工作流](.github/workflows/release.yml)只演练构建。推送匹配的新标签后，检查通过才会发布，再从已发布的安装包复查安装。已发布版本禁止覆盖。

反馈问题时请附软件版本、构建标识、图修订、系统与架构、操作步骤及预期和实际结果。请先移除私有代码、绝对路径和敏感业务信息。
