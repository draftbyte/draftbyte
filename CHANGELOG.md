# Changelog

All notable changes to this project will be documented in this file.
The format is based on [Keep a Changelog](https://keepachangelog.com/en/1.1.0/).

## [1.0.0] - 2026-12-04

### Added
- dbcheck tool: single-file, stdlib-only validator for dbcheck provenance
  records (`provenance.json`, format 0.1.0) with a 31-test suite.
- AI manifest schema draft (`ai-manifest.schema.json`).
- Repository standards: AI disclosure policy, contributing guidelines,
  security policy, code of conduct, MIT license.
- Documentation site under `docs/` (GitHub Pages).
- `provenance.json` — this repository's own self-reported provenance record.

### Fixed
- `docs/index.html` now links to `dbcheck/README.md` instead of the
  nonexistent `docs/dbcheck/SPEC.md`.
- README status list updated to name all released tools (dbcheck, pocketbox,
  plainaudit, envsync, deadlink, slopguard, starter-landing) and the
  command-center dashboard.
