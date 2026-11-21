# Feature: Telegram dry-run ticket

- Status: built
- Risk: high
- Key files: `scanner/app/dry_run_ticket.py`, `scanner/app/dry_run_ticket_message.py`, `scanner/app/dry_run_pending_store.py`, `scanner/app/approve_dispatch.py`, `.github/workflows/dry-run-ticket.yml`, `.github/workflows/approve.yml`, `worker/src/index.ts`

## Problem and goal

The Worker and approve job are live, but there is no ticket message with Approve / Skip buttons. The trader needs a real Telegram message they can tap tomorrow, without waiting for full T10 nightly layout or T12 cron. This feature posts a single dry-run FOCUS-style ticket to the test chat (today: Himan / `TELEGRAM_TEST_CHAT_ID`), with HMAC-signed buttons, and stores a pending approval so Approve does not place broker orders—it replies with a clear dry-run outcome instead.

## Requirements

- R1. When the dry-run ticket workflow runs with required Telegram and HMAC secrets, the app shall post one HTML Telegram message to `TELEGRAM_TEST_CHAT_ID` that includes ticker, strategy code, buy/stop/target/shares fields, and inline buttons ✅ Approve, ⏭ Skip, and 📈 Chart.
- R2. When Approve or Skip buttons are built, the app shall set callback data to `approve:<approval_id>:<hmac>` or `skip:<approval_id>:<hmac>` where `<hmac>` is the first 16 hex chars of HMAC-SHA256 of the approval id with `APPROVAL_HMAC_SECRET` (Telegram `callback_data` ≤ 64 bytes; Worker verifies the same truncation).
- R3. When the dry-run ticket is posted, the app shall persist a pending approval record on the `state` branch under a fixed dry-run path so a later tap can find it by approval id.
- R4. When `approve_dispatch` receives an approve action for a stored dry-run pending approval, the app shall transition that approval, send a Telegram notice that the dry-run was approved and that no broker order was placed, and shall not read or use Alpaca keys.
- R5. When `approve_dispatch` receives a skip action for a stored dry-run pending approval, the app shall mark it skipped, notify Telegram, and place no broker order.
- R6. When Chart is tapped, the Worker or follow-up path shall not place orders; Chart may no-op or open a non-order acknowledgment (default: answer the callback only; no broker).
- R7. When the dry-run message body is rendered, the app shall not include bot tokens, API keys, or HMAC secrets in the message text or logs.
- R8. When required secrets are missing, the dry-run workflow shall fail closed without posting a partial unsigned message.

## Out of scope

Full SPEC §16.1 nightly sections (header, FORMING, MOVERS, overflow “More”, report JSON); position-management buttons; real Alpaca placement on Approve; T9 reconcile / general event store; Anthropic/DeepSeek text; changing SPEC.md; nightly cron (T12).

## Experience

Trader runs Actions workflow **dry-run-ticket** (manual). Himan chat gets one ticket message. Tap ✅ → ⏳ → notice that dry-run approved, no order. Tap ⏭ → skipped notice. No paper fill.

## Data and interfaces

- New: `scanner/app/` module to render + send dry-run ticket; small pending-approval store read/write for dry-run only; workflow `dry-run-ticket.yml` (`workflow_dispatch`).
- Env (existing): `TELEGRAM_BOT_TOKEN`, `TELEGRAM_TEST_CHAT_ID`, `APPROVAL_HMAC_SECRET`; approve job also uses `TELEGRAM_CHAT_ID` (must remain the chat that receives taps—today the same Himan id).
- State: pending dry-run approval JSON on `state` branch (path decided in plan; schema_version required).
- Fixture ticket defaults: synthetic `QBRK`-shaped levels from config/fixtures (no live scan).

## Security

| Item | Threat | Mitigation | Category |
|---|---|---|---|
| Telegram send (output) | Secret leak in message/logs | Redact; never interpolate env secrets into text | No secrets in output |
| HMAC / approval id (input to Worker) | Forged tap | Existing Worker webhook + chat + HMAC checks | AuthZ |
| Pending store on `state` | Tamper / wrong id | Only Actions with secrets write; approve matches id + dry-run kind | Input validation |
| Approve path | Accidental broker order | Dry-run kind forbids Alpaca; no Alpaca env required on that branch | Safe failure |
| Workflow dispatch | Unsigned post | Fail if secrets missing | Safe failure |

## Verification

- Unit: render includes required fields and three buttons; HMAC matches Worker scheme; secrets absent from body.
- Unit/contract: approve/skip dry-run updates store and sends notice; Alpaca session never constructed.
- Workflow lint: `dry-run-ticket.yml` exists, manual dispatch, uses test chat secret names.
- Manual: run workflow → message in Himan → tap Approve → dry-run notice, no Alpaca order.

## Open questions

None. Defaults: fixture `QBRK`-style ticket; Chart = callback ack only; pending path `state/dry_run/pending/<approval_id>.json`; Skip uses `skip:` callback prefix handled by extending Worker command/callback parsing only as needed for skip (if Worker today only handles `approve:`, plan must add `skip:` without broker).

---

## How it works

1. `dry-run-ticket.yml` checks out `state`, runs `python -m scanner.app.dry_run_ticket`, commits pending JSON.
2. Message render signs Approve/Skip with HMAC-SHA256 of the approval id; Chart is `chart:<id>` only.
3. Worker accepts approve/skip (HMAC), answers Chart without dispatch.
4. `approve.yml` loads `DRY_RUN_STATE_ROOT`, updates pending, notifies Telegram, never touches Alpaca.

## Tests

- R1 → `tests/unit/app/test_dry_run_ticket_message.py::test_message_has_ticket_fields_and_three_buttons`
- R2 → `tests/unit/app/test_dry_run_ticket_message.py::test_approve_and_skip_callback_hmac_matches_worker_scheme`
- R3 → `tests/unit/app/test_dry_run_pending_store.py::test_post_persists_pending_dry_run_approval`
- R4 → `tests/unit/app/test_approve_dispatch.py::test_dry_run_approve_notifies_and_skips_broker`
- R5 → `tests/unit/app/test_approve_dispatch.py::test_dry_run_skip_notifies_and_skips_broker`
- R6 → `worker/test/webhook.test.ts` (chart + skip cases)
- R7 → `tests/unit/app/test_dry_run_ticket_message.py::test_rendered_body_contains_no_secret_values`
- R8 → `tests/unit/workflows/test_dry_run_ticket_workflow.py::test_workflow_requires_secrets_and_is_manual_dispatch`

## History

- 2026-11-20 · proposed → approved → built · branch `feat/telegram-dry-run-ticket`
