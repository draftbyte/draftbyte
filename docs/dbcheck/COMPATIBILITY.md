# dbcheck Provenance Format — Versioning & Compatibility

Applies to the format specified in `SPEC.md` v0.1.0 (record filename
`provenance.json`, schema `provenance-record.schema.json`).

## 1. Versioning policy

`format_version` follows SemVer (`MAJOR.MINOR.PATCH`) and is the version of
**the format**, not of any tool.

- **PATCH** (e.g. `0.1.1`) — editorial only: typo fixes, clarifications,
  examples. No schema change. Records for `0.1.0` and `0.1.1` validate against
  the same schema interchangeably.
- **MINOR** (e.g. `0.2.0`) — **additive and optional only**: new optional
  fields, new enum values appended to existing enums, new optional
  `unverified` semantics. All `0.1.x` records must still validate. Readers
  that encounter a higher minor version than they know must **warn, not
  fail** (unknown-but-legal fields could be present thanks to minor-version
  extension rules; readers using a strict schema may warn instead).
- **MAJOR** (e.g. `1.0.0`) — breaking: field removal or rename, semantic
  change of an existing field or enum value, newly required field. Readers
  **must reject** records whose major version they do not understand; guessing
  semantics across a major boundary is forbidden.

Rules for authors:

- A record is written for exactly one `format_version`; do not mix.
- Until 1.0.0, minor bumps may still change things, but only additively and
  every change is recorded in a CHANGELOG entry in this spec directory.
- The schema file's `$id` embeds the version; a schema file validates exactly
  one minor line of the format.

## 2. Compatibility commitments

- v0.1.0 commits to: claim binding by full 40-hex commit SHA; evidence by
  content SHA-256 (`sha256:<64hex>`); the four assurance-level names in
  §4 of SPEC.md are frozen — no renaming, no semantic change.
- `unverified` remains a required field in every future version: the honest
  no-claims record (`claims: []` + real `unverified` list) stays the minimal
  legal record forever.
- Privacy minimization rules (SPEC.md §6) are never weakened.

## 3. Non-goals

This format explicitly does NOT do any of the following, and no future minor
version will smuggle these in without a major bump and a stated rationale:

1. **Not a replacement for SLSA.** No build provenance, no attestation
   signatures, no in-toto layout, no hermetic-build or reproducibility
   claims. If you need supply-chain attestation, use SLSA/in-toto.
2. **Not a replacement for CycloneDX / SPDX / SBOM.** No dependency graph, no
   package inventory, no vulnerability mapping. Use an SBOM format.
3. **Not a replacement for OpenSSF Scorecard.** No automated scoring of
   project security practices. The format intentionally has no score field;
   a trust score would misrepresent self-reported data.
4. **Not proof.** Every field is self-reported by the record author. The
   format enables a reader to verify evidence hashes and commit binding —
   nothing more. It is not certification, not detection of AI code, not a
   guarantee that any review actually happened.
5. **Not a secret channel.** No prompt transcripts, chat logs, credentials,
   or personal data — ever (SPEC.md §6).
6. **Not a trust score or grade.** Assurance levels describe *who performed a
   check*, not how trustworthy the code is. Downstream consumers must not
   convert them into numeric confidence.
