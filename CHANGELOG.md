# Changelog

All notable changes to Tekelili are documented here, following [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).
Versions follow [Semantic Versioning](https://semver.org/).

## [Unreleased]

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
