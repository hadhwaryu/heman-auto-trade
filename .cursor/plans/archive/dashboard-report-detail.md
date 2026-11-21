# Plan: Dashboard report load + expandable tickets

## Goal

Fix night-desk “Report unavailable” when GitHub Contents auth fails, and make each FOCUS ticket clickable for full levels, checklist, headlines, and chart link.

## Done when

- Desk message names Contents: Read / `DASHBOARD_GITHUB_TOKEN` on auth failure (not a blank unavailable).
- Fetch prefers `DASHBOARD_GITHUB_TOKEN`, falls back to `GH_DISPATCH_TOKEN`, looks back ≤7 days.
- Ready HTML tickets use `<details>` with pivot, limit, stop, T1/T2, catalyst, checklist, headlines, TradingView link.
- `cd worker && npm test` at 100% coverage.

## Design

None: single-component Worker change (fetch + view + render + deploy secret wiring).

## Security

| Item | Threat | Mitigation | Category |
|---|---|---|---|
| `DASHBOARD_GITHUB_TOKEN` | Over-privilege | Contents: Read only; never logged | Secrets from environment only |
| Chart/headline links | XSS / open redirect noise | Escape all text; `rel=noopener` | Input validation / XSS |

## Tasks

- [x] Expand fetch errors + lookback + optional token. Check: `npx vitest run test/dashboard-fetch.test.ts`
- [x] Expand ticket view/render (`<details>`). Check: view + render tests
- [x] Wire setup-deploy-worker + ops/security docs. Check: files mention `DASHBOARD_GITHUB_TOKEN`
- [x] Coverage 100%. Check: `cd worker && npm test`

## Docs to update

docs/operations.md, docs/security.md, docs/features/dashboard.md, PROGRESS.md.

## Notes

None.
