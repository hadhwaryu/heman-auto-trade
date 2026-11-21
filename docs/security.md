# Security

_Last reviewed: YYYY-MM-DD_

## Assets
<!-- What's worth protecting: API keys, user accounts and data, admin access, the repo and CI itself. -->

## Secrets inventory
| Secret (env var name) | Used by | Where it's stored | Scope / least privilege | Rotation |
|---|---|---|---|---|
| | | local .env (gitignored) / GitHub secret | e.g. read-only | |

Use separate keys for development, test, and production. Production keys never live on a dev machine or in an agent's environment.

## Trust boundaries
**Untrusted inputs** (every place outside data enters): HTTP requests, form fields, query params, API responses, webhooks, uploaded files, CLI args, scraped or fetched web content, LLM output.

**Output channels** (every place data leaves): logs, HTTP responses, rendered HTML, emails or chat messages, files, outbound API calls.

## Threats and mitigations
| Threat | Where | Mitigation | Test |
|---|---|---|---|
| Secret leaked to logs, responses, messages, or commits | | redaction, gitleaks, hooks | tests/security/... |
| | | | |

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
<!-- Anything knowingly not fixed, why, and when to revisit. -->
