<p align="center">
  <img src="assets/logo.svg" width="220" alt="The six-eyed Tekelili mascot reaching for a star">
</p>

# Tekelili

[简体中文](README.zh-CN.md) · [Map guide](map/README.md) · [Agent skill](.agents/skills/tekelili/SKILL.md)

> Give words to the unnameable.

Tekelili is a local concept map for software investigations. Link a concept or a decision to the code and documents that explain it. Someone picking up the next change can check the evidence, follow the relationships and see what still needs investigation.

```sql
SELECT old_name AS old_name FROM users
```

The first `old_name` reads a database column. The second names the output field. If the API serializes the result directly and older clients still need that key, the safe rename is `SELECT new_name AS old_name FROM users`. Give the column and the field separate identities. Attach the compatibility decision and its exit condition to the API, where the next engineer can find it even if the alias disappears.

- **Start with one question.** Follow links from a requirement to code or from a source location back to its purpose. Stop when you have enough evidence to answer.
- **Keep the reasoning.** Record who made a trade-off, why and when to revisit it. Keep one authoritative version of a decision and link to it from the graph.
- **Name the gaps.** Check what could change the answer. A report that reads from `${table}` needs a deployment mapping before it counts as a consumer of `users`.
- **Work offline.** A small Rust kernel manages concepts, relations, placements and notes. The `tkll` CLI and browser map share one graph. Both work without a model, an account or a language server.

## Try the map from source

**0.0.3 supports Windows, macOS and Linux.** One executable provides the standalone CLI and the map server, which runs only while `tkll serve` is active. You can [install the release](#install-a-release) or build it from a checkout. If you extracted the example archive, run `tkll serve` inside `tekelili-example` with the installed CLI. The [development plan](artifacts/tekelili_spec.md#9-开发顺序与后续能力的引入条件) reserves human handoff and controlled comparisons for M5. The existing [agent experiments](experiments/RESULTS.md) do not establish a benefit for human readers.

From the repository root, use Rust 1.89+, Node.js 24+ and the pnpm version in [map/package.json](map/package.json). The following commands build the embedded map and open an editable copy of [Tekelili's own graph](map/tekelili.json). Source references still resolve against the checkout.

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

Search for `dispatch` to trace a write from the command entry point into the kernel. Check `precheck` and `recheck` to see what the preview and the final write each verify. The sample uses Chinese names. The interface supports English, Simplified Chinese and Japanese, with light, dark and system themes. See the [map guide](map/README.md) for navigation, preferences and recovery.

Press Ctrl+C to stop the server. To reopen this copy in the same shell, repeat the last command. Install your build with `.\scripts\install-cli.ps1 -Local target\release\tkll.exe` on Windows or `bash scripts/install-cli.sh --local target/release/tkll` on macOS and Linux. For CLI development alone, `cargo build --locked` needs no frontend tools. During map development rebuild with `pnpm --dir map build`, then restart `cargo run --locked -- --graph "$example/graph.json" serve` to load files from `target/map/`.

## Install a release

Use the [GitHub CLI](https://cli.github.com/manual/gh_release_download) with repository access to install [v0.0.3](https://github.com/billstark001/tekelili/releases/tag/v0.0.3).

**Windows x86-64 · PowerShell 5.1+**

```powershell
gh release download v0.0.3 -R billstark001/tekelili -p install-cli.ps1 -O install-cli.ps1
if ($LASTEXITCODE -ne 0) { throw 'Download failed' }
.\install-cli.ps1 -Release v0.0.3
$env:Path = "$HOME\.local\bin;$env:Path"
tkll --version
```

The [PowerShell installer](scripts/install-cli.ps1) verifies the release SHA-256 and executable version before installing to `$HOME\.local\bin\tkll.exe`. Omit `-Release` for the latest release. Use `-BinDir DIR` to change the directory and `-Uninstall` to remove the CLI. Stop any running `tkll serve` before updating. The PATH command affects this shell only. You can also verify the ZIP against SHA256SUMS and extract it to a directory on PATH.

**macOS ARM64 / Linux x86-64 · Bash**

```sh
(installer=$(gh release download v0.0.3 -R billstark001/tekelili -p install-cli.sh -O -) && printf '%s\n' "$installer" | bash -s -- --release v0.0.3)
```

The [installer](scripts/install-cli.sh) selects the platform archive, checks its SHA-256 against the same release and replaces `~/.local/bin/tkll`. Pass `--bin-dir DIR` to change the destination. If needed, run `export PATH="$HOME/.local/bin:$PATH"`. The installer leaves shell startup files alone. To uninstall, run `bash scripts/install-cli.sh --uninstall` with the same bin directory or remove the installed binary. Project graphs and preferences remain.

The installed program needs no Python, Rust or Node runtime. To explore the optional example, verify `tekelili-v0.0.3-example.tar.gz` against that release's `SHA256SUMS`, extract it into a fresh directory and run `tkll serve --root tekelili-example` there. The archive contains the graph, its cited files and the five skill exercises. Use a full checkout for development and experiment links. Share those sources only with people authorized to access them.

## Start a project

In your own project, run `tkll init` once to create an empty `.tekelili/graph.json`. For an existing workspace, go straight to `tkll serve`. It listens on `127.0.0.1`, chooses an available port and opens your browser. To choose a fixed port, run `tkll serve --root /path/to/project --no-open --port 8765`. An occupied fixed port produces an error.

Use the CLI with or without the server. Other commits refresh a browsing page. An open draft keeps its original revision and must be reviewed if that revision becomes stale.

### Trace the two names

This exercise uses only a temporary directory. The relation `读取` means “reads” in this example. The one-line query has no neighboring lines for automatic relocation, so `anchor` warns that you can still check the original positions.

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

The column reference fails after the rename. The alias still matches, with a warning that the file changed elsewhere. Undo restores the empty graph at revision 2. The SQL file still contains the new column name.

## Optional agent skill

The [Tekelili skill](.agents/skills/tekelili/SKILL.md) ships under the same tag as the CLI. Installation uses Node and the [Skills CLI](https://github.com/vercel-labs/skills/blob/main/docs/commands.md). Run one of these commands in the target project, adding `-g` for a global installation. The remote option requires Git access.

```sh
# From a local checkout
npx skills add /path/to/tekelili --skill tekelili -a codex
# From the published tag
npx skills add billstark001/tekelili@v0.0.3 --skill tekelili -a codex
# Install globally without prompts
npx --yes skills@1.11.0 add billstark001/tekelili@v0.0.3 --skill tekelili -a codex -g --yes --copy
```

Ask an agent to trace a proposed change and verify its evidence. Five [standalone exercises](.agents/skills/tekelili/SKILL.md#optional-exercises) cover a column migration, a superseded decision, partial anchor repair, job state and a translation defect. Each runs from the installed skill directory with a POSIX shell (Git Bash on Windows) and the matching `tkll`. The [repair walkthrough](.agents/skills/tekelili/references/repair.md) shows how to preserve a conflicting reference.

### Project policy in the development skill

The entry point links to separate guides for investigation, review, maintenance and collaboration. Even when installed globally, the skill skips ordinary tasks in projects without a graph or instructions to use one. The agent can consult an existing graph when relevant. To make updates part of implementation, name the graph and the scope of allowed changes in the project's `AGENTS.md`. For instance, a service could adopt this policy.

> Use `.tekelili/graph.json` from the project root. Check the API decisions before editing handlers. When implementing a contract change, update the affected relationships and references. Keep reviews read-only. Report any conflict with an approved requirement.

This checkout's [AGENTS.md](AGENTS.md) selects `map/tekelili.json` for bootstrap maintenance. The extracted example uses the default path. The [agent checks](experiments/skill/README.md) cover selection and write scope in disposable projects.

## Query and maintain the graph

By default `tkll` uses the current directory. `--root DIR` sets the root for source paths. A relative `--graph FILE` resolves from the shell's current directory. Use `tkll COMMAND --help` for the complete options.

| Question | Command |
| --- | --- |
| What mentions this term or source location? | `tkll find TERM`, `tkll find --source file:line:column` |
| What decision replaced this one? | `tkll find --notes OLD-ID`, then `tkll find --target ID` for parallel conditions |
| What surrounds this object? | `tkll show ID` |
| Who depends on it? | `tkll expand ID --incoming --relation reads --depth 2` |
| Which references need review? | `tkll status ID --candidates` |
| What changed in the last commit? | `tkll history` |

`find` without a term lists the graph. It accepts the ranges printed by the CLI. Note searches check each note's own references and return `noteChecks` in JSON. Check the authoritative wording and the actual receipt separately. A test may mention a superseded ID. A missing receipt leaves approval unknown. `expand` defaults to one hop in both directions. Use `--outgoing` to follow outgoing edges and repeat `--relation` to include multiple exact predicates.

**Predicate identity.** The only built-in is `tkll:contains`, directed from whole to part. Multiple parents are allowed. Cycles in this subgraph are rejected. Free text such as `contains`, `包含` or `reads` may form cycles. An initial identifier followed immediately by an ASCII colon is reserved. Escape a literal once with `text:` in JSON and exact filters. For example, `text:tkll:contains` denotes the literal text and `text:text:reads` denotes the literal `text:reads`. Unknown prefixes and built-in keys are rejected. See [the encoding rules](artifacts/tekelili_spec.md#71-内核与客户端).

**Source references.** `tkll anchor path [start [end]]` captures a file or UTF-8 line range. On one line, `--columns first last` counts Unicode scalar values. Both ends are inclusive and numbering starts at 1. The full `sha256` covers the selection or the entire file. Ranges also record `file_sha256` and, when useful, `context_sha256`. For complete references use `tkll --json show ID` or `tkll --json status ID --candidates`. Add `--full-digests` to JSON searches, expansions, previews and history when you need the hashes.

**Review.** A match verifies only the recorded text. Check callers, configuration and any new consumers separately. Candidates require a unique match in the same file with identical context. A Markdown heading can provide context for an isolated paragraph. Check the candidate's meaning before rebinding. A missing baseline, a moved file or ambiguous context requires manual investigation. A hash cannot recover historical text.

**Edits and conflicts.** `apply` accepts a JSON batch. Use `create`, `update` with a complete replacement of the same type, or `delete` without an item. Include additional evidence in `inputs`. Preview and submission both verify the graph revision, explicit inputs and new or replaced references. Editing the claim rechecks all its sources. A source-only repair can retain other stale references. The graph lock coordinates graph writers. Source files can still change, so inspect conflicts before preparing a new batch.

Deleted IDs remain reserved. Resolve dangling references in the same batch. A concept with placements must have exactly one primary placement. `tkll undo --base-revision N` restores the previous graph as a new revision. By default only one previous snapshot is retained. Verify the last author and diff first.

### Sharing a local graph (development builds)

Use a distinct `author` for each writer. Labels help readers distinguish edits but cannot authenticate the writer. On a build from this checkout, `tkll history --since 12` returns retained edits **after** r12, oldest first. When `complete` is false, check the current objects and their sources for gaps. Verify the graph lineage separately after switching branches.

The default format remains compatible with 0.0.3. For a new graph use `tkll init --history-limit 16`. For an existing graph add `--history-limit 16` to both preview and commit of the next real edit. The graph retains the setting. The limit is 1–64 edits including the last one. Older diffs share a 4 MiB budget measured as compact JSON, so retention may be shorter. **0.0.3 cannot read extended history.** Update all writers and readers first. Lowering the limit to 1 discards older diffs and restores the previous file format. Review retained notes and source references before sharing a graph.

For example, at r15, review the reversal of r13 while preserving unrelated changes from r14 and r15.

```sh
tkll history --since 12
tkll undo --base-revision 15 --revision 13 --author reviewer --preview
```

Inspect the inverse and `unchangedReferences`. To publish r16, replace `--preview` with `--base-token TOKEN`, substituting the returned `baseToken`. To redo, reverse r16. The entire reversal fails if another edit touched the same IDs, even if their values were restored, or the resulting graph would be invalid. Recheck restored evidence with `tkll status`. Workspace files are unaffected.

For ordinary edits, pass the `baseToken` from `tkll --json show ID` as `--base-token TOKEN` to both `apply --preview` and `apply`. It detects graph replacements even at the same revision. It covers the stored graph and history. Continue to supply `inputs` and `sources` for file checks. See the [design review discussion](artifacts/design-review.md) for proposed integrations, debt notes and reusable selections.

## Evidence and verification

- [Bootstrap investigation](experiments/bootstrap/README.md), [multi-round handoffs](experiments/longitudinal/RESULTS.md), [anchor recovery](experiments/longitudinal/ANCHORS.md) and the [replay protocol](experiments/longitudinal/PROTOCOL.md) document the experimental setup and limitations. The [TenSnap batch](experiments/tensnap-update.json) is an example of a real graph update.
- For the [M3 regression](experiments/m3.py), keep the five historical repositories alongside this checkout. Run `cargo build --locked` and `python3 experiments/m3.py`. The replay checks the original 12 matches, 37 unique candidates and 24 references requiring investigation, plus archived decision lookups. It uses a temporary directory.
- Run `cargo test --locked`, `cargo clippy --all-targets --locked -- -D warnings` and the [map checks](map/README.md#verification). [CI](.github/workflows/ci.yml) covers the minimum Rust version, all three platforms, global skill installation, map concurrency and the example. The [four-round replay](.github/workflows/experiments.yml) also runs on demand.

After the embedded release build, use Python 3.12+ to rehearse packaging for this machine under `target/dist/`.

On Windows use `python` and `tkll.exe`, and first run `cargo build --locked` to supply the test installer with a local binary.

```sh
python3 scripts/release.py check --graph target/release/tkll
python3 -m unittest discover -s scripts
python3 scripts/release.py package
python3 scripts/release.py smoke
```

Maintain the version in `Cargo.toml`. After changing it, run `cargo check` and `python3 scripts/release.py sync` and review affected sample references. Record changes in [Unreleased](CHANGELOG.md#unreleased). At release time move them under a dated version and verify with `python3 scripts/release.py notes v0.0.3`. Manually running the [release workflow](.github/workflows/release.yml) rehearses the build. A fresh matching tag triggers publication after checks and an installation test from the published artifacts. Never overwrite a published release.

When reporting a problem include the version, build ID, graph revision, OS, architecture, steps and expected and actual results. Remove private code, absolute paths and sensitive data first.
