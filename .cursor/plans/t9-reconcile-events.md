# T9 · Reconciliation + event log · REVIEW

## SPEC
§14 Reconciliation, §15 Event log, §21 Dead-man's switch (also §12.3 b/c split + T1, §11.4 inv. 8).

## Plan
1. **Tests first** (this PR): map every Done-when to named tests; stateful Hypothesis for sell-qty invariant; failure paths for event-write abort + mismatch blocks entries; property redaction; Worker dead-man holiday quiet.
2. **`scanner/core/positions/`** (money, pure): broker/state snapshots → mismatch checks, missing-stop auto-repair only, fill/partial/cancel/T1 updates, `mismatch_open` blocks entries.
3. **`scanner/core/events/`**: secret redaction; write-before-action guard; append-only path helpers; `/log` ticker timeline filter.
4. **`scanner/app/reconcile.py`**: pull broker via adapter ports, call core, apply only auto-repair, emit events/notices.
5. **`StateStore` port + in-memory/fs adapter** for events/positions/mismatch flag (tests use fakes).
6. **Alpaca**: list positions/orders/activities needed by reconcile (paper guard unchanged).
7. **`reconcile.yml`**: cron + state-writer concurrency; calls app entrypoint.
8. **Worker**: `scheduled` dead-man — trading day + missing `reports/YYYY-MM-DD.json` → `⚠️ No scan tonight`; holidays quiet.

## Out of scope
T10 message layout, T11 journal/verdicts, T12 full workflow suite, dry-run ticket files.
