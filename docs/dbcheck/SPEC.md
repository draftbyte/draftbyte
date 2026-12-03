# dbcheck — Provenance Record Format Specification

**Status:** Draft v0.1.0 for maintainer review (working name; not published).
**Record filename:** `provenance.json`, placed at repository root.
**Schema:** `provenance-record.schema.json` (JSON Schema draft 2020-12).

---

## 1. Purpose

`provenance.json` is a **self-reported, claim-bound audit record** for a
repository that contains AI-drafted code. It turns vague audit assertions
("security checked: true") into verifiable claims: every claim names the exact
commit it applies to and points at an evidence artifact whose content hash is
recorded.

This format makes two things visible and falsifiable:

1. **What was checked, against what evidence, at which commit.**
2. **What was explicitly NOT checked** — a required, honest disclosure.

### What this record is NOT

- It is **not proof** of anything. It is a signed-by-no-one, self-reported
  statement by the repository author. Any reader can verify only that the
  evidence files exist, hash correctly, and belong to the claimed commit.
- It is **not a replacement** for SLSA, CycloneDX/SBOM, OpenSSF Scorecard, or
  any supply-chain attestation framework. It stores no build provenance, no
  dependency graph, no reproducibility guarantees.
- It is **not detection or certification**. Nothing in this format proves that
  a human actually reviewed anything; it records only what the author claims
  and links to artifacts a reader can independently inspect.

---

## 2. Record structure

A record is a single JSON object:

| Field | Type | Required | Meaning |
|---|---|---|---|
| `format_version` | string | yes | Semantic version of this format the record conforms to. Must be `"0.1.0"` for this spec. |
| `record_name` | string | yes | Always `"provenance"` (constant; lets tools confirm they are reading the right file type). |
| `project` | string | yes | Repository or project name, e.g. `"draftbyte"`. |
| `project_commit` | string | yes | The exact full git commit SHA (40 hex chars) the whole record applies to. |
| `generated_at` | string | yes | RFC 3339 UTC timestamp when the record was written. |
| `generator` | string | no | What wrote the record (e.g. `"hand-written"` or `"dbcheck 0.1.0"`). Free text, self-reported. |
| `claims` | array | yes | May be **empty**. Each claim is an object (§3). |
| `unverified` | array | yes | May be **empty only in theory**; see §6. Each entry is a required disclosure of what was NOT verified (§5). |

`additionalProperties: false` at every object level. Unknown/undisclosed
values must be expressed through the legal `unknown`/`null` mechanisms below —
never by inventing extra fields.

---

## 3. Claims

Each element of `claims` is an object:

| Field | Type | Required | Rules |
|---|---|---|---|
| `claim_id` | string | yes | Unique within the record. `^[a-z0-9][a-z0-9._-]{0,63}$`. |
| `statement` | string | yes | What is claimed, in plain prose. **MUST NOT** be asserted as fact beyond what the evidence shows; it describes what was done/checked. |
| `claim_commit` | string | yes | Full 40-hex commit SHA the claim is bound to. SHOULD equal `project_commit`; if it differs, the record is still valid but the CLI reports the claim as `stale` (§7). |
| `assurance` | enum | yes | One of `unchecked`, `ai_assisted_check`, `human_reviewed`, `independently_verified` (§4). |
| `evidence` | array | yes | At least one evidence reference (§3.1). |
| `limitations` | string | no | Honest caveats for this claim. |

### 3.1 Evidence

Each element of `evidence` is an object with **exactly one** of:

| Field | Rules |
|---|---|
| `repo_path` | Path relative to the repository root, POSIX style, no leading `/`, no `..`. File must exist in the claimed commit. |
| `url` | Immutable URL: a permalink (e.g. `https://github.com/<owner>/<repo>/blob/<sha>/<path>` pinned to a full SHA, a archived snapshot, or an immutable release asset). Redirecting or mutable URLs are forbidden. |

Plus, always:

| Field | Rules |
|---|---|
| `sha256` | `sha256:` followed by exactly 64 lowercase hex chars — the SHA-256 of the evidence file content at the claimed commit. |
| `role` | One of `test_report`, `lint_output`, `review_note`, `benchmark`, `document`, `other`. |
| `note` | Optional free text. |

The hash binds the evidence to content, not to a path: swapping a file after
the fact breaks verification.

---

## 4. Assurance levels — exact definitions

These are the only four legal values, defined precisely and **ordered by
increasing strength**. Everything is self-reported; the levels describe who
performed the check, not how reliable it actually is.

1. **`unchecked`** — No verification of any kind was performed for this claim.
   The claim exists only to state that the topic is known and deliberately not
   checked. Valid use: listing a known gap inside `claims` rather than
   hiding it.
2. **`ai_assisted_check`** — An automated or AI-assisted procedure (tests,
   linters, static analysis, an AI review pass) produced the evidence, and no
   human has independently reviewed that evidence beyond reading the output.
   Evidence must be machine-generated artifacts (test output, logs).
3. **`human_reviewed`** — A human read the evidence and the relevant code and
   asserts the claim based on that review. Evidence must include a
   human-authored artifact (review note, annotated diff, checklist) or a
   document recording the review. The human is the record author or a named
   collaborator; no independent third party is required.
4. **`independently_verified`** — A person or process **other than the record
   author** reproduced the verification and confirms the claim. Evidence must
   include an artifact authored or produced by that independent party (CI run
   on an external service, third-party report, another maintainer's review
   note with attribution in `note`).

Escalation rule: if a claim mixes levels, record the **lowest** applicable
level. A human-reviewed AI output is still `ai_assisted_check` unless the
independence condition of level 4 is met.

---

## 5. Unknown and undisclosed values — they are legal, and required

- **Unknown values must be representable without lying.** Any field where a
  value is genuinely unknown is simply omitted (it is not in `required`), or —
  for claim-level facts — the claim is recorded with `assurance:
  "unchecked"` and a `limitations` note. There is no field in this format
  whose only legal values force a false positive assertion.
- **`unverified` is mandatory content, not optional decoration.** The `unverified`
  array lists every audit area the author knows is NOT verified. Each entry:

  | Field | Type | Required | Rules |
  |---|---|---|---|
  | `area` | string | yes | Short label, e.g. `"fuzzing"`, `"dependency audit"`. |
  | `reason` | string | yes | Why it is unverified (no tooling, no expertise, out of scope…). |

  A minimal honest record is therefore `claims: []` plus a real `unverified`
  list. An empty `unverified` array alongside an empty `claims` array is
  technically valid JSON but semantically a red flag; the CLI warns on it
  (§7). Claiming "everything verified" via omission is the failure mode this
  field exists to prevent.

---

## 6. Privacy minimization

The following are **forbidden as fields** anywhere in the record, including
inside `note`, `statement`, `reason`, and `limitations` free text:

- Prompt transcripts or LLM chat/conversation logs (even excerpts).
- API keys, tokens, credentials, or any secret material.
- Personal data: names/emails of third parties, private account handles,
  contributor identities beyond what the public git history already exposes.
- Contents of private repositories, private issue trackers, or internal
  channels.

Free-text fields must describe *what kind* of evidence exists, not paste it.
The CLI performs a heuristic scan for obvious violations (§7, rule D4).

---

## 7. Validation rules and CLI exit codes (future `dbcheck` CLI)

The CLI validates a record against the schema plus these semantic rules:

- **D1 — Schema conformance:** the record validates against
  `provenance-record.schema.json` (which enforces `required` everywhere and
  `additionalProperties: false`, closing the `{"audit":{}}` hole of the old
  manifest).
- **D2 — Commit binding:** `project_commit` and every `claim_commit` are full
  40-hex SHAs that exist in the repository's history. Claims whose
  `claim_commit` ≠ HEAD are flagged `stale` (visible status, not silent pass).
- **D3 — Evidence integrity:** every `repo_path` evidence exists at the
  claimed commit and its SHA-256 matches `sha256`; every `url` evidence is
  syntactically an immutable permalink (contains a full commit SHA or is an
  approved immutable host) and, when fetchable, hashes match.
- **D4 — Privacy scan:** heuristic rejection if forbidden content (§6) is
  detected in any free-text field.

Exit codes:

| Code | Meaning |
|---|---|
| `0` | Record valid; all D1–D4 pass. Any `stale` claims are printed as a warning but do not fail. |
| `1` | Schema validation failure (D1). |
| `2` | Commit binding failure (D2): SHA malformed or not in history. |
| `3` | Evidence integrity failure (D3): missing file or hash mismatch. |
| `4` | Privacy scan violation (D4). |
| `5` | Usage/IO error (file missing, unreadable, invalid JSON). |

Warnings (stale claims, empty `unverified` with empty `claims`) never change
the exit code; they are printed to stderr so humans see them.

---

## 8. Versioning

See `COMPATIBILITY.md`. Summary: `format_version` follows SemVer; patch =
editorial/typo fixes, minor = additive optional fields or new enum values,
major = breaking changes (field removal, semantic change, required-field
addition). Readers must reject records whose major version they do not
understand, and warn on unknown minor versions rather than failing.

## 9. Non-goals

See `COMPATIBILITY.md` §3. Not SLSA, not SBOM, not Scorecard, not proof, not
detection, not a trust score.
