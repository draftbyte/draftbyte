#!/usr/bin/env python3
# Assisted-by: AI-drafted (Hermes agent) per the repo AI policy;
# content is self-reported and pending human review.
"""Tests for dbfootprint. Uses a tiny generated target script, no network."""

import json
import os
import stat
import subprocess
import sys
import tempfile
import unittest
from pathlib import Path

HERE = Path(__file__).resolve().parent
TOOL = HERE / "dbfootprint.py"

TARGET_TEMPLATE = """\
#!/usr/bin/env python3
import sys
x = [0] * 1000
print("ok")
"""

TARGET_FAILING = """\
#!/usr/bin/env python3
import sys
sys.exit(3)
"""


def make_executable(dirpath, name, content):
    p = Path(dirpath) / name
    p.write_text(content)
    p.chmod(p.stat().st_mode | stat.S_IEXEC)
    return p


class DbFootprintTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = tempfile.TemporaryDirectory(prefix="dbfp_test_")
        cls.target = make_executable(cls.tmp.name, "tiny_target.py", TARGET_TEMPLATE)
        cls.failing = make_executable(cls.tmp.name, "failing.py", TARGET_FAILING)

    @classmethod
    def tearDownClass(cls):
        cls.tmp.cleanup()

    def run_tool(self, *args):
        return subprocess.run(
            [sys.executable, str(TOOL)] + list(args),
            capture_output=True, text=True, timeout=120)

    def test_cost_card_fields(self):
        r = self.run_tool(str(self.target), "--runs", "3", "--label", "tiny")
        self.assertEqual(r.returncode, 0, r.stderr)
        out = r.stdout
        self.assertIn("```", out)
        self.assertIn("# Cost card: tiny", out)
        self.assertIn("File size (raw):", out)
        self.assertIn("Startup time (median of 3 runs):", out)
        self.assertIn("not comparable across machines", out)

    def test_json_schema(self):
        r = self.run_tool(str(self.target), "--runs", "2", "--json")
        self.assertEqual(r.returncode, 0, r.stderr)
        m = json.loads(r.stdout)
        for key in ("format_version", "label", "target", "file_size_bytes",
                    "startup_time_median_s", "startup_time_samples_s",
                    "runs", "warmup", "host_note"):
            self.assertIn(key, m)
        self.assertIsInstance(m["file_size_bytes"], int)
        self.assertGreater(m["file_size_bytes"], 0)
        self.assertIsInstance(m["startup_time_median_s"], float)
        self.assertGreater(m["startup_time_median_s"], 0.0)
        self.assertEqual(len(m["startup_time_samples_s"]), 2)
        self.assertEqual(m["runs"], 2)
        # peak_rss_* : key present; value may be None (honest fallback)
        self.assertIn("peak_rss_kib", m)
        self.assertIn("peak_rss_note", m)

    def test_missing_file_errors(self):
        r = self.run_tool("/nonexistent/definitely/absent_xyz")
        self.assertEqual(r.returncode, 5)
        self.assertIn("ERROR", r.stderr)

    def test_destructive_refusal(self):
        r = self.run_tool("rm", "--json")
        self.assertEqual(r.returncode, 5)
        self.assertIn("refusing", r.stderr)
        self.assertIn("--i-know-what-this-runs", r.stderr)

    def test_destructive_allowed_with_flag(self):
        # touch is not in the blocklist; use `true`-like safe override instead:
        # verify the flag lets a listed command through using "rm doomed" on a
        # disposable file inside a throwaway tempdir (harmless).
        with tempfile.TemporaryDirectory() as d:
            # Disposable file inside a throwaway tempdir: rm exits 0.
            with open(os.path.join(d, "doomed"), "w") as f:
                f.write("x")
            r = subprocess.run(
                [sys.executable, str(TOOL), "rm doomed", "--runs", "1",
                 "--i-know-what-this-runs", "--json"],
                capture_output=True, text=True, timeout=120, cwd=d)
            self.assertEqual(r.returncode, 0, r.stderr)

    def test_failing_target_reports_error(self):
        r = self.run_tool(str(self.failing), "--runs", "1")
        self.assertEqual(r.returncode, 5)
        self.assertIn("exited with code 3", r.stderr)

    def test_runs_validation(self):
        r = self.run_tool(str(self.target), "--runs", "0")
        self.assertEqual(r.returncode, 5)


if __name__ == "__main__":
    unittest.main()
