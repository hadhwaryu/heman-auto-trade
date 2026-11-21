# AGENTS.md

Always-on context for any coding agent (Cursor, Claude Code). Keep under 100 lines.

## Project
<!-- One or two sentences: what this repo does and who uses it. -->

## Stack
<!-- Language, framework, package manager, test runner. -->

## Commands
<!-- Only commands verified to work. -->
- Install:
- Run:
- Test (all, with coverage):
- Test (security):
- Test (UI, web apps):
- Lint / typecheck:
- Security scans:

## How work happens
Three sizes:
- **Tiny** (the diff fits in one sentence): Agent mode, with a test → `/ship`.
- **Change** (several files or unclear approach): Plan mode → save plan to `.cursor/plans/` → Build → `/ship`.
- **Feature** (new capability with real unknowns): one worktree agent: `/spec` → approve `docs/features/<feature>.md` → same agent, Plan mode from the spec → Build → `/ship`.
One change type per PR (dependencies, formatting, refactor, behavior). If a build goes wrong, fix the plan or spec and rebuild; don't patch with follow-up prompts.

## Testing policy
- Tests first: write failing tests, then the code that makes them pass.
- Every behavior change ships with tests: happy path, edge cases, failures, and the security categories in docs/security.md.
- Mock external services. Tests never use real secrets or hit live accounts.
- Coverage floor lives in CI (COV_MIN or the test runner's threshold). Raise it when coverage rises. Never lower it.
- Before refactoring code with thin coverage, add characterization tests that pin current behavior.

## Security rules
- Secrets only from environment variables. Never hardcode, log, print, or include them in messages, errors, responses, or files.
- Treat every external input as untrusted: validate type, size, and format before use.
- Every network call has a timeout. Every retry has a ceiling.
- Never build shell commands, SQL, HTML, file paths, or eval input from untrusted data without escaping or parameterizing.
- Any new input, output, secret, or external write is added to docs/security.md with a test.
- Ask before adding a dependency. Confirm the package name and publisher are real.

## Conventions
<!-- Naming, structure, error handling, logging style observed in the code. -->

## Never do
- Never commit secrets, API keys, or .env files.
- Never weaken, skip, or delete a test to make it pass.
- Never change dependencies, CI, hooks, or security config without asking first.
- Never push to main directly.
- Never work around a block from .cursor/hooks. Ask the user instead.
<!-- Project-specific items below. -->

## High-risk paths
<!-- Code touching auth, secrets, user data, payments, or external writes. Ask before changing; full human review on PRs. -->

## Docs map
- docs/architecture.md: what this is, how it works, modules, tech debt, refactor roadmap, decisions
- docs/features/: one doc per feature: its spec before it's built, its living doc after
- docs/security.md: threat model and required security tests
- docs/operations.md: environments, deploy, rollback, monitoring
- docs/backlog.md: what's left to do, plus tool notes
- .cursor/plans/: one plan per change (archive/ when shipped)
