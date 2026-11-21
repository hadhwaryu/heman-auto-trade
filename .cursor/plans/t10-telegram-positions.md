# T10 · Telegram message, report JSON, position management

## Goal
SPEC §13 + §16. Nightly HTML message, notifications, versioned report JSON, management rules → approval/action mapping. REVIEW merge.

## Tasks
- [ ] test-author: failing tests for every Done-when + §13 rules + §16.1–§16.4
- [ ] Implement pure management evaluators in `scanner/core/positions/` (no I/O)
- [ ] Nightly message renderer + 4096 overflow → "More"
- [ ] Report JSON schema + writer contract
- [ ] Notifications strings (§16.2)
- [ ] Dry-run mode posts to test chat (wire to existing dry-run ticket where possible)
- [ ] Snapshot mock for trader approval (lock once approved)
- [ ] test-auditor on money/management
- [ ] reviewer APPROVE
- [ ] Open REVIEW PR; stop for trader merge

## Out of scope
- T12 nightly.yml / preopen / weekly orchestration
- Live trading paths
