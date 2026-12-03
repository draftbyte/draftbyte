#!/usr/bin/env python3
# Assisted-by: AI-drafted (Hermes agent, Claude model) per the repo AI policy;
# content is self-reported and pending human review.
"""dbcheck — validate and render dbcheck provenance records (format 0.1.0).

A single-file, stdlib-only CLI. It is NOT proof of anything: it checks only
that a self-reported record is well-formed, that its evidence hashes match the
referenced files, and that its commit binding is coherent. See SPEC.md.

Exit codes (SPEC.md §7):
  0 valid (warnings printed to stderr)   1 schema (D1)   2 commit binding (D2)
  3 evidence integrity (D3)              4 privacy (D4)  5 usage/IO error
"""

import argparse
import hashlib
import json
import os
import re
import subprocess
import sys
from pathlib import Path

FORMAT_VERSION = "0.1.0"
SHA256_RE = re.compile(r"^sha256:[0-9a-f]{64}$")
COMMIT_RE = re.compile(r"^[0-9a-f]{40}$")

# Approved immutable URL hosts (D3): a URL is accepted if it contains a full
# 40-hex commit SHA or its host is in this list. No network fetches are made.
IMMUTABLE_HOSTS = ("github.com", "gitlab.com", "web.archive.org")

# ---------------------------------------------------------------------------
# Embedded minimal JSON Schema (subset) — no third-party validator dependency.
# Supports: type, const, enum, pattern, minLength, maxLength, minItems,
# maxItems, required, properties, additionalProperties:false, items, oneOf,
# $ref (#/$defs/...). Mirrors provenance-record.schema.json v0.1.0.
# ---------------------------------------------------------------------------

EMBEDDED_SCHEMA = {
    "type": "object",
    "required": [
        "format_version", "record_name", "project", "project_commit",
        "generated_at", "claims", "unverified",
    ],
    "additionalProperties": False,
    "properties": {
        "format_version": {"type": "string", "const": "0.1.0"},
        "record_name": {"type": "string", "const": "provenance"},
        "project": {"type": "string", "minLength": 1, "maxLength": 128},
        "project_commit": {"type": "string"},
        "generated_at": {"type": "string", "pattern": r"^\d{4}-\d{2}-\d{2}[Tt ]\d{2}:\d{2}:\d{2}(\.\d+)?([Zz]|[+-]\d{2}:\d{2})$"},
        "generator": {"type": "string", "maxLength": 256},
        "claims": {"type": "array", "items": {"$ref": "#/$defs/claim"}, "maxItems": 500},
        "unverified": {"type": "array", "items": {"$ref": "#/$defs/unverifiedEntry"}, "maxItems": 200},
    },
    "$defs": {
        "claim": {
            "type": "object",
            "required": ["claim_id", "statement", "claim_commit", "assurance", "evidence"],
            "additionalProperties": False,
            "properties": {
                "claim_id": {"type": "string", "pattern": "^[a-z0-9][a-z0-9._-]{0,63}$"},
                "statement": {"type": "string", "minLength": 1, "maxLength": 2000},
                "claim_commit": {"type": "string"},
                "assurance": {"type": "string", "enum": [
                    "unchecked", "ai_assisted_check", "human_reviewed",
                    "independently_verified"]},
                "evidence": {"type": "array", "minItems": 1, "maxItems": 50,
                             "items": {"$ref": "#/$defs/evidence"}},
                "limitations": {"type": "string", "maxLength": 2000},
            },
        },
        "evidence": {
            "type": "object",
            "oneOf": [{"required": ["repo_path"]}, {"required": ["url"]}],
            "required": ["sha256", "role"],
            "additionalProperties": False,
            "properties": {
                "repo_path": {"type": "string",
                              "pattern": "^(?!/)(?!.*\\.\\.).+$", "maxLength": 512},
                "url": {"type": "string", "pattern": "^https?://", "maxLength": 2048},
                "sha256": {"type": "string", "pattern": "^sha256:[0-9a-f]{64}$"},
                "role": {"type": "string", "enum": [
                    "test_report", "lint_output", "review_note", "benchmark",
                    "document", "other"]},
                "note": {"type": "string", "maxLength": 2000},
            },
        },
        "unverifiedEntry": {
            "type": "object",
            "required": ["area", "reason"],
            "additionalProperties": False,
            "properties": {
                "area": {"type": "string", "minLength": 1, "maxLength": 128},
                "reason": {"type": "string", "minLength": 1, "maxLength": 2000},
            },
        },
    },
}

ASSURANCE_ORDER = ["unchecked", "ai_assisted_check", "human_reviewed",
                   "independently_verified"]
ASSURANCE_DESC = {
    "unchecked": "no verification performed (claim records a known gap)",
    "ai_assisted_check": "machine/AI-assisted check, no independent human review",
    "human_reviewed": "a human reviewed the evidence (record author or collaborator)",
    "independently_verified": "confirmed by a party other than the record author",
}

# D4 heuristic patterns: secrets/credentials and prompt/chat transcript
# markers. Deliberately conservative to avoid false positives; it is a
# heuristic, not a guarantee (SPEC.md §7).
D4_PATTERNS = [
    (re.compile(r"(?i)\b(api[_-]?key|secret|password|passwd|token|credential)s?\s*[:=]\s*\S"), "possible credential assignment"),
    (re.compile(r"AKIA[0-9A-Z]{16}"), "AWS access key id"),
    (re.compile(r"gh[pousr]_[A-Za-z0-9]{20,}"), "GitHub token"),
    (re.compile(r"sk-[A-Za-z0-9]{20,}"), "API key (sk-...)"),
    (re.compile(r"xox[baprs]-[A-Za-z0-9-]{10,}"), "Slack token"),
    (re.compile(r"-----BEGIN (RSA |EC |OPENSSH |PGP )?PRIVATE KEY-----"), "private key material"),
    (re.compile(r"(?i)prompt\s*(transcript|log)|conversation\s*log|chat\s*transcript"), "prompt/chat transcript reference"),
    (re.compile(r"(?i)\b(role|user)\s*:\s*(system|assistant)\b"), "LLM chat log excerpt"),
]


# ---------------------------------------------------------------------------
# Minimal JSON Schema subset validator
# ---------------------------------------------------------------------------

def _resolve_ref(schema, ref):
    node = schema
    for part in ref.lstrip("#/").split("/"):
        node = node[part]
    return node


def _validate(node, value, schema, path, errors):
    if "$ref" in schema:
        return _validate(node, value, _resolve_ref(node, schema["$ref"]), path, errors)
    t = schema.get("type")
    if t:
        ok = {
            "object": lambda v: isinstance(v, dict),
            "array": lambda v: isinstance(v, list),
            "string": lambda v: isinstance(v, str),
            "number": lambda v: isinstance(v, (int, float)) and not isinstance(v, bool),
            "integer": lambda v: isinstance(v, int) and not isinstance(v, bool),
            "boolean": lambda v: isinstance(v, bool),
            "null": lambda v: v is None,
        }[t](value)
        if not ok:
            errors.append("%s: expected type %s" % (path or "record", t))
            return
    if "const" in schema and value != schema["const"]:
        errors.append("%s: must be %r (got %r)" % (path or "record", schema["const"], value))
    if "enum" in schema and value not in schema["enum"]:
        errors.append("%s: must be one of %s (got %r)" % (path or "record", schema["enum"], value))
    if isinstance(value, str):
        if "pattern" in schema and not re.search(schema["pattern"], value):
            errors.append("%s: does not match pattern %s" % (path or "record", schema["pattern"]))
        if "minLength" in schema and len(value) < schema["minLength"]:
            errors.append("%s: shorter than minLength %d" % (path or "record", schema["minLength"]))
        if "maxLength" in schema and len(value) > schema["maxLength"]:
            errors.append("%s: longer than maxLength %d" % (path or "record", schema["maxLength"]))
    if isinstance(value, list):
        if "minItems" in schema and len(value) < schema["minItems"]:
            errors.append("%s: fewer than minItems %d" % (path or "record", schema["minItems"]))
        if "maxItems" in schema and len(value) > schema["maxItems"]:
            errors.append("%s: more than maxItems %d" % (path or "record", schema["maxItems"]))
        if "items" in schema:
            for i, item in enumerate(value):
                _validate(node, item, schema["items"], "%s[%d]" % (path, i), errors)
    if isinstance(value, dict):
        for req in schema.get("required", []):
            if req not in value:
                errors.append("%s: missing required field %r" % (path or "record", req))
        props = schema.get("properties", {})
        if schema.get("additionalProperties") is False:
            for key in value:
                if key not in props:
                    errors.append("%s: unexpected field %r (additionalProperties=false)" % (path or "record", key))
        for key, sub in props.items():
            if key in value:
                _validate(node, value[key], sub, "%s.%s" % (path, key) if path else key, errors)
    if "oneOf" in schema:
        n = 0
        for sub in schema["oneOf"]:
            sub_errors = []
            _validate(node, value, sub, path, sub_errors)
            if not sub_errors:
                n += 1
        if n != 1:
            errors.append("%s: must match exactly one oneOf variant (matched %d)" % (path or "record", n))


def validate_schema(record):
    """Validate a parsed record against the embedded schema subset.

    Returns a list of human-readable error strings (empty = valid).
    """
    errors = []
    _validate(EMBEDDED_SCHEMA, record, EMBEDDED_SCHEMA, "", errors)
    # Duplicate claim_id check (schema-level rule: unique within record).
    seen = set()
    for i, claim in enumerate(record.get("claims", []) if isinstance(record, dict) else []):
        cid = claim.get("claim_id") if isinstance(claim, dict) else None
        if cid in seen:
            errors.append("claims[%d]: duplicate claim_id %r" % (i, cid))
        seen.add(cid)
    return errors


# ---------------------------------------------------------------------------
# Repository context (D2/D3)
# ---------------------------------------------------------------------------

class RepoContext:
    """What we know about the surrounding git repository (may be None)."""

    def __init__(self, start_dir):
        self.root = None
        self.head = None
        self.commits = set()
        self.base = Path(start_dir).resolve()
        try:
            top = subprocess.run(
                ["git", "-C", str(start_dir), "rev-parse", "--show-toplevel"],
                capture_output=True, text=True, timeout=10)
            if top.returncode == 0:
                self.root = Path(top.stdout.strip())
                self.base = self.root
                head = subprocess.run(
                    ["git", "-C", str(self.root), "rev-parse", "HEAD"],
                    capture_output=True, text=True, timeout=10)
                if head.returncode == 0:
                    self.head = head.stdout.strip()
                # Existence check per candidate commit, done lazily.
        except (OSError, subprocess.SubprocessError):
            pass

    def commit_exists(self, sha):
        """True if sha exists in the repository history."""
        if not self.root:
            return None  # cannot check (not a git repo)
        if sha in self.commits:
            return True
        r = subprocess.run(
            ["git", "-C", str(self.root), "cat-file", "-e", sha + "^{commit}"],
            capture_output=True, timeout=10)
        exists = r.returncode == 0
        if exists:
            self.commits.add(sha)
        return exists


def file_sha256(path):
    h = hashlib.sha256()
    with open(path, "rb") as f:
        for chunk in iter(lambda: f.read(65536), b""):
            h.update(chunk)
    return "sha256:" + h.hexdigest()


# ---------------------------------------------------------------------------
# Semantic rules D2–D4
# ---------------------------------------------------------------------------

def check_d2(record, repo):
    """Commit binding. Returns (errors, warnings)."""
    errors, warnings = [], []
    pc = record["project_commit"]
    if not COMMIT_RE.match(pc):
        errors.append("project_commit %r is not a full 40-hex SHA" % pc)
    ids = set()
    for i, claim in enumerate(record["claims"]):
        cc = claim["claim_commit"]
        if not COMMIT_RE.match(cc):
            errors.append("claims[%d] (%s): claim_commit %r is not a full 40-hex SHA"
                          % (i, claim.get("claim_id", "?"), cc))
            continue
        if cc in ids:
            pass  # duplicate commits across claims are legal
        ids.add(cc)
        if repo.head and cc != repo.head:
            warnings.append("STALE: claim %r bound to %s but HEAD is %s"
                            % (claim.get("claim_id", "?"), cc, repo.head))
    if repo.root is None:
        warnings.append("not run inside a git repository: commit existence could not be checked")
    else:
        for sha in sorted({record["project_commit"]} | ids):
            if COMMIT_RE.match(sha) and repo.commit_exists(sha) is False:
                errors.append("commit %s does not exist in repository history" % sha)
        if repo.head and record["project_commit"] != repo.head:
            warnings.append("project_commit %s differs from HEAD %s"
                            % (record["project_commit"], repo.head))
    return errors, warnings


def check_d3(record, repo):
    """Evidence integrity: existence, hash, immutable-URL syntax. No network."""
    errors = []
    root = repo.base
    for i, claim in enumerate(record["claims"]):
        cid = claim.get("claim_id", "?")
        for j, ev in enumerate(claim["evidence"]):
            where = "claims[%d] (%s) evidence[%d]" % (i, cid, j)
            if "url" in ev:
                url = ev["url"]
                if not (COMMIT_RE.search(url) or
                        any("//%s/" % h in url or url.startswith("https://%s/" % h)
                            for h in IMMUTABLE_HOSTS)):
                    errors.append("%s: url is not a recognized immutable permalink "
                                  "(no full commit SHA, unapproved host)" % where)
                continue  # no network calls
            path = root / ev["repo_path"]
            if not path.is_file():
                errors.append("%s: evidence file not found: %s" % (where, ev["repo_path"]))
                continue
            actual = file_sha256(path)
            if actual != ev["sha256"]:
                errors.append("%s: hash mismatch for %s (recorded %s, actual %s)"
                              % (where, ev["repo_path"], ev["sha256"], actual))
    return errors


def check_d4(record):
    """Privacy heuristic scan over all free-text fields (SPEC.md §6)."""
    errors = []
    texts = []
    if isinstance(record.get("generator"), str):
        texts.append(("generator", record["generator"]))
    for i, claim in enumerate(record["claims"]):
        cid = claim.get("claim_id", "?")
        texts.append(("claims[%d] (%s).statement" % (i, cid), claim["statement"]))
        if "limitations" in claim:
            texts.append(("claims[%d] (%s).limitations" % (i, cid), claim["limitations"]))
        for j, ev in enumerate(claim["evidence"]):
            if "note" in ev:
                texts.append(("claims[%d] (%s) evidence[%d].note" % (i, cid, j), ev["note"]))
    for i, u in enumerate(record["unverified"]):
        texts.append(("unverified[%d].area" % i, u["area"]))
        texts.append(("unverified[%d].reason" % i, u["reason"]))
    for where, text in texts:
        for pattern, label in D4_PATTERNS:
            m = pattern.search(text)
            if m:
                errors.append("%s: privacy violation (%s) near %r"
                              % (where, label, m.group(0)[:60]))
    return errors


# ---------------------------------------------------------------------------
# Commands
# ---------------------------------------------------------------------------

EXIT_D1, EXIT_D2, EXIT_D3, EXIT_D4, EXIT_IO = 1, 2, 3, 4, 5
D_EXIT = {"D1": EXIT_D1, "D2": EXIT_D2, "D3": EXIT_D3, "D4": EXIT_D4}


def load_record(path):
    try:
        with open(path, "r", encoding="utf-8") as f:
            return json.load(f)
    except OSError as e:
        raise IOError("cannot read %s: %s" % (path, e))
    except json.JSONDecodeError as e:
        raise ValueError("invalid JSON in %s: %s" % (path, e))


def evaluate(record, repo):
    """Run D1–D4. Returns (exit_code, errors, warnings). First failing rule wins."""
    warnings = []
    schema_errors = validate_schema(record)
    if schema_errors:
        return EXIT_D1, [("D1", e) for e in schema_errors], warnings
    d2_errors, d2_warnings = check_d2(record, repo)
    warnings.extend(d2_warnings)
    if d2_errors:
        return EXIT_D2, [("D2", e) for e in d2_errors], warnings
    d3_errors = check_d3(record, repo)
    if d3_errors:
        return EXIT_D3, [("D3", e) for e in d3_errors], warnings
    d4_errors = check_d4(record)
    if d4_errors:
        return EXIT_D4, [("D4", e) for e in d4_errors], warnings
    if not record["claims"] and not record["unverified"]:
        warnings.append("both 'claims' and 'unverified' are empty: an empty record "
                        "that claims nothing and discloses nothing is a red flag (SPEC.md §5)")
    return 0, [], warnings


def cmd_validate(args):
    try:
        record = load_record(args.record)
    except (IOError, ValueError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return EXIT_IO
    if not isinstance(record, dict):
        print("ERROR: record must be a JSON object", file=sys.stderr)
        return EXIT_IO
    repo = RepoContext(Path(args.record).resolve().parent)
    code, errors, warnings = evaluate(record, repo)
    for w in warnings:
        print("WARNING: %s" % w, file=sys.stderr)
    for rule, msg in errors:
        print("%s ERROR: %s" % (rule, msg), file=sys.stderr)
    if code == 0:
        print("OK: record valid (D1-D4 pass); %d claim(s), %d unverified area(s)"
              % (len(record["claims"]), len(record["unverified"])))
    else:
        print("FAILED: exit code %d" % code, file=sys.stderr)
    return code


def cmd_render(args):
    try:
        record = load_record(args.record)
    except (IOError, ValueError) as e:
        print("ERROR: %s" % e, file=sys.stderr)
        return EXIT_IO
    if not isinstance(record, dict):
        print("ERROR: record must be a JSON object", file=sys.stderr)
        return EXIT_IO
    repo = RepoContext(Path(args.record).resolve().parent)
    schema_errors = validate_schema(record)
    lines = []
    lines.append("# Provenance record: %s" % record.get("project", "?"))
    lines.append("")
    lines.append("> **This entire record is SELF-REPORTED by the repository author.**")
    lines.append("> It is not proof, not certification, not detection. dbcheck verifies")
    lines.append("> only that the record is well-formed and that referenced evidence")
    lines.append("> hashes match — nothing more (SPEC.md §1).")
    lines.append("")
    lines.append("- Format version: `%s`" % record.get("format_version", "?"))
    lines.append("- Project: `%s`" % record.get("project", "?"))
    lines.append("- Bound commit: `%s`" % record.get("project_commit", "?"))
    if repo.head:
        if repo.head == record.get("project_commit"):
            lines.append("- Git HEAD: `%s` (matches)" % repo.head)
        else:
            lines.append("- Git HEAD: `%s` (**differs from bound commit**)" % repo.head)
    lines.append("- Generated at: %s" % record.get("generated_at", "?"))
    lines.append("- Generator: %s" % record.get("generator", "(not stated)"))
    lines.append("")
    lines.append("## Claims (%d)" % len(record.get("claims", [])))
    lines.append("")
    for claim in record.get("claims", []):
        stale = ""
        if repo.head and claim.get("claim_commit") != repo.head:
            stale = " ⚠ **STALE** (bound to `%s` ≠ HEAD)" % claim.get("claim_commit", "?")
        lines.append("### `%s`%s" % (claim["claim_id"], stale))
        lines.append("")
        lines.append("%s" % claim["statement"])
        lines.append("")
        lines.append("- Assurance: **%s** — %s (self-reported)"
                     % (claim["assurance"], ASSURANCE_DESC[claim["assurance"]]))
        if "limitations" in claim:
            lines.append("- Limitations: %s" % claim["limitations"])
        lines.append("- Evidence:")
        for ev in claim["evidence"]:
            status = "url (not fetched offline)"
            if "repo_path" in ev:
                path = repo.base / ev["repo_path"]
                if path.is_file():
                    status = "present, hash %s" % (
                        "matches" if file_sha256(path) == ev["sha256"] else "**MISMATCH**")
                else:
                    status = "**file missing**"
            target = ev.get("repo_path") or ev.get("url")
            lines.append("  - `%s` — role: %s, sha256: `%s`, status: %s"
                         % (target, ev["role"], ev["sha256"], status))
            if "note" in ev:
                lines.append("    - note: %s" % ev["note"])
        lines.append("")
    lines.append("## NOT verified — mandatory disclosure (self-reported)")
    lines.append("")
    for u in record.get("unverified", []):
        lines.append("- **%s**: %s" % (u["area"], u["reason"]))
    if not record.get("unverified"):
        lines.append("(empty)")
    lines.append("")
    if schema_errors:
        lines.append("## ⚠ Schema errors")
        lines.append("")
        for e in schema_errors:
            lines.append("- %s" % e)
        lines.append("")
    sys.stdout.write("\n".join(lines))
    return 0


def main(argv=None):
    parser = argparse.ArgumentParser(
        prog="dbcheck",
        description="Validate/render dbcheck provenance records (format 0.1.0). "
                    "Stdlib-only; makes no network calls.")
    sub = parser.add_subparsers(dest="command", required=True)

    p_val = sub.add_parser("validate", help="validate a provenance record (D1-D4)")
    p_val.add_argument("record", help="path to provenance JSON record")
    p_val.set_defaults(func=cmd_validate)

    p_ren = sub.add_parser("render", help="render a provenance record as Markdown")
    p_ren.add_argument("record", help="path to provenance JSON record")
    p_ren.set_defaults(func=cmd_render)

    args = parser.parse_args(argv)
    return args.func(args)


if __name__ == "__main__":
    sys.exit(main())
