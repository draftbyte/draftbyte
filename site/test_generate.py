#!/usr/bin/env python3
"""Unit tests for the DraftByte showcase generator (stdlib unittest)."""

import json
import shutil
import sys
import tempfile
import unittest
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent))

import generate  # noqa: E402

SITE = Path(__file__).resolve().parent
SNAPSHOT_PATH = SITE / "data" / "snapshot.json"


class YamlParsingTests(unittest.TestCase):
    def test_site_yaml_shape(self):
        site = generate.parse_site_yaml((SITE / "site.yml").read_text(encoding="utf-8"))
        self.assertIn("site", site)
        self.assertEqual(len(site["projects"]), 1)
        p = site["projects"][0]
        self.assertEqual(p["repo"], "draftbyte/draftbyte")
        self.assertEqual(p["category"], "CLI Tools")
        self.assertEqual(p["status"], "released")
        self.assertIn("git clone", p["install"])
        self.assertIn("OK: record valid", p["demo"])
        self.assertIsInstance(p["notes"], list)

    def test_folded_style_joins_lines(self):
        text = "a:\n  install: >\n    git clone repo &&\n    python3 run.py\n"
        data = generate.parse_site_yaml(text)
        self.assertEqual(data["a"]["install"],
                         "git clone repo && python3 run.py")

    def test_literal_style_keeps_newlines(self):
        text = "x:\n  demo: |\n    one\n    two\n"
        data = generate.parse_site_yaml(text)
        self.assertIn("one\ntwo", data["x"]["demo"])


class ApiParsingTests(unittest.TestCase):
    REPO = {
        "description": "  A tiny tool.  ",
        "topics": ["cli", "python"],
        "stargazers_count": 7,
        "pushed_at": "2026-12-01T10:00:00Z",
    }
    RELEASES = [
        {"tag_name": "v1.1.0", "published_at": "2026-12-02T00:00:00Z",
         "html_url": "https://example.com/r11", "draft": False},
        {"tag_name": "v1.0.0", "published_at": "2026-11-01T00:00:00Z",
         "html_url": "https://example.com/r10", "draft": False},
        {"tag_name": "v1.2.0-rc1", "published_at": "2026-12-03T00:00:00Z",
         "html_url": "https://example.com/rc", "draft": True},
    ]

    def test_parse_repo_payload_basic(self):
        snap = generate.parse_repo_payload(self.REPO, self.RELEASES)
        self.assertEqual(snap["description"], "A tiny tool.")
        self.assertEqual(snap["stars"], 7)
        self.assertEqual(snap["latest_release"]["tag"], "v1.1.0")  # skips draft
        self.assertEqual(snap["latest_release"]["date"], "2026-12-02")

    def test_parse_no_releases(self):
        snap = generate.parse_repo_payload(self.REPO, [])
        self.assertEqual(snap["latest_release"]["tag"], "")

    def test_parse_nulls_are_tolerated(self):
        snap = generate.parse_repo_payload({}, None)
        self.assertEqual(snap["stars"], 0)
        self.assertEqual(snap["topics"], [])


class GenerationTests(unittest.TestCase):
    @classmethod
    def setUpClass(cls):
        cls.tmp = Path(tempfile.mkdtemp(prefix="draftbyte-test-"))
        site = generate.parse_site_yaml((SITE / "site.yml").read_text(encoding="utf-8"))
        snapshot = generate.load_snapshot(SNAPSHOT_PATH)
        generate.build(site, snapshot, cls.tmp)
        cls.index = (cls.tmp / "index.html").read_text(encoding="utf-8")

    @classmethod
    def tearDownClass(cls):
        shutil.rmtree(cls.tmp)

    def test_all_pages_generated(self):
        for name in ("index.html", "about.html", "contact.html", "style.css",
                     "projects/dbcheck.html"):
            self.assertTrue((self.tmp / name).is_file(), name)

    def test_card_renders_correct_fields(self):
        card = self.index
        self.assertIn("dbcheck", card)
        self.assertIn("CLI Tools", card)
        self.assertIn("status-released", card)
        self.assertIn("draftbyte/draftbyte", card)
        self.assertIn("projects/dbcheck.html", card)
        # only one real project -> one card
        self.assertEqual(card.count('class="card"'), 1)

    def test_filter_buttons_match_categories(self):
        # site.yml has exactly one category, plus the "All" button
        self.assertIn('data-cat="all"', self.index)
        self.assertIn('data-cat="CLI Tools"', self.index)
        # exactly the "All" button plus one category button
        self.assertEqual(self.index.count('<button class="filter-btn"'), 2)
        # no phantom categories
        for cat in ("Web Templates", "Utilities"):
            self.assertNotIn('data-cat="%s"' % cat, self.index)

    def test_project_page_contains_install_demo_changelog(self):
        page = (self.tmp / "projects" / "dbcheck.html").read_text(encoding="utf-8")
        self.assertIn("<h2>Install</h2>", page)
        self.assertIn("git clone https://github.com/draftbyte/draftbyte", page)
        self.assertIn("<h2>Example output</h2>", page)
        self.assertIn("OK: record valid (D1-D4 pass); 3 claim(s), 2 unverified area(s)", page)
        self.assertIn("<h2>Changelog</h2>", page)
        self.assertIn("v1.0.0", page)
        self.assertIn("releases/tag/v1.0.0", page)
        self.assertIn("status-released", page)
        self.assertIn("chip", page)  # topics rendered as chips

    def test_pages_escaped_and_valid_ish(self):
        for f in self.tmp.rglob("*.html"):
            text = f.read_text(encoding="utf-8")
            self.assertIn("<!DOCTYPE html>", text)
            self.assertIn("</html>", text)
            self.assertNotIn("Traceback", text)
            self.assertNotIn("<script src=", text)  # no external JS (offline)

    def test_no_tracking(self):
        for f in self.tmp.rglob("*.html"):
            text = f.read_text(encoding="utf-8")
            self.assertNotIn("google-analytics", text)
            self.assertNotIn("http-equiv=\"refresh\"", text)


class IdempotenceTests(unittest.TestCase):
    def test_rerun_produces_identical_output(self):
        tmp = Path(tempfile.mkdtemp(prefix="draftbyte-idem-"))
        try:
            site = generate.parse_site_yaml((SITE / "site.yml").read_text(encoding="utf-8"))
            snap = generate.load_snapshot(SNAPSHOT_PATH)
            generate.build(site, snap, tmp / "a")
            generate.build(site, snap, tmp / "b")
            fa = {p.name: p.read_bytes() for p in (tmp / "a").rglob("*") if p.is_file()}
            fb = {p.name: p.read_bytes() for p in (tmp / "b").rglob("*") if p.is_file()}
            self.assertEqual(fa, fb)
        finally:
            shutil.rmtree(tmp)

    def test_clean_output_removes_stale_files(self):
        tmp = Path(tempfile.mkdtemp(prefix="draftbyte-clean-"))
        try:
            site = generate.parse_site_yaml((SITE / "site.yml").read_text(encoding="utf-8"))
            snap = generate.load_snapshot(SNAPSHOT_PATH)
            (tmp / "projects").mkdir(parents=True)
            (tmp / "projects" / "stale.html").write_text("old")
            generate.build(site, snap, tmp)
            self.assertFalse((tmp / "projects" / "stale.html").exists())
        finally:
            shutil.rmtree(tmp)


if __name__ == "__main__":
    unittest.main(verbosity=2)
