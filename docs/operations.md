# Operations

## Dry-run ticket (Telegram tap without broker)

1. Ensure GitHub secrets exist: `TELEGRAM_BOT_TOKEN`, `TELEGRAM_TEST_CHAT_ID`, `TELEGRAM_CHAT_ID` (same Himan chat for taps), `APPROVAL_HMAC_SECRET`, Worker webhook secrets already deployed.
2. Actions → **dry-run-ticket** → Run workflow.
3. Himan test chat gets one FOCUS-style HTML ticket with Approve / Skip / Chart.
4. Tap ✅ → Worker → `approve.yml` → notice `DRY-RUN approved — no broker order placed` (no Alpaca keys used).
5. Pending JSON lives on the `state` branch under `state/dry_run/pending/<approval_id>.json`.
