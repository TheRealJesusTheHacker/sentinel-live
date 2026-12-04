#!/usr/bin/env python3
"""Sitemap freshness layer — Estate Polish Lane A rebuild, 2026-11-01
(Round 3 item 12, rebuilt fresh from the design record).

Context: /sitemap.xml and the three RSS feeds are per-request renders
in app.py, so the feeds need nothing. This job maintains ONE
materialized file for the sitemap:

    <site>/data/sitemap.xml

which the app's already-shipped seam (_load_sitemap_cache in app.py)
serves only when the file is fresh (<= 2h old), well-formed, carries
the canonical /products loc, and contains no gated surface; in every
other case the route live-renders. This job can therefore never
break or freeze the sitemap.

Behaviour:
  * The public page inventory is derived by AST from the DEPLOYED
    app.py's _SITEMAP_PATHS literal — never a frozen copy here.
  * Insights posts (insights/*.md front matter) and published news
    items (data/news/*.json, state == "published") join with their
    real dates as <lastmod>, mirroring app._render_sitemap_xml.
    Published What We Found stories (stories/*.md front matter,
    state == "published") join with BOTH language URLs
    (GROWTH-2026-11-07, Lane 3).
  * A SHA-256 over exactly those inputs decides: unchanged + cache
    present -> no-op, one quiet line. Changed -> render, validate,
    write-temp + os.replace; the state file is written last.
  * Gated surfaces (/admin, /news, /status, /health, /api/*,
    /internal/*) are excluded by construction and FAIL LOUD if the
    derived inventory ever contains one.
  * Any failure: previous cache + state untouched, loud stderr line,
    exit 1. Stdlib only (system python3, no venv).

    python3 sitemap_regen.py [--force] [--check]
Env overrides (same names the app seam uses):
    SENTINEL_LIVE_DIR, SENTINEL_LIVE_SITEMAP_CACHE,
    SENTINEL_LIVE_NEWS_DIR
"""

import argparse
import ast
import hashlib
import json
import os
import re
import sys
import xml.etree.ElementTree as ET
from datetime import datetime, timezone
from pathlib import Path

SITE_BASE = "https://sentinelsafeguard.net"
APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
DATA_DIR = APP_DIR / "data"
GATED_EXACT = frozenset({"/admin", "/news", "/status", "/health"})
GATED_PREFIXES = ("/api/", "/internal/")
SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
NEWS_TAGS = ("Announcement", "Threat Watch", "Patch Alert",
             "From the House")


def is_gated(path):
    return path in GATED_EXACT or path.startswith(GATED_PREFIXES)


def page_inventory(app_py):
    """_SITEMAP_PATHS from the deployed app.py, read by AST."""
    src = Path(app_py).read_text(encoding="utf-8")
    for node in ast.parse(src).body:
        if not isinstance(node, ast.Assign):
            continue
        if not any(isinstance(t, ast.Name) and t.id == "_SITEMAP_PATHS"
                   for t in node.targets):
            continue
        paths = [el.value for el in node.value.elts
                 if isinstance(el, ast.Constant)
                 and isinstance(el.value, str)]
        if not paths:
            break
        gated = [p for p in paths if is_gated(p)]
        if gated:
            raise ValueError(
                "derived inventory contains gated paths: %r" % (gated,))
        return paths
    raise ValueError("_SITEMAP_PATHS literal not found in %s" % app_py)


def insights_posts(insights_dir):
    """[(slug, date)] from insights/*.md front matter, app-strict."""
    posts = []
    d = Path(insights_dir)
    if not d.is_dir():
        return posts
    for f in sorted(d.glob("*.md")):
        try:
            text = f.read_text(encoding="utf-8")
            if not text.startswith("---"):
                continue
            meta = {}
            for line in text.split("---", 2)[1].splitlines():
                if ":" in line:
                    k, _, v = line.partition(":")
                    meta[k.strip()] = v.strip().strip("\"'")
            slug, date = meta.get("slug", ""), meta.get("date", "")
            if not SLUG_RE.fullmatch(slug):
                continue
            datetime.strptime(date, "%Y-%m-%d")
            posts.append((slug, date))
        except Exception:
            continue
    posts.sort(key=lambda p: (p[1], p[0]), reverse=True)
    return posts


def news_items(news_dir):
    """[(slug, date, updatedAt)] for published news only, app-strict."""
    items = []
    d = Path(news_dir)
    if not d.is_dir():
        return items
    for f in sorted(d.glob("*.json")):
        try:
            raw = json.loads(f.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(raw, dict):
            continue
        slug = str(raw.get("slug") or "").strip()
        date = str(raw.get("date") or "")
        if not SLUG_RE.fullmatch(slug) or len(slug) > 80:
            continue
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except (TypeError, ValueError):
            continue
        if str(raw.get("tag") or "").strip() not in NEWS_TAGS:
            continue
        if not str(raw.get("title") or "").strip():
            continue
        if not str(raw.get("summary") or "").strip():
            continue
        if str(raw.get("state") or "") != "published":
            continue
        items.append((slug, date, str(raw.get("updatedAt") or "")))
    items.sort(key=lambda i: (i[1], i[2], i[0]), reverse=True)
    return items


def story_items(stories_dir):
    """[(slug, date)] for PUBLISHED What We Found stories only,
    mirroring app._load_stories at this layer's discipline
    (GROWTH-2026-11-07, Lane 3): front-matter slug/date validity
    plus state == "published" — an absent state is a draft in the
    app, so it is excluded here too. Each story contributes BOTH
    language URLs in render(), as the app's live render does."""
    stories = []
    d = Path(stories_dir) if stories_dir else None
    if d is None or not d.is_dir():
        return stories
    for f in sorted(d.glob("*.md")):
        if f.name == "README.md":
            continue
        try:
            text = f.read_text(encoding="utf-8")
            if not text.startswith("---"):
                continue
            meta = {}
            for line in text.split("---", 2)[1].splitlines():
                if ":" in line:
                    k, _, v = line.partition(":")
                    meta[k.strip()] = v.strip().strip("\"'")
            slug, date = meta.get("slug", ""), meta.get("date", "")
            if not SLUG_RE.fullmatch(slug) or len(slug) > 80:
                continue
            if f.stem != slug:
                continue
            datetime.strptime(date, "%Y-%m-%d")
            if meta.get("state", "") != "published":
                continue
            stories.append((slug, date))
        except Exception:
            continue
    stories.sort(key=lambda s: (s[1], s[0]), reverse=True)
    return stories


def library_items(library_dir):
    """[slug] for library explainers, mirroring app._load_library's
    slug discipline (MORE-CONTENT-2026-11-09): valid slug equal to
    the filename. Each contributes BOTH language URLs in render(),
    as the app's live render does (records carry no date)."""
    slugs = []
    d = Path(library_dir) if library_dir else None
    if d is None or not d.is_dir():
        return slugs
    for f in sorted(d.glob("*.md")):
        if f.name == "README.md":
            continue
        try:
            text = f.read_text(encoding="utf-8")
            if not text.startswith("---"):
                continue
            meta = {}
            for line in text.split("---", 2)[1].splitlines():
                if ":" in line:
                    k, _, v = line.partition(":")
                    meta[k.strip()] = v.strip().strip("\"'")
            slug = meta.get("slug", "")
            if not SLUG_RE.fullmatch(slug) or len(slug) > 80:
                continue
            if f.stem != slug:
                continue
            slugs.append(slug)
        except Exception:
            continue
    slugs.sort()
    return slugs


def inputs_hash(pages, posts, items, stories=(), library=()):
    canon = json.dumps(
        {"pages": pages,
         "insights": [list(p) for p in posts],
         "news": [list(i) for i in items],
         "stories": [list(s) for s in stories],
         "library": list(library)},
        sort_keys=True, separators=(",", ":"))
    return hashlib.sha256(canon.encode("utf-8")).hexdigest()


def render(pages, posts, items, stories=(), library=(), base=SITE_BASE):
    out = ["<url><loc>%s%s</loc></url>" % (base, p) for p in pages]
    out += ["<url><loc>%s/insights/%s</loc><lastmod>%s</lastmod></url>"
            % (base, slug, date) for slug, date in posts]
    out += ["<url><loc>%s/sentinel-news/%s</loc>"
            "<lastmod>%s</lastmod></url>" % (base, slug, date)
            for slug, date, _u in items]
    for slug, date in stories:
        out += ["<url><loc>%s/what-we-found/%s</loc>"
                "<lastmod>%s</lastmod></url>" % (base, slug, date),
                "<url><loc>%s/es/lo-que-encontramos/%s</loc>"
                "<lastmod>%s</lastmod></url>" % (base, slug, date)]
    for slug in library:
        out += ["<url><loc>%s/library/%s</loc></url>" % (base, slug),
                "<url><loc>%s/es/biblioteca/%s</loc></url>"
                % (base, slug)]
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/'
            '0.9">%s</urlset>' % "".join(out))


def validate(xml_text):
    """Mirror the app seam: parse, require /products, refuse gated."""
    root = ET.fromstring(xml_text)
    if not root.tag.endswith("urlset"):
        raise ValueError("rendered document is not a urlset")
    ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
    locs = [el.text or "" for el in root.iter(ns + "loc")]
    if (SITE_BASE + "/products") not in locs:
        raise ValueError("rendered sitemap lost the /products loc")
    for loc in locs:
        if not loc.startswith(SITE_BASE):
            raise ValueError("foreign loc in render: %r" % loc)
        if is_gated(loc[len(SITE_BASE):]):
            raise ValueError("gated loc in render: %r" % loc)
    return len(locs)


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def read_state(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        return data if isinstance(data, dict) else {}
    except Exception:
        return {}


def run(app_py, news_dir, insights_dir, out, state_path,
        force=False, check=False, stories_dir=None, library_dir=None):
    pages = page_inventory(app_py)
    posts = insights_posts(insights_dir)
    items = news_items(news_dir)
    stories = story_items(stories_dir)
    library = library_items(library_dir)
    digest = inputs_hash(pages, posts, items, stories, library)
    state = read_state(state_path)
    if not force and state.get("hash") == digest and Path(out).is_file():
        return 0, ("sitemap-regen: no change (hash=%s... urls=%s)"
                   % (digest[:12], state.get("url_count", "?")))
    xml_text = render(pages, posts, items, stories, library)
    count = validate(xml_text)
    if check:
        return 0, ("sitemap-regen: CHECK inputs moved (hash=%s... "
                   "urls=%d) - nothing written" % (digest[:12], count))
    atomic_write(out, xml_text)
    atomic_write(state_path, json.dumps({
        "hash": digest,
        "generated_at": datetime.now(timezone.utc).isoformat(
            timespec="seconds"),
        "url_count": count,
        "pages": len(pages), "insights": len(posts),
        "news_published": len(items),
        "stories_published": len(stories),
    }, indent=1, sort_keys=True))
    return 0, ("sitemap-regen: regenerated %s (urls=%d hash=%s...)"
               % (out, count, digest[:12]))


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Hash-triggered sitemap.xml regeneration.")
    ap.add_argument("--app-py", default=str(APP_DIR / "app.py"))
    ap.add_argument("--news-dir", default=os.environ.get(
        "SENTINEL_LIVE_NEWS_DIR", str(DATA_DIR / "news")))
    ap.add_argument("--insights-dir", default=str(APP_DIR / "insights"))
    ap.add_argument("--stories-dir", default=str(APP_DIR / "stories"))
    ap.add_argument("--library-dir", default=str(APP_DIR / "library"))
    ap.add_argument("--out", default=os.environ.get(
        "SENTINEL_LIVE_SITEMAP_CACHE", str(DATA_DIR / "sitemap.xml")))
    ap.add_argument("--state", default=str(DATA_DIR /
                                           "sitemap_regen_state.json"))
    ap.add_argument("--force", action="store_true")
    ap.add_argument("--check", action="store_true")
    args = ap.parse_args(argv)
    try:
        code, msg = run(args.app_py, args.news_dir, args.insights_dir,
                        args.out, args.state,
                        force=args.force, check=args.check,
                        stories_dir=args.stories_dir,
                        library_dir=args.library_dir)
    except Exception as exc:
        print("SITEMAP-REGEN FAILED: %s: %s"
              % (type(exc).__name__, exc), file=sys.stderr, flush=True)
        return 1
    print(msg, flush=True)
    return code


if __name__ == "__main__":
    sys.exit(main())
