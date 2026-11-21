# Feature: <name>

- Status: proposed | approved | built | deprecated
- Risk: low | medium | high
- Key files: <!-- filled when built -->

<!-- This file is the feature's spec before it's built, and its living documentation after.
     /spec writes the top half (status: proposed). You approve it (status: approved).
     Plan mode plans from it. /ship marks it built and fills the bottom half. -->

## Problem and goal
<!-- Who it's for, what problem it solves, why now. 2-4 sentences. -->

## Requirements
<!-- Numbered, testable. Format: "When <situation>, the app shall <behavior>." Each one gets a test. -->
- R1. When …, the app shall …
- R2.

## Out of scope
<!-- What this feature deliberately won't do. Prevents the agent from over-building. -->

## Experience
<!-- For user-facing features: screens or flows, empty/loading/error states, key interactions. -->

## Data and interfaces
<!-- New or changed data, APIs, files, config, env vars. -->

## Security
<!-- New inputs, outputs, secrets, external writes; the threat and mitigation for each; docs/security.md category. -->

## Verification
<!-- How we'll know it works end to end: the tests (unit, security, UI) and one manual check. -->

## Open questions
<!-- Must be empty before status: approved. -->

---
<!-- Filled by /ship once built. -->

## How it works
<!-- Main flow and components, as built. -->

## Tests
<!-- Requirement → test file/name, e.g. R1 → tests/test_export.py::test_export_matches_table -->

## History
<!-- date · plan (.cursor/plans/archive/…) · PR -->
