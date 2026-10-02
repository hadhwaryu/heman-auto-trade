---
description: Run the next TASKS.md task through the full agent pipeline, then continue the loop.
---

Run the build loop:

1. Read `CLAUDE.md`, `PROGRESS.md`, then find the first task in `TASKS.md` not marked done in `PROGRESS.md`. Read every SPEC.md section it cites.
2. Post a short plan in a draft PR.
3. **test-author** subagent: write failing tests from the spec. Confirm they fail for the right reason.
4. Implement until all tests pass. You may not edit test-author's tests to make them pass. If one seems wrong, record it in PROGRESS.md "Open questions" and stop.
5. Run every SPEC §20.1 gate.
6. **test-auditor** subagent (required for money modules and strategy rules): add every missing test it lists, then re-run the gates.
7. **reviewer** subagent: fix everything until it returns APPROVE.
8. Update `PROGRESS.md`: task status, gate numbers, decisions made, open questions.
9. Finish:
   - **AUTO** task: merge when CI is green, then go back to step 1 for the next task.
   - **REVIEW** task (or any change to a REVIEW path in CLAUDE.md): mark the PR ready, post a plain-English summary for the trader, and stop until it is merged. After it is merged, continue from step 1.

Stop and ask only when the spec is unclear, a gate cannot be met without breaking a CLAUDE.md rule, or a secret or trader action is needed.
