# Momentum Scanner — SPEC v4.3

**Status:** v4.3 · 2026-09-30. **Single source of truth** for the whole system: strategy rules, market regime, allocation, execution, logging, testing, setup and the manual TradingView layer. No other document defines rules. `TASKS.md` is the build order. `CLAUDE.md` holds standing orders for the build agent. `SETUP.md` covers accounts and secrets.

**Monthly cost:** Massive Stocks Starter $29 + Claude API ≈ $1–3 = **≈ $31**. Free: Finnhub, Alpaca paper, GitHub Actions (private repo), Cloudflare Workers, Telegram. The Claude digest tasks (§17) run on the Claude plan, not the API budget.

**v4.3 changes (from v4.1):**
- Approval-gated **Alpaca paper execution** (§12), with exact execution math (§11) and broker reconciliation (§14)
- **Strategy plugin model** with lifecycle states and unlimited SHADOW strategies (§6)
- **Risk-budget allocation** across strategies (§10)
- **Append-only event log** (§15)
- **Cloudflare Worker** for instant Telegram taps and a dead-man's switch (§2, §16)
- **Ports-and-adapters architecture** (§2.2)
- **Testing standard** with enforced gates (§20)
- **All-cloud setup** with no local install (§2, SETUP.md)
- Fixes:
  - T1 half-sell is placed as a resting order with the entry plan (§12.3)
  - workflow concurrency group (§21)
  - dead-man's switch (§21)
  - slippage haircut (§18)
  - approval auto-renew (§12.5)
  - point-in-time replay universe (§18.3)
  - catalyst fallback (§7.2)
  - uptrend-ratio cross-check (§5)
  - instant `/halt` (§16)
  - PDT note for live (§24)

---

## 1. Goal and constraints

Low-touch, automated swing trading of long-only momentum setups. Automation does the scanning, ranking, sizing, order preparation, paper execution, exit management and journaling. The trader does the final chart check and **approves every order action with one tap**.

| Constraint | Rule |
|---|---|
| Instrument | Shares only. No options. |
| Style | Swing, Kullamägi / Martin Luk / Bonde. Hold days to weeks. |
| Screen time | No intraday watching. One nightly Telegram message (~15 min), plus fill notifications. |
| Execution | Orders are placed, modified or cancelled **only in the Alpaca paper account and only after the trader taps Approve** on that action. Exception: protective orders that are part of an approved entry plan (§12.3). Live trading has **no code path** in v1. |
| AI | Only where judgment is needed (catalyst text, digests). Never for arithmetic, levels, sizing or order decisions. |
| Liquidity floor | Price ≥ $10, ADV$ ≥ $20M, market cap ≥ $300M (§4). |

---

## 2. Architecture

### 2.1 Components
| Layer | Choice |
|---|---|
| Runtime | GitHub Actions (scheduled + event-triggered), Python 3.11+, **private repo** (`heman_scan_auto`). Private, because public repos auto-disable schedules after 60 days without activity, and state holds positions |
| Market data | Massive (formerly Polygon.io) **Stocks Starter**. Used: Daily Market Summary (whole market per day), Ticker Overview (incl. market cap), Splits, Ticker Events (renames), Float, News (with per-ticker sentiment), 8-K Text and 8-K Disclosures, Single Ticker Snapshot (15-min delayed). **Not used:** Massive financials (paid add-on) |
| Earnings and growth | Finnhub free tier: earnings calendar (date, BMO/AMC, EPS and revenue actual vs. estimate) and basic financials (quarterly YoY growth) |
| Breadth cross-check | The public uptrend-ratio CSV read by the tradermonty `uptrend-analyzer` skill (URL from that skill's script). Display only |
| Classification | Anthropic API (Claude), strict JSON, temperature 0, only for news/8-K text |
| Execution | Alpaca **paper** Trading API (`https://paper-api.alpaca.markets`, hard-coded) |
| Tap handling | **Cloudflare Worker** (free tier): Telegram webhook → verify → instant reply → `repository_dispatch` to GitHub. Never touches the broker or money logic |
| Digests | Claude scheduled tasks (§17), read-only on the `state` branch |
| Messages | Telegram bot, two chats: main and test |
| State | `state` branch committed by workflows: cache, tracking, positions, approvals, event log, journal, nightly reports |
| Market calendar | `pandas_market_calendars`; broker clock (`GET /v2/clock`) is authoritative for execution timing |
| Config | Every threshold, account, risk and strategy-state setting in `config.yaml` |

### 2.2 Code layout: ports and adapters
```
scanner/
  core/                  # PURE: no network, no clock, no filesystem; deterministic
    features/            # ADR, ranges, EMAs, RS, LEADER, breadth50, exposure level, index trend
    strategies/          # plugin interface + registry (§6)
      catalyst/          # ep_detect.py, catalyst_rules.py, ep2.py, dep.py
      breakout/          # brk.py, vcp.py, lbo.py
      feeders/           # forming.py, movers.py
    scoring/             # checklist, confidence, tiers
    allocation/          # conflicts, risk budget, sleeves, eligibility (§10)
    risk/                # rounding, sizing, invariants, targets (§11)
    positions/           # management rules + state machine (§13)
    execution/           # approvals, order intents, idempotency, re-validation (§12)
    journal/             # simulation, R math, digest stats, promotion/kill verdicts (§18–§19)
    events/              # event types and schema (§15)
  ports/                 # Protocols: MarketData, Earnings, Breadth, Broker, Messenger, StateStore, Clock, Classifier
  adapters/              # massive.py, finnhub.py, uptrend_csv.py, alpaca_paper.py, telegram.py,
                         # state_git.py, anthropic_classifier.py, system_clock.py
  app/                   # job orchestration only: nightly, approve, preopen, reconcile, weekly, bootstrap, setup
  config.yaml
worker/                  # Cloudflare Worker (TypeScript): webhook, verify, dispatch, dead-man cron
tests/                   # unit/, property/, stateful/, scenario/, contract/, golden/, regression/, fixtures/
.github/workflows/       # see §3
```
**Dependency rule:** `core` imports only the standard library, pandas/numpy and `ports`. It never imports `adapters` or `app`. Enforced by `import-linter` in CI. All time comes from the `Clock` port.

**Order intents:** core produces immutable, validated `OrderIntent` objects. Only `adapters/alpaca_paper.py` turns them into HTTP payloads, and every payload is schema-validated before sending.

### 2.3 Secrets
GitHub Actions secrets and Cloudflare Worker secrets. Names and setup in SETUP.md. Never in code, config, logs or messages. The event log redacts anything matching a secret value.

---

## 3. Schedule and workflows
Cron times are UTC with both DST variants. Code guards on US/Eastern time and trading days. MT = trader's local time.

| Workflow | Trigger | ET | MT | Does |
|---|---|---|---|---|
| `reconcile.yml` | cron, plus after `approve.yml` submits | 16:30 | 14:30 | §14 |
| `nightly.yml` | cron | 18:00 | 16:00 | §4–§13, §16 message, report JSON |
| `approve.yml` | `repository_dispatch` from the Worker | on tap | on tap | §12.2: validate → submit → reply |
| `preopen.yml` | cron | 08:30, 09:00 | 06:30, 07:00 | Renewals (§12.5), expiries at 09:25 ET, missed submissions |
| `weekly.yml` | cron | Sat 10:00 | Sat 08:00 | §18 digest, promotion/kill verdicts, TradingView export |
| `bootstrap.yml` | manual | — | — | ~600 sessions of history (EMA200 warm-up) |
| `setup-*.yml` | manual | — | — | §25: verify APIs, discover chat IDs, deploy Worker, set webhook |
| `smoke.yml` | weekly + manual | — | — | Paper smoke test (§20.2) |
| `ci.yml` | every PR | — | — | Tests and all §20 gates |
| Worker cron | Cloudflare | 19:00 | 17:00 | Dead-man's switch (§21) |
| L2 digest | Claude task | ~19:00 | ~17:00 | §17 |
| L3 review | Claude task | Sat ~11:00 | Sat ~09:00 | §17 |

All workflows that write state share `concurrency: { group: state-writer, cancel-in-progress: false }` (§21).

---

## 4. Universe
- US common stocks on NYSE, Nasdaq, NYSE American; ADRs included. Excludes ETFs, OTC, warrants, units, rights, preferreds.
- Prior close ≥ **$10**; ADV$ ≥ **$20M**; market cap ≥ **$300M** (config `min_price`, `min_adv_dollars`, `min_market_cap`).

---

## 5. Definitions (as of the scan date; no look-ahead)
- **ADV** = mean share volume over the **prior 20 sessions, excluding today**. **ADV$** = same for close × volume.
- **Range%** = `high / low − 1`, always percent, never dollars.
- **ADR%** = mean Range% over 20 sessions × 100.
- **RS score** = `0.4·r63 + 0.2·r126 + 0.2·r189 + 0.2·r252` (rN = % return over N sessions). **RS rank** = percentile 1–99 within the universe.
- **EMAs** only, periods **9, 21, 50, 150, 200** (config `ema_periods`):
  - `EMA_n = close × k + EMA_prev × (1 − k)`, `k = 2/(n+1)`, seeded with the SMA of the first n closes.
  - Valid after 3 × n sessions. A stock with fewer uses the EMA only if ≥ n sessions exist, flagged `SHORT EMA`.
- **Rising** = today's value > its value 5 sessions ago, unless a rule says otherwise.
- **LEADER** = percentile rank ≥ **98** on the 21-, 63- or 126-session return. The tag lists the qualifying windows, e.g. `LEADER 1M·3M`.
- **breadth50** = % of today's universe with close > EMA50, counting only stocks with ≥ 50 sessions of history.
- **Exposure level:**

  | breadth50 | Level | Risk multiplier |
  |---|---|---|
  | > `breadth_full` (50%) | FULL | 1.0 |
  | `breadth_half`–`breadth_full` (30–50%) | HALF | 0.5 |
  | < `breadth_half` (30%) | DEFENSIVE | 0.25 |

- **Uptrend cross-check:** the latest uptrend ratio from the public CSV (§2.1). Header flag `BREADTH DISAGREE` when the level is FULL and uptrend ratio < `uptrend_low` (15%), or the level is DEFENSIVE and uptrend ratio > `uptrend_high` (35%). Display only; it never sizes. If the CSV is unavailable, show `uptrend n/a`.
- **Index trend** = `UP` if QQQ EMA9 > QQQ EMA21 and both are rising, else `DOWN`. Display and confidence only.
- **Splits:** each night, back-adjust every cached bar for any ticker with a new split.
- **Short history:** RS needs 252 sessions. With 63–251 sessions, use the available terms reweighted to sum to 1. Under 63 sessions: no RS rank (excluded from breakouts, allowed for EP detection).
- **Ticker changes:** key the cache on ticker + CIK.
- **Sector** = SIC → sector table. **Sector RS** = median RS score of the sector's universe members, ranked into thirds nightly. **Cap tag** = SMALL < $2B, MID $2–10B, LARGE > $10B.

---

## 6. Strategy plugin model

### 6.1 Interface
Every strategy is an independent plugin in `core/strategies/` implementing:

| Method | Returns |
|---|---|
| `detect(features, context) → [Candidate]` | Stocks that qualify tonight |
| `levels(candidate) → Levels` | Pivot/trigger, stop-loss, T1, T2, expiry |
| `checklist(candidate) → [CheckItem]` | Each rule: actual value, threshold, ✅/⚠️ |
| `score_inputs(candidate) → ScoreInputs` | Inputs for §9 confidence |
| `management_profile() → Profile` | Trail EMA rule, sell-half rule, renewable (yes/no), max sessions |

Plus metadata: `code` (e.g. `BRK`), `pack` label (display grouping only), `version`.

### 6.2 Registry and lifecycle states
`config.yaml`:
```yaml
strategies:
  catalyst.ep2:  {state: PAPER}
  catalyst.dep:  {state: PAPER}
  breakout.brk:  {state: PAPER}
  breakout.vcp:  {state: SHADOW}
  breakout.lbo:  {state: SHADOW}
```

| State | Behavior |
|---|---|
| **SHADOW** | Runs nightly. Every alert is journaled and simulated. No tickets, no allocation, no message rows (a weekly count only). **Unlimited** number of SHADOW strategies |
| **PAPER** | Full tickets, allocation (§10), paper execution on approval |
| **LIVE** | Reserved. No code path in v1 |
| **PARKED** | Not run. Journal history kept |

- **State changes are made only by the trader editing `config.yaml`.** The weekly digest and L3 recommend changes (§19); the system never changes a state itself.
- **Adding a strategy** = a new plugin folder + its tests and goldens (§20) + a config entry starting in `SHADOW`. No changes to core allocation, risk, execution or journal code.
- **Feeder lists** (FORMING, MOVERS) are display-only plugins with no tickets and no state.

---

## 7. Catalyst strategies (pack: Catalyst)

### 7.1 EP detection (nightly, gap day = day 1)
All required:
1. **Gap** = `open / prev_close − 1` ≥ **8%**
2. **Hold** = close ≥ prev_close × 1.05, and `(close − low)/(high − low)` ≥ 0.5
3. **Volume** ≥ **9M shares** or ≥ **3 × ADV** (tag `9M` if the share test passes)
4. **Catalyst** matched as EARNINGS or NEWS (§7.2)

### 7.2 Catalyst matching (first match wins)
1. **EARNINGS:** Finnhub shows a report after close on T−1 or before open on T. Beat/miss is computed from actual vs. estimate in code. Guidance comes from the classifier on the 8-K or press-release text.
   - **Fallback:** if the Finnhub call fails or has no entry, a Massive 8-K with Item 2.02 (Results of Operations) since the prior close counts as EARNINGS, tagged `VIA 8-K`.
2. **NEWS:** a Massive 8-K disclosure since the prior close (category used directly), or a news headline in the last 18h. Claude labels the type (guidance, fda, contract, m_and_a, analyst, other) and extracts numbers only if stated in the text.
3. **SYMPATHY:** no news, but a same-sector stock is an EARNINGS/NEWS EP today. Listed, not tracked.
4. **UNEXPLAINED:** nothing found. Listed, not tracked.
5. **CATALYST UNVERIFIED:** a data source failed, so a catalyst could not be checked. Listed in Watch only with the failing source named; never silently dropped.

**Tags:**
- `BIG GROWTH`: EPS YoY ≥ **100%** or revenue YoY ≥ **25%**
- `NEGLECTED`: ≥ 2 of 3, measured before the gap:
  - 126-session return between −30% and +20%
  - no session in the prior 60 with volume > 2× ADV
  - close < EMA50, or EMA50 < EMA200 (skipped if EMA200 is unavailable; then 2 of the remaining 2)
- `EXTENDED`: 63-session return before the gap > +50%

### 7.3 EP2: Day-2 entry
Trigger = day-1 high; stop-loss = day-1 low; `WIDE STOP` tag if the distance is > **10%**. Valid for the next session only (not renewable).

### 7.4 DEP: Delayed entry
Track confirmed EARNINGS/NEWS EPs for **15 sessions**; drop on any close below the day-1 low.

**BASE READY** when all hold:
- ≥ 3 sessions since day 1
- base = bars since the highest close after day 1, depth `(base_high − base_low)/base_high` ≤ **15%**
- mean Range% over the last 3 sessions < **0.7 ×** mean Range% from day 1 through the post-gap high
- close < base high

Pivot = base high; stop-loss = `max(today_low, pivot × (1 − ADR%))`. Renewable (§12.5).

---

## 8. Base breakout strategies (pack: Base Breakout)

### 8.1 BRK: Momentum breakout
All required:
1. **Move:** L = lowest low in the last 60 sessions, H = highest high after L; `H/L − 1` ≥ **30%**
2. **Base:** 5–30 sessions since H
3. **Depth:** `(base_high − base_low)/base_high` ≤ **20%**
4. **Contraction:** mean Range% over 5 sessions < **0.7 ×** mean Range% over 20
5. **Trend:** close > EMA9 or EMA21, and EMA21 rising
6. **Dry-up:** mean volume over 5 sessions < mean volume over 50
7. **ADR%** ≥ **4**
8. **RS rank** ≥ **70**
9. **Near pivot:** `pivot × (1 − 1.5 × ADR%) ≤ close < pivot`
10. **Not extended:** `close / EMA9 − 1` ≤ **2 × ADR%** (`max_ext_adr`)

Pivot = base high; stop-loss = `max(today_low, pivot × (1 − ADR%))`. Tag `EARNINGS SOON` if earnings are within **10 sessions** (`earnings_soon_sessions`). Renewable.

### 8.2 LBO: Long-base breakout
All required:
1. 31–65 sessions since base high H (H = highest high in the last 65 sessions)
2. Depth ≤ **30%**
3. close ≥ 0.85 × 52-week high
4. 126-session return measured at H ≥ **30%**
5. Same as BRK rules 4–10

Levels and tags as BRK. Renewable.

### 8.3 VCP: Volatility contraction
**Stage 2 trend:**
1. close > EMA50 > EMA150 > EMA200, and EMA200 > EMA200 twenty sessions ago
2. close ≥ 1.30 × 52-week low and ≥ 0.75 × 52-week high
3. RS rank ≥ 70; ADR% ≥ 3

**Contraction geometry** (inside the base, 15–65 sessions from base high H):

4. Swing points from a percent zigzag, minimum swing = max(3%, 1 × ADR%)
5. **2–4 contractions**, each depth ≤ **0.75 ×** the previous one
6. First ≤ **35%**; final ≤ **10%**
7. Final-contraction mean volume < **0.6 ×** 50-session mean
8. Near pivot and not extended, as BRK rules 9–10

**Levels:**
- pivot = high of the final contraction
- stop-loss = low of the final contraction, capped at 8% below pivot (`VCP WIDE` if the cap binds)
- T2 = pivot + 0.5 × (H − L), where L = lowest low in the 126 sessions before H

Reported: contraction depths (e.g. `18→9→4%`), final volume ratio, sessions in base. Renewable.

### 8.4 Feeder lists (no tickets)
- **FORMING:** passes the run-up and base-length rules of any breakout strategy but fails **one or two** of contraction, dry-up, near-pivot.
  - Reported: days in base, depth, tightening ratio, volume ratio, % below pivot, and what's missing (e.g. "needs tighter range: 0.84 vs 0.70").
  - Tag `MOVER` if it was on MOVERS in the last 20 sessions.
  - Ranked by fewest missing rules, then tightness. Max 5.
- **MOVERS:** day change ≥ **4%**, volume ≥ **2 × ADV**, RS rank ≥ 70, not an EP today. Ranked by RS. Max 5 in the message; all go to the weekly export.
- **Triggered check:** each night, previous pivots are compared with today's high and marked TRIGGERED.

---

## 9. Checklist, news and confidence
Rule-based; no AI in the arithmetic. **Not a probability of profit.** It ranks candidates consistently so the journal can test it.

**Checklist:** every rule passed, with actual value and threshold.
- ✅ = pass with margin
- ⚠️ = passed within 10% of the threshold
- ❌ never appears (a failed rule means no candidate)

**News line:** Massive news over the last 7 days (EP: since prior close). The top item is summarized by Claude in ≤ 12 words, with source, age and sentiment. "No news in 7 days" is shown explicitly.

**Confidence (0–100):**

| Component | Points | How |
|---|---|---|
| Setup quality | 0–40 | 40 × mean of checklist items (✅ = 1, ⚠️ = 0.5) |
| Catalyst / news | 0–30 | **EP:** 4 × surprise_score (1–5) + 5 if guidance raised + 5 if BIG GROWTH (max 30). **Breakouts:** positive news 7d = 20, none/neutral = 15, negative = 5; −10 if EARNINGS SOON |
| Market | 0–20 | Index trend UP 10 (DOWN 0) + sector RS top third 10 / middle 5 / bottom 0 |
| Risk | 0–10 | stop distance ≤ 5% = 10, ≤ 8% = 5, else 0 |
| Adjustments | | +10 LEADER (breakouts only); DEP −2 per session after day 5; cap 100 |

**Labels:** High ≥ 75 · Medium 55–74 · Low < 55. Shown as `checks n/n · conf NN`.

**History line** (after ≥ 30 journaled alerts for that strategy and label): "Similar: 9 of 22 reached 2R (41%), median best 2.1R."

---

## 10. Allocation: which candidates become tickets
Applied nightly to PAPER-strategy candidates, in this order. Every candidate that doesn't get a ticket is shown in Watch only with its reason tag; none are silently dropped.

1. **One ticket per ticker.** If several strategies flag the same ticker, the one with the higher **strategy rank** wins: higher journaled expectancy once both have ≥ 30 alerts, otherwise higher confidence. The others are listed as tags.
2. **Blocking tags → Watch only:** Low confidence, EARNINGS SOON, SYMPATHY, UNEXPLAINED, CATALYST UNVERIFIED, already holding the ticker.
3. **Exposure-level eligibility:**

   | Level | Rule |
   |---|---|
   | FULL | No change |
   | HALF | Medium → Watch only (`EXPOSURE`). Breakouts need sector RS in the top third |
   | DEFENSIVE | Only EP2/DEP with High confidence stay eligible; breakouts → Watch only |

4. **Sector cap:** at most `max_positions_per_sector` (2) open + pending per sector → `SECTOR FULL`.
5. **Risk budget:**
   - `open_risk` = Σ over positions of `max(0, (avg_entry − current_stop) × qty)` + Σ over working or approved-not-filled entries of `(limit − stop_loss) × shares`
   - `risk_budget` = `equity × max_open_risk_pct (4%) × level multiplier`
   - A ticket is allowed only if `open_risk + ticket_risk ≤ risk_budget`, else `NO RISK ROOM`.
6. **Strategy sleeves:**
   - Each PAPER strategy s gets `sleeve_s = risk_budget × w_s`. Equal weights until a strategy has ≥ 30 journaled alerts.
   - After that, `w_s ∝ max(expectancy_s, 0)`, clamped to [`sleeve_min` 0.15, `sleeve_max` 0.50] and renormalized.
   - A ticket must fit its strategy's sleeve → else `NO SLEEVE ROOM`. No borrowing in v1 (`sleeve_borrow: false`).
7. **Tiers:**
   - **FOCUS** = up to `max_new_entries` (2) per session, High confidence, at most 1 per sector, ordered by strategy rank then confidence
   - **Tier 2** = further eligible tickets, up to `max_tickets_shown` (4) in total
   - Beyond that → Watch only (`NO SLOT`)
8. **Position cap and exposure cap** are enforced in sizing (§11.2).

---

## 11. Order tickets and execution math
Pure functions in `core/risk/`. All money is `decimal.Decimal`; no float may reach `core/risk` or an order payload (tested).

### 11.1 Price rounding (Alpaca: ≤ 2 decimals for prices ≥ $1)
Direction is chosen so rounding can never increase risk:

| Price | Rounding |
|---|---|
| Buy stop (pivot/trigger) | **up** to $0.01 |
| Limit = `pivot × (1 + limit_adr_mult × ADR%)` (default 0.5) | **down** |
| Stop-loss | **up** |
| T1 sell limit | **up** |
| Breakeven stop | **up** to the nearest cent ≥ average fill |

After rounding: `stop_loss < buy_stop ≤ limit` and `buy_stop − stop_loss ≥ $0.01`. Otherwise reject with `INVALID LEVELS`.

### 11.2 Size
```
risk_pct       = max(0.125%, 0.5% × level_multiplier × brake_multiplier)
risk_dollars   = equity × risk_pct
per_share_risk = limit − stop_loss                   # worst-case fill
shares_risk    = floor(risk_dollars / per_share_risk)
shares_cap     = floor(0.20 × equity / limit)         # position cap
shares_room    = floor((equity − open_exposure) / limit)   # exposure cap 100%
shares_bp      = floor(buying_power / limit)
shares         = min(shares_risk, shares_cap, shares_room, shares_bp)
```
- **Drawdown brake:** `brake_multiplier = 0.5` after 3 consecutive losing closed trades or month-to-date P&L ≤ −5%. Clears after a winning trade or at month start.
- `shares = 0` → no ticket, tagged `TOO SMALL` / `NO ROOM` / `NO BP`. The ticket shows which constraint was binding.

### 11.3 Targets and R
- Planning `R = buy_stop − stop_loss`. Realized `R_real = avg_fill − stop_loss`.
- **Ticket preview:** `T1 = buy_stop + 2 × R`. **After the fill**, it is recomputed as `T1 = avg_fill + 2 × R_real` (rounded up), and that value is used for the resting T1 order.
- **T2, breakouts** = pivot + 0.5 × (H − L). **T2, EP** = trigger + (day-1 high − prior close).
- `R:R = (T2 − pivot)/(pivot − stop_loss)`, one decimal.
- Trade result in R = `(exit_value − entry_value) / (entry_qty × R_real)`, partial exits weighted by quantity.

### 11.4 Invariants (property-tested, §20)
1. `shares × (limit − stop_loss) ≤ equity × risk_pct`
2. `shares × limit ≤ 0.20 × equity`
3. `open_exposure + shares × limit ≤ equity`
4. `open_risk + ticket_risk ≤ risk_budget`, and the ticket fits its sleeve
5. `shares` is a non-negative integer
6. `stop_loss < buy_stop ≤ limit`, all on the $0.01 grid
7. Monotonicity: larger risk_pct never gives fewer shares; a wider stop never gives more shares
8. Working sell quantity across all open sell orders for a ticker = position quantity (after every action)

---

## 12. Execution: approval-gated paper trading

### 12.1 Principles
1. Nothing reaches the broker without an approval, except protective orders inside an approved plan (§12.3).
2. **Paper only:** the base URL is a constant. On every run the adapter calls `GET /v2/account` and refuses to proceed unless it is the paper account.
3. **Idempotent:** deterministic `client_order_id` (§12.6).
4. **Fail closed:** any validation failure, stale approval, broker error or open reconcile mismatch → no order, plus a Telegram notice with the reason.
5. **Re-validate at execution:** shares may go down at execution, never up.

### 12.2 Approval flow
1. The nightly job stores each ticket and position action as a **pending approval** with a unique `approval_id`.
2. Telegram buttons carry `approval_id` + HMAC-SHA256 signature (`APPROVAL_HMAC_SECRET`).
3. **Worker:**
   - verifies the Telegram webhook secret header, the sender's chat ID and the HMAC
   - answers the tap instantly (`⏳ Approved — sending…`)
   - fires `repository_dispatch` (`event_type: approval`) with `approval_id`, action and timestamp
4. **`approve.yml`:** checks the approval is `PENDING` and not expired (broker clock) → re-validation (§12.7) → broker call (§12.3) → reply `✅ PLACED` / `❌ REJECTED: <reason>` / `⌛ EXPIRED`.
5. **States:** `PENDING → APPROVED → SUBMITTED → (ACCEPTED | REJECTED)`, `PENDING → SKIPPED`, `PENDING → EXPIRED`. Every transition is an event (§15).

### 12.3 Approved entry plan → broker orders
Approving an entry approves the **whole plan**: entry, stop-loss, T1 half-sell and the breakeven move. Each step below runs automatically, and each is an event.

| Step | When | Broker action |
|---|---|---|
| **a. Entry** | On approval | `POST /v2/orders`: `order_class=oto`, entry `type=stop_limit` (buy stop, limit), `time_in_force=day`, `stop_loss={stop_price}` with **no** limit price (stop-market) |
| **a′. Fallback** | If Alpaca rejects a stop-limit entry inside OTO (decided once by `verify_apis`, §25) | Plain stop-limit entry; on fill, reconcile places the stop-market. `⚠️ UNPROTECTED <ticker>` alert until it is live |
| **b. Split protection** | Reconcile sees the fill and qty ≥ 2 | Let `h = floor(qty/2)`. **PATCH** the stop-loss qty to `qty − h` (protection stays continuous), then place an **OCO** for `h` shares: limit sell at T1 + stop-market at the stop-loss. If the OCO fails, PATCH the stop qty back to `qty` and alert |
| **c. T1 fills** | Broker cancels the OCO's stop leg | **PATCH** the remaining stop to breakeven (§11.1). Notify `🎯 T1 hit` |
| qty = 1 | | No split; T1 is not placed; the trail rules (§13) apply |

**Actions that need their own approval:**

| Action (§13) | Broker action |
|---|---|
| Raise stop | PATCH every working stop leg for the ticker to the new stop (only if it is higher, §13) |
| Day-3 sell-half (T1 not yet hit) | Cancel the OCO (frees `h`) → market sell `h`, `tif=day` → PATCH the remaining stop to breakeven |
| Exit remainder / exit before earnings | Cancel all working sell orders for the ticker → market sell the full position |
| `/cancel TICKER` | Cancel an unfilled entry |
| `/halt` | Block new entry approvals and cancel unfilled entries. **Never cancels stop-losses.** `/resume` clears it |

If any multi-step action fails after a cancel, the original protection is re-placed immediately and `🚨 PROTECTION RESTORED <ticker>` is sent.

Orders submitted outside market hours with `tif=day` are queued for the next session (confirmed by `verify_apis`).

### 12.4 Expiry
- Entry approvals and position-action approvals expire at **09:25 ET** on the next session.
- Exception: Exit before earnings expires at the earnings timestamp.
- Unfilled day orders end at the close.
- Expired items post `⌛ EXPIRED` once and are journaled as not taken.

### 12.5 Auto-renew (breakouts and DEP only; EP2 never)
If an approved entry did not fill and the same strategy re-qualifies that night with **identical** buy stop, limit and stop-loss (to the cent), it is renewed automatically as APPROVED for the next session. This happens at most `renew_max_sessions` (3) times from the original tap, with full re-validation each time. Shown as `♻️ Renewed 2/3`. Any level change creates a new PENDING approval that needs a tap.

### 12.6 Idempotency
`client_order_id = "ms-" + sha256(ticker | strategy | pivot_cents | session_date | action | leg)[:24]`. A duplicate is treated as success (behavior confirmed by `verify_apis`).

### 12.7 Re-validation at execution
1. The account is paper; not halted; no open reconcile mismatch.
2. The approval is not expired (broker clock).
3. Re-fetch equity, buying power, open exposure and open risk. Recompute §11.2 and §10.5–10.6 with the ticket's prices. `shares = min(ticket_shares, recomputed)`. 0 → reject.
4. Session limits: `max_new_entries` and 1 per sector, counting entries already submitted.
5. Sector cap counting pending entries.
6. Last trade (15-min delayed snapshot):
   - ≥ limit → reject `GAPPED ABOVE LIMIT`
   - ≥ buy stop but < limit → submit, tagged `ABOVE TRIGGER`
7. No existing position or working entry for the ticker.

---

## 13. Position management
Evaluated nightly per open position. Where an action needs a tap, it appears in the message with Approve / Skip. Automatic steps belong to the approved plan (§12.3).

| Rule | Condition | Action | Approval |
|---|---|---|---|
| Raise stop | Entry day: low > stop-loss | Raise every stop leg to `min(entry-day low − $0.01, last close − $0.01)`, rounded up; must be > current stop | Tap |
| T1 half-sell | High reaches T1 | Resting OCO fills automatically; remaining stop → breakeven | Plan (auto) |
| Day-3 sell-half | Third close after entry is above entry and T1 not yet hit | Market sell `h`, stop → breakeven | Tap |
| Trail exit | After the half is sold: close < trail EMA. Trail = **EMA9 if ADR% ≥ 6** (`trail_adr_split`), else **EMA21**, fixed at entry | Exit remainder at market | Tap |
| Exit before earnings | Earnings within 2 sessions and (no half sold, or stop still below breakeven) | Exit all at market | Tap |
| Stop hit | Broker stop fills | Recorded by reconcile | — |

`/took` and `/closed` remain as **manual-correction commands** only. Broker fills are the source of truth (§14).

---

## 14. Reconciliation (broker = source of truth)
Runs per §3:
1. Pull positions, orders (`status=all` since the last run) and fill activities.
2. Update state from fills, using actual average fill prices; partial fills recorded as such. Trigger §12.3 steps b and c.
3. **Checks:**
   - every position has protective stop quantity = position quantity
   - total working sell qty = position qty (invariant 8)
   - every broker order maps to an approval or plan step
   - every state position exists at the broker
4. **Any mismatch** → `🚨 RECONCILE MISMATCH: <details>`, and new entry approvals are blocked until it clears or the trader sends `/resolve`.
   - The only automatic repair: re-place a missing stop-market at the recorded stop price.
5. A gap through a stop is recorded at the actual fill, so slippage shows in the journal.

---

## 15. Event log (append-only)
Every state change writes one event to `state/events/YYYY/MM/DD.jsonl`. Events are never edited or deleted. A trade's history is its events in order.

**Event fields:** `event_id`, `ts` (UTC), `actor` (SYSTEM / TRADER / BROKER / WORKER), `type`, `ticker`, `strategy`, `approval_id`, `order_ids`, `inputs` (prices, breadth, equity…), `computed` (all derived values, binding constraint), `payload` (exact broker request), `response` (exact broker reply), `schema_version`.

**Event types (minimum):**
- `SIGNAL`, `TICKET`, `WATCH`
- `APPROVAL_CREATED`, `APPROVED`, `SKIPPED`, `EXPIRED`, `RENEWED`
- `RECHECK`, `SUBMIT`, `ACCEPTED`, `REJECTED`, `FILLED`, `PARTIAL_FILL`, `REPLACED`, `CANCELLED`
- `PROTECTION_SPLIT`, `PROTECTION_RESTORED`, `UNPROTECTED`
- `ACTION_CREATED`, `CLOSED`
- `RECONCILE_OK`, `RECONCILE_MISMATCH`
- `HALT`, `RESUME`, `SCAN_FAILED`, `DEADMAN`

**Rules:**
- No action may execute unless its event is written first. A failed write aborts the action (tested).
- Secrets are redacted.
- `/log TICKER` returns the trade's timeline.
- The weekly export includes `events.csv` and `trades.csv`.

---

## 16. Telegram

### 16.1 Nightly message
One message per night, HTML parse mode, tables in `<pre>` ≤ 36 characters wide. Telegram's limit is 4,096 characters; if exceeded, sections 1–4 stay and the rest goes in one follow-up titled "More".

**1. Header:**
- date · `Breadth 31% · HALF` · `uptrend 13%` (+ `BREADTH DISAGREE` if flagged) · `QQQ UP` · % invested · open risk vs budget · brake flag
- decision line ("Act now: QNEG, QFAI · 2 position actions")
- market line (strategy counts, sector clusters, top-third sectors)

**2. 🎯 FOCUS — Episodic Pivots** (max 3): table `TKR TIER BUY STOP TARGET R:R`, then per ticker:
- header: ticker · strategy · `checks n/n · conf NN`
- **What happened:** prior close → open (gap %) → close (day %), where it closed in the range
- **Timeline:** "Day 2 of 15" (DEP: "Day 10 of 15, 6-day base, 3% deep")
- **Volume check:** gap-day volume vs 20-day average with the rule
- **News:** ≤ 12 words · source · age · sentiment
- **Ticket:** buy stop, limit, stop-loss, shares, $ risk, T1, T2, R:R, binding constraint, expiry
- buttons: ✅ Approve · ⏭ Skip · 📈 Chart

**3. 🎯 FOCUS — Breakouts** (BRK/VCP/LBO, max 4): table `TKR TYPE T BUY STOP TGT R:R`, then per ticker:
- header, `LEADER` tag
- **What happened:** prior run → base
- **Timeline:** "Base day 14 · 6% deep · 1.5% below pivot" (VCP adds contraction depths)
- **Volume check** and **Tightening** with rule thresholds
- **News**, **Ticket**, buttons

**4. ⚡ LONGS:** per position: action, level, one reason line, with buttons where a tap is needed.

**5. 🧱 FORMING** (max 5) with "missing" lines.

**6. 🔁 Follow-up** (last 5 sessions, max 5): TRIGGERED / WAITING / RENEWED / EXPIRED / FAILED.

**7. Watch only** (collapsed): every non-ticketed candidate with its reason tag; MOVERS (max 5); SHADOW alert count tonight.

**Message wording and layout are finalized at T10** against an approved rendered mock (snapshot-tested).

### 16.2 Notifications (separate pushes; `notify_fills: true` by default)
`✅ PLACED`, `❌ REJECTED`, `⌛ EXPIRED`, `♻️ RENEWED`, `🟢 FILLED`, `🎯 T1 hit`, `🔻 STOPPED`, `🏁 CLOSED +x.xR`, `⚠️ UNPROTECTED`, `🚨 PROTECTION RESTORED`, `🚨 RECONCILE MISMATCH`, `⚠️ No scan tonight`, `SCAN FAILED: <job> <reason>`.

### 16.3 Commands (via Worker; take effect within ~1 min)
`/positions` · `/log TICKER` · `/halt` · `/resume` · `/cancel TICKER` · `/resolve` · `/took TICKER PRICE SHARES` and `/closed TICKER PRICE` (corrections) · `/skip TICKER`.

### 16.4 Nightly report file
`reports/YYYY-MM-DD.json` on the `state` branch:
- date, breadth50, level, uptrend ratio, index trend, sector thirds, open risk and budget
- every FOCUS/Tier 2 ticket: strategy, checklist, confidence breakdown, levels, catalyst, headlines and URLs, Finnhub actual vs. estimate and growth
- FORMING, MOVERS, positions and actions, SHADOW counts

Versioned schema (`schema_version`), backward compatible.

Dedupe key = `ticker + strategy + pivot`. Holidays send nothing.

---

## 17. Claude digest layers
Claude scheduled tasks. They are read-only on the `state` branch (plus web lookups for listed tickers). They never recompute levels or sizing and never recommend an order the scanner did not ticket.

**L2 evening digest** (weekdays ~17:00 MT):
> Read the latest `reports/*.json` on the `state` branch of the hadhwaryu/heman_scan_auto repo. If today is not a trading day or the file is missing, reply "No report tonight" and stop.
> For each FOCUS and Tier 2 EP/DEP (max 5): check the catalyst against the company's press release or 8-K. Answer: (1) Is revenue growth ≥ 25% YoY and accelerating? (2) Was guidance raised, and by how much? (3) Is this a one-time item (asset sale, one-off contract, share-count trick) rather than a business change? (4) Is the stock in a top-third sector? Give each a verdict: CONFIRM, CAUTION or SKIP, with one line of reasoning and the source link.
> For breakouts: flag only negative news in the last 7 days or earnings within 10 sessions that the scanner missed.
> Output: header line (breadth, level, uptrend, index trend, open risk), then a table `TKR STRATEGY VERDICT REASON`, then position actions copied from the report. Max 25 lines. Never change entry, stop, target or share numbers. Never recommend an order the scanner did not ticket.

**L3 weekend review** (Sat ~09:00 MT):
> Read the week's `reports/*.json` and the weekly digest on the `state` branch.
> 1) Leading groups: rank sectors by 1-month and 3-month RS change; name the top 3 and any that entered or left the top third.
> 2) Watchlist: from FOCUS, FORMING, MOVERS and LEADERS, flag stocks whose Leading/Mediocre/Lagging color may need changing, with one-line reasons. The trader decides.
> 3) Strategy health: per strategy (PAPER and SHADOW), alerts, trigger rate, running expectancy, and any promotion or kill verdict from the weekly digest (SPEC §19).
> 4) Breadth: breadth50 and uptrend ratio each day; Monday's level.
> Max 40 lines. No threshold or state changes; list suggestions separately for the trader.

L2 verdicts are recorded and joined to outcomes (§18). Delivery: Claude app notification.

---

## 18. Journal and weekly digest

### 18.1 Simulation (every alert, PAPER and SHADOW, taken or not)
Applies the plan mechanically on daily bars, matching §12–§13 exactly:
- **Entry:** fills at `max(open, buy_stop)` only if ≤ limit, on the first eligible session; day-2 EP gets one session; renewable strategies get up to 1 + `renew_max_sessions` sessions with unchanged levels.
- **Stop:** fills at `min(open, stop)` on a gap down.
- **T1:** half fills at `max(open, T1)` when high ≥ T1. If one bar touches both the stop and T1 (or the entry and the stop), assume the stop hit first (worst case).
- **Breakeven move** applies from the bar after T1 fills.
- **Day-3 sell-half, trail exit, exit-before-earnings:** fill at the **next session's open**.
- **Slippage haircut:** `slippage_bps` (default 10) per side on every market and stop fill. Results are shown both with and without the haircut.

### 18.2 Actual trades
Results from broker fills. Skips (`SKIPPED`) and expiries are recorded so the digest can show whether the trader's chart judgment adds value. L2 verdicts are joined to outcomes.

### 18.3 Replay
`replay.py` runs the full pipeline over history. The universe is built **point-in-time** from each day's own grouped data (price, ADV$, which includes since-delisted tickers). The market-cap filter uses current values and is labeled as non-point-in-time in the replay report.

### 18.4 Weekly digest
Per strategy, confidence band, tag (incl. LEADER), exposure level and L2 verdict:
- trigger rate, win rate, average win/loss in R, expectancy (with and without haircut)
- % reaching T1/T2
- actual vs. simulated
- promotion/kill verdicts (§19)

---

## 19. Validation, promotion and kill criteria
1. **Paper phase (3–4 weeks):** full pipeline live, approvals and paper orders.
2. **Go/no-go for live (future):** ≥ 30 simulated alerts across PAPER strategies; FOCUS expectancy > 0 after haircut; no unexplained errors; no open reconcile mismatches.

**Promotion (SHADOW → PAPER, recommended in the weekly digest):**
- ≥ 30 simulated alerts with expectancy > 0 after haircut
- **If ≥ 10 strategies are non-PARKED**, it must also stay positive over the next 20 alerts (out-of-sample) before promotion

**Kill review (per PAPER strategy, after ≥ 30 alerts):**
- keep if expectancy > 0 in both FULL and HALF
- restrict to FULL only if > 0 in FULL but ≤ 0 in HALF
- park if ≤ 0 overall

**Other checks:**
- If High doesn't beat Medium on expectancy after 60 alerts, simplify the confidence score.
- If L2's SKIP names do as well as its CONFIRM names after 30 verdicts, drop L2.
- If DEFENSIVE breakouts would have been profitable, loosen the rule.

All verdicts are recommendations. The trader applies them in `config.yaml`.

---

## 20. Testing standard (part of every task's "Done when")

### 20.1 Gates (enforced in `ci.yml`; the PR fails if any gate fails)
| Gate | Whole repo | Money modules: `core/risk`, `core/allocation`, `core/execution`, `core/positions`, `adapters/alpaca_paper`, `worker/` |
|---|---|---|
| Test LOC ÷ source LOC | ≥ **2.0** | ≥ **3.0** |
| Line coverage | ≥ 95% | **100%** |
| Branch coverage | ≥ 90% | **100%** |
| Mutation score (`mutmut`; Stryker for `worker/`) | — | ≥ **90%**; surviving mutants listed in the PR with a justification |
| Import rules (`import-linter`) | pass | pass |
| Lint/type (`ruff`, `mypy --strict` on `core/`) | pass | pass |

### 20.2 Required test types
| Type | Tooling | Required for |
|---|---|---|
| Hand-computed examples | pytest | Every formula in §5, §7–§13 (e.g. the reference ticket: pivot 58.18, limit 59.52, stop-loss 55.52, H − L 23.14 → 125 shares at $100k / 0.5% FULL, T1 63.50, T2 69.75, R:R 4.3) |
| Property-based | hypothesis | Every §11.4 invariant; rounding directions; EMA vs reference; idempotency keys; allocation never exceeds budget or sleeves |
| Boundary | pytest parametrize | Every threshold at exactly-equal, just-inside, just-outside |
| Stateful | hypothesis.stateful | Approval lifecycle, position lifecycle incl. split protection, reconcile; random sequences never break invariants |
| Scenario | pytest + fake adapters | Full trades: approve → fill → split → T1 → breakeven → trail exit; gap through stop; partial fill; OTO fallback; renewal ×3; halt mid-trade |
| Failure paths | pytest + fakes | Duplicate tap, expired approval, wrong chat, bad HMAC, broker 4xx/5xx/429, timeouts, failure after cancel (protection restored), event-write failure aborts the action, reconcile mismatch blocks entries |
| Contract | recorded fixtures (`responses`) | Every Massive, Finnhub, Alpaca, Telegram and GitHub-dispatch call, incl. error bodies |
| Golden | pytest | ≥ 3 historical positives + 3 negatives **per PAPER strategy**, plus the synthetic fixture suite (TASKS.md) |
| Regression snapshots | pytest | Message render, report JSON schema, order payloads, event schema |
| Paper smoke | `smoke.yml` | Places and cancels a 1-share far-from-market order; asserts the paper account |

### 20.3 Determinism
No network in unit tests (`pytest-socket`). Time only via the `Clock` port (frozen in tests). Hypothesis seeds recorded. Decimal money only.

### 20.4 Review
Tests are written before implementation. Each PR lists the spec sections covered, test counts by type and every gate number. A `reviewer` subagent checks the diff against SPEC.md, and checks that each new rule has a boundary test and each money-module change has property tests.

---

## 21. Reliability and monitoring
- **Concurrency:** every state-writing workflow uses the `state-writer` concurrency group; `cancel-in-progress: false`. Tested by a workflow lint check.
- **Dead-man's switch:** the Worker cron checks at 17:00 MT on trading days that today's `reports/YYYY-MM-DD.json` exists. If not → `⚠️ No scan tonight`.
- Retries with exponential backoff and jitter on every adapter; 429 aware.
- Incremental cache; pinned dependencies (lock file); `SCAN FAILED: <job> <reason>` on any job failure.
- The run key per job per day prevents duplicate messages.

---

## 22. Security
- Secrets only in GitHub Actions secrets and Cloudflare Worker secrets; never logged (redaction tested).
- The Worker accepts only Telegram requests with the correct secret-token header. It acts only on the configured chat ID and valid HMACs, and it can only dispatch events. It has no broker keys.
- The GitHub token used by the Worker is fine-grained: this repo only, `contents: read`, `actions: write`.
- 2FA on GitHub, Alpaca, Cloudflare and Anthropic. Anthropic monthly spend limit set.

---

## 23. Out of scope (v1) and parked
**Out of scope:**
- **Live execution**
- Options, shorts, parabolic shorts
- Day-1 / gap-day entries
- Intraday polling
- Adding to winners
- Dashboard

**Parked for v2 as SHADOW candidates:**
- Martin Luk inside-day and prior-day-high entries
- Stockbee 4% momentum burst (3–5 day hold)

**Parked indefinitely:** AVWAP options, TTM Squeeze, EMA ribbon crossovers, social-arbitrage modules.

---

## 24. Live-trading notes (future, not v1)
- **Pattern Day Trader rule:** a T1 fill on entry day is a day trade. A margin account under $25K is restricted after 4 day trades in 5 sessions. Use a cash account or keep equity ≥ $25K.
- Live requires a new spec version, a separate secrets set and the §19 go/no-go.

---

## 25. Setup (all-cloud; details in SETUP.md)
`setup-*.yml` workflows, run manually from the GitHub Actions tab:

1. **`setup-verify-apis`** runs `verify_apis.py`. It checks:
   - every key
   - the Massive plan tier and endpoints
   - the Finnhub fields
   - the Alpaca paper-account identification
   - whether a `stop_limit` entry is accepted inside `order_class=oto` (decides §12.3 a vs a′)
   - OCO on an existing position
   - PATCH of OCO stop legs
   - after-hours `tif=day` queuing
   - duplicate `client_order_id` behavior

   Results are written to `state/verify_report.json` and posted to the test chat.
2. **`setup-telegram-discover`** prints the chat IDs of the groups the bot was added to (from `getUpdates`, before the webhook is set).
3. **`setup-deploy-worker`** deploys `worker/` with Wrangler using `CLOUDFLARE_API_TOKEN`, and pushes the Worker secrets.
4. **`setup-set-webhook`** points the Telegram bot at the Worker URL with the secret token, and sends `✅ Setup complete` to the test chat.

---

## 26. Open items
- `account_size` = the paper account starting equity.
- Golden cases: the agent proposes candidates from replay per strategy (T4/T5); the trader confirms each on a chart.
- Approve the rendered Telegram mock at T10.
- `limit_adr_mult`: 0.5 (default) or 0.25.
- After launch: tune thresholds after 4–6 weekly digests.

---

## 27. Manual layer (TradingView)
The scanner finds, ranks, sizes and prepares. TradingView is where the trader looks and decides.
- **Chart template:** daily candles, EMA 9/21/50/150/200, ADR-used readout, anchored VWAPs from the last earnings gap and the base high.
- **Watchlists:** import the weekly export (sections FOCUS, FORMING, LONGS, MOVERS, LEADERS with RS ≥ 90). The trader colors Leading/Mediocre/Lagging; L3 flags candidates for a change.
- **Chart check before tapping Approve:** clean daily base, no overhead supply within T1, an obvious pivot, not fighting its sector. Disagree → tap Skip (journaled).
- **Daily loop:**
  - ~17:00 MT: read the message and the L2 digest, chart-check FOCUS, tap Approve or Skip. Position actions are taps too.
  - Fills arrive as pushes.
  - Saturday: weekly digest + L3, then update watchlist colors and apply any strategy state changes in `config.yaml`.
