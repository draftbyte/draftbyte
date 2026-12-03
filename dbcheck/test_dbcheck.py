#!/usr/bin/env python3
# Assisted-by: AI-drafted (Hermes agent, Claude model) per the repo AI policy;
# content is self-reported and pending human review.
"""Tests for dbcheck. stdlib unittest only; fixtures are generated on the fly
plus copies of the three spec example records. No git repo required except for
explicit repo-context tests (git is skipped gracefully if absent)."""

import json
import os
import shutil
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))
import dbcheck  # noqa: E402

SPEC_EXAMPLES = Path(__file__).resolve().parent / "fixtures"
def sha256_hex(data):
    import hashlib
    return "sha256:" + hashlib.sha256(data).hexdigest()


GOOD_HASH_OF_HELLO = sha256_hex(b"hello")  # fixture evidence content


def base_record(**overrides):
    record = {
        "format_version": "0.1.0",
        "record_name": "provenance",
        "project": "test",
        "project_commit": "0f1e2d3c4b5a69788796a5b4c3d2e1f009182736",
        "generated_at": "2026-12-04T00:00:00Z",
        "claims": [],
        "unverified": [{"area": "everything", "reason": "test fixture"}],
    }
    record.update(overrides)
    return record


def claim(**overrides):
    c = {
        "claim_id": "unit-tests-pass",
        "statement": "Tests pass.",
        "claim_commit": "0f1e2d3c4b5a69788796a5b4c3d2e1f009182736",
        "assurance": "ai_assisted_check",
        "evidence": [{"repo_path": "reports/test.txt",
                      "sha256": GOOD_HASH_OF_HELLO,
                      "role": "test_report"}],
    }
    c.update(overrides)
    return c


class TempCase(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dbcheck-test-"))
        (self.tmp / "reports").mkdir()

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def write_evidence(self, name="reports/test.txt", content=b"hello"):
        p = self.tmp / name
        p.parent.mkdir(parents=True, exist_ok=True)
        p.write_bytes(content)
        return p

    def evaluate(self, record):
        code, errors, warnings = dbcheck.evaluate(record, dbcheck.RepoContext(self.tmp))
        return code, [msg for _, msg in errors], warnings

    def write_record(self, record, name="provenance.json"):
        p = self.tmp / name
        p.write_text(json.dumps(record, indent=2), encoding="utf-8")
        return p


class TestExamples(unittest.TestCase):
    """All three spec example records must pass D1 (schema)."""

    def test_example_a(self):
        record = json.loads((SPEC_EXAMPLES / "example-A.json").read_text())
        self.assertEqual(dbcheck.validate_schema(record), [])

    def test_example_b(self):
        record = json.loads((SPEC_EXAMPLES / "example-B.json").read_text())
        self.assertEqual(dbcheck.validate_schema(record), [])

    def test_example_c(self):
        record = json.loads((SPEC_EXAMPLES / "example-C.json").read_text())
        self.assertEqual(dbcheck.validate_schema(record), [])


class TestSchemaD1(unittest.TestCase):
    def test_minimal_honest_record_valid(self):
        errors = dbcheck.validate_schema(base_record())
        self.assertEqual(errors, [])

    def test_empty_audit_hole_closed(self):
        # The old ai-manifest failure mode: {"audit": {}} must NOT validate.
        errors = dbcheck.validate_schema({"audit": {}})
        self.assertTrue(errors)

    def test_missing_required(self):
        record = base_record()
        del record["unverified"]
        self.assertTrue(any("unverified" in e for e in dbcheck.validate_schema(record)))

    def test_additional_properties_forbidden(self):
        record = base_record(extra_field="nope")
        self.assertTrue(any("extra_field" in e for e in dbcheck.validate_schema(record)))

    def test_bad_assurance_enum(self):
        record = base_record(claims=[claim(assurance="trustworthy")])
        self.assertTrue(dbcheck.validate_schema(record))

    def test_claim_without_evidence(self):
        record = base_record(claims=[claim(evidence=[])])
        self.assertTrue(dbcheck.validate_schema(record))

    def test_evidence_needs_exactly_one_of_repo_path_url(self):
        ev = {"sha256": GOOD_HASH_OF_HELLO, "role": "document"}
        self.assertTrue(dbcheck.validate_schema(base_record(claims=[claim(evidence=[ev])])))
        ev2 = dict(ev, repo_path="a/b.txt", url="https://github.com/x/y/blob/"
                   "0f1e2d3c4b5a69788796a5b4c3d2e1f009182736/a/b.txt")
        self.assertTrue(dbcheck.validate_schema(base_record(claims=[claim(evidence=[ev2])])))

    def test_duplicate_claim_id(self):
        c = claim()
        record = base_record(claims=[c, dict(c)])
        self.assertTrue(any("duplicate claim_id" in e for e in dbcheck.validate_schema(record)))

    def test_bad_format_version(self):
        self.assertTrue(dbcheck.validate_schema(base_record(format_version="1.0.0")))


class TestCommitBindingD2(TempCase):
    def test_malformed_sha(self):
        code, errors, _ = self.evaluate(base_record(project_commit="abc123"))
        self.assertEqual(code, 2)

    def test_stale_claim_is_warning_not_failure(self):
        self.write_evidence()
        record = base_record(claims=[claim(claim_commit="0" * 40)])
        repo = dbcheck.RepoContext(self.tmp)
        repo.head = "f" * 40  # simulate a repo whose HEAD differs from the claim
        code, errors, warnings = dbcheck.evaluate(record, repo)
        self.assertEqual(code, 0)
        self.assertTrue(any("STALE" in w for w in warnings))

    def test_commit_existence_checked_in_git_repo(self):
        if shutil.which("git") is None:
            self.skipTest("git not available")
        self.write_evidence()
        subprocess.run(["git", "init", "-q", str(self.tmp)], check=True)
        subprocess.run(["git", "-C", str(self.tmp), "-c", "user.email=t@t",
                        "-c", "user.name=t", "commit", "--allow-empty", "-q",
                        "-m", "init"], check=True)
        head = subprocess.run(["git", "-C", str(self.tmp), "rev-parse", "HEAD"],
                              capture_output=True, text=True).stdout.strip()
        record = base_record(project_commit=head,
                             claims=[claim(claim_commit=head)])
        code, errors, _ = dbcheck.evaluate(record, dbcheck.RepoContext(self.tmp))
        self.assertEqual(code, 0)
        # A fabricated commit must fail D2.
        bad = base_record(project_commit="1" * 40)
        code2, _, _ = dbcheck.evaluate(bad, dbcheck.RepoContext(self.tmp))
        self.assertEqual(code2, 2)

    def test_outside_repo_only_warns(self):
        # Not a git repo: existence can't be checked -> warning, exit 0.
        record = base_record()
        code, errors, warnings = self.evaluate(record)
        self.assertEqual(code, 0)
        self.assertTrue(any("not run inside a git repository" in w for w in warnings))


class TestEvidenceD3(TempCase):
    def test_hash_match(self):
        self.write_evidence()
        record = base_record(claims=[claim()])
        code, errors, _ = self.evaluate(record)
        self.assertEqual(code, 0, errors)

    def test_hash_mismatch(self):
        self.write_evidence(content=b"tampered")
        record = base_record(claims=[claim()])
        code, errors, _ = self.evaluate(record)
        self.assertEqual(code, 3)
        self.assertTrue(any("hash mismatch" in e for e in errors))

    def test_missing_file(self):
        record = base_record(claims=[claim()])
        code, errors, _ = self.evaluate(record)
        self.assertEqual(code, 3)
        self.assertTrue(any("not found" in e for e in errors))

    def test_immutable_url_ok(self):
        ev = {"url": "https://github.com/draftbyte/draftbyte/actions/runs/"
                      "0f1e2d3c4b5a69788796a5b4c3d2e1f009182736",
              "sha256": GOOD_HASH_OF_HELLO, "role": "test_report"}
        record = base_record(claims=[claim(evidence=[ev])])
        code, _, _ = self.evaluate(record)
        self.assertEqual(code, 0)

    def test_mutable_url_rejected(self):
        ev = {"url": "https://example.com/log.txt",
              "sha256": GOOD_HASH_OF_HELLO, "role": "test_report"}
        record = base_record(claims=[claim(evidence=[ev])])
        code, errors, _ = self.evaluate(record)
        self.assertEqual(code, 3)
        self.assertTrue(any("immutable" in e for e in errors))


class TestPrivacyD4(TempCase):
    def test_api_key_in_statement(self):
        self.write_evidence()
        c = claim(statement="Checked with key api_key: sk-abc123SECRETXYZ")
        code, errors, _ = self.evaluate(base_record(claims=[c]))
        self.assertEqual(code, 4)

    def test_token_in_note(self):
        self.write_evidence()
        ev = dict(claim()["evidence"][0], note="token: ghp_0123456789abcdefghij0123456789abcd")
        code, errors, _ = self.evaluate(base_record(claims=[claim(evidence=[ev])]))
        self.assertEqual(code, 4)

    def test_private_key_in_reason(self):
        record = base_record(unverified=[{"area": "x", "reason": "-----BEGIN RSA PRIVATE KEY-----"}])
        code, _, _ = self.evaluate(record)
        self.assertEqual(code, 4)

    def test_clean_text_passes(self):
        self.write_evidence()
        code, _, _ = self.evaluate(base_record(claims=[claim()]))
        self.assertEqual(code, 0)


class TestWarnings(TempCase):
    def test_empty_claims_and_unverified_warns(self):
        record = base_record(unverified=[])
        code, _, warnings = self.evaluate(record)
        self.assertEqual(code, 0)
        self.assertTrue(any("red flag" in w for w in warnings))


class TestCli(unittest.TestCase):
    def setUp(self):
        self.tmp = Path(tempfile.mkdtemp(prefix="dbcheck-cli-"))
        (self.tmp / "reports").mkdir()
        (self.tmp / "reports" / "test.txt").write_bytes(b"hello")

    def tearDown(self):
        shutil.rmtree(self.tmp, ignore_errors=True)

    def run_cli(self, *args):
        return subprocess.run(
            [sys.executable, str(Path(dbcheck.__file__).resolve()), *args],
            capture_output=True, text=True, cwd=str(self.tmp))

    def test_validate_ok(self):
        record = base_record(claims=[claim()])
        p = self.tmp / "provenance.json"
        p.write_text(json.dumps(record))
        r = self.run_cli("validate", str(p))
        self.assertEqual(r.returncode, 0, r.stderr)

    def test_validate_hash_mismatch_exit_3(self):
        (self.tmp / "reports" / "test.txt").write_bytes(b"tampered")  # ≠ recorded hash
        record = base_record(claims=[claim()])
        p = self.tmp / "provenance.json"
        p.write_text(json.dumps(record))
        r = self.run_cli("validate", str(p))
        self.assertEqual(r.returncode, 3)
        self.assertIn("hash mismatch", r.stderr)

    def test_validate_invalid_json_exit_5(self):
        p = self.tmp / "bad.json"
        p.write_text("{not json")
        r = self.run_cli("validate", str(p))
        self.assertEqual(r.returncode, 5)

    def test_validate_missing_file_exit_5(self):
        r = self.run_cli("validate", str(self.tmp / "nope.json"))
        self.assertEqual(r.returncode, 5)

    def test_render_outputs_markdown(self):
        record = base_record(claims=[claim()])
        p = self.tmp / "provenance.json"
        p.write_text(json.dumps(record))
        r = self.run_cli("render", str(p))
        self.assertEqual(r.returncode, 0, r.stderr)
        self.assertIn("SELF-REPORTED", r.stdout)
        self.assertIn("NOT verified", r.stdout)


if __name__ == "__main__":
    unittest.main(verbosity=2)
