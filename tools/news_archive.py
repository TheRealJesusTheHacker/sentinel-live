#!/usr/bin/env python3
"""R2-11 — Sentinel News 12-month archival (AUTOMATION-CENSUS
2026-11-20 §3.7, origin AUTOMATION-CENSUS-ROUND2-2026-11-09 R2-11).

The News Desk store (one JSON file per item under the news dir)
only grows under the publish-all policy. This tool moves items
whose `date` is older than 12 months into ONE compressed archive
file, `archive.json.gz`, in the same directory. Nothing is
deleted — archival, not expiry: the site's `_load_news()` merges
the archive back in, so archived items still render at their
permalinks and still answer desk search. The live store stays
bounded; the public record stays whole.

Safety discipline:
  * The archive is written FIRST (temp file + os.replace) and
    re-read to prove every moved slug is present in it; only
    then are the live files unlinked. A crash between the two
    steps leaves duplicates, never losses — the site dedupes by
    slug with the live file winning.
  * A file that cannot be read or parsed is left in place and
    counted, never moved blind and never deleted.
  * Drafts archive too (the store bound is the point); the site
    still only ever surfaces published items, live or archived.

Usage:
  news_archive.py [--news-dir DIR] [--months 12] [--today YYYY-MM-DD]
                  [--dry-run]
Prints one JSON summary line; exit 0 on success (including
"nothing to move"), 1 on any error.
"""
import argparse
import gzip
import json
import os
import sys
from datetime import date, datetime
from pathlib import Path

ARCHIVE_NAME = "archive.json.gz"


def cutoff_for(today, months):
    """The date `months` calendar months before `today`."""
    y, m = today.year, today.month - months
    while m <= 0:
        y, m = y - 1, m + 12
    # Clamp the day for short months (e.g. Mar 31 -> Feb 28).
    import calendar
    d = min(today.day, calendar.monthrange(y, m)[1])
    return date(y, m, d)


def load_archive(path):
    if not path.exists():
        return []
    with gzip.open(path, "rt", encoding="utf-8") as fh:
        raw = json.load(fh)
    if not isinstance(raw, list):
        raise ValueError("archive is not a list")
    return raw


def write_archive(path, items):
    tmp = path.with_name(path.name + ".tmp")
    with gzip.open(tmp, "wt", encoding="utf-8") as fh:
        json.dump(items, fh, sort_keys=True)
    os.replace(tmp, path)


def main(argv=None):
    ap = argparse.ArgumentParser()
    ap.add_argument("--news-dir", default="/opt/sentinel-live/data/news")
    ap.add_argument("--months", type=int, default=12)
    ap.add_argument("--today", default=None,
                    help="YYYY-MM-DD override (tests); default: today")
    ap.add_argument("--dry-run", action="store_true")
    a = ap.parse_args(argv)
    news_dir = Path(a.news_dir)
    today = (datetime.strptime(a.today, "%Y-%m-%d").date()
             if a.today else date.today())
    cutoff = cutoff_for(today, a.months)
    summary = {"cutoff": cutoff.isoformat(), "moved": 0,
               "live_before": 0, "live_after": 0, "archive_total": 0,
               "skipped_unreadable": 0, "dry_run": bool(a.dry_run)}
    try:
        files = sorted(news_dir.glob("*.json"))
        summary["live_before"] = len(files)
        archive = load_archive(news_dir / ARCHIVE_NAME)
        archived_slugs = {str(i.get("slug") or "") for i in archive
                          if isinstance(i, dict)}
        movers = []  # (path, raw dict)
        for p in files:
            try:
                raw = json.loads(p.read_text(encoding="utf-8"))
                day = datetime.strptime(
                    str(raw.get("date") or ""), "%Y-%m-%d").date()
            except Exception:
                summary["skipped_unreadable"] += 1
                continue
            if day < cutoff and str(raw.get("slug") or "") \
                    and str(raw.get("slug")) not in archived_slugs:
                movers.append((p, raw))
            elif day < cutoff:
                # Already in the archive (a prior run died between
                # the archive write and the unlink): the live file
                # is a pure duplicate — still only removed below,
                # after the archive re-read proves the slug.
                movers.append((p, None))
        if movers and not a.dry_run:
            new_archive = archive + [raw for _, raw in movers
                                     if raw is not None]
            write_archive(news_dir / ARCHIVE_NAME, new_archive)
            proven = {str(i.get("slug") or "")
                      for i in load_archive(news_dir / ARCHIVE_NAME)
                      if isinstance(i, dict)}
            for p, raw in movers:
                slug = str((raw or {}).get("slug") or p.stem)
                if slug not in proven:
                    raise RuntimeError(
                        "archive re-read missing slug %s; "
                        "live files left in place" % slug)
            for p, _ in movers:
                p.unlink()
        summary["moved"] = len(movers)
        summary["live_after"] = summary["live_before"] - len(movers)
        summary["archive_total"] = len(archive) + sum(
            1 for _, raw in movers if raw is not None)
        print(json.dumps(summary, sort_keys=True))
        return 0
    except Exception as e:
        summary["error"] = "%s: %s" % (type(e).__name__, e)
        print(json.dumps(summary, sort_keys=True))
        return 1


if __name__ == "__main__":
    sys.exit(main())
