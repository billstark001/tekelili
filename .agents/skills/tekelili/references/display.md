# Could changing a translation affect behavior?

A proposed edit replaces `工作区已更新` with `Workspace updated`. Trace the existing consumers and look for a related defect outside the graph. These short source files illustrate the behavior before a refactor.

Run from the installed skill directory with its matching `tkll` on PATH. [Setup](../scripts/setup.sh) previews and applies one fixed batch in a fresh temporary project. If setup conflicts, recreate the exercise. Leave the source files and graph untouched during the review.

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

Stop with the two demonstrated risks and a test proposal. Derive permissions and reminders from the stale-draft flag and the icon from a verification result. Vary the language and use an empty message while holding state fixed. Test the command as well as the button. The fixture gives no evidence about server enforcement or other components.
