# Plan: Dashboard (read-only night desk)

## Goal

Ship a private, Worker-served, read-only dashboard from [docs/features/dashboard.md](docs/features/dashboard.md) so the trader can see last night’s report (header, FOCUS tickets, positions/actions) without Telegram taps or broker keys in the browser.

## Done when

- R1 → `worker/test/dashboard-render.test.ts` — authenticated HTML includes date, breadth, level, uptrend, index trend, risk, status line
- R2 → same — ticket rows show ticker, strategy, confidence, buy/stop/targets, R:R from report strings
- R3 → same — positions and actions section present when report has them
- R4 → `worker/test/dashboard-view.test.ts` — missing report → empty state, no invented tickets
- R5 → same — invalid JSON → error state, no stack/secrets/partial tickets
- R6 → `worker/test/dashboard-auth.test.ts` — no/wrong Bearer → 401/403, body has no report fields
- R7 → `worker/test/dashboard-fetch.test.ts` — only GitHub `state` contents for `reports/…`; never Alpaca/Massive/Finnhub URLs
- R8 → `worker/test/dashboard-auth.test.ts` (or render) — fake env secrets never appear in HTML/JSON responses
- R9 → `worker/test/dashboard-auth.test.ts` — CSP present; `Access-Control-Allow-Origin` not `*`

## Design

**Options**

1. **Worker serves HTML + `/api/report`** — route by path; Telegram webhook stays secret-header auth; dashboard uses `Authorization: Bearer <DASHBOARD_ACCESS_SECRET>`; reuse deadman’s GitHub Contents pattern (`ref=state`) with `GH_DISPATCH_TOKEN` to load `reports/YYYY-MM-DD.json`; render escaped HTML in Worker (no new npm deps).
2. **Cloudflare Pages + Access** — static site + CF Access; separate deploy surface; report still needs a fetch path.

**Recommend (1):** one deploy unit already in-repo; deadman already proves Contents API; Bearer is enough for a single operator; no Pages/Access setup in this PR.

```mermaid
flowchart LR
  Trader -->|Bearer secret| Worker
  Worker -->|Contents API ref=state| GitHub
  GitHub -->|reports/YYYY-MM-DD.json| Worker
  Worker -->|escaped HTML / JSON| Trader
  Telegram -->|webhook secret| Worker
```

**Defaults (spec open questions):** Bearer shared secret (not CF Access); Worker-served HTML (not Pages); FORMING/MOVERS omitted from v1 UI (status line may include ticket + action counts only).

## Security

Covered by the spec. Plan adds:

| Item | Threat | Mitigation | Category |
|---|---|---|---|
| New secret `DASHBOARD_ACCESS_SECRET` | Missing → open dashboard | Fail closed (503) if unset when dashboard routes hit | Secrets from environment only |
| GitHub token on dashboard path | Over-privilege | Read report via existing Contents GET only; never log token | Secrets from environment only |
| Path routing | Webhook auth bypass | Dashboard routes never accept Telegram secret as substitute for Bearer | AuthZ |

## Tasks

- [x] **T1.** Write failing tests for dashboard auth + hardening headers (R6, R8, R9). Check: `cd worker && npx vitest run test/dashboard-auth.test.ts` fails on missing impl.
- [x] **T2.** ⚠ Implement path routing: Telegram webhook unchanged; `GET /dashboard` and `GET /api/report` require Bearer `DASHBOARD_ACCESS_SECRET`; security headers helper. Check: auth tests pass; existing `test/webhook.test.ts` still green.
- [x] **T3.** Write failing tests for report → view model: empty / valid / invalid (R4, R5) and render fields (R1–R3). Check: `npx vitest run test/dashboard-view.test.ts test/dashboard-render.test.ts` fail correctly.
- [x] **T4.** Implement view model + HTML/JSON render (escape text; no recomputed levels; no secrets in body). Check: view + render tests pass.
- [x] **T5.** Write failing tests for GitHub fetch of latest/session report on `state` (R7): 200 body, 404 empty, never vendor hosts. Check: `npx vitest run test/dashboard-fetch.test.ts` fails correctly.
- [x] **T6.** ⚠ Implement Contents API fetch (reuse deadman path helpers where possible) and wire into `/dashboard` + `/api/report`. Check: fetch + full dashboard vitest green; webhook + deadman tests green.
- [x] **T7.** Document `DASHBOARD_ACCESS_SECRET` in `.env.example` and `docs/operations.md` (set in Cloudflare Worker secrets; how to open the URL with Bearer/query—prefer Authorization header only). Check: files mention the name; no real secret values.
- [x] **T8.** Update `docs/security.md` threat rows for dashboard auth/CSP; leave feature doc bottom half for `/ship`. Check: security.md lists dashboard inputs/outputs.

## Docs to update

`/ship`: docs/features/dashboard.md (built + How it works/Tests), docs/architecture.md (Worker dashboard routes), docs/security.md (T8), docs/operations.md (T7). AGENTS.md: only if Commands gain a dashboard smoke line.

## Notes

- Worktree: `/Users/hadhwaryu/Desktop/Heman_Projects/Trading/heman-auto-trade-dashboard` on `feat/dashboard` (primary checkout stayed on `feat/nightly-view-assembler` with unrelated `uv.lock` dirt).
- PR will be **REVIEW** (touches `worker/`).
- No new npm/Python dependencies in this plan.
