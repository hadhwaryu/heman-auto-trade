# Nightly scan pipeline

Status: building (SPEC §3–§13, §16 already trader-approved; this doc names the glue)

## Problem
T10 shipped render/report/management. T12 shipped workflows and a placeholder Telegram post. Nothing yet turns a session into `NightlyView` + `reports/YYYY-MM-DD.json` + HTML with Approve buttons, so paper night cannot start.

## Requirements
- R1. On a session day after the run key is claimed, nightly shall run features → detect → score/size/allocate → management over open positions, then write `reports/YYYY-MM-DD.json` on the `state` branch at the path the Worker dead-man checks (`reports/` at branch root).
- R2. Nightly shall post the §16 HTML message(s) via `post_nightly` (parse_mode + reply_markup), not the plain-text messenger stub.
- R3. Each focus/long approval button shall persist a pending record the current `approve_dispatch` path can load (dry-run store until real approval store is wired to taps).
- R4. `scanner.app.dry_run.run_dry_run(fixture_dir)` shall implement the T0/T4/T5 contract so `tests/regression/test_dry_run.py` can leave xfail.
- R5. A `NIGHTLY_FIXTURE_DIR` (or equivalent) path shall let Actions prove HTML + report without live Massive.
- R6. Live Massive/Alpaca path uses `data_update` + cache under `STATE_ROOT`; paper-only; no live broker URL.
- R7. Failures still send `SCAN FAILED: nightly <reason>`; holidays write no report.

## Non-goals
- Live trading path
- Changing strategy lifecycle states in config
- Full journal simulation inside the first slice (may land empty / follow-up)
- Changing SPEC.md

## Acceptance
- Fixture dry-run contract tests pass (xfail removed)
- Forced nightly with fixture dir writes report JSON and posts HTML in unit/contract tests
- Workflow commits `reports/` and `state/`
- Reviewer APPROVE; PR is REVIEW because `.github/workflows/` changes
