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
| T0 Foundation | **done** (on main) | REVIEW | #1 | 3.43 / 97.9% / 94.2% / n/a | |
| T1 Data layer | **done** (on main via #12) | AUTO → REVIEW | #5 | 3.25 / 98.6% / 94.8% / n/a | |
| T2 Features | **done** (on main via #12) | AUTO | #6 | 3.39 / 98.8% / 95.6% / n/a | |
| T3 Plugin framework | **done** (on main via #12) | REVIEW | #7 | | |
| T4 Breakout plugins | **done** (on main via #12) | AUTO → REVIEW | #8 | 3.07 / 98.5% / 94.9% / n/a | Goldens deferred |
| T5 Catalyst plugins | **done** (on main via #12) | AUTO | #9 | 2.75 / 97.84% / 93.75% / n/a | Goldens deferred |
| T6 Scoring + allocation | **done** (on main via #12) | REVIEW | #10 | 2.91 / 98.03% / 94.29% / 91.69% | Money ratio 4.28 |
| T7 Execution core | **done** (on main via #13) | REVIEW | | | Bundled with T8 |
| T8 Alpaca adapter + Worker | **done** (on main via #13) | REVIEW | #11 | 2.99 / 98.20% / 94.76% / 92.19% | Money ratio 3.30. Stryker 90.63% |
| feat/telegram-dry-run-ticket | **done** (on main) | — | #17 | | Manual Actions: dry-run-ticket |
| T9 Reconcile + event log | **done** (on main) | REVIEW | #26 | local mut ~91.65% | Merged after #16/#17 |
| T10 Telegram + positions | **done** (on main) | REVIEW | #33 | 2.78 / 97.46% / 93.18% / 92.07% | Merged; mock Q31 + trail Q32 still open |
| T11 Journal + digest | **done** (on main) | AUTO | #16 / #27 | 2.87 / 98.09% / 94.37% local | #27: entry-close trail + mypy + mutmut gitleaks |
| T12 Workflows | **done** (on main) | REVIEW | #32 | | nightly/preopen/weekly on main; live Actions prove still needed |
| T13 Claude digest tasks | trader | — | | | Done in the Claude app |

**2026-11-21 · After T10+T12 merge:** `main` at `#32`/`#33`. `nightly.py` imports `post_nightly_message`, which T10's `nightly_post` dropped — restored on `fix/nightly-post-t10-t12-wire` alongside T10's `post_nightly`. Next: run setup-verify-apis → deploy-worker → set-webhook → smoke → manual nightly.

**2026-11-21 · Status check:** `main` holds T0–T12. CI after #32/#33 broke on missing `post_nightly_message` (T10 replaced the T12 stub with `post_nightly` only). Hotfix restores both APIs. Deploy workflow still a stub (`scripts/deploy.sh` exits 1). Full scan→`NightlyView`→post still not wired inside `nightly.py`. T13 + Actions `workflow_dispatch` + §19 replay/paper are trader steps.

**2026-11-21 · Nightly pipeline · REVIEW PR #35**
- `scanner.app.dry_run.run_dry_run` — T0/T4/T5 fixture contract; regression xfail removed.
- `scanner.app.nightly_pipeline.publish_nightly` — writes `reports/YYYY-MM-DD.json` at state-branch root before `poster`.
- `scanner.app.nightly_assemble.assemble_fixture_nightly` + `NIGHTLY_FIXTURE_DIR` in `nightly.main`.
- `nightly.yml`: `git add reports state`. Hotfix #34 on main.
- Still open: live Massive path; real pending-approval store; weekly digest; trader Actions prove + T13 + §19; `deploy.sh` stub.

**2026-11-21 · Dashboard report detail (fix/dashboard-report-detail)**
- Desk showed “Report unavailable” when the Worker token lacked Contents: Read on `state`. Prefer optional `DASHBOARD_GITHUB_TOKEN`; clear auth error in HTML; 7-day lookback.
- Tickets are clickable `<details>` with pivot/limit/checklist/headlines + TradingView link (no JS). Dummy `reports/2026-11-21.json` already on `state`.
- Vitest worker coverage 100%. REVIEW PR (touches `worker/`). After merge: set `DASHBOARD_GITHUB_TOKEN` in GitHub secrets, run **setup-deploy-worker**, refresh `/dashboard`.

**2026-11-21 · Dashboard GitHub diag (PR #46)**
- Normalize pasted PATs; try dedicated then dispatch on auth/HTTP failures; desk shows `(HTTP NNN via dedicated|dispatch)` without token values. R8 401 canary added.
- Vitest 97 tests / 100% coverage. Local Stryker **81.35%** (under §20.1 90% — dashboard-render already weak; justify survivors on PR). setup-deploy-worker overwrites CF secret from GH Actions.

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

**2026-10-07 · Trader decisions on the T0 open questions** (SPEC.md unchanged; the trader may fold these into a SPEC revision)
- **§9 surprise_score:** EPS surprise% = (actual − estimate)/|estimate| × 100, bucketed ≤ 0% → 1, (0, 10] → 2, (10, 25] → 3, (25, 50] → 4, > 50% → 5 (`scoring.ep_surprise_score_*`). NEWS EPs score 3. (The missing/zero-estimate case is open question 1, not decided.)
- **SYMPATHY / UNEXPLAINED (§7.2 vs §10):** shown as Watch-only rows with their tag and gap stats; no EP2 ticket, no DEP tracking; journaled so the digest can measure them.
- **"Over N sessions" windows (§5, §8):** ADR%, Range% contraction (5/20), dry-up (5/50) and the 60-session move window **include today's bar**. Only ADV/ADV$ exclude today (§5).
- **verify_apis probe share:** kept. The sell-back retries once a second within `setup.verify_fill_wait_seconds`, because Alpaca cancels OCO legs asynchronously.
- **Values the SPEC doesn't give** are accepted as defaults: `reliability.retry_*` (5 attempts, 1–60 s) and `setup.verify_*` (SPY, AAPL, 2×, 30 s). `account.account_size` stays "100000" until the trader sets it to the paper equity.

**2026-10-07 · T1**
- **Bar prices are float64** in the cache and feature frames (Massive returns floats). Money becomes `Decimal` at the risk/order boundary (§11: "no float may reach core/risk or an order payload"). Reference money (market cap, Finnhub values) is `Decimal`.
- **Split back-adjustment is applied when reading:** the raw daily files `cache/bars/YYYY/MM/DD.parquet` are written once and never edited. Splits are stored in `cache/meta.json` and applied on load, ignoring any split after `as_of`. The effect is the same as §5's nightly back-adjustment, and each night's commit stays small.
- **Ticker + CIK keying:** key = CIK, or `T:<ticker>` when the CIK is unknown. Older rows under a previous ticker are linked to the CIK through Massive ticker-change events.
- **Exchanges:** Massive MIC codes map to the config names via `universe.exchange_mics` (XNYS, XNAS, XASE).
- **Bootstrap timing:** a session's bars are fetched only after `data.session_data_ready_et` (17:00 ET).
- **Process note:** T1's implementation was drafted while test-author was writing the tests (to save wall-clock time). Neither side read the other's work; the tests were committed first (871cc31) and caught two real bugs (reused-ticker keying, cache column order). Future tasks go back to strict tests-first.
- **Renames during back-fill:** bootstrap stages fetched days in `cache/staging/`, looks up ticker changes for tickers that first appear inside the window, then stamps each historical row's CIK. A recorded rename says who held a ticker on that day; otherwise today's reference owner. Then the day is committed to the immutable cache. A crashed bootstrap resumes from staging. Splits apply to the key that held the split's ticker on its execution date, so a reused ticker's split never adjusts the previous company.
- **Market caps:** after `update`, the CLI refreshes the market cap (Ticker Overview) of every reference ticker whose type and exchange can enter the universe, when its stored cap is older than `data.market_cap_refresh_days` (default 7, open question 4). The SPEC sets no freshness; §18.3 already treats market cap as a current, non-point-in-time value.
- **Splits after bootstrap:** bootstrap does not fetch splits. The first `update` fetches every split since the first cached day, so the nightly job must run `update` before computing features (T12 ordering).
- **Handoff to T2:** ADV$ (prior 20 sessions, excluding today; fewer than 20 → `None`) and prior close (previous session's close) are computed in T2 features. T1's universe filter only consumes them.
- **load_history fails closed:** a missing session inside the requested window raises `FileNotFoundError` rather than returning a shorter history.
- **Trader decisions (2026-10-07):** "prior close" (§4) is the close of the session *before* the scan date. A security with fewer than 20 prior sessions has no ADV$, so it is excluded from the universe (reason `adv_dollars`) until a full 20-session ADV exists.

**2026-10-07 · T2**
- **Trader decisions:**
  - RS rank and the LEADER percentile are IBD-style: sort ascending, rank r of n (1 = weakest), pct = 1 + floor(98 × (r−1)/(n−1)). Ties share the lowest rank; n = 1 gives 99.
  - Sector comes from `features.sic_sectors` (11 GICS-style sectors; inclusive SIC ranges; first match wins; it reproduces every fixture sector).
  - Sector RS thirds: top = best ceil(n/3), bottom = worst floor(n/3), middle = the rest (4/4/3 with 11 sectors).
- **Session counting (agent's reading):** an N-session return is close_t / close_(t−N) − 1, so it needs N+1 bars. "Sessions of history" in §5's short-history rule means the number of such returns (bars − 1). Under 63 → no RS rank; 63–251 → available terms reweighted; 252 or more → full RS.
- **Windows:** ADR%, Range% means and volume means include today (trader decision, T0); ADV/ADV$ exclude today. A window without enough bars gives `None`, never a partial mean.
- **NEGLECTED volume signal:** "volume > 2× ADV" in the prior 60 sessions is checked against each session's own ADV (rolling, prior 20 excluding that day).
- **Trader decision, no breadth:** when breadth50 can't be computed (no member with ≥ 50 sessions), the night runs at `market.breadth_unavailable_level` (DEFENSIVE, ×0.25), and the header flag is `breadth n/a` instead of a BREADTH DISAGREE comparison.
- **Breadth counts bars:** breadth50's "≥ 50 sessions" means ≥ 50 bars (EMA50 exists from 50 bars), whereas the RS short-history rule counts returns (bars − 1).
- **Base geometry readings (§8.1 rules 1–3):**
  - The 60-session L window includes today.
  - Ties: L takes the earliest lowest low; H takes the earliest highest high after L.
  - Base length = bars after H's bar. base_low = lowest low after H's bar; when H is today, H's own low.
  - The H tie and base_low rules are open question 5.
- **Features table scope:** the table carries the contraction and dry-up window means (`mean_range_short/long`, `mean_volume_short/long`, sized by `breakout.brk`). Base geometry (lookback differs per strategy: BRK 60, LBO 65, VCP) and NEGLECTED (measured on the session before a gap) stay as on-demand core helpers for T4/T5, not table columns.
- **Config:** RS rank range comes from `features.rs_rank_min/max`. `features.rs_full_history_sessions` must equal the longest `rs_weights` window (checked at build time). `sector_rs_buckets` was removed, because thirds are fixed by §5 and the 4/4/3 decision.
- **Branching:** T2 is stacked on `t1-data-layer` while PR #5 awaits the trader's merge.
- **Trader decision, NEGLECTED (§7.2):** with no EMA200 (fewer than 200 sessions, so SHORT EMA200 still counts), the third signal is dropped entirely and the stock is NEGLECTED only if both remaining signals are true ("2 of the remaining 2").

**2026-10-07 · T3**
- **Plugin loading is config-driven:** each `strategies:` key `<pack>.<name>` (e.g. `breakout.brk`) is the module `scanner.core.strategies.<pack>.<name>`, which exposes `PLUGIN`. The plugin's own settings are the config section at the same path (`breakout.brk`). Feeders are `scanner.core.strategies.feeders.<name>` for each `feeders:` key. Adding a strategy = its folder/module + a config entry; the loader takes the base package as a parameter, so tests prove this with a fixture package.
- **Lifecycle at startup:** an unknown state fails at startup. `LIVE` also fails at startup ("no code path in v1", CLAUDE.md: never add a live path). `PARKED` plugins are not imported or run.
- **Placeholders:** until T4/T5 land, the five configured strategies and two feeders exist as placeholder modules whose `detect` raises `NotImplementedError`, so the real config loads and nothing pretends to scan.
- **Trader decision, rank ties (§10 step 1):** on an equal strategy rank, Catalyst beats Base Breakout (`allocation.tie_break_pack_order`). `resolve_conflicts` keeps a generic deterministic fallback (strategy key order, as the test-author's tests require). T6 must build its rank as `(strategy rank, pack_priority)` so a catalyst/breakout tie never reaches that fallback.
- **Startup:** nothing calls `load_registry` yet. "Fail at startup" takes effect once the scan entrypoint (T4 onward, nightly in T12) loads the registry first.
- **Branching:** T3 is stacked on `t2-features`.

**2026-10-07 · T4**
- **Trader decisions:**
  - LBO rule 4: close on H's day ÷ close 126 sessions before it − 1 ≥ 30%.
  - ⚠️ checklist mark: |actual − threshold| ≤ 10% × |threshold|; range rules check the nearer bound.
  - VCP: H = highest high in the last 65 sessions; the base runs from H to today (15–65 sessions). Zigzag uses min swing max(3%, 1 × ADR%). Each swing-high → next swing-low is a contraction, depth = (high − low)/high. The final contraction may still be forming (latest swing high → lowest low since).
- **Agent's readings (§8):**
  - FORMING = universe member that passes the run-up and base-length rules of a breakout strategy and fails 1–2 of {contraction, dry-up, near-pivot}. Other rules (depth, trend, ADR, RS, not-extended) are not required, since QLSE fails depth yet is expected FORMING. VCP's run-up = Stage-2 rules 1–2.
  - LBO's L for T2 = lowest low in the 126 sessions before H.
  - EARNINGS SOON = the earnings date is among today plus the next 10 sessions (today = 0 … 10 in, 11 out).
  - Breakout levels are exact Decimals; §11.1 directional rounding happens in core/risk (T6/T7).
  - Expiry = the next session's date (09:25 ET applied in T7).
- **Golden candidates (T4 Done-when):** proposing ≥ 3 positive and 3 negative historical goldens per strategy needs real replay data. That's blocked until the Actions secrets exist and bootstrap runs, so it's deferred to a follow-up.
- **Trader-approved test change:** T3's placeholder tests in `tests/unit/app/test_strategy_loader.py` asserted that BRK/LBO/VCP/FORMING/MOVERS raise `NotImplementedError`. T4 replaced them by design. With the trader's OK, the "detect raises" case now covers only the catalyst placeholders (until T5), and the feeder test keeps its key/code checks without the raise. No assertion about existing behaviour was weakened.
- **Float tolerance at thresholds (audit fix):** prices are floats, so a value exactly at a SPEC limit in cents could compute a hair on the wrong side (e.g. 13.52/10.40 − 1 = 29.999…%). Every breakout/MOVERS threshold uses `core/features/compare.py` with `features.compare_rel_tol` (1e-9): inclusive bounds pass at the limit, strict bounds fail at it.
- **No look-ahead in plugins (audit fix):** plugin bar lookups are trimmed to `as_of` even if the history frame holds later rows.
- **FORMING (audit fix):** a stock that is a full BRK/LBO/VCP setup is never FORMING. Otherwise it qualifies through any strategy whose run-up and base-length pass with 1–2 of {contraction, dry-up, near-pivot} missing. The route with the fewest missing wins (ties: BRK, LBO, VCP).
- **Zigzag ties / final-volume window (agent readings):** on equal highs/lows the zigzag keeps the earliest bar. The VCP final-contraction volume is averaged from the final swing high to today. Both are in open questions.
- **Plugins are stateless:** each candidate carries its evaluation and the full config in `Candidate.data`, so `levels`/`checklist`/`score_inputs` need no plugin state.
- **Branching:** T4 is stacked on `t3-plugins` (PRs #5→#6→#7 await the trader's merge).

**2026-10-09 · T5**
- **Tickets:** `catalyst.ep` is not a strategy key. Detection is shared. EP2 and DEP are the only catalyst tickets. SYMPATHY, UNEXPLAINED and CATALYST UNVERIFIED are listed, not tickets.
- **Source contract:** `None` means the call failed; a list means it succeeded (possibly empty). Failing names: `finnhub`, `massive_8k`, `massive_news`, `massive_disclosures`.
- **Since the prior close:** `prior_session < filing_date <= as_of` (a weekend filing between sessions counts; the prior session itself does not).
- **News window:** `as_of_ts − news_lookback_hours <= published_utc <= as_of_ts`. Tests anchor `as_of_ts` at 16:00 America/New_York on the scan date. SPEC names no clock (open question 11).
- **Item 2.02** is a whitespace-separated token. `12.02` does not match.
- **UNVERIFIED** when the earnings path or the news path could not be completed (a needed source failed and nothing else matched). A failed Finnhub call with a successful empty 8-K and empty news is UNEXPLAINED, and the failed source stays named.
- **DEP geometry:** the post-gap high is the earliest highest close after day 1; `base_high` is that bar's high; `base_low` is the lowest low after it. A close equal to the day-1 low does not fail. Session 15 can still be TRACKING; session 16 is EXPIRED.
- **Stops:** EP2 stop is the day-1 low. DEP stop is `max(today_low, pivot × (1 − ADR%/100))` with ADR parsed via `Decimal(str(...))`. WIDE STOP is strict: exactly 10% is not wide.
- **Management tokens:** EP2 and DEP use `ADR_SPLIT` / `DAY3_OR_T1`, the same tokens as the breakouts. EP2 is not renewable and lasts one session. DEP is renewable with `max_sessions` None (the renew cap is T7).
- **Test corrections (not weakenings):** `set(statuses)` in the EP2 checklist test was the rule names; it is `set(statuses.values())`. The look-ahead helper dated the earnings report on the future bar; an explicit `as_of` now dates that report too. `test_placeholders_raise.py` expected catalyst methods to raise until T5; they are real now, so the file asserts no configured plugin is still a placeholder.
- **Goldens:** deferred, same as T4. `tests/golden/` was not edited.
- **Branching:** T5 is stacked on `t4-breakouts`. Local gates 2026-10-09: ratio 2.69, line 97.81%, branch 93.63%, mutation n/a (no money code). ruff, mypy, import-linter green.
- **Audit (2026-10-09):** the test-auditor's 19 holes were already implemented as specified. New tests lock them (60-session volume and each session's own ADV, 126- and 63-session returns, news at the scan instant, source-failure order, another ticker's earnings, a missing classifier key, DEP base low / wick / pivot high / last-3 contraction, `scan_dep` on session 15, a catalyst dated after day 1, FAILED before EXPIRED). `tests/regression/test_catalyst_on_synthetic.py` locks QNEG, QHOT, QSYM, QUNX, QSML, QDEL and QFLD, which the dry-run file still xfails. Reviewer APPROVE. Gates after the audit tests: ratio 2.75, line 97.84%, branch 93.75%, mutation n/a.


**2026-10-11 · T6**
- **Packages:** `scanner/core/scoring`, `allocation`, and `risk` were empty T0 packages. The functions live in each package's `__init__.py` so `import scanner.core.scoring` is the module the tests call.
- **Test correction:** `test_half_and_defensive_budgets_use_the_level_multiplier` sent a breakout into the DEFENSIVE budget check. §10 step 3 keeps only High EP2/DEP eligible there, so that leg now uses EP2. The breakout-at-DEFENSIVE rule stays covered by `test_defensive_keeps_only_high_ep2_and_dep`. Not a weakening.
- **Step-3 tag (open question 12):** a HALF breakout outside the top sector third, and a DEFENSIVE name that is not a High EP2/DEP, are Watch rows tagged `EXPOSURE`. HALF + Medium is the tag the spec names; the other two strings are this reading until you say otherwise.
- **Scarce budget (open question 15):** candidates are considered in confidence order, then pack order. A ticket larger than the whole budget is `NO RISK ROOM`. A ticket that fits the budget but not its sleeve is `NO SLEEVE ROOM`.
- **Sleeves (open question 14):** weights stay equal when any strategy in the set has fewer than 30 alerts, or when every expectancy is ≤ 0. No clamp loop yet; the tests only use weights already inside the band.
- **Watch tags:** if the winning strategy for a ticker is later sent to Watch, the losing strategy keys stay on `WatchItem.tags`. They are not dropped.
- **Gates (local, 2026-10-11):** ratio 2.91 overall, money 4.28; line 98.03%, branch 94.29%; money line/branch 100/100. Mutation 761 killed / 69 survived / 830 total = 91.69%. Survivors are error-message text, equivalent comparisons (`>` vs `>=` inside a `!=` guard), the unasserted step-3 tag string (question 12), and a per-sector focus increment that still exceeds the configured cap of 1. ruff, mypy, import-linter pass. Reviewer APPROVE.

**2026-10-12 · T7**
- **Rounding** is in `core/risk`: limit floors to `risk.price_tick`, every other price ceilings. The tick is a multiple, so 0.05 is a nickel, not another cent exponent.
- **Test correction:** `test_earnings_exit_expires_before_0925_when_earnings_is_earlier` built the comparison entry from Friday, whose approval already expired Monday. The entry in that test is now created so its next session is Tuesday, and 08:00 ET is still before 09:25. Not a weakening of the Monday expiry.
- **Renewal past the cap** returns a non-renewal `PENDING` with an empty text (open question 19). EP2 never renews, even if its config flag is forced true.

**2026-11-20 · T8**
- **OTO fallback** is the one-time `oto_rejected` flag from `verify_apis` (SPEC §12.3 a′). A 422 while posting an OTO entry does not place a second order. When the flag is true, the only order is the plain stop-limit and the notice is `⚠️ UNPROTECTED`.
- **Failed OCO** patches the stop quantity back to the full quantity and raises `HttpError` (`POST /v2/orders failed: HTTP <status>`). That message is the alert reason. The spec says "alert" and does not give a separate sentence. A duplicate `client_order_id` is success and does not patch back.
- **Stop price PATCH:** `patch_qty` sends `stop_price` when the caller gives one, as a decimal string, so breakeven and a raised stop can be sent.
- **Worker gates** are in CI: Vitest coverage 100/100 and Stryker break threshold 90. Stryker 90.63%. The 9 survivors are equivalent (default HTTP 200, a null secret still fails the inequality, a missing callback piece still fails HMAC, `importKey` extractable does not change the signature).
- **Python mutation** 2161 killed / 183 survived / 2344 = 92.19%. Alpaca survivors are equivalent under the libraries the tests use: header names and HTTP methods are case-insensitive, a missing account number still fails the PA check, `datetime` equality ignores the timezone display, a non-empty body makes `content or True` the same as `if content`, and the success-path arguments to `_require_ok` are unused because a status ≥ 400 has already raised. The earlier money-module survivors (error text, comparisons inside a `!=` guard, the step-3 tag, the per-sector focus increment) remain.
- **Not run:** `smoke.yml` against the paper account, and a real tap in the test chat. Both need the trader's keys.
- **2026-11-20 · v1 connections:** `smoke.yml` runs `scanner.app.paper_smoke` (paper guard, one SPY limit at last trade / `verify_far_mult`, then cancel). `setup-deploy-worker.yml` runs Wrangler 4 and pushes Worker secrets only (no Alpaca keys). `setup-set-webhook.yml` takes the Worker HTTPS URL and posts `✅ Setup complete` to the test chat. `approve.yml` answers `❌ REJECTED: no pending approval` and does not call Alpaca, because a tap still has no stored ticket. Live smoke, deploy, and webhook have not been clicked.
- **Reviewer APPROVE** after the four findings (worker gates, one-time OTO decision, OCO failure reason, stop-price PATCH).

**2026-11-20 · Secret scan**
- CI job `secrets` runs gitleaks 8.30.1 over the full history, redacted, using `.gitleaks.toml`. That file allowlists `tests/` because the contract tests use fake keys. `tests/unit/workflows/test_secret_hygiene.py` still fails the build on real token shapes and on key filenames, including inside tests. `.gitignore` now covers `.env`, key files, and private-key names. `.env.example` stays committable.
- A scan with no allowlist reported 5 `generic-api-key` hits. All five are fake keys in contract tests. No real key.

**2026-11-20 · T11**
- **Package:** `scanner/core/journal/` — `simulate`, haircut, digest stats, promotion/kill verdicts, TradingView watchlist, `events_csv`/`trades_csv`, and a point-in-time `replay_universe_report`. Pure; money is Decimal. Not listed in SPEC §20.1 money modules, so not added to `money_modules` / mutmut (the gates test locks that list).
- **QBRK/QFAI levels:** BRK stop = max(scan-day low, pivot × (1 − ADR%/100)), then §11.1 rounding. Hand paths use constructed forward bars (fixture CSVs end on the scan date).
- **Slippage:** `journal.slippage_bps` on market and stop fills only; T1 limit fills are not haircut.
- **Day-3:** `positions.sell_half_close_number` counts closes *after* the entry session (entry excluded). Signal on that close; fill at the next open.
- **Trail EMA / T2:** supplied on `AlertPlan` (`trail_ema`, `t2`). Simulation does not recompute EMAs (keeps core free of feature coupling).
- **Full pipeline `replay.py`:** only the PIT universe helper in core. Nightly/weekly orchestration stays for T12.
- **Local gates (2026-11-20):** 3110 passed, 2 skipped, 26 xfailed. ratio 2.87 overall / 3.30 money; line 98.13% / branch 94.44%; money 100/100. ruff, mypy, import-linter green. Mutation: money-module sources unchanged from T8; CI re-runs mutmut.

**2026-11-21 · T12**
- **Workflows:** `nightly.yml`, `preopen.yml`, `weekly.yml` with dual UTC crons (DST), `workflow_dispatch`, `state-writer` concurrency, state-branch checkout/commit.
- **Guards:** `scanner/app/schedule_guard.py` — ET slot match via `schedule.cron_match_window_minutes` (30); session-day for nightly/preopen/reconcile; Saturday for weekly; holidays skip.
- **Run keys / failure:** `run_keys.py` claims `state/run_keys/<job>/YYYY-MM-DD`; `failure_notice.py` formats `SCAN FAILED: <job> <reason>`.
- **Preopen:** expires PENDING approvals with `BrokerClock` (Alpaca `/v2/clock`); renewals via `core.execution.renew_entry` when proposed levels are stored; notices `⌛ EXPIRED` / `♻️ RENEWED`.
- **Nightly post:** calls `scanner.app.nightly_post` — stub until T10; manual dispatch defaults `force=true` and `use_test_chat=true` → `TELEGRAM_TEST_CHAT_ID`.
- **Not done in this PR:** full scan/allocation pipeline inside nightly (needs T10 message + tickets); weekly digest reading real reports; trader must click Actions → nightly → Run workflow to prove test-chat delivery.
- **Local gates (2026-11-21):** 3257 passed, 2 skipped, 26 xfailed before extra telegram_send tests. ratio 2.68 / money 3.39; line 95.85% / branch 90.80%; money 100/100. ruff, mypy, import-linter green. Mutation not re-run (money modules unchanged).

**2026-11-21 · T10↔T12 wire hotfix**
- Keep T10 `post_nightly(messages, dry_run=…)` (HTTP path for dry-run contract tests).
- Restore T12 `post_nightly_message(messenger=…, chat_id=…, session_day=…, config=…, render=…)` used by `scanner.app.nightly`.
- Without `render`, posts a dated placeholder so Actions can prove test-chat delivery before the full scan builds a `NightlyView`.

**2026-11-21 · T10 reviewer follow-up** (post-merge; [reviewer](f4d2b64d-d11e-4abd-b9f6-6be3c4741bdb) CHANGES REQUIRED → process docs)
- **Gates (CI #33):** ratio 2.78 / money 3.59; line 97.46% / branch 93.18%; money 100/100; mutmut **92.07%** (2764 killed / 238 survived / 3002).
- **Surviving mutants:** same class as T6/T8 money runs — equivalent comparisons inside `!=` guards (`>` vs `>=`), error-message / display strings the tests do not lock, and no-op paths already covered by status ≥ 400 or earlier returns. None change §13 stop math or share counts when the surrounding guard holds. Comment mirrored on PR #33.
- **§13 trail vs `half_sold`:** `evaluate_management` enables trail when `half_sold` **or** `t1_fired` the same night, selling only the remainder (`qty - qty//2`) while state still holds full qty. That matches §18 same-bar simulation (`test_same_night_t1_and_trail_sell_only_the_remainder`). Literal §13 table says “After the half is sold” — recorded as open question 32; code unchanged pending your call.
- **Snapshot mock:** still Q31 (trader wording OK required for TASKS Done-when).

## Open questions for the trader
31. **T10 nightly message mock (§16.1):** `tests/regression/snapshots/t10_nightly_message.html` is a proposed layout. Approve the wording/structure, or list edits, before treating the snapshot as locked.
32. **§13 trail same night as T1:** Keep allowing trail when `t1_fired` even if `half_sold` is still false (current code + §18 same-bar), or require `half_sold` only (literal table)?


1. **Earnings EP with no usable EPS estimate** (missing, or zero so the surprise % is undefined): what surprise_score? `scoring.ep_surprise_score_no_estimate` holds a **placeholder 3** (same as NEWS EPs) until you answer. Needed by T5/T6.
2. **`account.account_size`:** set it to your Alpaca paper starting equity if that isn't $100,000 (SPEC §26).
3. **Rename the local folder** to drop the trailing space (`heman-auto-trade ` → `heman-auto-trade`). Python drops the space from the editable install, so gate scripts need `PYTHONPATH=.` locally. Close Claude Code first, rename in Finder, then reopen.
4. **Market-cap freshness:** how old may a market cap be before the universe filter refreshes it? `data.market_cap_refresh_days` defaults to 7 days (Massive Ticker Overview, one call per eligible ticker).
5. **Base geometry ties (§8.1):** (a) if two bars share the highest high after L, H is the *earliest* one, so the base counts more sessions; (b) the base low excludes H's own bar. Both are my reading. Confirm, or say whether H should be the latest tie and whether H's low should count.
6. **Ties inside one pack (§10 step 1):** on an equal strategy rank between two strategies of the same pack, the strategy key decides (DEP beats EP2; BRK beats LBO/VCP). BRK over LBO matches §8.2. DEP over EP2 is only key order, so tell me if EP2 should win instead.
7. **LBO/VCP upper base bound (§8.2 rule 1, §8.3), non-blocking (test-author, T4):** H is the highest high of the last 65 sessions *including today*, so at most 64 sessions can follow H and the "65" in "31–65" / "15–65" can never be reached. T4 tests assert 31 and 64 (pass) and 30 (fail) only. Say whether the window should be 66 bars (so 65 is reachable) or the bound is simply 64 in practice.
8. **VCP details (§8.3):** (a) when two bars tie for a swing high/low, the zigzag uses the earliest one; (b) the final contraction's volume is averaged from its swing high to today, including any bounce after a confirmed low. Confirm, or say if (b) should stop at the final low.
9. **T4 readings to confirm (§8):** (a) FORMING = not a full setup, and for some strategy its run-up + base length pass with 1–2 of {contraction, dry-up, near-pivot} missing (BRK move+base; LBO base+prior return; VCP stage-2 + base); (b) LBO's T2 uses L = lowest low in the 126 sessions before H; (c) EARNINGS SOON = earnings today or within the next 10 sessions; (d) a ticket's expiry date = the next session (09:25 ET applied in T7); (e) EARNINGS SOON and LEADER tags also apply to VCP and LBO.
10. **T4 golden candidates:** TASKS T4 asks for ≥ 3 positive + 3 negative historical goldens per strategy from replay data. That needs the Actions secrets and a bootstrap first, so it is deferred. Do you accept T4 merging without them (goldens in a follow-up PR)? T5 goldens are deferred the same way.
11. **News-window clock (§7.2):** "the last 18h" names no clock, and core has no Clock. Tests anchor the window on the scan session's 16:00 America/New_York close (`as_of_ts`). Confirm, or name a different anchor. The EP2/DEP management tokens `ADR_SPLIT` and `DAY3_OR_T1` are the T4 tokens reused here; confirm they are the §13 names you want.
12. **Exposure-step tags (§10 step 3), T6:** HALF + Medium is `EXPOSURE` (tested). What tag should a HALF breakout outside the top sector third use, and what tag should DEFENSIVE use when the name is not a High EP2/DEP? Those rows are tested as Watch-only, not silently dropped. The tag string is not asserted.
13. **Breakout news floor (§9), T6:** negative news is 5 and EARNINGS SOON is −10. Is the catalyst component −5, or floored at 0 because the column says 0–30? Tests subtract 10 only where the result stays positive (20 − 10 and 15 − 10).
14. **Sleeve weights (§10 step 6), T6:** (a) Clamp once, then renormalize — which can push a weight back outside [sleeve_min, sleeve_max] — or repeat until the weights sum to 1 and stay inside the band? (b) If some PAPER strategies have ≥ 30 alerts and some have fewer, do all sleeves stay equal until every one has 30, or does each strategy switch on its own? (c) If every expectancy is ≤ 0, the proportions are 0/0. Tests only cover equal weights, and expectancy weights that already sit inside the band.
15. **Scarce budget or sleeve (§10 steps 5–6), T6:** when two eligible candidates each fit alone but not together, which one is considered first? Tests check the caps, and that a set which fits all at once is all ticketed. They do not name a winner.
16. **Brake clear (§11.2), T6:** the streak trigger and the month-to-date trigger are tested separately. If month-to-date P&L is still ≤ −5%, does one winning trade clear the whole brake? Does month start clear an intact losing streak, or only reset month-to-date P&L?
17. **DEP decay index (§9), T6:** session 5 is not decayed and session 6 is −2 (tested). QDEL's case file says 9 sessions since day 1. The aging example passes that 9 in as the session (−8). If day 1 is session 1, the scan date is session 10 and the decay is −10. Which index should scoring use?
18. **APPROVED → EXPIRED (T7, §12.2 vs §12.4):** the state list has only `PENDING → EXPIRED`. A renewed entry is `APPROVED`, and §12.4 expires approvals at 09:25 ET. Tests expire a `PENDING` approval from the Clock. They do not say whether an `APPROVED` approval can move to `EXPIRED`.
19. **Renewal past the cap (T7, §12.5):** the attempt after `renew_max_sessions` (3) is not a renewal. The spec does not say whether that night is a new `PENDING` approval or a refusal with no approval. Tests only assert it is not renewed.
20. **Budget and sleeve at revalidation (T7, §12.7 step 3):** `shares = min(ticket_shares, recomputed)` after recomputing §11.2 and §10.5–§10.6. Nightly allocation rejects a ticket that does not fit (`NO RISK ROOM` / `NO SLEEVE ROOM`) and does not trim shares. Tests keep the budget and the sleeve large enough not to bind, and they lock the §11.2 minimum only. They do not say whether a shortfall trims shares or rejects.
21. **Prices under $1 (T7, §11.1):** the spec states the Alpaca rule for prices ≥ $1 (≤ 2 decimals). Tests use prices ≥ $1 and `risk.price_tick`. They do not define a tick below $1.
22. **Several revalidation failures at once (T7, §12.7):** which reason is reported when more than one check fails? Tests fail one check at a time.
23. **Sub-cent level change (T7, §12.5):** "identical to the cent" is locked for numerically equal prices, including trailing zeros (`58.190` and `58.19`). A proposal that differs by less than one cent (for example `58.194` vs `58.19`) is not asserted.
24. **Alpaca JSON keys the spec does not name (T8, §2.1, §12.3).** Tests lock the Trading API names: entry `symbol`, `side=buy`, `qty` as a decimal string, `stop_price`, `limit_price`; OCO `take_profit.limit_price` and `stop_loss` with only `stop_price`; headers `APCA-API-KEY-ID` and `APCA-API-SECRET-KEY`; clock field `timestamp`, parsed to UTC. Confirm, or name different keys.
25. **Worker tap and command payload (T8, §12.2, §16.3).** Tests use callback data `approve:<approval_id>:<hex>`, HMAC-SHA256 of the approval id alone. Dispatch `client_payload` is `{approval_id, action, timestamp}` for a tap and `{text, chat_id}` for a slash command. Commands are checked with the webhook secret and `TELEGRAM_CHAT_ID` only (no HMAC). Does the worker also accept `TELEGRAM_TEST_CHAT_ID`?
26. **Re-placed stop order type (T8, §12.3).** After DELETE succeeds and the next POST fails, tests expect a later POST `type=stop`, `side=sell`, no `limit_price`, carrying the original qty and stop price. The spec says the original protection is re-placed and does not name that JSON type.
27. **smoke.yml weekly cron (T8, §3).** The table says weekly and manual, and names no cron. Tests require `workflow_dispatch` only.
28. **Day-3 close count (T11, §13 / §18.1).** Tests treat `sell_half_close_number` as closes *after* entry (entry day excluded). Confirm, or say entry is close #1 (so day-3 is the second session after entry).
29. **Journal vs money modules (T11, §20.1).** Journal does R and slippage math but is not in the SPEC money-module list. Left out of `money_modules` / mutmut so the gates contract stays exact. Say if it should be added in a SPEC revision.
30. **Trail EMA at entry (T11, §13).** Simulation takes `AlertPlan.trail_ema` as the fixed-at-entry value. Confirm the caller (weekly/replay job) freezes EMA9 or EMA21 on the entry session.

