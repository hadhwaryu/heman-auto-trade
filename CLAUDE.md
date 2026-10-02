# CLAUDE.md — standing orders for every build session

## Source of truth
- `SPEC.md` (v4.3) defines every rule. If code and spec disagree, the spec wins. If the spec is unclear, contradictory or seems wrong, **STOP and ask**. Never guess a rule, and never edit SPEC.md.
- Only `SPEC.md`, `TASKS.md`, `SETUP.md` and this file define the project. `PROGRESS.md` is shared memory and never overrides them. Other documents are informational only.
- Work on one task at a time, in `TASKS.md` order. Move to the next task only as `.claude/commands/next-task.md` allows (after an AUTO merge, or after the trader merges a REVIEW PR). T13 is done by the trader in the Claude app.

## Merge policy
- Tasks marked **AUTO** in TASKS.md: merge only when CI is fully green (every SPEC §20.1 gate) and the `reviewer` subagent approves.
- Tasks marked **REVIEW**: open the PR and stop. Never merge these yourself.
- Any change to these paths makes a PR REVIEW, whatever the task: `core/risk`, `core/allocation`, `core/execution`, `core/positions`, `adapters/alpaca_paper.py`, `worker/`, `.github/workflows/`, `config.yaml` risk or strategy-state keys.

## Hard rules
- **Paper only.** Never add a live-trading code path or a configurable broker URL. Never weaken the paper-account guard.
- Never place, modify or cancel orders outside the approval flow and plan steps in SPEC §12.
- Never change a strategy's lifecycle state in `config.yaml`. Only the trader does that.
- Every threshold, window, risk and schedule setting lives in `config.yaml`. No magic numbers.
- Money is `Decimal`. Ranges are percent. ADV excludes today. No look-ahead: a calculation for date D reads bars only up to D.
- `core/` stays pure: no network, clock, filesystem or adapter imports.
- Write tests **before** implementation. Meet every §20.1 gate. Never lower a gate, skip a test or mark one xfail to get green (except the T0 dry-run xfail named in TASKS.md).
- Never edit files under `tests/golden/` or `tests/fixtures/`. Add new ones instead. If a golden seems wrong, stop and report.
- Never commit, print or log secrets. Keys come only from environment variables or GitHub/Cloudflare secrets.
- Keep the state, event and report schemas backward compatible; bump `schema_version` and add a migration when they must change.
- No action executes unless its event is written first (SPEC §15).

## Memory
- **Read `PROGRESS.md` at the start of every session.** It holds the project context, task status, decisions and open questions that earlier sessions produced.
- Update `PROGRESS.md` at the end of every task: status, PR link, gate numbers, decisions, open questions.

## Workflow per task (run as a loop with `/next-task`)
1. Read the task and every SPEC section it cites. Post a short plan in the PR draft.
2. The **`test-author`** subagent writes failing tests from the spec only. You may not edit its tests to make them pass; if one seems wrong, record it in PROGRESS.md and stop.
3. Implement until green. Run the full CI locally: tests, coverage, test ratio, mutation (money modules), ruff, mypy, import-linter.
4. For money modules and strategy rules, the **`test-auditor`** subagent attacks the tests; add every missing test it lists.
5. The **`reviewer`** subagent checks the diff against SPEC.md and CLAUDE.md; fix until it returns APPROVE.
6. PR description must include:
   - what changed and the SPEC sections covered
   - test counts by type
   - every §20.1 gate number
   - surviving mutants with justification
   - anything you were unsure about
7. Update PROGRESS.md, then merge (AUTO) or stop for review (REVIEW).

## Stack
Python 3.11, uv, pandas, numpy, requests, pyyaml, pandas_market_calendars, mplfinance, pytest, hypothesis, pytest-socket, responses, mutmut, ruff, mypy, import-linter. Plain HTTPS for Telegram and Alpaca (no SDK lock-in). Worker: TypeScript on Cloudflare Workers, Vitest + Stryker, deployed with Wrangler.
