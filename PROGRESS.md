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
- Repo: `hadhwaryu/heman-auto-trade` (private; renamed from `heman_scan_auto` on 2026-10-06, old URLs redirect). Secrets are already set in GitHub Actions (SETUP.md Step 5). Chat IDs are added after T0.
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
| T0 Foundation | PR open, awaiting trader review | REVIEW | #1 | 3.35 / 97.8% / 93.8% / n/a (no money code yet) | Trader: run setup-telegram-discover, add chat IDs, then setup-verify-apis |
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

**2026-10-07 · T0**
- **Layout:** package `scanner/` per §2.2; `scanner/config.yaml`. Paths in CLAUDE.md (`core/risk`, …) are relative to `scanner/`.
- **Config conventions:** `*_pct` keys hold percents (8 = 8%), `*_mult` plain multipliers, money as YAML strings (parsed as Decimal). Thresholds the SPEC states without a name were given names in `config.yaml`; retry/backoff numbers (§21 gives none) are `reliability.retry_*` defaults.
- **Gate values** live in `pyproject.toml` `[tool.gates]` (CI build settings, not trading settings).
- **LOC** for the ratio gate = non-blank, non-comment-only lines (docstrings count). Source = `scanner/`, `scripts/`, `worker/src` (non-test .ts). Tests = `tests/` excluding `tests/fixtures/`, plus Worker .ts tests.
- **Money tests** are identified by path: a test mirrors its module under its type dir (e.g. `tests/unit/core/risk/…`, `tests/contract/adapters/test_alpaca_paper*.py`). Every later task must follow this layout or the money ratio won't count its tests.
- **Mutation score** = (killed + timeout + segfault) / (total − skipped); `no_tests` and `suspicious` count as survivors. CI skips mutmut while money modules have no code (`--allow-missing`), and runs it as soon as any money file is non-empty.
- **mutmut 3.8** config keys are `source_paths` / `pytest_add_cli_args_test_selection`; `also_copy` must include `.github/` (workflow-lint tests run inside `mutants/`).
- **Import rules:** layers app > adapters > core > ports; core and ports may not import network, filesystem, clock or YAML libraries.
- **verify_apis** lives in `scanner/app/setup/` with its own minimal paper-only HTTP calls (the Alpaca adapter is T8). Paper guard = `account_number` starts with `PA` and status `ACTIVE`; any other answer stops before any order. Probe orders are 1 share at 2× / ½ the last price; every probe order is tracked and cancelled in a `finally`, and a failed cancel or sell-back is reported as `alpaca:cleanup` FAIL. A pre-existing position is used for the OCO probe only if it has free shares (`qty_available ≥ 1`) and is never sold. (The probe buy/sell itself is open question 5.)
- **CI fail-closed:** once any money file is non-empty, the mutation gate runs with `--require-mutants` (missing stats or zero mutants = FAIL). The Worker step fails if `worker/src` exists until T8 wires Vitest coverage + Stryker into ci.yml.
- **Config:** the 52-week window is one shared key `features.week52_sessions`; the §9 news window is `scoring.news_lookback_days` only; §27 LEADERS threshold is `weekly_export.leaders_min_rs_rank`.
- **Synthetic fixtures:** 320 XNYS sessions ending 2026-09-25; 15 named stocks + 64 fillers + QQQ. Dry-run contract: `scanner.app.dry_run.run_dry_run(fixture_dir) -> dict` (see `tests/regression/test_dry_run.py`); T4/T5 must implement it to that shape.
- **Local dev note:** the clone's folder name ends with a space (`heman-auto-trade `). Python drops it from the editable-install `.pth`, so locally run gate scripts with `PYTHONPATH=.` (CI is unaffected).

## Open questions for the trader
1. **§9 `surprise_score (1–5)`** (EP confidence) has no definition or config key. How is it computed from actual vs estimate? Needed before T5/T6.
2. **SYMPATHY / UNEXPLAINED EPs:** §7.2 says "listed, not tracked", §10 step 2 lists them as blocking tags (Watch only). Should they produce a blocked EP2 row in Watch only, or only a listing? Not asserted by the T0 fixtures; needed by T5/T6.
3. **Windows "over N sessions"** (ADR%, Range% contraction, dry-up, BRK move window): SPEC says ADV excludes today but doesn't say whether the other windows include today. The fixtures pass under both readings; T2 needs one answer.
5. **verify_apis probe share:** §25 asks to test "OCO on an existing position". To have a position, verify_apis buys 1 share of SPY at market (only during market hours, only if no position exists) and sells it back at the end; every other probe order is far from the market and cancelled. Is that acceptable, or should the OCO/PATCH checks only SKIP unless you hold a position? (Run setup-verify-apis outside market hours to avoid any buy.)
6. **Values not given by the SPEC** that I had to set in `config.yaml` — please confirm or change:
   - `account.account_size: "100000"` (§26 open item: your paper starting equity)
   - `reliability.retry_max_attempts: 5`, `retry_base_seconds: 1`, `retry_max_seconds: 60` (§21 says "retries with backoff" but no numbers)
   - `setup.verify_probe_symbol: SPY`, `verify_reference_ticker: AAPL`, `verify_far_mult: "2"`, `verify_fill_wait_seconds: 30`
4. **Rename the local folder** to drop the trailing space (e.g. `heman-auto-trade`) when convenient; it breaks Python's editable install locally.
