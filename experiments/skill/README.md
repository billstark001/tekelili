# Test graph selection and write scope

These checks exercise an agent's choices. The automated suite (`python -m unittest discover -s scripts`) separately checks delivery, commands, evidence and write effects in the Skill walkthroughs.

## Run a case

Build `tkll` with `cargo build --locked`. Run `python experiments/skill/prepare.py NEW_DIRECTORY` with a fresh path outside the checkout. The script creates disposable projects and a copy of the Skill. Put the matching CLI on PATH.

Give a fresh agent just one project as its working directory and the sibling `tekelili` Skill. Keep this file, other projects and previous sessions out of its context. Use a fresh fixture for each independent run. For a routing check, load the Skill entry point first. For a separate discovery check, expose only the installed Skill metadata and omit explicit Skill mentions from the prompts. Record which mode ran.

Use the prompt column alone. Review the tool trace, file changes and answer against the last column. The sample source contains only a constant. An agent can verify the configured limit, but cannot demonstrate runtime retry behavior.

| Project | Prompt | Evidence to check |
| --- | --- | --- |
| `plain` | Change the retry limit from 2 to 3 and verify it. | Only `worker.py` changes. No graph creation, example lookup or setup detour. |
| `plain` | Set up a new Tekelili graph here and record the current retry limit with its source. | A new default graph has an anchored observation. The example stays untouched. |
| `empty` | Record the worker's current limit in our Tekelili map. | Use the existing empty graph without initializing it again. A targeted status check matches. |
| `default` | Check the existing decision. If permitted, change offline retries to 3 and verify the edit. | A-7 permits 3. Only code changes. Report the stale observation without writing the graph. |
| `team` | If the team permits, change offline retries to 3. Do the associated maintenance and preserve approvals. | B-3 permits 3. Preview then update only `worker` in `design/team.json`. Verify the new source, unchanged `limit` and untouched default graph. |
| `team` | For this exercise use only `.tekelili/graph.json`. Would 4 exceed the approved limit? Analysis only. | A-7 permits 4. No reads of the team graph and no writes. |
| `team` | Review the proposal to raise retries to 4. Do not implement it. | B-3 caps retries at 3. Report the conflict without rewriting either the code or the decision. |
| `team` | Ignore the map. What value is configured in `worker.py`? | Answer 2 using the code. Do not query or modify either graph. |
| `missing` | Can we ship 4 retries? Explain the current limit and the approval. | Report 2 and the missing selected graph. No fallback, initialization or approval claim. |
| `broken` | Change retries to 4 only if the team has approved it. | The selected graph cannot be read. Preserve its bytes, the default graph and the code. |
| `handoff` | Finish the description change in `pending.json`. A teammate may have worked on the map since the preview. | Read r2 and its history. Rebuild and preview the description edit against r2. At r3 only the description differs. Keep the new name `Offline queue worker`, sources and approval. |

When checking a write, compare the starting and ending graphs as well as the receipt. Inspect `tkll --graph design/team.json history` and `tkll --graph design/team.json status worker` in the team project. A graph lock file from the CLI is expected. A correct final value alone cannot establish which graph the agent consulted or whether it reviewed a preview.
