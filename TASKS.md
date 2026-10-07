# TASKS.md — build plan (SPEC v4.3)

One PR per task. Each task cites SPEC sections. **"Done" = the task's criteria pass AND every SPEC §20.1 gate is green in CI.**

**Merge policy:**
- **AUTO:** the agent merges once CI is fully green and the reviewer subagent approves.
- **REVIEW:** the agent opens the PR and stops; the trader reviews and merges.

**Fixtures:** 15 named synthetic stocks are the regression baseline. The earlier `dry_run.py` is **not available**, so T0 builds them from scratch in `tests/fixtures/synthetic/` as deterministic daily-bar series, each designed to hit exactly one case:

| Stock | Designed case | Expected result |
|---|---|---|
| QBRK, QFAI | Clean breakouts | BRK alert |
| QERN | Clean breakout, earnings in 4 sessions | BRK alert, EARNINGS SOON, sorted last |
| QLSE | Loose, ~25%-deep base | Rejected (depth) → FORMING |
| QVOL | Tight base, volume above 50d average | Rejected (dry-up) |
| QMEG | Mega cap, ADR < 2% | Rejected (ADR) |
| QTHN | Perfect shape, $6 price | Rejected (universe) |
| QEXT | Base valid but close > 2×ADR above EMA9 | Rejected (not extended) |
| QNEG | Neglected stock, earnings gap +14%, 11× volume, beat + guidance raise | EP confirmed: NEGLECTED, BIG GROWTH, 9M |
| QHOT | Extended stock gaps but closes in bottom 25% of range | Tagged EXTENDED, fails hold |
| QSYM | No news, same-sector peer is an EP | SYMPATHY |
| QUNX | No news, no peer | UNEXPLAINED |
| QSML | 6% gap | Rejected (gap) |
| QDEL | Earnings EP, then tight 3%-deep base | DEP BASE READY |
| QFLD | Earnings EP, then closes below day-1 low | DEP FAILED |

Plus ≥ 60 random filler stocks that must produce **zero** alerts. Each fixture file documents its intended case and the hand-computed expected values. Once committed, fixtures and goldens are never edited; new ones may be ADDED. If a v4.3 rule flips an expected result, stop and report.

---

## T0 · Foundation · REVIEW
SPEC §2, §3, §20, §25
- Repo layout per §2.2: `pyproject.toml` (Python 3.11, uv), `config.yaml` with every threshold and setting named in the SPEC (incl. `strategies:` block per §6.2), ruff, mypy, pytest, hypothesis, pytest-socket, mutmut, import-linter.
- `ci.yml` enforcing **every** §20.1 gate, including a `scripts/test_ratio.py` that computes test LOC ÷ source LOC overall and for money modules.
- Build the synthetic fixtures above and `tests/regression/test_dry_run.py` asserting every expected result (xfail until T4/T5).
- `verify_apis.py` with every check in §25 item 1, run from `setup-verify-apis.yml`; results go to `state/verify_report.json` and the test chat.
- `setup-telegram-discover.yml`.
- Skeletons for `ports/` and the `Clock` port; event schema stub (§15).
- **Done when:**
  - CI passes on the skeleton
  - **a deliberately under-tested demo PR is blocked by the ratio gate**, and a mutant-surviving demo is blocked by the mutation gate (show both runs in the PR)
  - `setup-verify-apis` runs green with the trader's keys and reports the four Alpaca answers (OTO stop-limit, OCO, PATCH legs, after-hours queue) plus duplicate client_order_id behavior

## T1 · Data layer · AUTO
SPEC §2.1, §4, §5 (splits, short history, ticker changes)
- Massive and Finnhub adapters with retries/backoff; uptrend-CSV adapter; market calendar; Parquet cache on `state`; bootstrap workflow (~600 sessions); nightly incremental update; split back-adjustment; ticker+CIK keying; market cap.
- **Done when:**
  - contract tests cover every endpoint used, including error bodies and 429s
  - unit tests cover a 2:1 split (history halves, no fake crash), a holiday (no fetch), a rename (history preserved), the universe filter at each boundary ($10.00/$9.99, $20M, $300M), and excluded security types
  - a live smoke test is skipped without keys

## T2 · Features · AUTO
SPEC §5
- Features table (one row per ticker per day): ADR%, Range% windows, EMAs with warm-up flags, volume averages, RS score + rank, LEADER, sector + sector RS thirds, cap tag, base geometry helpers, neglect signals.
- Market rows: breadth50, exposure level, index trend, uptrend ratio + `BREADTH DISAGREE`.
- **Done when:**
  - every metric has a hand-computed test
  - ADV excludes today
  - EMA matches a hand-computed series and pandas `ewm(span=n, adjust=False)` after seeding (property test over random series)
  - short-history rules are tested
  - breadth50 is hand-computed on a 10-stock universe incl. a < 50-session stock
  - level boundaries are tested at exactly 30% and 50%
  - index trend tested incl. "both rising"
  - `BREADTH DISAGREE` tested at both thresholds, plus uptrend n/a

## T3 · Strategy plugin framework · REVIEW
SPEC §6
- Plugin interface, registry, lifecycle states from config, SHADOW handling (journal-only), feeder-list type, conflict resolution hook (one ticket per ticker by strategy rank).
- **Done when:**
  - a dummy plugin can be added with zero changes outside its folder and config (proved by a test that adds one in a fixture)
  - SHADOW alerts never produce tickets or allocation (property test)
  - PARKED plugins don't run
  - unknown states fail at startup

## T4 · Base Breakout plugins · AUTO
SPEC §8, §9
- BRK, LBO, VCP (incl. zigzag), FORMING, MOVERS, triggered check, checklist and score inputs.
- **Done when:**
  - QBRK, QFAI, QERN alert (QERN tagged EARNINGS SOON, sorted last); QLSE, QVOL, QMEG, QTHN, QEXT rejected for the right reasons
  - not-extended passes at exactly 2 × ADR% and fails just above; EARNINGS SOON in at 10 sessions, out at 11
  - LBO: 45-session 22% base near highs alerts; 40%-below-high base rejected; a stock meeting both BRK and LBO is reported once as BRK
  - VCP: 18→9→4% with final volume 0.35× alerts with the correct pivot; 18→15→12% rejected; below-EMA200 rejected; zigzag unit tests
  - FORMING/MOVERS per §8.4 incl. max 5 and the `MOVER` tag
  - **the agent proposes ≥ 3 positive + 3 negative golden candidates per strategy from replay data, as tickers + dates with charts, for the trader to confirm** (confirmed goldens are added in a follow-up PR)

## T5 · Catalyst plugins · AUTO
SPEC §7
- EP detection, Finnhub earnings mapping (AMC T−1 / BMO T), 8-K Item 2.02 fallback, news/8-K matching, Claude classifier (strict JSON, schema-validated, temperature 0), tags, EP2 and DEP entries with 15-session tracking.
- **Done when:**
  - QNEG confirmed with NEGLECTED + BIG GROWTH + 9M; QHOT fails hold; QSYM → SYMPATHY; QUNX → UNEXPLAINED; QSML rejected
  - Finnhub failure → `VIA 8-K` path tested; both sources failing → CATALYST UNVERIFIED (never dropped)
  - classifier failure → `unclassified`, never drops an alert
  - QDEL → BASE READY; QFLD → FAILED; 15-session expiry; EP2 valid one session
  - golden candidates proposed as in T4

## T6 · Scoring and allocation · REVIEW
SPEC §9, §10, §11.2–§11.4
- Checklist ✅/⚠️, confidence, labels, history line; allocation steps 1–8; risk budget; sleeves; tiers; sizing; brake; targets.
- **Done when:**
  - sizing reference ticket (pure math, independent of fixtures): pivot 58.18, stop-loss 55.52, limit 59.52, H − L = 23.14, $100k, 0.5% FULL → 125 shares, T1 63.50, T2 69.75, R:R 4.3
  - HALF halves and DEFENSIVE quarters risk; brake halves again with the 0.125% floor
  - every §11.4 invariant is property-tested
  - allocation never exceeds the risk budget or any sleeve (property test over random candidate sets)
  - one-ticket-per-ticker by strategy rank (both before and after 30 alerts)
  - sector cap; `max_new_entries` with 1 per sector; `max_tickets_shown`
  - every Watch-only reason tag reachable and tested
  - confidence values hand-computed from the synthetic fixtures (documented in each fixture), incl. at least one High EP, one High breakout blocked to Tier 2 by the sector rule, and a DEP aged into Medium

## T7 · Execution core · REVIEW
SPEC §11.1, §12 (pure parts)
- Rounding, approval state machine, plan steps a/a′/b/c as order intents, action intents, expiry, auto-renew, idempotency keys, re-validation logic. No adapters.
- **Done when:**
  - rounding direction is proven per price type (property tests)
  - the approval state machine is stateful-tested (no illegal transitions, no double submit)
  - expiry uses the Clock port; renewal only with identical levels, max 3, never EP2
  - idempotency: same inputs → same ID, any field change → new ID
  - re-validation never increases shares (property test); each reject reason is tested

## T8 · Alpaca adapter + Worker · REVIEW
SPEC §2.1, §12.1–§12.3, §16.3, §22
- `adapters/alpaca_paper.py`: paper guard, OTO, fallback, OCO split, PATCH, cancel, market sell, broker clock.
- `worker/` (TypeScript): webhook secret check, chat-ID check, HMAC check, instant answer, `repository_dispatch`, commands.
- `approve.yml`; `setup-deploy-worker.yml`; `setup-set-webhook.yml`.
- **Done when:**
  - the paper guard refuses a non-paper account
  - contract tests cover every broker call incl. rejects and the fallback path
  - protection is restored after a failure following a cancel (scenario test)
  - a duplicate client_order_id is treated as success
  - forged taps (wrong chat, bad HMAC, missing secret header) are rejected (Worker tests)
  - `smoke.yml` passes against paper
  - an end-to-end dispatch test in the test chat: tap → `⏳` → `✅ PLACED`

## T9 · Reconciliation + event log · REVIEW
SPEC §14, §15, §21 (dead-man's switch)
- Reconcile job, split-protection trigger, mismatch blocking, the single auto-repair, the append-only event store, `/log`, redaction, the Worker dead-man cron.
- **Done when:**
  - stateful tests: any sequence of fills, partial fills, cancels and T1 fills ends with working sell qty = position qty, or `RECONCILE MISMATCH` raised
  - entries are blocked while a mismatch is open
  - a missing stop is re-placed at the recorded price
  - an event-write failure aborts the action
  - secrets never appear in events (property test)
  - the dead-man alert fires when the report is missing and stays quiet on holidays

## T10 · Telegram message, report JSON, position management · REVIEW
SPEC §13, §16
- The nightly message per §16.1 with buttons, notifications per §16.2, report JSON, management rules and their action/approval mapping.
- **Done when:**
  - a **rendered mock is approved by the trader** and locked as a snapshot
  - the 4,096-character overflow to "More" is tested
  - report JSON validates against a versioned schema
  - the management state machine covers raise stop, T1 auto path, day-3 sell-half, trail split (ADR 6.0% → EMA9, 5.9% → EMA21), exit before earnings
  - dry-run mode posts to the test chat

## T11 · Journal, replay, weekly digest, verdicts · AUTO
SPEC §18, §19
- Simulation matching §18.1 exactly, slippage haircut, actual-trade results, point-in-time replay, weekly digest, promotion and kill verdicts incl. the ≥ 10-strategy out-of-sample rule, TradingView export, events.csv/trades.csv.
- **Done when:**
  - the simulation matches hand-computed trade results for QBRK and QFAI fixtures within rounding
  - the worst-case same-bar rule is tested
  - simulation and the execution plan agree on a scenario suite (same trades → same fills before haircut)
  - verdicts are tested on synthetic journals (keep / FULL only / park / promote / out-of-sample hold)

## T12 · Workflows and reliability · REVIEW
SPEC §3, §21
- All workflows, DST/holiday guards, the `state-writer` concurrency group, run keys, failure notices, preopen renewals and expiries.
- **Done when:**
  - DST and holiday guard tests pass
  - a workflow lint test asserts every state-writing workflow uses the concurrency group
  - a manual `workflow_dispatch` of the nightly job posts to the test chat
  - preopen expires at 09:25 ET by the broker clock

**After T12:** 12-month replay → the trader reviews 20 random alerts as charts → paper phase (SPEC §19).

## T13 · Claude digest tasks · TRADER (in the Claude app, not the repo)
SPEC §17
- Create the L2 and L3 scheduled tasks with the §17 prompts, pointed at the `state` branch.
- **Done when:** each runs once on a real report within its line limit, and L2 replies "No report tonight" on a holiday.
