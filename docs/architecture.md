# Architecture

_Last updated: 2026-11-21_

## What this is

Paper-only swing scanner: nightly GitHub Actions scan → Telegram tickets → Cloudflare Worker tap verify → approve job places Alpaca paper orders. State lives on the `state` git branch.

## How it works

```mermaid
flowchart LR
  Nightly[nightly.yml] --> State[state branch reports]
  State --> Telegram[Telegram message]
  Telegram --> Worker[Cloudflare Worker]
  Worker -->|repository_dispatch| Approve[approve.yml]
  Approve --> Alpaca[Alpaca paper]
  Trader -->|Bearer| Dash[Worker /dashboard]
  Dash -->|Contents API| State
```

## Modules
| Path | Responsibility |
|---|---|
| `scanner/` | Python scan, risk, reporting, adapters |
| `worker/src/` | Telegram webhook, dead-man, read-only night-desk dashboard |
| `.github/workflows/` | Nightly, preopen, weekly, approve, setup |

## External services
| Service | Used for | Env vars (names only) |
|---|---|---|
| Alpaca paper | Orders (Actions only) | `ALPACA_API_KEY_ID`, `ALPACA_API_SECRET_KEY` |
| Telegram | Messages + taps | `TELEGRAM_BOT_TOKEN`, `TELEGRAM_CHAT_ID`, `TELEGRAM_WEBHOOK_SECRET` |
| GitHub | State branch + dispatch | `GH_DISPATCH_TOKEN` |
| Cloudflare Worker | Webhook + dashboard | `DASHBOARD_ACCESS_SECRET`, plus Telegram/HMAC/dispatch |

## Tech debt (highest risk first)
| Item | Where | Risk | Notes |
|---|---|---|---|
| `scripts/deploy.sh` stub | deploy | medium | Exits 1; Worker deploy still manual/setup workflow |
| Dashboard Bearer UX | Worker | low | Browsers can't set Authorization from the address bar; use curl or a client |

## Refactor roadmap

None for this change.

## Decisions

- 2026-11-21 · Dashboard on Worker with Bearer secret (not Cloudflare Access / Pages) · Reuses dead-man Contents API; one deploy unit; no new npm deps · Alternative: CF Access + Pages
