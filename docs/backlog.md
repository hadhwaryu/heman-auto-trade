# Backlog

What's left to do. Start an item with Plan mode; /ship removes it when its PR is ready.
Tags: bug · gap · debt · security · refactor · ops · verify. Priority: P1 (next) → P3 (someday).

| Pri | Tag | Item | Where | Notes |
|---|---|---|---|---|
| P1 | gap | T9 reconcile + event log (event before action) | `core/events`, app reconcile, Worker dead-man | TASKS T9; REVIEW |
| P1 | gap | T10 Telegram report + position management | Messenger adapter, `core/positions` | TASKS T10; REVIEW |
| P1 | gap | Wire `approve_dispatch` to pending tickets + place intents | `approve_dispatch.py` | Today reject stub |
| P1 | ops | E9: remove or rewrite kit `deploy.yml` / `deploy.sh` | `.github/workflows/deploy.yml` | Conflicts with Worker deploy |
| P1 | refactor | Split fat money modules | `core/risk|execution|allocation|scoring` | Plan: `.cursor/plans/core-module-split.md` |
| P2 | gap | T11 journal + weekly digest / verdicts | `core/journal` empty | TASKS T11 |
| P2 | gap | T12 nightly/preopen workflows + DST/holiday guards | `.github/workflows/` | TASKS T12 |
| P2 | gap | Scan/dry_run orchestrator entrypoint | `scanner/app` | Plugins exist; no nightly driver |
| P2 | debt | Telegram + Classifier adapters | `ports` empty shells | HTTP inlined in app today |
| P2 | verify | CLAUDE.md “only SPEC/TASKS/SETUP/CLAUDE define project” vs new `AGENTS.md`+`docs/` | `CLAUDE.md` | Trader: confirm AGENTS is always-on; SPEC still wins for rules |
| P2 | verify | Refresh PROGRESS.md task table vs main (T1–T8 merged) | `PROGRESS.md` | Stale rows (e.g. T3 “not started”) |
| P3 | refactor | Split `ep_detect.py` / `breakout/rules.py` | catalyst/breakout | After money split |
| P3 | security | Expand `tests/security/` beyond hygiene (E7) | `tests/security/` | Categories 1,3,6,8 |
| P3 | ops | T13 Claude digest tasks in Claude app | trader | Not a repo task |

## Proposed doc moves (E6 — **do not move until OK**)

| Path | Proposal | Reason |
|---|---|---|
| `SPEC.md`, `TASKS.md`, `SETUP.md`, `CLAUDE.md`, `README.md` | **Keep at root** | Product/build law; SETUP still the account checklist |
| `PROGRESS.md` | **Keep for now**; after verify pass, either slim task table or copy durable decisions into `docs/architecture.md` Decisions and move old diary to `docs/archive/PROGRESS-2026.md` | Session memory; table stale vs main |
| `.claude/agents/*`, `.claude/commands/next-task.md` | **Keep**; stop using AUTO `/next-task` | Optional helpers; AGENTS documents the preference |
| `docs/features/*.md` (new) | **Keep** | As-built living docs |
| Fixture `tests/fixtures/**/*.md` | **Keep** | Test case docs |
| Nothing deleted without your OK | — | Skill rule |

## Tool notes

| Date | Plan | What happened | Takeaway |
|---|---|---|---|
| 2026-11-20 | onboarding | Shell often blocked writes under `.claude/` / chmod on hooks; Write tool worked | Prefer Write for kit files in this clone |
