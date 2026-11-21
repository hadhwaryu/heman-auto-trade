# Security

_Last reviewed: 2026-11-20_

## Assets

- Broker paper credentials and ability to place/cancel paper orders
- Telegram bot token and chat IDs (trader’s private groups)
- Approval HMAC (forged Approve = unauthorized order path once tickets exist)
- Market-data and Anthropic API keys
- Cloudflare Worker deploy token and `GH_DISPATCH_TOKEN`
- Private GitHub repo, `state` branch (positions, cache, event log when T9 lands)
- Trading math integrity (wrong size/stop is financial risk even on paper)

## Secrets inventory

| Secret (env var name) | Used by | Where stored | Scope / least privilege | Rotation |
|---|---|---|---|---|
| `MASSIVE_API_KEY` | data fetch | GitHub Actions secrets | Stocks Starter API | Provider dashboard |
| `FINNHUB_API_KEY` | earnings/financials | GitHub Actions secrets | Free tier | Provider dashboard |
| `ANTHROPIC_API_KEY` | verify / future digests | GitHub Actions secrets | Spend-capped key | Console; set monthly limit |
| `ALPACA_API_KEY_ID` / `ALPACA_API_SECRET_KEY` | paper broker | GitHub Actions secrets | **Paper account only** | Alpaca paper keys |
| `TELEGRAM_BOT_TOKEN` | bot + Worker | GitHub + Worker secrets | One bot | BotFather `/revoke` then redeploy Worker |
| `TELEGRAM_CHAT_ID` / `TELEGRAM_TEST_CHAT_ID` | allowlisted chats | GitHub + Worker | Main vs test groups | Re-run telegram-discover |
| `TELEGRAM_WEBHOOK_SECRET` | Worker webhook | GitHub + Worker | Telegram header check | Regenerate 64-char; redeploy + set-webhook |
| `APPROVAL_HMAC_SECRET` | sign/verify taps | GitHub + Worker | Approval ids only | Regenerate; redeploy Worker |
| `CLOUDFLARE_API_TOKEN` / `CLOUDFLARE_ACCOUNT_ID` | Worker deploy | GitHub Actions secrets | Edit Workers template | Cloudflare dashboard |
| `GH_DISPATCH_TOKEN` | Worker → GitHub | Worker secret | Fine-grained: one repo, Actions write | Rotate yearly |
| `WORKER_URL` | set-webhook | Actions input / env | Public Worker URL (not a secret value, but config) | — |

No production broker keys. No `ALPACA_BASE_URL`. Local `.env` is gitignored; prefer Actions secrets over a laptop `.env`.

## Trust boundaries

**Untrusted inputs**
- Telegram webhook body (Worker)
- GitHub `repository_dispatch` / `GITHUB_EVENT_PATH` payload (`approve_dispatch`)
- Massive / Finnhub / Alpaca / uptrend CSV HTTP responses
- CLI args to `data_update`, setup scripts
- LLM/classifier text when wired (treat as untrusted; never drives arithmetic)
- Config YAML is trader-controlled but still validated at load

**Output channels**
- Telegram messages (main + test)
- GitHub Actions logs
- Commits to `state` branch (cache, reports, future event log)
- Outbound HTTPS to Massive, Finnhub, Alpaca paper, Telegram, GitHub API, Anthropic
- Worker responses to Telegram

## Threats and mitigations

| Threat | Where | Mitigation | Test |
|---|---|---|---|
| Secret in git history / tracked files | repo | `.gitignore`, gitleaks in CI, hygiene tests | `tests/security/test_repo_hygiene.py`, `tests/unit/workflows/test_secret_hygiene.py`, gitleaks |
| Secret in Telegram / logs | approve, Worker, events | Reject notices omit tokens; Worker must not echo secrets; event redaction (T9) | `test_approve_dispatch.py::test_reject_notice_does_not_include_the_token`; Worker Vitest secret canaries |
| Forged Approve tap | Worker | Webhook secret + chat ID + HMAC over approval id | `worker/test/webhook.test.ts` |
| Dry-run ticket / pending JSON | `dry-run-ticket.yml`, `state/dry_run/pending/` | No Alpaca env on workflow; pending has no HMAC secret; approve path never constructs Alpaca | `tests/unit/app/test_dry_run_ticket_message.py`, `test_approve_dispatch.py`, `test_dry_run_ticket_workflow.py` |
| Live broker / wrong account | Alpaca adapter | Hard-coded paper host; PA + ACTIVE guard before orders | `tests/contract/adapters/test_alpaca_paper.py` |
| Order without approval / event | execution path | Intents pure; place only after approval flow (SPEC §12); event-before-action (T9) | Execution unit/stateful; T9 backlog |
| Worker places orders | Worker | No Alpaca calls in Worker | Workflow lint: no ALPACA in Worker deploy secrets path used for trading; Worker tests |
| Wrong sizing / threshold drift | core money | Decimal-only; config thresholds; mutation + ratio gates | Money unit/property + mutmut CI |
| Prompt injection → orders | classifier / digests | AI judgment only; no order decisions from text (SPEC) | Policy; classifier adapter not live on order path |
| Kit CD deploy with wrong secrets | `deploy.yml` | Do not use for this product until E9 removes/rewrites | Onboarding backlog |

## High-risk paths

- `scanner/core/risk/`, `allocation/`, `execution/`, `positions/` (when filled)
- `scanner/adapters/alpaca_paper.py`
- `worker/src/index.ts`
- `scanner/app/approve_dispatch.py`, `paper_smoke.py`
- `.github/workflows/{approve,smoke,setup-deploy-worker,ci}.yml`
- `scanner/config.yaml` risk / strategy-state keys (trader-only state changes)

## Required security test categories

1. **No secrets in output.** Applies. Partial coverage (approve reject notice, Worker canaries, event redaction TBD T9). Kit hygiene + workflow tests. More `tests/security/` cases in E7.
2. **Secrets from environment only.** Applies. Covered by `tests/security/test_repo_hygiene.py` and `tests/unit/workflows/test_secret_hygiene.py`.
3. **Input validation.** Applies (webhook, dispatch payload, HTTP JSON). Worker + approve_dispatch + adapter contract tests. Expand in E7 where gaps found.
4. **Authentication and authorization.** Applies as chat-ID allowlist + HMAC + webhook secret (not end-user accounts). Worker tests. N/A for multi-user auth.
5. **Injection.** Applies lightly (no SQL/HTML UI). Path/shell: avoid building commands from untrusted data. Workflow/python hygiene. XSS N/A (no web UI).
6. **Safe failure.** Applies. HTTP retries/timeouts in adapters; paper guard fail-closed; missing session fail-closed.
7. **Dependencies and supply chain.** Applies. `uv.lock` / `package-lock.json`; dependabot added by kit; audits in E7.
8. **Prompt injection.** Applies when Anthropic digests/classifier live. Today: verify-only / mapping injection at detect boundary. Mitigate: JSON schema, no tools on order path.
9. **Web hardening.** Partial: Worker is an HTTPS webhook endpoint (secret header), not a public multi-page app. Full CSP/CORS/cookie suite N/A for Telegram bot UX. Rate limiting / abuse: Telegram + CF edge [VERIFY].

## Accepted risks

- Paper trading only; live keys out of scope by design.
- `approve_dispatch` cannot place yet — reduces blast radius until pending tickets exist; then authZ tests must stay green.
- Generic kit `deploy.yml` present but must not be the product deploy path (E9).
