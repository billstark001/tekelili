# Investigate a change

Start from a question that could change the next action. Work in the graph and source root selected in `SKILL.md`. If the user wants to explore visually, `tkll serve` opens the same workspace and follows external writes. CLI queries work independently.

## Find the deciding evidence

- If compatibility, approval or an exception matters, search the project's terms first. Try `tkll find --notes 约定`, `tkll find --notes OLD-ID` and `tkll find --target ID`. The last command finds notes attached directly to a concept or relation.
- Read the authoritative passage. Separate the active decision, superseded wording, scope, exit condition and actual sign-off. A test note may mention the right ID. A missing receipt in the graph leaves approval unknown.
- Start from code with `tkll find --source src/file.ts:42:7` or search for a distinctive term with `tkll find TERM`. Inspect `tkll show ID` for neighbors and notes. Two occurrences of a name can represent different concepts.

## Follow only the relevant path

For a proposed change to a column, `tkll expand column --incoming --relation 读取 --depth 2` follows the project's exact read predicate upstream. Without options, `expand` follows one hop in both directions. Confirm the edge direction and why each step matters. Stop when additional paths would no longer affect the answer. Mention any truncation that could hide a decision.

Only `tkll:contains` denotes built-in containment, directed from whole to part. Free predicates can be recursive. Encode literals beginning with an identifier and a colon using `text:`, for example `--relation text:tkll:contains` or `--relation text:vendor:reads`. Containment and shared terminology alone cannot establish data flow.

## Check the limits of the answer

Run `tkll status ID` for the objects you rely on. Note searches also report checks on each note's sources (`noteChecks` in JSON). Inspect individual matches and file or context warnings even on a successful exit. An empty list means the object has no recorded sources.

Read the underlying code or documents. Checks do not follow neighbors, verify a callee's behavior or find new consumers. Search the workspace for paths that could change the answer, including configuration and dynamic references. For unresolved paths report the location, missing input and consequence separately from established relationships.
