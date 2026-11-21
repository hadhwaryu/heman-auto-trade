# Nightly scan pipeline (Change / Feature glue)

## Goal
Wire deferred T12 scan body: fixture `run_dry_run` → NightlyView + report JSON → `post_nightly`, and teach `nightly.yml` to commit `reports/`.

## Done when
- [ ] `scanner.app.dry_run.run_dry_run` exists; dry-run regression no longer xfail
- [ ] Nightly can render+post HTML via `post_nightly` when a view is built
- [ ] Report written at state-branch `reports/YYYY-MM-DD.json`
- [ ] Pending dry-run approvals saved for focus ids
- [ ] Workflow `git add reports state`
- [ ] §20.1 gates green; REVIEW PR

## Tasks
- [ ] Failing tests: dry_run contract (un-xfail), nightly posts HTML when fixture set, report path, workflow lint for `git add reports`
- [ ] Implement dry_run + view/report assembler (fixture first)
- [ ] Wire `run_nightly` / `main` to assembler + `post_nightly`
- [ ] Fix nightly.yml commit step
- [ ] Gates + PROGRESS + REVIEW PR

## Notes
- Stack on/after #34 (`post_nightly_message` restore).
- Do not import `tests/` from production code; copy fixture loaders into `scanner/app/`.
- Approve taps stay dry-run store until a real pending store is hooked (PROGRESS note).
