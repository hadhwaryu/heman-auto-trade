# Plan: telegram-dry-run-ticket

## Goal

Ship [docs/features/telegram-dry-run-ticket.md](../../docs/features/telegram-dry-run-ticket.md): a manual dry-run FOCUS ticket in Telegram with HMAC buttons, a pending record on `state`, and approve/skip notices that never touch Alpaca.

## Done when

- R1 → `tests/unit/app/test_dry_run_ticket_message.py::test_message_has_ticket_fields_and_three_buttons`
- R2 → `tests/unit/app/test_dry_run_ticket_message.py::test_approve_and_skip_callback_hmac_matches_worker_scheme`
- R3 → `tests/unit/app/test_dry_run_pending_store.py::test_post_persists_pending_dry_run_approval`
- R4 → `tests/unit/app/test_approve_dispatch.py::test_dry_run_approve_notifies_and_skips_broker`
- R5 → `tests/unit/app/test_approve_dispatch.py::test_dry_run_skip_notifies_and_skips_broker`
- R6 → `worker/test/webhook.test.ts` (Chart / unknown non-order callback does not dispatch broker; approve/skip still dispatch)
- R7 → `tests/unit/app/test_dry_run_ticket_message.py::test_rendered_body_contains_no_secret_values`
- R8 → `tests/unit/workflows/test_dry_run_ticket_workflow.py::test_workflow_requires_secrets_and_is_manual_dispatch`

## Design

Two options for pending storage:

1. **Dry-run-only JSON on `state`** (`state/dry_run/pending/<id>.json`) — small, no full event log. Fast. Risk: parallel to future T9 store; needs a clear `kind: dry_run` so T9 can migrate or ignore.
2. **Wait for T9 event store** — correct long-term, blocks “tap tomorrow.”

**Recommend (1)** with `schema_version` and `kind: dry_run`. T9 later absorbs or deletes the path.

```mermaid
flowchart LR
  WF[dry-run-ticket.yml] --> Render[render + HMAC buttons]
  Render --> TG[Telegram test chat]
  Render --> ST[state dry_run pending]
  TG --> Worker
  Worker --> Disp[repository_dispatch]
  Disp --> AD[approve_dispatch]
  AD --> Notice[Telegram dry-run notice]
  AD -.->|never| Alpaca
```

## Security

Covered by the feature spec (Telegram output, HMAC, fail-closed, no Alpaca on dry-run). Plan adds: workflow must not print secrets; pending JSON must not store raw HMAC secret (only approval id + kind + ticket fields).

## Tasks

- [x] **T1** Write failing tests for message render + HMAC callback data + no secrets in body (R1, R2, R7).
  - Check: `uv run pytest tests/unit/app/test_dry_run_ticket_message.py -q` fails for missing module/functions

- [x] **T2** Implement pure render + HMAC helpers (no network) so T1 passes.
  - Check: same pytest file green

- [x] **T3** Write failing tests for pending store persist/load (R3).
  - Check: `uv run pytest tests/unit/app/test_dry_run_pending_store.py -q` fails for the right reason

- [x] **T4** Implement dry-run pending store + wire post path (filesystem behind app, not core).
  - Check: T3 green

- [x] **T5** ⚠ Write failing tests for approve_dispatch dry-run approve/skip with no Alpaca (R4, R5); extend Worker tests for `skip:` if needed (R5, R6).
  - Check: those tests fail until implementation

- [x] **T6** ⚠ Implement approve/skip dry-run handling; Worker `skip:` callback → dispatch with `action: skip` if not already supported.
  - Check: T5 tests green; `cd worker && npm test`

- [x] **T7** Add `dry-run-ticket.yml` + workflow lint test (R8); CLI/module entry `python -m scanner.app.dry_run_ticket`.
  - Check: `uv run pytest tests/unit/workflows/test_dry_run_ticket_workflow.py -q`

- [x] **T8** Docs touch-ups for /ship: feature status, operations “how to run dry-run-ticket”, security row if new path names appear.
  - Check: files exist; no SPEC.md edit

## Docs to update

`docs/features/telegram-dry-run-ticket.md` (built), `docs/operations.md` (runbook), `docs/security.md` if pending path is new write surface, `docs/architecture.md` one line on dry-run path. Not AGENTS.md unless commands change.

## Notes

- Onboarding parked: stash `stash@{0}` on `chore/onboarding` (E6 waiting OK). Resume separately.
- After this ships: start **T9** on a new branch from main (option 1). Do not mix T9 into this PR.
- Anthropic/DeepSeek unchanged; not used here.
- Ship review: Telegram `callback_data` ≤ 64 bytes — approve/skip use first 16 hex chars of HMAC-SHA256 on Python + Worker; persist pending only after successful sendMessage.
