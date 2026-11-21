# T12 · Workflows and reliability

## Goal
SPEC §3 + §21: add `nightly.yml` / `preopen.yml` / `weekly.yml`, DST/holiday guards, `state-writer` concurrency (lint), run keys, failure notices, and preopen expiry/renewal using the broker clock. REVIEW merge. T10 message rendering is a dependency — wire stubs only.

## Done when
- DST and holiday guard tests pass → `tests/unit/app/test_schedule_guard.py`
- Workflow lint: every state-writing workflow uses `state-writer` → existing `test_state_writer_concurrency.py` + new workflow files
- Manual `workflow_dispatch` of nightly posts to test chat → `nightly.yml` + `scanner.app.nightly` (+ T10 stub)
- Preopen expires at 09:25 ET by broker clock → `tests/unit/app/test_preopen.py` / scenario

## Design
App orchestration modules (`scanner/app/schedule_guard.py`, `run_keys.py`, `failure_notice.py`, `nightly.py`, `preopen.py`, `weekly.py`) + three workflows. Nightly calls `scanner.app.nightly_post` when present; otherwise a thin stub that posts a placeholder to the test chat so Done-when #3 is checkable before T10 merges.

## Security
Secrets only via workflow `env:`; no secrets in `run:`. Paper-only Alpaca host unchanged. Telegram posts use timeout from config.

## Tasks
- [x] Failing tests from SPEC (guards, workflows, run keys, failure notice, preopen broker clock)
- [x] Implement guards / run keys / failure notice
- [x] Implement nightly / preopen / weekly + YAML
- [x] Gates + PROGRESS + REVIEW PR

## Docs to update
PROGRESS.md (T12 status). SETUP.md Step 10 already covers post-merge.

## Notes
- `.env` copy during worktree setup was blocked by Cursor hooks; deps installed via `uv sync --frozen`.
- T10 not on main: nightly uses stub/import for `nightly_post`.
