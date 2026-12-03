<!--
Assisted-by: AI-drafted (Hermes agent, Claude model) per the repo AI policy;
content is self-reported and pending human review.
-->

# dbcheck

A single-file, stdlib-only Python CLI that **validates and renders dbcheck
provenance records** (`provenance.json`, format 0.1.0). See `SPEC.md` /
`docs/dbcheck/` in the draftbyte repo for the format specification.

**What it is not:** proof, certification, or detection. A provenance record is
a *self-reported* statement by a repository author. dbcheck checks only that
the record is well-formed, that its evidence hashes match the referenced
files, and that its commit binding is coherent with the surrounding git
repository. Nothing more.

## Requirements

- Python 3.11+ (standard library only — no third-party packages)
- `git` **optional**: used only to check commit binding (D2) when run inside
  a git repository. Outside a repo, commit existence is skipped with a
  warning instead of failing.
- No network access is ever performed.

## Usage

```sh
python3 dbcheck.py validate provenance.json   # exit code 0-5
python3 dbcheck render   provenance.json      # Markdown summary to stdout
```

### Commands

- **`validate <record.json>`** — runs the four spec rules:
  - **D1** — schema conformance against the embedded validator (minimal JSON
    Schema subset; supports `type`, `const`, `enum`, `pattern`, length/item
    bounds, `required`, `additionalProperties: false`, `oneOf`, `$ref`). This
    closes the old `{"audit": {}}` hole.
  - **D2** — commit binding: full 40-hex SHAs; when run in a git repo, commits
    must exist in history and claims bound to a commit other than HEAD are
    flagged **STALE** (warning on stderr, still exit 0).
  - **D3** — evidence integrity: `repo_path` evidence must exist (relative to
    the repo root, or the record's directory when outside a repo) and its
    SHA-256 must match `sha256:`; `url` evidence must look like an immutable
    permalink (contains a full commit SHA or is an approved immutable host).
    No URLs are fetched.
  - **D4** — privacy heuristic scan (SPEC.md §6) over all free-text fields for
    secrets/credentials and prompt/chat-transcript content. Heuristic, not a
    guarantee.
- **`render`** — readable Markdown: claims, assurance levels, evidence
  status, and the mandatory **NOT verified** list. Clearly labeled
  self-reported throughout.

### Exit codes

| Code | Meaning |
|---|---|
| `0` | Valid; warnings (stale claims, empty record) go to stderr only |
| `1` | D1 schema failure |
| `2` | D2 commit binding failure |
| `3` | D3 evidence integrity failure |
| `4` | D4 privacy violation |
| `5` | Usage/IO error (missing file, invalid JSON, …) |

## Tests

```sh
./run_tests.sh        # or: python3 -m unittest test_dbcheck -v
```

`test_dbcheck.py` uses only `unittest` and temp directories. Fixtures include
copies of the three spec example records (`fixtures/`, verbatim from
`fase1/spec/examples` — JSON cannot carry an `Assisted-by` header, so the
disclosure for them lives in `fixtures/README-assisted-by.json`), plus
generated cases: stale commit, hash mismatch/tampered evidence, missing
evidence file, privacy violations (API key, token, private key), the
`{"audit": {}}` regression, mutable URL rejection, and CLI exit codes.

## Package provenance

`provenance.json` in this directory is the dogfooding record for dbcheck
itself: zero claims (the tool is not yet verified in CI), and an honest
`unverified` list. JSON does not allow comments, so the required
`Assisted-by:` disclosure for this file is recorded here and in its
`generator` field instead.

## Known limitations

- The embedded schema validator implements only the subset of JSON Schema
  used by `provenance-record.schema.json` v0.1.0 — not a general validator.
- **One deliberate deviation from the published schema:** the 40-hex commit
  pattern on `project_commit`/`claim_commit` is enforced by rule D2 (exit 2)
  instead of D1, so a malformed SHA reports the spec's commit-binding exit
  code rather than a generic schema failure. All other schema checks mirror
  `provenance-record.schema.json` exactly.
- The privacy scan is heuristic; absence of a D4 hit does not prove the
  record contains no sensitive material.
- URL evidence is checked for immutability syntactically only (offline tool;
  hash verification of remote evidence is out of scope).
