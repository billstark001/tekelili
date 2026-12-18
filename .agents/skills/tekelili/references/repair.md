# Repair one reference while another stays ambiguous

A heading moved both references to `read(key)`. Someone also duplicated a block. The authorized change in this exercise is limited to the first reference, after verifying its new location. Keep the original claim and leave the second reference available for review.

Run the blocks in order in one shell, starting in the installed skill directory with the matching `tkll` on PATH. [Setup](../scripts/setup.sh) previews and applies a fixed batch in a fresh temporary project, saves the original second reference and simulates the source edit.

## Compare the old and new text

```sh
work=$(sh scripts/setup.sh repair) && (
  set -e
  cd "$work"
  pwd
  cat -n original.txt
  cat -n input.txt
  tkll --json status reader --candidates
  tkll --json show reader
  cat second.json
)
```

Both responses must show revision 1. Compare each check's `source` with `items.reader.sources[sourceIndex]` and compare index 1 with `second.json`. The original line 2 now appears at line 3 between the two primary markers. The other pair of markers occurs twice, around lines 6 and 9. Stop if these observations differ. Seeing the same call text at a new location cannot establish ownership by itself.

## Preview the verified replacement

This known fixture has a name, an empty description and two sources. The first reference below comes from a fresh capture of the reviewed line. Keep the second object byte-for-byte from setup. For a real item, start from its complete `show` result and replace only the reviewed array entry.

```sh
(
  set -eu
  cd "${work:?run the first block}"
  first=$(tkll anchor input.txt 3)
  second=$(cat second.json)
  cat > repair.json <<JSON
{"baseRevision":1,"author":"exercise","operations":[
  {"op":"update","id":"reader","item":{"type":"abstraction","name":"Key reader",
   "description":"","sources":[$first,$second]}}
]}
JSON
  tkll --full-digests apply --preview < repair.json
)
```

Compare the new first reference to the candidate and the preview to the original item. Stop on any additional change. A revision conflict or a changed input requires a new investigation. Never advance the revision by hand to force the patch through.

## Apply and check

Only after reviewing the preview, apply the same batch in the temporary project.

```sh
(
  set -eu
  cd "${work:?run the first block}"
  tkll apply < repair.json
  tkll history
  tkll --json status reader --candidates
  tkll --json show reader
)
```

Expect revision 2, one changed item, a match at line 3 and an unresolved reference to the original line 5. Stop there. Ask for the history of the duplicated block before rebinding the other source. Changing the claim would require rechecking both sources.
