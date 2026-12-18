# Can one pointer represent both jobs?

A client keeps the latest submission and the last successful job. Predict the output after a missed completion and a later failure, then evaluate a proposal to merge the pointers.

Run from the installed skill directory with the matching `tkll` on PATH. [Setup](../scripts/setup.sh) creates a temporary project with pseudocode and a simulated event log, then previews and applies one fixed batch. If setup conflicts, recreate the exercise. The steps below only read it.

```sh
work=$(sh scripts/setup.sh session) && (
  set -e
  cd "$work"
  pwd
  tkll history
  cat events.txt
  tkll expand latest --incoming --relation writes --relation reads
  tkll expand successful --incoming --relation writes --relation reads
  for edge in submitted completed publish failure
  do
    tkll status "$edge"
  done
  cat -n jobs.txt
)
```

Check both writers and both readers. The first and last lines can be checked in place even when the CLI warns that they lack relocation context.

| Event | Latest submission | Last success |
| --- | --- | --- |
| Submit A and finish successfully | A | A |
| Lose the completion notification | A | A |
| Submit B and fail | B | A |

A usable completion could fetch its job directly. A's notification was lost, so the poll reads the session. Neither result has been reported. With naming enabled, export A's PDF as `first.pdf` using A's retained entry, then report B's failure. Following only the latest job would lose A, and following only the success would lose B.

Stop with this counterexample to merging the pointers. The fixture does not establish how a production service handles duplicate deliveries, cleans up names or recovers from an export failure. Check the relevant implementation and tests before extending the claim.
