# Does the old approval allow removal?

A teammate cites Y-55 as approval to remove an API alias. Check the rule in effect, the independent requirement and the evidence for each.

Run from the installed skill directory with its matching `tkll` on PATH. [Setup](../scripts/setup.sh) previews and applies one fixed batch in a fresh temporary directory. The investigation is read-only. If setup conflicts, stop and recreate the exercise.

```sh
work=$(sh scripts/setup.sh decision) && (
  set -e
  cd "$work"
  pwd
  tkll find --notes Y-55
  tkll find --target api
  tkll status gate
  tkll status export
  cat -n policy.md
  tkll find --source policy.md:3
  cat receipts.txt
  tkll history
)
```

The old ID leads to `gate`. Read the heading and the exact replacement sentence in `policy.md`. Y-67 requires Platform approval for the current release. Looking up the target separately also finds R-8. Its export test still applies.

| Evidence | What it establishes |
| --- | --- |
| Platform approval under Y-55 | Covers the previous release only |
| Passing R-8 export test | Covers this release's independent test |
| No current Y-67 receipt in the supplied materials | Current Platform approval remains unknown |

Stop before recommending removal. Ask Platform for the current release receipt. A matching policy anchor verifies the wording, and a separate receipt must establish approval. These IDs and decisions belong only to the exercise.
