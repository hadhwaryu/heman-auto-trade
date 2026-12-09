# Private publication review

Status: **Not cleared for public release.** This file is an internal review record; exclude it from any public export.

## Repository-specific decision

Do not flip visibility. The state branch contains 601 cache files plus reports and operational state. Exclude all state, market-data caches, account identifiers, order routing, deployment hooks and proprietary strategy parameters from a fresh public demo. Audit workflow permissions and the broad tests/ Gitleaks exclusion; root license absent.

## Revised owner direction

Aim to publish the substantive engineering project, including owned strategy implementations, algorithms, architecture and tests where licensing permits. Do not strip useful functionality solely because it is trading-related. Remove sensitive account information, credentials, actual reports, operational state, private configuration and non-redistributable data from the public release. Prefer a clean-history export when the original contains private refs or historical material. Preserve existing operational data privately until dependencies and retention needs have been checked; no destructive cleanup or visibility change is authorized by this review record.

## Required release checks

- [ ] Review every exported file, including images, generated assets and metadata.
- [ ] Scan all source refs and historical commits for secrets and confidential data; rotate any exposed credentials.
- [ ] Independently initialize a fresh repository from an explicit allowlist where required; do not copy .git or operational branches.
- [ ] Run dependency vulnerability and license checks; preserve required attribution.
- [ ] Review CI, workflow permissions, application boundaries and tests.
- [ ] Run secret scanning again on the exact staged export and verify reproducible setup.
- [ ] Obtain explicit owner approval before changing visibility or publishing an export.

Initial inventory and selected pattern checks are not a complete security audit. No release clearance is implied.
