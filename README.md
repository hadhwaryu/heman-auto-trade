# heman_scan_auto: Momentum Scanner

An automated, long-only swing-trading system for US stocks (Kullamägi / Martin Luk / Stockbee style). Every night it scans the market, finds setups, sizes positions and sends one Telegram message. You tap **Approve**, and the order goes to an **Alpaca paper** account. Every step is logged and every alert is journaled, so each strategy has to prove itself with data.

## Start here
1. Accounts and secrets → **SETUP.md** (Steps 1–5 are done once).
2. Open this folder in Ghostty and run `claude`.
3. First message: *"Read README.md, CLAUDE.md and PROGRESS.md. Make sure this Mac has git, Python 3.11, uv and Node 22. Then run /next-task."*
4. The agents build the system task by task (T0 → T12) and stop at each **REVIEW** task for you to check and merge.

## What each file is
| File | What it holds | Who edits it |
|---|---|---|
| `SPEC.md` | **Every rule**: strategies, risk, execution, Telegram, logging, testing. The single source of truth | Only you (via a planning chat) |
| `TASKS.md` | Build order T0–T13, each with "Done when" criteria and AUTO/REVIEW merge policy | Only you |
| `CLAUDE.md` | Standing orders the build agent must follow | Only you |
| `SETUP.md` | Accounts, secret names, setup workflows | Only you |
| `PROGRESS.md` | Shared memory across sessions: context, task status, decisions, open questions | The agents, every task |
| `.claude/agents/` | `test-author`, `test-auditor`, `reviewer`: the checking team | Only you |
| `.claude/commands/next-task.md` | The build loop (`/next-task`) | Only you |

## The system in one picture
```
Nightly (GitHub Actions, 4:00 PM MT)
  data (Massive, Finnhub) → features → breadth gate (FULL / HALF / DEFENSIVE)
  → strategy plugins → allocation (risk budget, sleeves, caps) → tickets
  → Telegram message with ✅ Approve buttons
You tap Approve → Cloudflare Worker verifies → GitHub job re-checks the numbers → Alpaca PAPER order
Fills → reconcile → automatic protection (stop, T1 half-sell, breakeven) → exit alerts (tap)
Every step → append-only event log → journal → weekly digest → promote or park strategies
```

## Strategies
| Code | Strategy | Starts as |
|---|---|---|
| EP2 | Day-2 Episodic Pivot: 8%+ gap on real news, buy above the gap-day high | PAPER |
| DEP | Delayed EP: same gap, entered from a tight base within 15 sessions | PAPER |
| BRK | Momentum breakout: 30%+ run, tight 5–30 day base, buy the pivot | PAPER |
| VCP | Minervini volatility contraction | SHADOW |
| LBO | Long-base (6–12 week) breakout | SHADOW |
| FORMING / MOVERS | Pipeline watch lists, no tickets | Display only |

**SHADOW** strategies are tracked silently and promoted only when the journal proves them (SPEC §19). New strategy ideas always enter as SHADOW plugins.

**Out of scope:** options, shorts, intraday trading, day-1 gap entries, live money (v1 is paper only).

## Cost
About $31/month: Massive Stocks Starter $29, plus a few dollars of Claude API. Everything else is on free tiers.
