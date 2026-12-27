# Could changing a translation affect behavior?

A proposed edit replaces `工作区已更新` with `Workspace updated`. Trace the existing consumers and look for a related defect outside the graph. These short source files illustrate the behavior before a refactor. Both icon helpers receive translated status strings.

Run both blocks in one shell from the installed skill directory with its matching `tkll` on PATH. [Setup](../scripts/setup.sh) previews and applies one fixed batch in a fresh temporary project. If setup conflicts, recreate the exercise. Leave the source files and graph untouched during the review.

```sh
work=$(sh scripts/setup.sh display) && (
  set -e
  cd "$work"
  pwd
  tkll history
  tkll find --source sync.ts:2
  tkll expand sync --incoming --relation constrains
  tkll status wording
  cat rule.md
  tkll expand sync --incoming --relation reads
  tkll status uses-warning
  tkll status tests-prefix
  cat -n sync.ts
  grep -nE 'warning|startsWith|state ===' *.ts
  tkll find --source icons.ts:2
  cat -n icons.ts
)
```

The `wording` rule requires program state to determine behavior. Trace the two calls with an outdated draft. A nonempty English warning still blocks saving, but its prefix fails the Chinese comparison and the copy reminder disappears. An empty translation could allow saving. Every recorded anchor can still match at review time.

The search also turns up `icons.ts`. No registered reference identifies that branch. A checkmark depends on the literal `匹配`, so translating a successful status can select the warning icon. This is a separate violation of the same rule.

Derive permissions and reminders from the stale-draft flag and the icon from a verification result. Vary the language and use an empty message while holding state fixed. Test the command as well as the button. The fixture gives no evidence about server enforcement.

## Is the new helper covered by an existing exception?

`before/` holds the earlier source tree. The current tree consists of the top-level `*.ts` files. The same rule and decision apply to both. Compare the two file sets and inspect the new consumers.

```sh
(
  set -eu
  cd "${work:?run the first block}"
  tkll find --notes '[debt]'
  tkll find --target wording
  cat debt.md
  (cd before && grep -nE 'startsWith|state ===' *.ts)
  grep -nE 'startsWith|state ===' *.ts
  cmp before/icons.ts icons.ts
  cmp before/sync.ts sync.ts
  cat -n batch.ts
  tkll find --source batch.ts:2
  tkll status wording
)
```

`[debt]` is plain text in the `pilot` note. Check its source before applying D-4. The narrower grep finds the same comparison in two helpers and misses the truth test in `canSave`. Use the source comparison to distinguish their histories.

- **Existing debt.** The UI owner accepted only `icons.ts` under D-4 for the Chinese pilot. An English release would trigger repayment. A translation proposal alone does not establish that release.
- **New violation.** `batch.ts:2` makes the same mistake at a new site. D-4 does not cover it. A successful status rendered as `Match` selects the warning icon.
- **Allowed.** `label` displays text without using it to choose an icon.
- **Unknown.** `extension` passes the text to a callback. Obtain the deployed callback to check how it uses the text.

Stop with a proposed update for the next reviewer. Keep D-4 and the rule intact, point to the new occurrence and flag the missing callback. The graph still has revision 1. The exercise demonstrates a manual review and leaves the behavior tests unrun.
