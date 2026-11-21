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
