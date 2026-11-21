# heman-auto-trade

A low-touch swing scanner for US stocks, in the style of Kullamägi, Martin Luk, and Stockbee. Each night it reads the whole market, finds a few long setups, sizes them, and sends **one Telegram message**. You check the chart and tap **Approve**. The order goes to an **Alpaca paper** account. Every later change to that position is either part of the plan you already approved, or it waits for another tap.

You spend about fifteen minutes after the close. The system does the scanning, the arithmetic, and the paperwork. It does not trade while you are away, and it does not trade live.

Rules live in [`SPEC.md`](SPEC.md) (v4.3). This page is the map. If the two disagree, the spec wins.

## What a night looks like

```mermaid
flowchart TD
  close["US close"] --> bars["Pull the day's bars, splits, earnings, news"]
  bars --> universe["Keep liquid US common stocks"]
  universe --> features["Features: ADR, EMAs, RS, breadth"]
  features --> gate{"Breadth gate"}
  gate -->|FULL| scan["Run every strategy plugin"]
  gate -->|HALF| scan
  gate -->|DEFENSIVE| scan
  scan --> rank["Score, drop conflicts, spend the risk budget"]
  rank --> message["One Telegram message: tickets and the watch list"]
  message --> tap{"You tap Approve"}
  tap -->|yes| paper["Alpaca paper: entry plus its protective plan"]
  tap -->|skip or 09:25 ET| journal["Journal it as not taken"]
  paper --> manage["Fills, stops, and later taps until the trade is closed"]
```

Breadth sets how much risk the night may use. Above 50% of the universe over its 50-day average is **FULL**. Between 30% and 50% is **HALF**. Below 30% is **DEFENSIVE**, and only the strongest episodic-pivot ideas stay eligible. A public uptrend-ratio print sits in the header as a second opinion. It never changes the size.

The universe floor is in config: price at least $10, average dollar volume at least $20M, market cap at least $300M. NYSE, Nasdaq, and NYSE American common stocks, ADRs included.

## How the pieces fit

The trading system runs in the cloud. The Mac is only where the code is written.

```mermaid
flowchart LR
  subgraph sources["Market data"]
    massive["Massive\ndaily bars, news, 8-Ks"]
    finnhub["Finnhub\nearnings and growth"]
    uptrend["Uptrend CSV\ndisplay only"]
  end

  subgraph actions["GitHub Actions"]
    nightly["nightly job"]
    approve["approve job"]
    reconcile["reconcile"]
  end

  subgraph code["This repo"]
    core["scanner/core\npure rules"]
    adapters["adapters\nHTTP and files"]
  end

  state["state branch\ncache, tickets, journal"]
  telegram["Telegram"]
  worker["Cloudflare Worker\nverify and dispatch"]
  alpaca["Alpaca paper"]

  massive --> nightly
  finnhub --> nightly
  uptrend --> nightly
  nightly --> core
  core --> adapters
  nightly --> state
  nightly --> telegram
  telegram --> worker
  worker --> approve
  approve --> core
  approve --> alpaca
  alpaca --> reconcile
  reconcile --> state
  reconcile --> telegram
```

The Worker answers the tap in a second. It never sees the broker and it never does the math. GitHub Actions is the only place an order can be built, and only after it has re-checked the ticket against a fresh account.

### Code, from the outside in

```mermaid
flowchart TB
  app["app\njobs: scan, approve, reconcile, setup"]
  adapters["adapters\nMassive, Finnhub, Alpaca paper, clock, cache"]
  ports["ports\nthe interfaces those adapters must satisfy"]
  core["core\nfeatures, strategies, scoring, allocation, risk, execution"]

  app --> core
  app --> ports
  adapters --> ports
  core --> ports
```

`core` is deterministic. It does not open a socket, read the clock, or touch the disk. Time arrives through the `Clock` port. Money is `Decimal`. A calculation for date D reads bars only through D. Every threshold lives in [`scanner/config.yaml`](scanner/config.yaml), so a rule change is a config change, not a buried constant.

Only the Alpaca adapter turns an order intent into HTTP. The paper URL is a constant. On every run the adapter reads the account and stops unless the account number starts with `PA` and the account is active.

## From a tap to a fill

Approving an entry approves the whole plan: the buy, the stop, the first target on half the shares, and the move of the remaining stop to breakeven. Anything outside that plan needs its own tap.

```mermaid
sequenceDiagram
  participant You
  participant Telegram
  participant Worker as Cloudflare Worker
  participant Job as approve job
  participant Alpaca as Alpaca paper

  You->>Telegram: Approve
  Telegram->>Worker: webhook
  Note over Worker: Check the webhook secret,<br/>the chat, and the button signature
  Worker->>Telegram: Approved — sending
  Worker->>Job: repository dispatch
  Note over Job: Still pending? Not expired?<br/>Still paper? Size may fall, never rise
  alt checks pass
    Job->>Alpaca: stop-limit entry with a protective stop
    Job->>Telegram: PLACED
  else a check fails
    Job->>Telegram: REJECTED, with the reason
  end
```

After the fill, reconcile splits the protection when the position is at least two shares: half rests as a target-or-stop pair, the rest stays stopped. If the target fills, the remaining stop moves to breakeven. Raising a stop, selling half on day 3, or exiting before earnings each show up as their own button.

A breakout or a delayed episodic pivot that does not fill can renew for the next session when the levels are unchanged, up to three times. A day-2 episodic pivot never renews. Unfilled approvals expire at 09:25 ET.

`/halt` blocks new entries and cancels unfilled buys. It leaves stop-losses in place.

## Strategies

Each strategy is a plugin. It detects, it prices the levels, and it explains every rule as a check. Allocation then decides which of those ideas may spend risk. Two ideas on the same ticker collapse to one ticket.

| Code | What it looks for | State |
|---|---|---|
| EP2 | An 8%+ gap on real news. Buy above the gap-day high the next session. | PAPER |
| DEP | The same kind of gap, entered later from a tight base within 15 sessions. | PAPER |
| BRK | A 30%+ run, then a tight base of 5–30 sessions. Buy the pivot. | PAPER |
| VCP | Minervini volatility contraction: successively tighter pullbacks near a pivot. | SHADOW |
| LBO | A longer base, roughly 6–12 weeks, then the breakout. | SHADOW |
| FORMING | Names that are close to a base but missing one or two pieces. | Watch list |
| MOVERS | Names already in motion. Context, not a ticket. | Watch list |

**PAPER** means a ticket, a size, and a button. **SHADOW** means the idea is scored and journaled, and it stays out of the message until the journal says it has earned a promotion. **PARKED** means it does not run. **LIVE** is a reserved word with no code path. The weekly digest may recommend a state change. Only you edit `config.yaml` to apply one. A new idea starts as SHADOW.

Claude reads catalyst text and writes the digests. It does not pick levels, sizes, or orders.

## What the repo holds today

T0–T9 and T11 are on `main`: scan, sizing, approval rules, paper adapter, Worker (including dead-man), reconcile + event log, journal/digest/verdicts, and a Telegram dry-run ticket that never hits the broker. Still ahead: **T10** (nightly Telegram message, report JSON, position management) and **T12** (`nightly.yml` / `preopen.yml` / `weekly.yml` and the reliability guards). Until T10 stores a real ticket, `approve.yml` still answers that there is nothing pending for a live paper fill.

| Piece | Where it lives |
|---|---|
| Bars, splits, universe | `scanner/core/data`, `scanner/adapters/massive.py` |
| Features and breadth | `scanner/core/features` |
| Plugins | `scanner/core/strategies` |
| Score, budget, sleeves | `scanner/core/scoring`, `scanner/core/allocation` |
| Tickets, approvals, intents | `scanner/core/risk`, `scanner/core/execution` |
| Paper broker | `scanner/adapters/alpaca_paper.py` |
| Reconcile + event log | `scanner/core/positions`, `scanner/core/events`, `scanner/app/reconcile.py` |
| Journal, digest, verdicts | `scanner/core/journal` |
| Tap verification + dead-man | `worker/src` |
| Dry-run ticket (no broker) | `scanner/app/dry_run_ticket.py`, `.github/workflows/dry-run-ticket.yml` |
| Thresholds | `scanner/config.yaml` |
| Tests | `tests/` — unit, property, contract, scenario, regression |

Progress, open questions, and which pull request is waiting are in [`PROGRESS.md`](PROGRESS.md). Build order is [`TASKS.md`](TASKS.md).

## Accounts and a first run

Accounts, secret names, and the one-time setup are in [`SETUP.md`](SETUP.md). Nothing secret belongs in the repo. Keys come from GitHub Actions and Cloudflare.

Roughly **$31 a month**: Massive Stocks Starter at $29, plus a few dollars of Claude API. Alpaca paper, Finnhub, GitHub Actions, Cloudflare Workers, and Telegram are on free tiers.

Standing orders for anyone changing the code are in [`CLAUDE.md`](CLAUDE.md).

## Left out of v1

Options, shorts, intraday trading, buying the gap on day 1, and any live-money path. Those are listed in SPEC §23 so they do not sneak back in as a configuration flag.
