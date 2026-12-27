# Working on Tekelili

## Use the repository's concept map

For this checkout, use the [local Skill](.agents/skills/tekelili/SKILL.md) and
[`map/tekelili.json`](map/tekelili.json) from the repository root. This is the
bootstrap graph shipped with the example. Leave any private `.tekelili/graph.json`
alone. A path or read-only scope supplied by the user takes precedence.

Before changing an established behavior or design decision, follow the relevant
concepts and check their evidence. After `cargo build --locked`, this query
finds the claims that cite the Skill entry point.

```sh
target/debug/tkll --graph map/tekelili.json find --source .agents/skills/tekelili/SKILL.md
```

Use the equivalent `tkll.exe` on Windows. Keep a discussion or review read-only.
During implementation, maintain affected explanations and source references
as part of the change. Check file digests even if the quoted lines stayed put.
Skip unrelated edits. Keep human decisions, stable IDs and manual placements
intact unless changing them is part of the task.

## Refresh the bootstrap example

1. Keep the original file for comparison. Copy it to a temporary graph and keep
   the repository root as the source root. Use `--graph` on every invocation.
2. Review changed sources and the claims they support. Preview the batch on
   the copy, check the diff, apply the same batch, then verify the receipt.
3. If the original changed meanwhile, re-evaluate against the new version.
   Save only the updated `{"current": ...}` in `map/tekelili.json` using the
   existing UTF-8, two-space format. Keep local history out of the example.
4. Run `python scripts/release.py check --graph target/debug/tkll` (use
   `target/debug/tkll.exe` on Windows). Resolve source warnings before handoff.

When changing Skill resources, update `SKILL_FILES` in
[`scripts/release.py`](scripts/release.py) and run
`python -m unittest discover -s scripts`. Files cited by the graph ship in
the example. Keep this checkout's `AGENTS.md` out of that archive, where
the graph lives at `.tekelili/graph.json`.
