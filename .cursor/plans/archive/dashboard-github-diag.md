# Plan: Dashboard GitHub auth diagnostics

## Goal

Make night-desk GitHub Contents failures diagnosable and resilient: normalize pasted PATs, try dedicated then dispatch tokens, surface HTTP status (never secret values).

## Done when

- Auth error HTML includes `HTTP NNN via dedicated|dispatch` and never token values → `dashboard-auth` R8 401 canary
- Paste accidents (`Bearer `, quotes) still authenticate → `dashboard-fetch` normalize/fallback tests
- Dedicated HTTP/network failure falls back to dispatch → `falls back to dispatch when dedicated hits HTTP 500`
- `cd worker && npm test` at 100% coverage

## Design

None: single-component Worker fetch/view change.

## Security

| Item | Threat | Mitigation | Category |
|---|---|---|---|
| `detail` in error HTML | Secret leak | Status/source only; R8 asserts canaries absent | No secrets in output |

## Tasks

- [x] Normalize token + dual-token try + status detail. Check: fetch tests
- [x] R8 401 canary for `DASHBOARD_GITHUB_TOKEN`. Check: auth tests
- [x] Docs + ship. Check: ops/feature mention detail; PR open

## Docs to update

docs/operations.md, docs/features/dashboard.md, PROGRESS.md

## Notes

Headline URL scheme check deferred (pre-existing; backlog). Stryker survivors to justify in PR if under 90%.
