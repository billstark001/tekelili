# Explore Tekelili through its own map

Follow the [source quickstart](../README.md#try-the-map-from-source) to open a copy of the [bootstrap graph](tekelili.json). For an initialized project with the installed binary, run `tkll serve`. The service listens on `127.0.0.1`, selects an available port and opens a browser. Press Ctrl+C to stop it. The CLI can use the same graph before, during and after the session.

To choose another workspace, run `tkll serve --root /path/to/project --no-open`. A relative `--graph FILE` resolves against the shell's current directory. Omitting it uses the project's `.tekelili/graph.json`. That graph evolves separately from the repository sample.

## Language and appearance

Open **Language and appearance** to switch the interface immediately. Browser language follows the first supported browser preference. English is the fallback for an unsupported language or a missing translation. The system theme follows the OS. Your view, selection, query, path, drafts and undo eligibility stay in place.

| Preference | Values | Default |
| --- | --- | --- |
| `ui.language` | `auto`, `en`, `zh-CN`, `ja` | `auto` |
| `ui.theme` | `system`, `light`, `dark` | `system` |

Preferences follow the OS user across workspaces, browsers and ports. The service stores them in `~/Library/Application Support/Tekelili/config.json5` on macOS, `%APPDATA%\Tekelili\config.json5` on Windows (an absolute `XDG_CONFIG_HOME` overrides this), or `$XDG_CONFIG_HOME/tekelili/config.json5` on Linux (default `~/.config/tekelili/config.json5`). An absent key uses the default. **Reset** removes just that key. For example, a file can contain the following settings.

```json5
{
  ui: {
    language: 'ja',
    theme: 'dark',
  },
}
```

Changing one value preserves unrelated settings, comments and formatting. If two editors change the same key, reload preferences and review the new value. On a save failure the current page retains the selection and warns you. Fix any reported file permissions, invalid syntax, duplicate keys or invalid values before retrying. Preference changes leave graph history untouched.

The sample's project terms appear in Chinese in every locale. Search for `调用` exactly as written. The built-in predicate `tkll:contains` can be found by key or by the current translation (`contains`, `包含`, `含む`). Check relation details to distinguish a built-in from identically named free text. Switching languages keeps your search text and updates the translated matches. See the [predicate encoding rules](../README.md#query-and-maintain-the-graph).

## Walk through a write

Start in **Full map**. Point at `图内核` (graph kernel) and zoom in, or select its detail count. The card becomes a frame. Zoom into `串行写入` (serialized writes) to find `原子发布` (atomic publication). Zoom out or click a frame title to return. Press **F** to fit the current projection. The **Previous view** button returns to the last view.

| Level 0 | Level 1 | Level 2 |
| --- | --- | --- |
| 展示与行为分离 · Design rule | Follow the three constraints into the map | Inspect the evidence on each relation |
| 概念地图 · Map | Semantic zoom, search, sync, submission and undo | Inspect the sources on the cards |
| 命令入口 · Command entry | Object context, traversal, search and source checks | Inspect the sources on the cards |
| 图内核 · Graph kernel | Results, source references and serialized writes | Capture, checks, relocation, batches, validation and publication |
| 图文件 · Graph file | Last change, undo, identity and revision | The four object types and their links |

1. At the architecture level, find the solid `调用` between the command entry and kernel. It records a direct call. The dashed `调用 ×7` groups underlying relations between the two regions. Select it to find the call to serialized writes. The two lines have different meanings even where their endpoints coincide.
2. Zoom into the kernel and search for `precheck`. The dashed line from serialized writes to source references shows `调用 1/2`. Open it and compare the preview check with the recheck immediately before publication.
3. Enter serialized writes and search for `dispatch`. Use **From 命令入口** to inspect an edge from outside the viewport. Locate the source, return and inspect `commit` from the frame to atomic publication. The two steps remain separate.
4. Zoom around the shared segment between the command and kernel regions. Clicking the shared section lists every relation that uses it. A branch or a label selects that branch. Lines crossing the view with both endpoints outside usually fade until a search or a traced path highlights them.

The **Relations** list counts each original relation ID once. It includes internal relations and those whose region remains unresolved. The [projection test](tests/projection.test.ts) checks that all 57 original relations in the sample remain accounted for at each level.

## Investigate without changing the graph

**Keep the selection while zooming.** Select a summary or a shared segment, then zoom across a level boundary. The details panel keeps the original relations you selected even when the strokes split or merge. Select another relation or card to inspect it. The map ignores wheel events while you hold the mouse button down on a card or line.

**Switch between views.** Local shows the neighborhood of the selected concept. For a summary it starts at the source region. Only regions opened in that neighborhood appear. Switching modes while choosing a path endpoint cancels the pending choice. It never selects an endpoint for you.

- Press **⌘/Ctrl+K** and type `原子发布`. At the outer level, the matching detail lies in the graph kernel. Follow the hit counts through serialized writes to the matching card. Clearing the search keeps the viewport and layout.
- Search for `cli-refresh-path` to follow a CLI write from the graph file to the browser. The `map-events` card explains the revision notification. The `map-state` card shows how the page fetches the updated content. Search for `placement-size` to see how a card's dimensions change with zoom.
- Select `展示与行为分离` (`display-policy`) above `概念地图` on the opening screen. The note explains how a translation once changed behavior. Select `约束 ×3` to inspect the constraints on refresh, submission and undo. To trace the rule from code, run `tkll --graph map/tekelili.json find --source map/sync.ts:50` in the checkout. Check other consumers separately, including the verification icons.
- Search for `撤销` (undo). Follow the `启动` relation from the command entry to the map. Inspect how each calls the kernel. Open `前端撤销与恢复` for the browser's checks before undo and its refresh afterward. Search for `keepundo` to find the note and run `tkll history` against the same graph to verify the latest change.
- Find `快照取样`, choose **Trace path**, then select `原子发布`. Read `digest ← check ← publish` to inspect the pre-publication checks. Paths use the shortest connection in either direction. Arrows retain each original direction. Verify execution order and conditions in code.
- Find `四个基本概念`, open `body` and follow `分为` to inspect the four object types. **Local** expands immediate neighbors across levels. Select an edge to see its predicate, explanation and sources. Use the badge on a card to expand or collapse it.

Search hits on relations highlight both endpoints. Notes highlight their target. A region's hit count describes placements on the next level that lead to results. Search and path highlighting can be cleared independently.

### Read placements and summaries

A concept can appear in multiple places. In the [sorting example](tests/cross.ts), quicksort and bubble sort both show a swap using temporary storage. The shared relation still counts once. A counter update explicitly tied to the quicksort operation can be grouped under quicksort. A relation attached only to the generic swap leaves that choice unresolved. Changing the primary placement cannot settle it.

**Other placements** identifies alternative regions. Inspect the original edge and its evidence to decide which context applies. A visible overlap does not establish an additional call or a semantic parent. See the [routing experiments](../experiments/longitudinal/spatial/ROUTING.md).

Adjacent levels use a factor of four. The world center is `center / 4 ** level`. The stored rectangle reserves room for finer detail. A card has its own display size. A fully enclosed rectangle on the next level is accessible from the containing region. A card without detail stays visible in the full map. The displayed percentage is relative to the current level. The wheel tries to enter at 240% and return below 44%. Choosing a level manually can skip intermediate levels.

## Edit and recover

The repository sample contains only the current snapshot. The revisions mentioned in `demo-b` belong to the original demonstration workspace. Your copy starts recording history with your first edit.

- Dashed cards are temporary query results. Drag one or choose **Place** to add it to a layout draft. Use **Placement** to change the level, size or primary placement, add another copy or remove one. All placements share the name and notes. Removing the last placement leaves the concept in the index.
- **Save layout** previews the changes. Confirm to write them. Save or discard a layout draft before editing a concept or note. Use the [CLI](../README.md#query-and-maintain-the-graph) to create relations and capture or repair references.
- With another tab or the CLI writing, a browsing page refreshes while keeping the view and any still-valid traced path. Editing and dragging pin the starting revision. If the draft goes stale, copy what you need before closing it, review the latest state, then start the edit again. No automatic merge occurs.
- **Undo layout step** and **Redo layout step** in the canvas toolbar affect one gesture at a time. Use Ctrl/⌘+Z, Ctrl/⌘+Shift+Z or Ctrl+Y outside text fields and dialogs. The last 64 gestures can be reversed. Earlier changes remain in the layout draft. Making a new edit clears redo. A new snapshot clears both stacks.
- **Discard layout draft** affects all unsaved layout edits on this page. **Undo my change** requires a successful receipt for the latest revision on this page. Direct redo is available only until another write intervenes. For someone else's latest change, open **Latest change**, inspect the author, revision and diff, then choose **Undo this revision**.
- With [extended history](../README.md#sharing-a-local-graph-development-builds), open **Latest change → Recent edits** to inspect retained revisions. Select an older edit, choose **Preview undo**, review the inverse including unchanged references, then confirm. Another write invalidates the preview. Reversing a change to an object edited again later is rejected. The server also checks for dangling references and other graph constraints. After undo, verify restored evidence against current files.
- If a write result is unknown, reload and inspect the latest change or run `tkll history` before attempting a new edit. The page never resends an uncertain write automatically. A failed graph lock returns an explicit rejection and leaves the preview open for review. Review the graph again after a server restart, replacement, rollback or unreadable file.

### Verify the evidence

The viewer shows recorded source or Markdown references only. A verified file version allows neighboring lines. An excerpt match with an unverified file baseline shows the verified selection alone. A mismatch retains the location, cause and any candidate. Expand the digest below the evidence to inspect or copy the full recorded hashes. A reference with no useful relocation context can still match at its original position. Use **Reload workspace** after a source-only edit, which does not generate a graph event.

The local viewer accepts regular UTF-8 files up to 2 MiB, excludes graph storage, symbolic links and files with multiple hard links, and returns up to 120 lines and 64 KiB per request. It requires support for opening each path component without following links.

## Implementation notes

The Rust server and CLI share a synchronous kernel, graph lock and revision checks. Server-sent events signal changes. The browser fetches a snapshot on initial connection, reconnection or an external change as needed. Each check indexes the original reference in that snapshot via `items[id].sources[sourceIndex]`. The candidate, if any, travels with the check. The CLI's `--json status ID --candidates` includes both references for independent repair.

Requests that rely on a graph snapshot carry the server instance and graph generation. A restarted server rejects writes based on an old instance even if it reuses the port and revision. The preferences endpoint accepts only the two settings above. It compares the expected value for the individual key under a separate lock. A missing key and a stored default are distinct.

The live snapshot includes the last diff and the history limit. Earlier edits load on demand. POST `{revision, since}` to `/api/history` at the displayed revision. Check `complete` for missing earlier edits. POST `{baseRevision, revision, author}` to `/api/undo/preview` and, after review, to `/api/undo`. The optional `revision` selects the edit to reverse. Omit it to reverse the latest edit. The optional author label is supplied by the writer. A conflict on a later change to the same ID returns `undo_conflict` with the ID and intervening revision.

Preact components and Signals manage the controls and view state. The renderer owns the HTML and SVG inside `#world` and `#outside`, including camera updates during gestures. It measures translated labels and controls without changing card positions or routes. i18next formats local messages from structured state and error codes. esbuild packages the interface and dictionaries for offline use.

## Verification

Run from the repository root. Browser tests use local Chrome and temporary workspaces.

```sh
cargo build --locked
pnpm --dir map install --frozen-lockfile
pnpm --dir map build
pnpm --dir map check
pnpm --dir map test
python3 -m unittest map.test_server
pnpm --dir map test:browser
python3 scripts/release.py check --graph target/debug/tkll
```

The [server tests](test_server.py) cover access boundaries, concurrent reads, replacement, reconnection and independent CLI use. [Preference tests](tests/preferences.ts) check storage across workspaces, conflicting edits and draft retention. [Three-language checks](tests/languages.ts) compare search, theme changes, source checks and concurrent edits. [Two-page checks](tests/sync.ts) exercise drafts, undo, late or lost receipts and rollback. [Rejection checks](tests/rejected.ts) cover a changed source and a failed graph lock between preview and confirmation. [Semantic zoom](tests/semantic.ts) compares the graph bytes before and after browsing. The [placement test](tests/browser.ts) covers shared names, promotion of a second placement and layout edits while unrelated evidence is stale.

The [handoff regression](tests/handoff.ts) reads `target/longitudinal` by default. To rebuild the material, keep a sibling latexmk checkout with the [four historical commits](../experiments/longitudinal/rounds.json) and choose a replay directory that does not exist.

```sh
export TKLL_LAB="$PWD/target/m4-handoff"
python3 experiments/longitudinal/measure.py replay
pnpm --dir map test:handoff
```

### Historical results

The [bootstrap archive](../experiments/bootstrap/README.md) preserves the M3 sources. Revision 5 retained the IDs from revision 2 and had 21 concepts, 28 relations, nine notes and 21 placements. All 59 references matched. Six older references lacked relocation context. Revision 12 replaced the map-to-CLI call with `serve` and `map-kernel` relations while retaining the hand-edited layout.

The four-round copy began with 84 concepts, 132 relations, 25 notes and no placements. Expanding the ten incoming edges of `state` revealed the writers `finish` and `admit` with stale references. Follow `dispatch4 → report → publish4 → contexts` for job A's naming record and `dispatch4 → failed → check4` for job B's diagnosis. Check `naming4` and `diagnose4` for test coverage. M-28 and M-44 are simulated decisions with no attached sign-off.

In that revision of latexmk, `live.go:345` reads both pointers. A successful export of A must finish before processing B. The graph omitted failures in `targets.go:139-152` when there is no matching PDF or several have the same name. Then `live.go:396-398` returns early. Adding a note on the copy survived reopening and produced the same revision in the CLI and map. Both detected a later source mismatch. M5 will separately evaluate human handoff and maintenance cost.
