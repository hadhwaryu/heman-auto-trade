# PROGRESS.md — shared memory for every build session

Agents don't remember earlier sessions. This file does. **Read it at the start of every session. Update it at the end of every task.**

## Project context (from the planning conversations, Sep–Oct 2026)
- Trader: long-only, **shares only** (no options), swing style of Kullamägi / Martin Luk / Bonde (Stockbee). Low-touch: one nightly message, ~15 min, no intraday watching.
- Earlier ideas that are **out of scope**: options/ITM calls, AVWAP-options, TTM Squeeze, EMA ribbons, social arbitrage, parabolic shorts, day-1 EP entries, intraday polling, live trading (SPEC §23).
- Execution is **Alpaca paper only**, and every order action needs the trader's Telegram tap (SPEC §12).
- AI is used only for judgment (catalyst text, digests), never for arithmetic or order decisions.
- The trader asked for heavy testing: ≥ 2× test code overall and ≥ 3× on money code, plus mutation testing (SPEC §20).
- Strategies are independent plugins. New ideas start in SHADOW and must earn promotion with data (SPEC §6, §19).
- The trading system runs entirely in the cloud: GitHub Actions, Cloudflare Worker, Telegram. The **build** happens in Claude Code in the trader's terminal (Ghostty on macOS), in a local clone of the repo.
- Repo: `hadhwaryu/heman_scan_auto` (private). Secrets are already set in GitHub Actions (SETUP.md Step 5). Chat IDs are added after T0.
- The earlier `dry_run.py` is not available. T0 builds the synthetic fixture suite from the table in TASKS.md instead.

## Agent team
| Agent | Role |
|---|---|
| main (Claude Code) | Plans, implements, runs gates, merges AUTO tasks |
| `test-author` | Writes failing tests from SPEC only, before code |
| `test-auditor` | Attacks the tests to find wrong math they'd miss |
| `reviewer` | Checks the diff against SPEC and CLAUDE.md, runs gates, APPROVE or CHANGES REQUIRED |

Loop: `/next-task` (see `.claude/commands/next-task.md`).

## Task status
| Task | Status | Merge | PR | Gates (ratio / cov / branch / mutation) | Notes |
|---|---|---|---|---|---|
| T0 Foundation | not started | REVIEW | | | |
| T1 Data layer | not started | AUTO | | | |
| T2 Features | not started | AUTO | | | |
| T3 Plugin framework | not started | REVIEW | | | |
| T4 Breakout plugins | not started | AUTO | | | |
| T5 Catalyst plugins | not started | AUTO | | | |
| T6 Scoring + allocation | not started | REVIEW | | | |
| T7 Execution core | not started | REVIEW | | | |
| T8 Alpaca adapter + Worker | not started | REVIEW | | | |
| T9 Reconcile + event log | not started | REVIEW | | | |
| T10 Telegram + positions | not started | REVIEW | | | |
| T11 Journal + digest | not started | AUTO | | | |
| T12 Workflows | not started | REVIEW | | | |
| T13 Claude digest tasks | trader | — | | | Done in the Claude app |

## Decisions log
Record any implementation decision not spelled out in SPEC.md (with date and task). Decisions here never override SPEC.md.

## Open questions for the trader
(none yet)
