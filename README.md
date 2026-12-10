# Heman Auto Trade

![Project banner](docs/portfolio-banner.svg)

**A human-approved paper-trading workflow for US stocks: scan market data, evaluate swing setups, size positions with deterministic risk rules, and route approved orders to Alpaca paper trading through Telegram.**

[The night](#the-night) · [The machine](#the-machine) · [The tap](#the-tap) · [CI](https://github.com/hadhwaryu/heman-auto-trade/actions/workflows/ci.yml)

A low-touch swing scanner for US stocks, in the style of Kullamägi, Martin Luk, and Stockbee. Each night it reads the market, sizes a few long setups, and sends **one Telegram message**. You check the chart and tap **Approve**. The order goes to an **Alpaca paper** account, and that tap covers the whole plan: the buy, the stop, half off at the first target, and the rest to breakeven.

You spend about fifteen minutes after the close. The arithmetic is in this repo. The discretion is the tap. It does not trade while you are away, and it does not trade live.

Rules live in [`SPEC.md`](SPEC.md) (v4.3). This page is the map. If the two disagree, the spec wins.

## Safety and deployment boundary

This is a paper-trading research system, not a live-money trading service. Repository visibility does not authorize sharing operational state, brokerage or messaging configuration, cached vendor data, or personal strategy parameters. Use synthetic inputs and disabled execution integrations when demonstrating the system publicly.

## The night

<img alt="Eight steps from the close to your tap: data, universe, features, the breadth gate, allocation, one message, then approve or let it expire." src="docs/readme/night.svg" width="880">

Breadth is the share of today's universe with a close above its 50-day average, counting only names with at least 50 sessions.

| Breadth | Level | Risk multiplier |
|---|---|---|
| above 50% | FULL | 1.00 |
| 30% to 50% | HALF | 0.50 |
| below 30% | DEFENSIVE | 0.25 |

At HALF, a medium-confidence idea is watch-only, and a breakout has to sit in the top third of its sector. At DEFENSIVE, only a high-confidence episodic pivot stays eligible. If breadth itself cannot be computed, the night fails closed to DEFENSIVE.

A public uptrend-ratio print sits in the header. It flags a disagreement. It never changes a size.

The universe floor is config, not a buried constant: last close at least $10, average dollar volume at least $20M, market cap at least $300M. NYSE, Nasdaq, and NYSE American common stocks, ADRs included.

Two definitions sit under every later number. Average dollar volume is the prior 20 sessions and excludes today. Relative strength is

```text
0.4 × return(63) + 0.2 × return(126) + 0.2 × return(189) + 0.2 × return(252)
```

turned into a 1–99 rank inside the universe. Under 63 sessions there is no rank, so the name can still be an episodic pivot and cannot be a breakout.

## The machine

| Workflow | Role |
| --- | --- |
| [Nightly](.github/workflows/nightly.yml) | Runs the scan and prepares the approval ticket. |
| [Approve](.github/workflows/approve.yml) | Revalidates the approved ticket and routes the paper order. |
| [CI](.github/workflows/ci.yml) | Runs repository checks separately from the operational jobs. |

The trading system runs in the cloud. The Mac is where the code is written.

<img alt="Market data feeds the nightly job. Telegram reaches a worker that only verifies the tap. The approve job re-checks the ticket and is the only path to Alpaca paper. Both jobs share the state branch." src="docs/readme/architecture.svg" width="880">

<img alt="Four layers. App runs the jobs. Adapters talk to the network. Ports are the contracts. Core holds the rules and cannot import an adapter." src="docs/readme/layers.svg" width="880">

`core` is deterministic. Time arrives through the clock port. Money is `Decimal`. A calculation for date D reads bars only through D. Every threshold lives in [`scanner/config.yaml`](scanner/config.yaml).

Only the Alpaca adapter turns an order intent into HTTP. The paper URL is a constant. On every run it reads the account and stops unless the account number starts with `PA` and the account is active.

## The arithmetic

Four calculations decide whether a setup becomes a ticket. All of them are pure functions. None of them is a forecast.

### One position

Risk on a trade starts at 0.50% of equity, scaled by the breadth multiplier and, if the brake is on, by one half. It never drops below 0.125%. The brake comes on after three losing closes, or when the month is down 5% or more.

Per-share risk uses the limit, not the trigger. The limit is the worst fill you are willing to take, so the share count is sized on that.

<img alt="Sizing floors, and a specimen. A 100,000 dollar book at FULL, limit 52.50 and stop 47.50, buys 100 shares. The same levels are 50 shares at HALF and 25 at DEFENSIVE." src="docs/readme/ticket.svg" width="880">

On that specimen the 20% position cap would still have allowed 380 shares. Risk is what binds, at 100. The same levels at HALF are 0.25% and 50 shares. At DEFENSIVE they are 0.125% and 25 shares. A zero share count is not a ticket. The tag says whether it was too small, no room, or no buying power.

The night's book is separate from the single-trade risk. Open risk plus this ticket has to fit:

```text
book = equity × 4% × breadth multiplier
```

So the $100,000 specimen has $4,000 of room at FULL, $2,000 at HALF, and $1,000 at DEFENSIVE. Each PAPER strategy then gets a sleeve of that book. Sleeves stay equal until a strategy has 30 journaled alerts. After that, weight follows expectancy, held between 15% and 50% of the book. A ticket that fits the book but not its sleeve is `NO SLEEVE ROOM`.

Planning R is the buy stop minus the stop. The first target on the ticket is the buy stop plus 2R. On the specimen that is 50.00 − 47.50 = 2.50, so T1 is 55.00. After a fill, both are recomputed from the actual average price.

Rounding is directional, so it cannot make the trade riskier. The buy stop, the stop, and T1 round up to the cent. The limit rounds down. After that, the stop has to sit at least one cent under the buy stop, and the buy stop cannot sit above the limit.

### Confidence

<img alt="Confidence adds to 100: setup 40, catalyst 30, market 20, risk 10. High is 75 or above. A clean example scores 90." src="docs/readme/confidence.svg" width="880">

The checklist never shows a failure. A failed rule means there is no candidate. A pass with margin scores 1, a pass within 10% of the threshold scores 0.5, and setup quality is 40 times the average. Breakout news is 20 for a positive item in the last 7 days, 15 for none or neutral, 5 for negative, and 10 points come off for earnings soon. An episodic pivot uses the earnings surprise instead. A leader adds 10, on breakouts only. The total caps at 100.

Low confidence is watch-only. It does not get a button.

## The tap

<img alt="Five steps. You, Telegram, the worker, the approve job, then Alpaca. A failed check never reaches the broker." src="docs/readme/tap.svg" width="880">

After the fill, a position of at least two shares is split. Half rests as a target-or-stop pair. The rest stays stopped. If the target fills, the remaining stop moves to breakeven. Raising a stop, selling half on day 3, or exiting before earnings each need their own tap.

A breakout or a delayed episodic pivot that does not fill can renew when the levels are unchanged, up to three times. A day-2 episodic pivot never renews. Unfilled approvals expire at 09:25 ET.

`/halt` blocks new entries and cancels unfilled buys. It leaves stop-losses in place.

## Strategies

Each strategy is a plugin. It detects, it prices the levels, and it explains every rule as a check. Two ideas on the same ticker collapse to one ticket.

| Code | What it looks for | State |
|---|---|---|
| EP2 | An 8%+ gap on real news. Buy above the gap-day high the next session. | PAPER |
| DEP | The same kind of gap, entered later from a tight base within 15 sessions. | PAPER |
| BRK | A 30%+ run, then a tight base of 5–30 sessions. Buy the pivot. | PAPER |
| VCP | Minervini volatility contraction: successively tighter pullbacks near a pivot. | SHADOW |
| LBO | A longer base, roughly 6–12 weeks, then the breakout. | SHADOW |
| FORMING | Close to a base, missing one or two pieces. | Watch list |
| MOVERS | Already in motion. Context, not a ticket. | Watch list |

**PAPER** means a ticket, a size, and a button. **SHADOW** means the idea is scored and journaled, and it stays out of the message until you promote it. **PARKED** means it does not run. **LIVE** is a reserved word with no code path. The weekly digest may recommend a change. Only you edit `config.yaml` to apply one. A new idea starts as SHADOW.

Claude reads catalyst text and writes the digests. It does not pick levels, sizes, or orders.

## What is in the tree

T0–T9 and T11 are on `main`: scan, sizing, approval rules, paper adapter, Worker (including dead-man), reconcile + event log, journal/digest/verdicts, and a Telegram dry-run ticket that never hits the broker. Still ahead: **T10** (nightly Telegram message, report JSON, position management) and **T12** (`nightly.yml` / `preopen.yml` / `weekly.yml` and the reliability guards). Until T10 stores a real ticket, `approve.yml` still answers that there is nothing pending for a live paper fill.

| Piece | Where it lives |
|---|---|
| Bars, splits, universe | `scanner/core/data`, `scanner/adapters/massive.py` |
| Features and breadth | `scanner/core/features` |
| Plugins | `scanner/core/strategies` |
| Score, book, sleeves | `scanner/core/scoring`, `scanner/core/allocation` |
| Tickets, approvals, intents | `scanner/core/risk`, `scanner/core/execution` |
| Paper broker | `scanner/adapters/alpaca_paper.py` |
| Reconcile + event log | `scanner/core/positions`, `scanner/core/events`, `scanner/app/reconcile.py` |
| Journal, digest, verdicts | `scanner/core/journal` |
| Tap verification + dead-man | `worker/src` |
| Dry-run ticket (no broker) | `scanner/app/dry_run_ticket.py`, `.github/workflows/dry-run-ticket.yml` |
| Thresholds | `scanner/config.yaml` |
| Tests | `tests/` — unit, property, contract, scenario, regression |

Progress and open questions are in [`PROGRESS.md`](PROGRESS.md). Build order is [`TASKS.md`](TASKS.md).

## Accounts

Accounts, secret names, and the one-time setup are in [`SETUP.md`](SETUP.md). Nothing secret belongs in the repo. Keys come from GitHub Actions and Cloudflare.

About **$31 a month**: Massive Stocks Starter at $29, plus a few dollars of Claude API. Alpaca paper, Finnhub, GitHub Actions, Cloudflare Workers, and Telegram are on free tiers.

Standing orders for anyone changing the code are in [`CLAUDE.md`](CLAUDE.md).

## Left out of v1

Options, shorts, intraday trading, buying the gap on day 1, and any live-money path. Those are listed in SPEC §23 so they do not come back as a setting.
