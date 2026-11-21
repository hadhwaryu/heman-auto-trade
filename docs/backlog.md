# Backlog

What's left to do. Start an item with Plan mode; /ship removes it when its PR is ready.
Tags: bug · gap · debt · security · refactor · ops. Priority: P1 (next) → P3 (someday).

| Pri | Tag | Item | Where | Notes |
|---|---|---|---|---|
| P1 | gap | Assemble NightlyView + ReportDraft from dry_run/live scan; wire `run_nightly` to `publish_nightly` + `post_nightly` | `scanner/app/nightly.py` | Placeholder Telegram post until this lands |
| P1 | gap | Persist real pending approvals for Worker taps (not only dry_run store) | `approve_dispatch` / preopen store | Today taps only resolve `dry_run/pending/` |
| P1 | ops | Trader: Actions → nightly `workflow_dispatch` to prove test-chat delivery | GitHub Actions | T12 Done-when |
| P1 | ops | T13 L2/L3 Claude digest tasks | Claude app | Not in repo |
| P2 | ops | After T12: 12-month replay → 20 chart reviews → paper (§19) | trader | |
| P2 | ops | Replace `scripts/deploy.sh` stub | `scripts/deploy.sh` | Deploy workflow exits 1 |
| P3 | debt | Live Massive path inside nightly (bootstrap/update before features) | `nightly.yml` / `data_update` | Fixture path works without it |
| P2 | security | Allowlist `http`/`https` for dashboard headline hrefs | `dashboard-render.ts` | Bugbot #46; escape-only today |
| P2 | ops | Raise Worker Stryker on dashboard modules to §20.1 90% | `worker/` | ~81% after desk feature |

## Tool notes
How the AI tools behaved (surprised, failed, impressed). /ship asks once per change. Becomes rules, habits, and product opinions.

| Date | Plan | What happened | Takeaway |
|---|---|---|---|
