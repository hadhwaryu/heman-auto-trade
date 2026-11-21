# Operations

How this scanner is run in the cloud today. There is **no** generic staging→production web app. Product deploy is GitHub Actions jobs + a Cloudflare Worker. Kit `scripts/deploy.sh` / `deploy.yml` are placeholders until onboarding E9 rewrites or removes them.

## Environments

| Environment | What runs | Deploys / runs when | Secrets live in |
|---|---|---|---|
| local | pytest, optional CLI (`data_update`, setup modules) | you run it | Prefer none; if needed, gitignored `.env` from `.env.example` |
| GitHub Actions (CI) | tests, gates, gitleaks | every PR / push per `ci.yml` | none required for unit tests |
| GitHub Actions (ops) | bootstrap, verify, smoke, approve, Worker deploy | manual `workflow_dispatch` or dispatch events | Repo **Actions** secrets (SETUP.md) |
| Cloudflare Worker | Telegram webhook | `setup-deploy-worker.yml` | Worker secrets copied from GitHub by that workflow |
| `state` branch | cache, reports, future positions/events | workflows that commit to `state` | same Actions secrets; branch is private repo data |

There is no separate staging URL. Use **Scanner Test** Telegram chat and paper Alpaca for dry runs.

## Deploy (as built)

1. **Code:** merge PR to `main` → `ci.yml` must be green (SPEC §20.1 gates).
2. **Worker (after T8-shaped code on main):** Actions → **setup-deploy-worker** → Run workflow. Then **setup-set-webhook** with `WORKER_URL`. Done when Scanner Test shows setup complete.
3. **Do not** use kit `.github/workflows/deploy.yml` / `scripts/deploy.sh` for this product until E9 adapts them; they expect `APP_URL` / `DEPLOY_TOKEN` and exit 1 today.

One-time account setup: `SETUP.md` (Alpaca paper, Massive, Finnhub, Anthropic, Telegram, Cloudflare, fine-grained `GH_DISPATCH_TOKEN`).

## Roll back

- **App code:** revert/merge fix on `main`; CI re-runs. No auto-promote to a host beyond git.
- **Worker:** re-run **setup-deploy-worker** from a known-good `main` commit (checkout that ref if the workflow allows, or revert on main first).
- **Webhook:** re-run **setup-set-webhook** after Worker URL or secrets change.
- **Leaked key:** revoke at provider, update GitHub secret, redeploy Worker if the secret is on the Worker (`SETUP.md` “If a key leaks”).

## Config and data changes

- Thresholds and strategy lifecycle states: `scanner/config.yaml`. **Never** change strategy lifecycle states in a coding agent PR—trader only (`CLAUDE.md`).
- New env/secret names: add to `.env.example`, SETUP.md / this doc, and GitHub (and Worker via deploy workflow) in the same change.
- Cache on `state` is append-style Parquet days (immutable files). Do not rewrite historical day files.
- Schema changes to state/events/reports: bump `schema_version` and migrate (SPEC); none required for onboarding docs.

## Scheduled product jobs

| Job | Status today |
|---|---|
| Nightly scan / Telegram report | Not scheduled (T12 / T10) |
| Preopen renew / expire | Not scheduled (T12) |
| Reconcile / dead-man | Not scheduled (T9) |
| Bootstrap / incremental data | `bootstrap.yml` manual; `data_update` CLI |
| Approve on tap | `approve.yml` via Worker `repository_dispatch` |
| Paper smoke | `smoke.yml` manual |

## Health and monitoring

- **CI:** PR checks must stay green; mutation and ratio gates fail closed once money modules exist.
- **Worker:** Telegram webhook; failed secret/HMAC returns without dispatch. Dead-man cron is T9.
- **Verify:** `setup-verify-apis` writes `state/verify_report.json` and notifies test chat.
- **Logs:** GitHub Actions job logs; Cloudflare Worker logs in CF dashboard. No secrets in messages (security.md).
- **Uptime:** no `/health` web app. Practical check: send a test command in Scanner Test after Worker deploy; run smoke against paper.

## When it breaks

1. Check latest failed Actions run and Scanner Test messages.
2. If Worker/webhook: redeploy Worker and set-webhook; confirm chat IDs.
3. If broker: confirm paper account `PA…` / ACTIVE; run smoke; never point at live.
4. If data: re-run bootstrap/update; do not hand-edit Parquet.
5. Fix forward with a failing test → patch → `/ship`. Log ops gaps in `docs/backlog.md` (tag `ops`).

## Cost (from SETUP.md)

Roughly Massive Stocks Starter (~$29) + small Anthropic spend; GitHub/Alpaca paper/Finnhub/Cloudflare/Telegram free tiers.

## Dry-run ticket (Telegram tap without broker)

1. Ensure GitHub secrets: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_TEST_CHAT_ID`, `TELEGRAM_CHAT_ID` (same Himan chat for taps), `APPROVAL_HMAC_SECRET`, Worker secrets already deployed.
2. Actions → **dry-run-ticket** → Run workflow.
3. Himan gets one FOCUS-style HTML ticket with Approve / Skip / Chart.
4. Tap ✅ → Worker → `approve.yml` → `DRY-RUN approved — no broker order placed` (no Alpaca).
5. Pending JSON on `state` at `state/dry_run/pending/<approval_id>.json`.
6. After merging Worker `skip:`/`chart:` changes, re-run **setup-deploy-worker**.
