# Maintain the selected graph

Use the source root, graph and write scope from `SKILL.md` throughout. Only for a requested new graph, verify the intended destination is unused and run `tkll init` there. Start with the decision or question at hand. Reuse an existing empty graph. If another writer created it meanwhile, inspect it before continuing.

## Model the durable part

Keep one editable original for each decision. If a Markdown passage is authoritative, attach a short searchable summary and source to the affected concept or edge. Retain scope, current and superseded IDs, conditions and evidence. Keep independent conditions separate. A human note can be the original when there is no document.

Record current observations separately from requirements and approved exceptions. Mark inferences and unresolved parts. Preserve rejected proposals with reasons when losing them would change future work. Obtain a decision or explicit authority before changing confirmed intent, merging, splitting or deleting concepts.

## Capture evidence

Start from `tkll --json show ID` for complete objects and their revision. For a new graph, `tkll --json status` also returns the revision. Capture evidence before investigating, then recheck if it changes.

Use `tkll anchor path [start [end]]` or `tkll anchor path line --columns first last` with project-relative paths. Positions are one-based inclusive Unicode characters. Keep the complete response, including file version and context digests, in `item.sources`. Put other inspected evidence the edit depends on into batch `inputs`. Use `--full-digests` in previews, history or structured searches when inspecting hashes. Never submit a display prefix.

### Repair a reference

1. Compare `tkll --json status ID --candidates` with `tkll --json show ID` at the same revision. A unique candidate is a location hint. Verify the surrounding logic, ownership and claim independently. Review file-version warnings even if the excerpt still matches.
2. A verified historical file or diff can help when text moved or changed. For a confirmed manual rebind, use `anchor`. Keep the old reference if attribution remains uncertain, including ambiguous duplicates.
3. Confirm `item.sources[sourceIndex]` (zero-based) equals the check's `source`. Replace only the reviewed entry with the complete candidate or fresh reference. A source-only edit can preserve unrelated stale sources. Changing a claim rechecks all its submitted sources. Explicit `inputs` are always checked.

## Preview, apply and verify

This example assumes revision 4. Adapt IDs, author, evidence and origin to the selected graph.

```json
{
  "baseRevision": 4,
  "author": "agent",
  "operations": [
    {"op":"create","id":"api","item":{"type":"abstraction","name":"Customer API"}},
    {"op":"create","id":"label","item":{"type":"abstraction","name":"Legacy label"}},
    {"op":"create","id":"returns","item":{"type":"relation","from":"api","predicate":"outputs","to":"label"}},
    {"op":"create","id":"why","item":{"type":"annotation","target":"api","content":"Keep label until client migration is confirmed.","origin":"Owner decision D17"}}
  ]
}
```

- Use `update` for a complete replacement of the same type. Preserve unrelated fields and sources. Encode literal predicates starting with an identifier and a colon with `text:`. For `delete` omit `item` and resolve all dependents. Omit no-ops and avoid creating and deleting an ID in one batch.
- Preserve manual layout. A placement needs `target`, `level`, `center` and positive `size`. Each placed concept needs exactly one primary placement.
- Run `tkll apply --preview < batch.json`. Inspect redirected edges, removed evidence, changed decisions and unchanged references. Where `tkll apply --help` supports it, pass `--base-token TOKEN` from the original `show` to preview and apply, or use the preview's `baseToken` when committing.
- Within the authorized scope submit the same batch with `tkll apply < batch.json` and the same options except `--preview`. Verify the receipt, `tkll history` and a targeted query. If another writer intervenes or the outcome is uncertain, use the collaboration guide linked from `SKILL.md`. Never blindly increment the revision or replay a write.

In PowerShell 7 use `Get-Content -Raw -Encoding utf8 batch.json | tkll apply --preview`. In Windows PowerShell 5.1 set `$OutputEncoding = [Text.UTF8Encoding]::new($false)` first for non-ASCII text. Keep the selected graph arguments for both preview and submission.
