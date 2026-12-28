# Changelog

All notable changes to Tekelili are documented here, following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

### Added

- Undo and redo up to 64 local layout gestures. Discarding a draft remains a separate action.
- Opt into bounded history across CLI and browser writes. Inspect retained changes, preview and reverse an independent edit while preserving later work. The default graph stays compatible with 0.0.3. Extended history requires an updated client.
- Use a graph token from a CLI query or preview to detect replacements at the same revision.
- Extend the agent skill with design review checkpoints, counterexample searches and an exercise on debt that applies to one occurrence.
- Load investigation, review, maintenance and collaboration guides on demand. Use project instructions to select a map and define which updates belong in an implementation task.

### Fixed

- Reconnect after a closed or malformed event stream, reject outdated reads and prevent repeating a conflicting write before the next notification arrives.

## [0.0.3] - 2026-12-20

[Installation and upgrade guide](https://github.com/billstark001/tekelili/blob/v0.0.3/README.md#install-a-release) · [中文安装说明](https://github.com/billstark001/tekelili/blob/v0.0.3/README.zh-CN.md#安装发行版)

### Changed

- Open large maps faster with parallel source file opens and direct snapshot serialization.
- Zoom into detailed areas with less waiting. The map reuses routes and layers, defers offscreen drawing and can prepare the next level while the browser is idle.
- Drag cards with live endpoint previews. Releasing a card recalculates its routes, and cancelling restores the original geometry.
- Search large result sets with less work per keystroke. Use the arrow keys, Home and End to navigate the list.

### Fixed

- On Windows, retry brief file sharing conflicts during atomic graph writes. Each retry rechecks source inputs and keeps the original writer lock. Initialization still refuses to overwrite an existing graph.

## [0.0.2] - 2026-12-19

[Installation and upgrade guide](https://github.com/billstark001/tekelili/blob/v0.0.2/README.md#install-a-release) · [中文安装说明](https://github.com/billstark001/tekelili/blob/v0.0.2/README.zh-CN.md#安装发行版)

### Added

- Install the standalone CLI and offline map on Windows x86-64 from a ZIP or with the PowerShell installer. It verifies the checksum and version before replacing the executable.
- Open Windows source references in the map. Native paths are saved with portable separators. Source reads exclude reparse points, hard links, alternate streams and graph storage.
- Save Windows preferences under the user's AppData directory and follow graph replacements even when timestamps and sizes match.

### Changed

- Windows x86-64, macOS ARM64 and Linux x86-64 now share the same build, browser, global skill installation, packaging and published installation checks.
- Wait for the sorting fixture to load before counting collapsed relationships in browser tests.

## [0.0.1] - 2026-12-19

This first trial release includes the standalone CLI and offline map for macOS ARM64 and Linux x86-64. See the [installation instructions](https://github.com/billstark001/tekelili/blob/v0.0.1/README.md#install-a-release) and [map guide](https://github.com/billstark001/tekelili/blob/v0.0.1/map/README.md).

### Added

- Save concepts, relationships, placements and decisions in a local project graph. Query it with `tkll`, preview edits and undo the last commit.
- Check source and Markdown references against current files and inspect proposed repairs for moved ranges.
- Open the map with `tkll serve`. Zoom from modules to implementation details, follow relationships across levels and inspect original sources.
- Follow changes from other tabs and the CLI while keeping local drafts and identifying which revision can be undone.
- Install the standalone CLI and browser UI on macOS ARM64 or Linux x86-64. Install the matching Tekelili agent skill separately.
- Choose English, Simplified Chinese or Japanese and a light, dark or system theme. The map saves these per-user settings across workspaces and ports in a JSON5 file, preserving unrelated text and comments.
- Follow the English or Chinese quickstart and run five self-contained investigation exercises with the installed skill.

### Changed

- Use `tkll:contains` for built-in containment. Plain `包含` is now free text. Escape literal predicates that begin with an identifier and a colon by adding `text:`, including in exact relation filters.
- Use `--full-digests` for full SHA-256 values in JSON searches, expansions, previews and history. Anchors, JSON object details and CLI repair candidates retain complete references.
- Map checks use the object ID and source index to reference evidence in the same snapshot. A restarted service rejects writes based on earlier sessions, including on the same port.

### Fixed

- Keep the selected relation group visible while zooming. The legend no longer intercepts clicks on the map.
- Hide unrelated region frames in local views and cancel unfinished endpoint selection when switching views.
