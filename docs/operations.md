# Operations

How this app is deployed, run, watched, and fixed. Projects that never deploy (local scripts, libraries) mark this file "Not deployed" and stop here.

## Environments
| Environment | URL | Deploys when | Secrets live in |
|---|---|---|---|
| local | http://localhost:… | you run it | `.env` (gitignored) |
| staging | | automatically after CI passes on main | GitHub → Settings → Environments → staging |
| production | | after staging passes and you approve | GitHub → Settings → Environments → production |

Each environment has its own keys. Production keys never live on your laptop or in an agent's environment.

## Deploy
1. Merge a PR to `main`. CI runs.
2. CI passes → the Deploy workflow ships to **staging** and runs the smoke test.
3. Staging passes → the **production** job waits for your approval in the GitHub Actions run. Approve to ship.

How it deploys: `scripts/deploy.sh <environment>`, run by `.github/workflows/deploy.yml`.
Host: <!-- e.g. Vercel, Render, Fly.io, Cloud Run -->

## Roll back
GitHub → Actions → Deploy → Run workflow → `ref` = the last good tag or commit → environment = production.
Then fix forward with a normal Plan → Build → /ship.

## Config and data changes
<!-- New env vars: add to .env.example, both GitHub environments, and the table above, in the same PR.
     Database migrations: must work with the previous app version still running (add columns before using them; remove in a later release). -->

### Dashboard (Worker)
- Secret name: `DASHBOARD_ACCESS_SECRET` — set in **GitHub Actions secrets** and pushed to Cloudflare by **setup-deploy-worker** (also listed in `.env.example`).
- Routes: `GET /dashboard` (HTML), `GET /api/report` (JSON) on `WORKER_URL`. Telegram webhook routes are unchanged.
- Auth: browser opens `WORKER_URL/dashboard`, enters `DASHBOARD_ACCESS_SECRET` on the login form (HttpOnly cookie). curl/API may still use `Authorization: Bearer <DASHBOARD_ACCESS_SECRET>`. No query-string token.
- Data: Worker reads `reports/YYYY-MM-DD.json` from the GitHub `state` branch via Contents API. Prefer a dedicated `DASHBOARD_GITHUB_TOKEN` with **Contents: Read**; falls back to `GH_DISPATCH_TOKEN`. Looks back up to 7 calendar days if today is missing. No Alpaca/Massive/Finnhub from this path.
- Paste the raw PAT only (no quotes, no `Bearer `). **setup-deploy-worker** overwrites the Cloudflare secret from the GitHub Actions secret — update both, or paste in Cloudflare after the last workflow run.
- If the desk says GitHub blocked reading reports: the message includes a safe suffix like `(HTTP 401 via dedicated)`. Fix the named token, then hard-refresh (no need to re-run setup-deploy-worker for a Cloudflare-only secret edit).
- Go-live today: (1) add `DASHBOARD_ACCESS_SECRET` in GitHub → Settings → Secrets, (2) merge coverage fix if CI is red on main, (3) run Actions → **setup-deploy-worker**, (4) open with curl below.
- Manual check after deploy:
  `curl -sS -H "Authorization: Bearer $DASHBOARD_ACCESS_SECRET" "$WORKER_URL/dashboard" | head`
  Without the header, expect 401 and no report body.
- If the secret is unset, dashboard routes return 503 (fail closed).

## Health and monitoring
- Health check: `GET /health` returns 200 when the app can serve requests. The smoke test calls it after every deploy.
- Logs: <!-- where to read them -->
- Errors: <!-- error tracker, if any -->
- Uptime alert: <!-- e.g. a free uptime monitor pinging /health; who gets alerted -->
- Logging rules: structured, no secrets, no personal data, errors include enough context to debug.

## When it breaks
1. Check the health URL and the latest Deploy run.
2. If the last deploy caused it: roll back (above). Recover first, debug second.
3. Find the cause (Debug mode helps), then fix through Plan → Build → /ship with a test that reproduces the failure.
4. Add a line to the backlog (tag `ops`) for anything that would have caught it sooner.
