# Feature: Dashboard

- Status: built
- Risk: medium
- Key files: `worker/src/dashboard.ts`, `worker/src/dashboard-view.ts`, `worker/src/dashboard-render.ts`, `worker/src/dashboard-fetch.ts`, `worker/src/index.ts`, `worker/test/dashboard-*.test.ts`

## Problem and goal

The trader runs a low-touch paper system (nightly Telegram + `state` branch reports) but has no visual overview of “what happened last night” and “what’s open now.” A private, read-only dashboard gives a designed first viewport for market header, FOCUS tickets, and positions/actions—without replacing Telegram taps or putting broker keys in the browser.

## Requirements

- R1. When an authenticated visitor opens the dashboard, the app shall show a single first-viewport composition with: session date, breadth50, exposure level, uptrend ratio, index trend, open risk vs risk budget, and a short status line (e.g. ticket count / position-action count).
- R2. When the latest `reports/YYYY-MM-DD.json` exists and validates against the report schema, the app shall list FOCUS/Tier-2 tickets with ticker, strategy, confidence, buy/stop/targets, and R:R (levels as strings from the report; no recomputation).
- R3. When the report includes positions and actions, the app shall show open positions and tonight’s position actions in a dedicated section below the first viewport.
- R4. When no report exists for the expected session (holiday, failed scan, or missing file), the app shall show an empty state that says there is no scan for that night and shall not invent tickets or levels.
- R5. When the report JSON fails schema validation or the data API errors, the app shall show a safe error state with no stack traces, no secret values, and no partial forged tickets.
- R6. When unauthenticated requests hit the dashboard HTML or its data API, the app shall reject them (401/403) and shall not return report bodies.
- R7. When the dashboard loads data, it shall read only state-branch artifacts (at minimum the latest report JSON); it shall not call Alpaca, Massive, or Finnhub from the client or from a path that exposes those secrets to the browser.
- R8. When rendered pages and API responses are produced, they shall never include bot tokens, API keys, HMAC secrets, or other env secret values.
- R9. When the dashboard is served over HTTPS, responses shall include web hardening headers appropriate to a private app (at least a Content-Security-Policy that blocks unexpected script sources, and no wide-open CORS for the data API).

## Out of scope

Approve / Skip / Halt / Resume / Cancel from the UI; live quotes or charts from Massive/Alpaca; weekly digest / strategy promotion lab; SHADOW deep dive; editing `config.yaml`; replacing Telegram; public unauthenticated access; mobile-native apps.

## Experience

- **Audience:** the trader only (one operator).
- **First viewport:** one composition—brand/product mark, market strip (breadth · level · uptrend · QQQ · risk), one decision line, then ticket list. Not a multi-card SaaS dashboard.
- **Look:** dark, calm “night desk”; expressive typography; atmospheric background (gradient/pattern, not flat gray); ticket rows are interaction containers only if we later add actions—v1 is read-only so prefer clean list/table, not decorative cards.
- **Empty:** “No scan tonight” (or equivalent) with date context.
- **Error:** short failure message; retry affordance if safe.
- **Loading:** brief skeleton or single loading line; no fake numbers.
- **Secondary:** positions & actions below the fold; FORMING / MOVERS / SHADOW counts may appear as compact summary only if space allows without cluttering the first viewport.
- **Taps stay on Telegram** for v1.
- **Browser login:** open `/dashboard`, enter `DASHBOARD_ACCESS_SECRET` once; HttpOnly cookie keeps the session.

## Data and interfaces

- **Read:** `reports/YYYY-MM-DD.json` on the `state` branch (schema_version, date, breadth50, level, uptrend_ratio, index_trend, open_risk, risk_budget, tickets, positions, actions; optionally forming/movers/shadow_counts for compact summary).
- **Serve:** Cloudflare Worker routes `GET /dashboard` (HTML) and `GET /api/report` (JSON).
- **Auth secret:** `DASHBOARD_ACCESS_SECRET` (Bearer)—never hardcoded; tests use fakes.
- **No new broker/data vendor keys** in the dashboard path.
- **Config:** session date is America/New_York calendar day (same helpers as dead-man).

## Security

| Item | Threat | Mitigation | Category |
|---|---|---|---|
| Dashboard auth (input) | Stranger reads paper book / tickets | Reject unauthenticated; Bearer `DASHBOARD_ACCESS_SECRET` | Authentication and authorization |
| Report JSON (input) | Malformed / oversized / XSS via headlines | Validate schema & size; escape all text in HTML | Input validation; Injection (XSS) |
| Data API / HTML (output) | Secret leak | Never interpolate env secrets; redact tests | No secrets in output |
| Browser → vendors | Key exfiltration | No Alpaca/Massive/Finnhub from client | Secrets from environment only |
| Hosted page (web) | XSS, clickjacking, open CORS | CSP, restrictive CORS, security headers | Web hardening |
| Auth secret (secret) | Leak in repo/logs | Env / CF secret only; fail closed if missing | Secrets from environment only |

## Verification

- Unit: empty / valid / invalid report → empty, success, and error view models (no invented levels).
- Security: unauthenticated request denied; fake secrets never appear in HTML/API body; XSS-ish headline escaped; CSP/headers present on responses.
- Contract (if API): serves only report-shaped fields from fixtures; no outbound broker calls (socket/network denied in tests).
- Manual: open hosted URL with auth → see latest fixture or real report header + tickets + positions; open without auth → denied; confirm Telegram still owns Approve/Skip.

## Open questions

None.

---

## How it works

1. Worker `fetch` routes `GET /dashboard` and `GET /api/report` before the Telegram webhook check.
2. Bearer `DASHBOARD_ACCESS_SECRET` is required; missing secret → 503; wrong/missing Bearer → 401 with CSP headers and no report body. Telegram webhook secret does not unlock these routes.
3. `fetchSessionReport` loads `reports/YYYY-MM-DD.json` from GitHub Contents API (`ref=state`), preferring `DASHBOARD_GITHUB_TOKEN` (Contents: Read) and falling back to `GH_DISPATCH_TOKEN` (also on non-auth token failures). Normalizes pasted PATs (strips `Bearer`/quotes). Auth failures include a safe `HTTP NNN via dedicated|dispatch` suffix — never the token value.
4. `buildDashboardView` maps valid reports to a ready view, or empty/error; `renderDashboardHtml` / `renderDashboardJson` escape text and never recompute levels. FOCUS tickets render as `<details>` rows (pivot, limit, checklist, headlines, TradingView link) with no client JS.

## Tests

- R1 → `worker/test/dashboard-render.test.ts` — first-viewport market strip and status
- R2 → `worker/test/dashboard-render.test.ts` — ticket levels as report strings
- R3 → `worker/test/dashboard-render.test.ts` — positions and actions sections
- R4 → `worker/test/dashboard-view.test.ts` + render empty state
- R5 → `worker/test/dashboard-view.test.ts` + render error state
- R6 → `worker/test/dashboard-auth.test.ts` — no/wrong Bearer; Telegram secret ignored
- R7 → `worker/test/dashboard-fetch.test.ts` — Contents API `ref=state` only
- R8 → `worker/test/dashboard-auth.test.ts` — env secrets absent from body
- R9 → `worker/test/dashboard-auth.test.ts` — CSP present; CORS not `*`

## History

- 2026-11-21 · `.cursor/plans/archive/dashboard.md` · PR #37 (Worker night desk); #41 browser login; #43 report-detail; #46 GitHub auth diagnostics (token normalize + status suffix)
