# Security

_Last reviewed: 2026-11-21_

## Assets
Paper trading book, nightly report JSON on `state`, Telegram bot, Alpaca paper keys, approval HMAC, GitHub dispatch token, dashboard access secret.

## Secrets inventory
| Secret (env var name) | Used by | Where it's stored | Scope / least privilege | Rotation |
|---|---|---|---|---|
| DASHBOARD_ACCESS_SECRET | Cloudflare Worker (`GET /dashboard`, `GET /api/report`) | Cloudflare Worker secret | Bearer gate for read-only night desk; not used for orders | Rotate in CF; update local `.env` only if testing |
| DASHBOARD_GITHUB_TOKEN | Worker dashboard Contents fetch (optional) | GitHub Actions secret → CF via setup-deploy-worker | Contents: Read on this repo (`state` reports) | Rotate in GitHub + re-run setup-deploy-worker |
| GH_DISPATCH_TOKEN | Worker (dispatch + Contents read for dead-man / dashboard fallback) | Cloudflare Worker secret | Repo dispatch + read `state` contents | Rotate in GitHub + CF |
| TELEGRAM_WEBHOOK_SECRET | Worker Telegram webhook | Cloudflare Worker secret | Webhook verification only | Rotate with bot webhook |
| TELEGRAM_CHAT_ID | Worker (tap/command allowlist) + Actions | CF + GitHub Actions | Main Scanner group only | Update both places if chat moves |
| TELEGRAM_TEST_CHAT_ID | Worker (tap allowlist) + dry-run / nightly test posts | CF + GitHub Actions | Scanner Test group; optional empty on Worker | Update both places if chat moves |
| APPROVAL_HMAC_SECRET | Worker + Actions approve path | CF + GitHub Actions | Sign/verify approval ids | Rotate both places |
| ALPACA_API_KEY_ID / ALPACA_API_SECRET_KEY | Actions approve / verify only | GitHub Actions | Paper account only | Rotate in Alpaca + GH |

Use separate keys for development, test, and production. Production keys never live on a dev machine or in an agent's environment.

## Trust boundaries
**Untrusted inputs** (every place outside data enters): HTTP requests, form fields, query params, API responses, webhooks, uploaded files, CLI args, scraped or fetched web content, LLM output.

**Output channels** (every place data leaves): logs, HTTP responses, rendered HTML, emails or chat messages, files, outbound API calls.

## Threats and mitigations
| Threat | Where | Mitigation | Test |
|---|---|---|---|
| Secret leaked to logs, responses, messages, or commits | Worker HTML/JSON, Telegram | Never interpolate env secrets; gitleaks | `worker/test/dashboard-auth.test.ts` |
| Unauthenticated dashboard read | `GET /dashboard`, `GET /api/report` | Bearer `DASHBOARD_ACCESS_SECRET`; Telegram secret does not unlock | `worker/test/dashboard-auth.test.ts` |
| XSS via report headlines | Dashboard HTML | Escape all text; CSP `default-src 'none'` + inline styles only | `worker/test/dashboard-render.test.ts` |
| Wide-open CORS / missing CSP | Dashboard responses | No `Access-Control-Allow-Origin: *`; CSP headers | `worker/test/dashboard-auth.test.ts` |
| Broker keys in browser path | Dashboard fetch | Contents API to `state` only; no Alpaca/Massive/Finnhub | `worker/test/dashboard-fetch.test.ts` |

## Required security test categories
Tests live in `tests/security/`. Each category applies if the repo has that surface; mark N/A with a reason otherwise.

1. **No secrets in output.** Logs, responses, rendered pages, messages, errors, and written files never contain a secret value. Test: set a fake secret, exercise the code, assert it never appears.
2. **Secrets from environment only.** No hardcoded credentials. A missing secret fails fast with a message naming the variable, never its value. Repo hygiene test: no tracked .env or key files, and .gitignore covers them.
3. **Input validation.** Every untrusted input rejects malformed, oversized, wrong-type, and malicious values.
4. **Authentication and authorization.** Protected routes and actions reject anonymous users, and users can only reach their own data. Destructive actions need confirmation or elevated rights.
5. **Injection.** No shell, SQL, HTML, path, or eval built from untrusted data. Includes XSS: user content is escaped when rendered. Path traversal (`../`) is rejected.
6. **Safe failure.** Timeouts on every network call, bounded retries, and errors that don't expose stack traces or internals to users.
7. **Dependencies and supply chain.** Pinned versions, audit clean (pip-audit / npm audit) or exceptions recorded below, no unknown or typo-named packages.
8. **Prompt injection** (if external text reaches an LLM or agent). External text can't trigger tools, actions, or data leaks.
9. **Web hardening** (if it serves web pages or APIs). Security headers and a content security policy, restrictive CORS, CSRF protection on state-changing requests, secure and httpOnly cookies, rate limiting on auth and expensive endpoints.

## Accepted risks
| Risk | Why accepted | Revisit |
|---|---|---|
| No rate limit on dashboard Bearer auth | Single-operator private Worker; constant-time compare only | Before sharing URL beyond one trader |
| 503 vs 401 when dashboard secret unset | Fail-closed; small config oracle | If Worker is ever multi-tenant |
