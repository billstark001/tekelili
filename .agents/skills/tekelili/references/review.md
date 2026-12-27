# Review a design or change

Keep the original question visible throughout the review. For each material requirement, find its authority, the affected concepts, a scenario that could disprove it and any missing evidence. A graph path is useful even if only part of the answer is mapped.

## Compare a proposal

Write down the proposed relationships, their trade-offs and a scenario that distinguishes the alternatives. Trace who relies on the existing behavior. Keep proposals and rejected options separate from implemented relationships. Preserve the reasons for an earlier rejection until an assumption or input changes.

## Look for counterexamples

1. Read the rule's authoritative wording, scope and accepted exceptions. Identify a violation, an allowed use and a case where the evidence would be insufficient.
2. Prefer a project check that covers the rule. Inspect its configuration, actual scope, exclusions and diagnostics. Otherwise search likely entry points and follow values to their consumers. Include new files and new occurrences between concepts already connected in the graph.
3. When possible, compare the same rule on earlier and current code. To measure a rule change, compare both rules on the same code. Wider coverage may uncover old problems. Without a comparable baseline report a first observation and leave its introduction date open.
4. Record the inputs, checks run, skipped paths and unresolved cases. A failed or partial check leaves a gap. Reproduce a fix against the original failure scenario.

## Check the bounds of an exception

Use the project's debt vocabulary. For a plain-text marker try `tkll find --notes '[debt]'`. Check the exact occurrence, decision maker, rationale, scope, exit condition and evidence. The marker helps retrieval and conveys no approval by itself.

For example, an exception permitting a translated label to control an icon in one Chinese-only pilot does not cover the same comparison in a new batch helper. Revisit the original exception when its evidence changes or the exit condition is met. Keep the rule, accepted deviation, new violation and unknowns distinguishable.

If a finding merits a durable update, follow the write-back policy in `SKILL.md`. A note can record one occurrence. Give a recurring mechanism its own abstraction when multiple findings need to refer to it.
