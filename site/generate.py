#!/usr/bin/env python3
# Assisted-by: AI-drafted (Hermes agent) per DraftByte's AI policy; self-reported, pending human review.
"""DraftByte project-showcase static site generator (stdlib only).

Usage:
  python3 generate.py --snapshot data/snapshot.json   # offline, committed snapshot
  python3 generate.py --fetch                         # live GitHub API (GITHUB_TOKEN optional)

Reads site.yml, merges it with GitHub API data (snapshot or live), writes
index.html, about.html, contact.html, style.css and projects/<slug>.html.

The YAML file is parsed by a tiny, deliberately narrow reader: site.yml is a
curated, human-edited file with a fixed shape (see site.yml), so a full YAML
parser is unnecessary and keeps this stdlib-only.
"""

import argparse
import html
import json
import os
import re
import shutil
import sys
import urllib.request
from pathlib import Path

SITE_DIR = Path(__file__).resolve().parent
OUTPUT_SUBDIR = "out"          # written to out/ ; deploy step copies to /docs
GITHUB_API = "https://api.github.com"
TIMEOUT_S = 30
USER_AGENT = "draftbyte-showcase-generator/1.0"


# ---------------------------------------------------------------------------
# Minimal YAML reader for the fixed site.yml shape (dicts of scalars/lists).
# Supports: 2-space indentation, scalars, lists ("- item"), inline comments,
# blank lines, and quoted strings. Not a general YAML parser.
# ---------------------------------------------------------------------------
def _strip_comment(line):
    out, in_s = [], None
    for ch in line:
        if in_s:
            out.append(ch)
            if ch == in_s:
                in_s = None
        elif ch in "\"'":
            in_s = ch
            out.append(ch)
        elif ch == "#":
            break
        else:
            out.append(ch)
    return "".join(out).rstrip()


def _parse_scalar(v):
    v = v.strip()
    if not v:
        return ""
    if (v[0] == v[-1] and len(v) >= 2 and v[0] in "\"'"):
        return v[1:-1]
    return v


def parse_site_yaml(text):
    """Parse site.yml into {"site": {...}, "projects": [...]}. Minimal by design."""
    root = {}
    stack = [(-1, root)]  # (indent, container)
    current_list_item = None
    block = None  # [key_indent, holder, style, lines]

    for raw in text.splitlines():
        line = _strip_comment(raw)
        if not line.strip():
            continue
        indent = len(line) - len(line.lstrip(" "))
        content = line.strip()

        # block scalars (| and >): collect lines more-indented than the key
        if block is not None:
            if indent > block_indent or not content:
                block[3].append(raw)
                continue
            key, holder, style, lines = block
            nonempty = [ln for ln in lines if ln.strip()]
            min_ind = min((len(ln) - len(ln.lstrip(" ")) for ln in nonempty), default=0)
            lines = [ln[min_ind:] if ln.strip() else "" for ln in lines]
            text_val = "\n".join(lines).strip("\n")
            if style == ">":
                text_val = re.sub(r"\n(?=\S)", " ", text_val)
            if isinstance(holder, dict):
                holder[key] = text_val
            else:
                holder[key] = text_val
            block = None

        while stack and indent <= stack[-1][0]:
            stack.pop()
        parent = stack[-1][1]

        if content.startswith("- "):
            item = {}
            if isinstance(parent, list):
                parent.append(item)
                current_list_item = item
                rest = content[2:].strip()
                if ":" in rest:
                    k, _, v = rest.partition(":")
                    item[_parse_scalar(k)] = _parse_scalar(v)
                    # this item becomes the current dict context
                    stack.append((indent + 1, item))
                else:
                    parent[-1] = _parse_scalar(rest)
                    current_list_item = None
            continue

        if ":" in content:
            k, _, v = content.partition(":")
            k = _parse_scalar(k)
            v = v.strip()
            if v in ("|", ">", "|-", ">-", "|+", ">+"):
                holder = parent if isinstance(parent, dict) else current_list_item
                block = [k, holder, v[0], []]
                block_indent = indent
                continue
            if v == "":
                # nested mapping or list follows; fixed-shape file, so known
                # collection keys become lists
                child = [] if k in ("projects", "notes", "claims") else {}
                if isinstance(parent, dict):
                    parent[k] = child
                elif current_list_item is not None:
                    current_list_item[k] = child
                stack.append((indent, child))
            else:
                if isinstance(parent, dict):
                    parent[k] = _parse_scalar(v)
                elif current_list_item is not None:
                    current_list_item[k] = _parse_scalar(v)
        # else: ignore unparseable lines (comments were stripped already)

    # flush a block scalar that runs to end of file
    if block is not None:
        key, holder, style, lines = block
        nonempty = [ln for ln in lines if ln.strip()]
        min_ind = min((len(ln) - len(ln.lstrip(" ")) for ln in nonempty), default=0)
        lines = [ln[min_ind:] if ln.strip() else "" for ln in lines]
        text_val = "\n".join(lines).strip("\n")
        if style == ">":
            text_val = re.sub(r"\n(?=\S)", " ", text_val)
        holder[key] = text_val

    if "projects" in root and isinstance(root["projects"], dict):
        root["projects"] = list(root["projects"].values())
    return root


# ---------------------------------------------------------------------------
# GitHub API fetch (only used with --fetch; parsing is unit-tested offline)
# ---------------------------------------------------------------------------
def github_request(path, token=None):
    url = path if path.startswith("http") else GITHUB_API + path
    req = urllib.request.Request(url, headers={
        "Accept": "application/vnd.github+json",
        "User-Agent": USER_AGENT,
        "X-GitHub-Api-Version": "2022-11-28",
    })
    token = token or os.environ.get("GITHUB_TOKEN")
    if token:
        req.add_header("Authorization", "Bearer %s" % token)
    with urllib.request.urlopen(req, timeout=TIMEOUT_S) as resp:
        return json.loads(resp.read().decode("utf-8"))


def parse_repo_payload(repo_json, releases_json):
    """Extract the snapshot fields we need. Pure function: unit-tested with fixtures."""
    releases = releases_json or []
    latest = None
    for rel in releases:
        if not rel.get("draft"):
            latest = rel
            break
    return {
        "description": (repo_json.get("description") or "").strip(),
        "topics": list(repo_json.get("topics") or []),
        "stars": int(repo_json.get("stargazers_count") or 0),
        "pushed_at": (repo_json.get("pushed_at") or ""),
        "latest_release": {
            "tag": (latest.get("tag_name") or "") if latest else "",
            "date": (latest.get("published_at") or "")[:10] if latest else "",
            "url": (latest.get("html_url") or "") if latest else "",
        },
    }


def fetch_snapshot(repo_slugs, token=None):
    snapshot = {}
    for slug in repo_slugs:
        owner, name = slug.split("/", 1)
        repo_json = github_request("/repos/%s/%s" % (owner, name), token)
        releases_json = github_request("/repos/%s/%s/releases" % (owner, name), token)
        snapshot[slug] = parse_repo_payload(repo_json, releases_json)
    return snapshot


# ---------------------------------------------------------------------------
# Rendering helpers
# ---------------------------------------------------------------------------
def esc(s):
    return html.escape(str(s if s is not None else ""), quote=True)


STATUS_CLASSES = {
    "released": "status-released",
    "beta": "status-beta",
    "draft": "status-draft",
    "wip": "status-draft",
    "planned": "status-planned",
}

CATEGORY_ICONS = {
    "CLI Tools": "terminal",
    "Web Templates": "layout",
    "Utilities": "wrench",
}


def icon_svg(name):
    """Inline SVG icons, 24x24, stroke-based, inherits currentColor (WCAG: decorative, aria-hidden)."""
    paths = {
        "terminal": '<polyline points="4 17 10 11 4 5"/><line x1="12" y1="19" x2="20" y2="19"/>',
        "layout": '<rect x="3" y="4" width="18" height="16" rx="2"/><line x1="3" y1="10" x2="21" y2="10"/><line x1="10" y1="10" x2="10" y2="20"/>',
        "wrench": '<path d="M14.7 6.3a4 4 0 0 0-5.4 5.4L3 18l3 3 6.3-6.3a4 4 0 0 0 5.4-5.4l-2.6 2.6-2.5-2.5 2.6-2.6z"/>',
        "db": '<ellipse cx="12" cy="5" rx="8" ry="3"/><path d="M4 5v14c0 1.7 3.6 3 8 3s8-1.3 8-3V5"/><path d="M4 12c0 1.7 3.6 3 8 3s8-1.3 8-3"/>',
    }
    body = paths.get(name, paths["wrench"])
    return ('<svg class="icon" viewBox="0 0 24 24" fill="none" stroke="currentColor" '
            'stroke-width="1.8" stroke-linecap="round" stroke-linejoin="round" '
            'aria-hidden="true">%s</svg>' % body)


def page(title, body, active_nav=""):
    nav = ""
    for slug, label in (("", "Home"), ("about", "About"), ("contact", "Contact")):
        cls = ' class="active"' if slug == active_nav else ""
        href = (slug + ".html") if slug else "index.html"
        nav += '<a href="%s"%s>%s</a>' % (href, cls, esc(label))
    return T_PAGE % {"title": esc(title), "body": body, "nav": nav}


T_PAGE = """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>%(title)s — DraftByte</title>
<link rel="stylesheet" href="style.css">
</head>
<body>
<header class="site-header">
  <a class="brand" href="index.html">Draft<span>Byte</span></a>
  <nav aria-label="Main">%(nav)s</nav>
</header>
<main id="content">
%(body)s
</main>
<footer class="site-footer">
  <p>DraftByte — small, offline, dependency-light tools. Built as AI-assisted drafts, reviewed and verified by a human. <a href="https://github.com/draftbyte">GitHub</a></p>
</footer>
</body>
</html>
"""


def card_html(p, snap, base=""):
    status = p.get("status", "draft")
    status_cls = STATUS_CLASSES.get(status.lower(), "status-draft")
    cat = p.get("category", "Utilities")
    icon = icon_svg(p.get("icon") or CATEGORY_ICONS.get(cat, "wrench"))
    desc = snap.get("description") or p.get("description") or ""
    if not desc:
        desc = p.get("notes", "")
    stars = snap.get("stars", 0)
    href = base + "projects/%s.html" % esc(p["slug"])
    return (
        '<article class="card" data-category="%s">'
        '<a class="card-link" href="%s">'
        '<div class="card-head">%s<span class="card-name">%s</span></div>'
        '<p class="card-desc">%s</p>'
        '<div class="card-meta"><span class="badge %s">%s</span>'
        '<span class="muted">%s · %s star%s</span></div>'
        "</a></article>"
    ) % (
        esc(cat), href, icon, esc(p.get("name") or p["slug"]),
        esc(desc.splitlines()[0] if desc else ""), status_cls, esc(status),
        esc(p["repo"]), stars, "" if stars == 1 else "s",
    )


def project_page(p, snap):
    slug = p["slug"]
    repo = p["repo"]
    status = p.get("status", "draft")
    status_cls = STATUS_CLASSES.get(status.lower(), "status-draft")
    cat = p.get("category", "Utilities")
    icon = icon_svg(p.get("icon") or CATEGORY_ICONS.get(cat, "wrench"))
    rel = snap.get("latest_release") or {}
    topics = snap.get("topics") or []

    parts = []
    parts.append('<div class="proj-head">%s<div>'
                 '<h1>%s</h1>'
                 '<p class="proj-sub"><span class="badge %s">%s</span> '
                 '<a class="muted" href="https://github.com/%s"><code>%s</code></a></p>'
                 "</div></div>"
                 % (icon, esc(p.get("name") or slug), status_cls, esc(status),
                    esc(repo), esc(repo)))

    desc = snap.get("description") or p.get("description") or ""
    if desc:
        parts.append('<p class="proj-desc">%s</p>' % esc(desc))

    if topics:
        chips = "".join('<span class="chip">%s</span>' % esc(t) for t in topics)
        parts.append('<div class="chips">%s</div>' % chips)

    if p.get("notes"):
        paras = "".join("<p>%s</p>" % esc(n) for n in
                        (p["notes"] if isinstance(p["notes"], list) else [p["notes"]]))
        parts.append('<section><h2>About this project</h2>%s</section>' % paras)

    if p.get("install"):
        parts.append('<section><h2>Install</h2>'
                     '<pre class="cmd"><code>%s</code></pre></section>' % esc(p["install"]))

    if p.get("demo"):
        parts.append('<section><h2>Example output</h2>'
                     '<pre class="cmd demo"><code>%s</code></pre></section>' % esc(p["demo"]))

    if rel.get("tag"):
        parts.append('<section><h2>Changelog</h2>'
                     '<p>Latest release: <strong>%s</strong> (%s) — '
                     '<a href="%s">release notes on GitHub</a>.</p></section>'
                     % (esc(rel["tag"]), esc(rel.get("date", "")), esc(rel.get("url") or
                        "https://github.com/%s/releases" % repo)))

    if rel.get("tag") and p.get("changelog"):
        pass  # curated changelog lines override-free; kept for future use

    parts.append('<p><a class="btn" href="https://github.com/%s">View on GitHub &rarr;</a></p>' % esc(repo))
    return page("%s" % (p.get("name") or slug), "\n".join(parts))


STYLE_CSS = """/* DraftByte showcase — paper/ink, system fonts, no frameworks. */
:root {
  --paper: #faf7f0;
  --paper-raised: #ffffff;
  --ink: #26241d;
  --ink-soft: #5c584c;
  --line: #d8d2c2;
  --accent: #4a5d43;
  --accent-ink: #ffffff;
  --badge-released: #4a5d43;
  --badge-beta: #8a6d3b;
  --badge-draft: #6b6b6b;
  --badge-planned: #9c8aa5;
  --code-bg: #f1ede3;
}
@media (prefers-color-scheme: dark) {
  :root {
    --paper: #1e1d19;
    --paper-raised: #282720;
    --ink: #e8e4d8;
    --ink-soft: #a5a091;
    --line: #3d3b33;
    --accent: #9fb994;
    --accent-ink: #1e1d19;
    --code-bg: #2c2b24;
  }
}
* { box-sizing: border-box; }
html { font-size: 16px; }
body {
  margin: 0;
  background: var(--paper);
  color: var(--ink);
  font-family: system-ui, -apple-system, "Segoe UI", Roboto, "Helvetica Neue", Arial, sans-serif;
  line-height: 1.6;
}
a { color: var(--accent); text-decoration-thickness: 1px; text-underline-offset: 2px; }
a:focus-visible, button:focus-visible { outline: 2px solid var(--accent); outline-offset: 2px; border-radius: 2px; }
code, pre { font-family: ui-monospace, SFMono-Regular, Menlo, Consolas, monospace; }

.site-header {
  display: flex; flex-wrap: wrap; align-items: baseline; gap: 1rem;
  padding: 1rem 1.25rem;
  border-bottom: 1px solid var(--line);
}
.brand { font-weight: 700; font-size: 1.25rem; color: var(--ink); text-decoration: none; letter-spacing: -0.01em; }
.brand span { color: var(--accent); }
.site-header nav { display: flex; gap: 1rem; }
.site-header nav a { color: var(--ink-soft); text-decoration: none; padding: 0.15rem 0; }
.site-header nav a.active { color: var(--ink); border-bottom: 2px solid var(--accent); }

main { max-width: 62rem; margin: 0 auto; padding: 1.25rem; }
.site-footer { border-top: 1px solid var(--line); color: var(--ink-soft); font-size: 0.875rem; padding: 1rem 1.25rem; max-width: 62rem; margin: 2rem auto 0; }

h1 { font-size: 1.6rem; line-height: 1.3; margin: 0 0 0.5rem; }
h2 { font-size: 1.15rem; margin: 1.75rem 0 0.5rem; }
.muted { color: var(--ink-soft); font-size: 0.85rem; }

/* Card grid + filter */
.intro { max-width: 42rem; margin-bottom: 1.25rem; }
.filter-bar { display: flex; flex-wrap: wrap; gap: 0.5rem; margin-bottom: 1.25rem; }
.filter-btn {
  font: inherit; font-size: 0.875rem;
  background: var(--paper-raised); color: var(--ink);
  border: 1px solid var(--line); border-radius: 999px;
  padding: 0.3rem 0.85rem; cursor: pointer;
}
.filter-btn[aria-pressed="true"] { background: var(--accent); color: var(--accent-ink); border-color: var(--accent); }
.filter-count { font-size: 0.75rem; opacity: 0.75; margin-left: 0.3rem; }

.grid { display: grid; grid-template-columns: repeat(auto-fill, minmax(16rem, 1fr)); gap: 1rem; padding: 0; margin: 0; }
.card {
  background: var(--paper-raised);
  border: 1px solid var(--line); border-radius: 0.5rem;
  transition: box-shadow 0.15s ease;
}
.card:hover { box-shadow: 0 2px 8px rgba(0,0,0,0.08); }
.card.is-hidden { display: none; }
.card-link { display: block; padding: 1rem; color: inherit; text-decoration: none; }
.card-head { display: flex; align-items: center; gap: 0.6rem; margin-bottom: 0.4rem; }
.icon { width: 22px; height: 22px; color: var(--accent); flex: none; }
.card-name { font-weight: 600; }
.card-desc { margin: 0 0 0.75rem; font-size: 0.9rem; color: var(--ink-soft); }
.card-meta { display: flex; align-items: center; gap: 0.6rem; flex-wrap: wrap; }

.badge {
  display: inline-block; font-size: 0.72rem; font-weight: 600;
  text-transform: uppercase; letter-spacing: 0.05em;
  color: var(--accent-ink); padding: 0.1rem 0.55rem; border-radius: 999px;
}
.status-released { background: var(--badge-released); }
.status-beta { background: var(--badge-beta); }
.status-draft { background: var(--badge-draft); }
.status-planned { background: var(--badge-planned); }

.chips { display: flex; flex-wrap: wrap; gap: 0.4rem; margin-top: 0.5rem; }
.chip { font-size: 0.75rem; background: var(--code-bg); color: var(--ink-soft); border-radius: 999px; padding: 0.1rem 0.6rem; }

.cmd {
  background: var(--code-bg); border: 1px solid var(--line); border-radius: 0.4rem;
  padding: 0.75rem 1rem; overflow-x: auto; font-size: 0.875rem; line-height: 1.5;
}
.proj-head { display: flex; align-items: flex-start; gap: 0.9rem; }
.proj-head .icon { width: 34px; height: 34px; margin-top: 0.2rem; }
.proj-sub { display: flex; align-items: center; gap: 0.75rem; flex-wrap: wrap; }
.proj-desc { max-width: 46rem; }
.btn {
  display: inline-block; margin-top: 1.5rem;
  background: var(--accent); color: var(--accent-ink);
  padding: 0.5rem 1.1rem; border-radius: 0.4rem; text-decoration: none; font-weight: 600;
}
.empty-note { color: var(--ink-soft); font-style: italic; }
"""

FILTER_JS = """// DraftByte showcase — category filter (progressive enhancement; links work without JS).
(function () {
  var btns = document.querySelectorAll(".filter-btn");
  var cards = document.querySelectorAll(".card");
  if (!btns.length || !cards.length) return;
  function apply(cat) {
    cards.forEach(function (c) {
      var show = cat === "all" || c.getAttribute("data-category") === cat;
      c.classList.toggle("is-hidden", !show);
      c.setAttribute("aria-hidden", show ? "false" : "true");
    });
    btns.forEach(function (b) {
      b.setAttribute("aria-pressed", b.getAttribute("data-cat") === cat ? "true" : "false");
    });
  }
  btns.forEach(function (b) {
    b.addEventListener("click", function () { apply(b.getAttribute("data-cat")); });
  });
})();
"""


def index_html(projects, snapshot):
    categories = []
    for p in projects:
        c = p.get("category", "Utilities")
        if c not in categories:
            categories.append(c)
    counts = {c: sum(1 for p in projects if p.get("category", "Utilities") == c) for c in categories}

    btns = ['<button class="filter-btn" data-cat="all" aria-pressed="true">All '
            '<span class="filter-count">(%d)</span></button>' % len(projects)]
    for c in categories:
        btns.append('<button class="filter-btn" data-cat="%s" aria-pressed="false">%s '
                    '<span class="filter-count">(%d)</span></button>'
                    % (esc(c), esc(c), counts[c]))

    cards = [card_html(p, snapshot.get(p["repo"], snapshot.get(p["slug"], {})))
             for p in projects]
    if not cards:
        cards = ['<p class="empty-note">No projects yet — coming soon.</p>']

    body = (
        '<h1>Projects</h1>'
        '<p class="intro">A small workshop of offline, dependency-light tools. '
        'Each one is an AI-assisted draft that a human has reviewed and verified '
        'before release. Pick a category, or browse everything.</p>'
        '<div class="filter-bar" role="group" aria-label="Filter projects by category">%s</div>'
        '<div class="grid">%s</div>'
        '<script>%s</script>'
    ) % ("".join(btns), "".join(cards), FILTER_JS)
    return page("Projects", body)


def about_html():
    body = (
        '<h1>About DraftByte</h1>'
        '<p>DraftByte is a personal workshop for a small number of offline, '
        'dependency-light command-line tools, built as AI-assisted drafts that a '
        'human reviews and verifies before release.</p>'
        '<p>It is for people running software on constrained machines — Termux, '
        'SSH sessions, minimal containers, CI — who want small tools and an honest '
        'account of how they were made.</p>'
        '<h2>How the projects are made</h2>'
        '<ul>'
        '<li>Every tool ships with a provenance record: what the AI drafted, what '
        'a human checked, and what remains unverified.</li>'
        '<li><code>dbcheck</code> validates those records — it checks structure, '
        'evidence hashes and commit binding. It is a checker, not a certification.</li>'
        '<li>Claims about what has been verified are self-reported and limited to '
        'what the files in a repository actually show.</li>'
        '</ul>'
        '<p>See <a href="https://github.com/draftbyte/draftbyte">the main repository</a> '
        'for the AI policy, contribution guidelines and the provenance schema.</p>'
    )
    return page("About", body, active_nav="about")


def contact_html():
    body = (
        '<h1>Contact</h1>'
        '<p>The fastest way to reach the project is through GitHub:</p>'
        '<ul>'
        '<li>Bugs and feature ideas: <a href="https://github.com/draftbyte/draftbyte/issues">'
        'open an issue</a> on the main repository.</li>'
        '<li>Proposing a tool or a change: read '
        '<a href="https://github.com/draftbyte/draftbyte/blob/main/CONTRIBUTING.md">'
        'CONTRIBUTING.md</a> first.</li>'
        '<li>Security reports: follow '
        '<a href="https://github.com/draftbyte/draftbyte/blob/main/SECURITY.md">'
        'SECURITY.md</a> — please do not open public issues for vulnerabilities.</li>'
        '</ul>'
        '<p>There is no email address, no analytics and no tracking on this site — '
        'it is plain static HTML.</p>'
    )
    return page("Contact", body, active_nav="contact")


# ---------------------------------------------------------------------------
# Build
# ---------------------------------------------------------------------------
def slugify(name):
    return re.sub(r"[^a-z0-9]+", "-", name.lower()).strip("-")


def build(site, snapshot, out_dir):
    out = Path(out_dir)
    if out.exists():
        shutil.rmtree(out)
    (out / "projects").mkdir(parents=True)
    (out / "assets").mkdir(parents=True)

    projects = []
    for i, p in enumerate(site.get("projects", [])):
        proj = dict(p)
        proj["slug"] = proj.get("slug") or slugify(proj.get("name") or proj["repo"].split("/")[-1])
        if proj["slug"] in {q["slug"] for q in projects}:
            raise SystemExit("error: duplicate project slug %r" % proj["slug"])
        projects.append(proj)

    snapshot = snapshot or {}
    for p in projects:
        data = snapshot.get(p["repo"]) or snapshot.get(p["slug"]) or {}
        (out / "projects" / ("%s.html" % p["slug"])).write_text(
            project_page(p, data), encoding="utf-8")

    (out / "index.html").write_text(index_html(projects, snapshot), encoding="utf-8")
    (out / "about.html").write_text(about_html(), encoding="utf-8")
    (out / "contact.html").write_text(contact_html(), encoding="utf-8")
    (out / "style.css").write_text(STYLE_CSS, encoding="utf-8")

    # static per-page assets live next to pages; keep one stylesheet + inline JS
    return sorted(str(f.relative_to(out)) for f in out.rglob("*") if f.is_file())


def load_snapshot(path):
    with open(path, encoding="utf-8") as f:
        return json.load(f)


def main(argv=None):
    ap = argparse.ArgumentParser(description="DraftByte showcase site generator")
    ap.add_argument("--site", default=str(SITE_DIR / "site.yml"))
    ap.add_argument("--snapshot", help="path to a JSON snapshot (offline mode)")
    ap.add_argument("--fetch", action="store_true",
                    help="fetch fresh data from the GitHub API (GITHUB_TOKEN honored)")
    ap.add_argument("--out", default=str(SITE_DIR / OUTPUT_SUBDIR))
    args = ap.parse_args(argv)

    site = parse_site_yaml(Path(args.site).read_text(encoding="utf-8"))
    slugs = [p["repo"] for p in site.get("projects", []) if p.get("repo")]

    if args.fetch and args.snapshot:
        ap.error("--fetch and --snapshot are mutually exclusive")
    if args.fetch:
        snapshot = fetch_snapshot(slugs)
    else:
        snapshot = load_snapshot(args.snapshot or str(SITE_DIR / "data" / "snapshot.json"))
        # keep only slugs referenced by site.yml (offline hygiene)
        snapshot = {k: v for k, v in snapshot.items() if k in slugs or k in
                    {p.get("slug") for p in site.get("projects", [])}}

    files = build(site, snapshot, args.out)
    print("wrote %d files to %s" % (len(files), args.out))
    for f in files:
        print("  " + f)
    return 0


if __name__ == "__main__":
    sys.exit(main())
