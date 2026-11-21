# Architecture

_Last updated: 2026-11-20_

## What this is

Private paper-trading momentum scanner for one trader. Nightly cloud jobs (when T12 lands) scan US equities, score breakout and catalyst setups, and send Telegram tickets. Orders go to **Alpaca paper only** after an HMAC-signed Telegram tap. Trading rules live in `SPEC.md` (v4.3); this doc describes the code as it exists today.

## How it works

Three paths are live today. The full nightly scan → tickets → place-order loop is **not** scheduled yet (T9–T12).

```mermaid
flowchart TB
  subgraph data [Data path]
    B[bootstrap.yml / data_update CLI] --> M[Massive adapter]
    M --> C[Parquet cache on state branch]
    C --> F[features_table library]
  end

  subgraph tap [Approval tap]
    T[Telegram callback] --> W[Cloudflare Worker]
    W --> D[repository_dispatch]
    D --> A[approve.yml → approve_dispatch]
    A --> R[Reject stub until pending tickets exist]
  end

  subgraph setup [Setup / smoke]
    V[verify_apis / smoke / set_webhook] --> P[Alpaca paper + Telegram + Worker]
  end

  F -.->|not orchestrated yet| Scan[Nightly scan T12]
  Scan -.-> Tickets[Telegram report T10]
  Tickets -.-> W
```

- **Data:** `python -m scanner.app.data_update bootstrap|update` and `bootstrap.yml` fetch bars, apply splits/CIK keys, write cache. Features are built via `scanner.app.features_table` (library only).
- **Tap:** Worker verifies webhook secret, chat ID, and approval HMAC (approve/skip), replies instantly, dispatches GitHub. Chart callbacks are answered only (no dispatch). Worker never calls the broker. `approve_dispatch` serves dry-run pending tickets from `state/dry_run/pending/` or reports no pending approval.
- **Dry-run ticket:** manual `dry-run-ticket.yml` posts one HMAC-signed FOCUS stub to the test chat and commits pending JSON on `state`.
- **Setup:** verify APIs, discover chat IDs, deploy Worker, set webhook, paper smoke.

## Modules

| Path | Responsibility |
|---|---|
| `scanner/core/` | Pure trading logic: data helpers, features, strategy plugins, scoring, allocation, risk, execution intents. No network/clock/filesystem. |
| `scanner/core/positions/`, `journal/` | Empty packages (T10 / T11). |
| `scanner/ports/` | Protocols. MarketData, Earnings, Breadth, Calendar, Clock are used; Broker / Messenger / StateStore / Classifier are empty shells. |
| `scanner/adapters/` | Massive, Finnhub, uptrend CSV, bar cache, market calendar, HTTP, system clock, Alpaca paper. No Telegram or Anthropic adapter yet. |
| `scanner/app/` | Job orchestration: data update, features table, strategy loader, approve dispatch, paper smoke, setup. |
| `scanner/config.yaml` | Every threshold, risk, and strategy-lifecycle setting. |
| `worker/` | TypeScript Cloudflare Worker: webhook verify → Telegram reply → `repository_dispatch`. |
| `tests/` | unit, property, stateful, scenario, contract, regression, live, security, fixtures. |
| `.github/workflows/` | `ci`, `bootstrap`, `approve`, `smoke`, setup-*; kit `deploy.yml` is generic CD and should be adapted or removed (E9). |

**Dependency rule:** `app` → `adapters` → `core` → `ports`. Enforced by import-linter. Money modules listed in `pyproject.toml` `[tool.gates]`.

## External services

| Service | Used for | Env vars (names only) |
|---|---|---|
| Massive | Daily bars, splits, news, snapshots | `MASSIVE_API_KEY` |
| Finnhub | Earnings calendar, basic financials | `FINNHUB_API_KEY` |
| Anthropic | Verify / future text judgment only | `ANTHROPIC_API_KEY` |
| Alpaca paper | Orders, account, clock (URL hard-coded) | `ALPACA_API_KEY_ID`, `ALPACA_API_SECRET_KEY` |
| Telegram | Bot messages, webhook | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TELEGRAM_TEST_CHAT_ID`, `TELEGRAM_WEBHOOK_SECRET` |
| Cloudflare | Worker deploy | `CLOUDFLARE_API_TOKEN`, `CLOUDFLARE_ACCOUNT_ID`, `WORKER_URL` |
| GitHub | `repository_dispatch`, Actions | `GH_DISPATCH_TOKEN`, `GITHUB_REPOSITORY`, `GITHUB_EVENT_PATH` |
| Approval HMAC | Sign / verify Approve buttons | `APPROVAL_HMAC_SECRET` |

## Tech debt (highest risk first)

| Item | Where | Risk | Notes |
|---|---|---|---|
| Unfinished T9–T12 | reconcile, events write, Telegram report, positions, journal, schedules | High | Approval cannot place orders; no nightly cron |
| Kit `deploy.yml` vs Worker deploy | `.github/workflows/deploy.yml`, `scripts/deploy.sh` | High | Generic CD exits 1; real path is `setup-deploy-worker.yml` |
| Fat money modules | `core/risk`, `execution`, `allocation`, `scoring` as single `__init__.py` | Medium | Plan: `.cursor/plans/core-module-split.md` |
| Fat strategy / setup files | `ep_detect.py`, `breakout/rules.py`, `verify_apis.py` | Medium | Separate cleanup plans |
| Missing Telegram / Classifier adapters | `ports` empty; HTTP inlined in app | Medium | T10 / digests |
| Empty `positions` / `journal` | `scanner/core/*/ __init__.py` | Medium | T10 / T11 |
| No scan / dry_run entrypoint | `scanner.app` | Medium | Plugins exist; orchestration does not |
| Stale PROGRESS task table vs tree | `PROGRESS.md` | Low | e.g. T3 marked not started while registry exists on main |

## Refactor roadmap

Proposal only (E8 expands this). Each step is its own Plan → Build → `/ship`, characterization tests first, no behavior change mixed in.

1. **Split money packages** — `.cursor/plans/core-module-split.md` (risk, execution, allocation, scoring; re-export from `__init__.py`).
2. **E9 onboarding** — remove or rewrite kit `deploy.yml` / deploy scripts to match Worker + paper smoke.
3. **Split `ep_detect` / `breakout/rules`** — readability only, after money split.
4. **Extract Telegram adapter** — when T10 builds Messenger; move inlined HTTP out of app modules.
5. **Fill `positions` / `journal`** — product tasks T10 / T11, not cleanup.

## Decisions

<!-- Append-only. Marked inferred, confirm until trader OKs. -->

- 2026-11-20 · Package root is `scanner/` · Matches `pyproject.toml` and PROGRESS T0 · Alternative: top-level `core/` as in some SPEC path shorthand — **inferred, confirm**
- 2026-11-20 · Ports-and-adapters with import-linter layers · Enforced in CI · Spec §2.2 — **inferred, confirm**
- 2026-11-20 · Alpaca base URL hard-coded to paper; no `ALPACA_BASE_URL` · Tests assert absence · Live trading out of scope — **inferred, confirm**
- 2026-11-20 · Money is `Decimal` at risk/order boundary; bar cache may use float64 · PROGRESS T1 — **inferred, confirm**
- 2026-11-20 · Worker never touches broker or money · `worker/src/index.ts` — **inferred, confirm**
- 2026-11-20 · Strategy plugins loaded from `config.yaml` keys `pack.name` · `strategy_loader.py` — **inferred, confirm**
- 2026-11-20 · `State.LIVE` fails at registry parse · No live code path — **inferred, confirm**
