# Coordinate writers and recover edits

Use the graph and source root selected in `SKILL.md`. Check `tkll history --help`, `tkll apply --help` and `tkll undo --help` for optional capabilities. Released 0.0.3 keeps only the last edit. Leave retention settings alone unless asked to change them.

## Before handing off or publishing

Identify each writer in `author` and coordinate overlapping changes by object ID. Give the next reviewer the original question, graph path, revision, affected IDs, inspected inputs, proposed operations and unresolved checks. Distinguish an applied change from a preview. An author label is a hint, never proof of identity.

On supporting builds take `baseToken` from `tkll --json show ID`. Pass `--base-token TOKEN` to preview and submission to detect replacement even at the same revision. If starting without a token, use the preview's token for submission. Keep the same batch and options. A graph token says nothing about current source files.

## A newer edit or missing receipt

- Check `tkll history` for the latest change. Where available, `tkll history --since N` returns retained edits after N. If `complete` is false, report the gap and reread affected objects. After changing branches verify the graph's origin before interpreting a range.
- On a revision, token or input conflict, preserve the proposed changes. Reread affected objects, decisions and sources. Reconcile the intent with the latest state, rebuild the batch and preview it again. Another writer's preview cannot authorize your write.
- If the result is unknown, inspect retained history, the current graph and any receipt before considering another write. Never resubmit automatically. A later revision alone cannot tell you who wrote it.

## Reverse a reviewed change

Only when authorized, verify the exact edit K and current revision N. On supporting builds use `tkll undo --base-revision N --revision K --author NAME --preview`. Inspect the inverse, including unchanged references. If still appropriate, repeat without `--preview` and with the preview's `--base-token TOKEN`.

If K is unavailable, touches an object changed later or would break graph constraints, investigate a compensating edit. Do not fall back to reversing the latest edit. On older builds `tkll undo --base-revision N` can reverse only N itself. Verify the new revision and use `tkll status` on restored objects. Undo changes the graph alone.
