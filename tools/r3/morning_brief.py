#!/usr/bin/env python3
"""Sentinel Morning Brief generator — ROUND 3 item 4 (2026-10-31).

Box-side, stdlib-only. Reads ONLY estate data the site already holds:

  * the Sentinel News store (data/news/*.json, same parse strictness
    as app.py _news_parse_item / digest parse_news_item),
  * the DEFCON change queue written by defcon_watch.py
    (data/defcon_changes_queue.jsonl — read-only here; the weekly
    digest is the only consumer that drains it),

and writes ONE JSON file, data/morning_brief.json, which the app
renders as a dated card on the operations homepage (templates/
index.html) and on /kc-cyber-weather. The card's words are the
store's OWN titles and summaries — this generator never fetches,
scrapes, or rewrites article text.

Window: items whose publish timestamp (updatedAt, falling back to
the item's date at end-of-day Chicago) is within the trailing 18
hours at run time. The timer fires daily ~05:40 America/Chicago,
so the window covers the previous afternoon and night.

Sections:
  * broke   — Threat Watch items (what broke / is being exploited)
  * patched — Patch Alert items (what got a fix)
  * kc      — Kansas City-scoped items (any tag), which includes
              the KC scam alerts (scope Kansas City + Threat Watch,
              the app's _kc_scam_alerts definition)
  * defcon_changes — queued DEFCON changes inside the window

A window with nothing in it is a QUIET night, and the card says so
honestly ("A quiet night — no new KC items, no major breaks") —
quiet is a valid brief, never padded with invented items.

Failure mode (LOUD): any exception prints to stderr (journal),
writes data/r3/morning_brief.failed with the error class, and
exits 1. The app independently omits the card when the JSON is
missing, malformed, not dated today (Chicago), or older than 26
hours — a failed morning can never surface as a stale card
wearing today's date.

Modes:
  python3 morning_brief.py            # build + write the JSON
  python3 morning_brief.py --dry-run  # print the JSON, write nothing
"""

import argparse
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
DATA_DIR = Path(os.environ.get("SENTINEL_LIVE_DATA_DIR", str(APP_DIR / "data")))
NEWS_DIR = Path(os.environ.get("SENTINEL_LIVE_NEWS_DIR", str(DATA_DIR / "news")))
QUEUE_PATH = DATA_DIR / "defcon_changes_queue.jsonl"
OUT_PATH = DATA_DIR / "morning_brief.json"
STATE_DIR = DATA_DIR / "r3"
FAIL_MARKER = STATE_DIR / "morning_brief.failed"

CHICAGO_TZ = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc
NEWS_TAGS = ("Announcement", "Threat Watch", "Patch Alert", "From the House")
WINDOW_HOURS = 18
PER_SECTION = 5

import re
NEWS_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")


def log(msg):
    print("morning-brief: " + msg, flush=True)


def parse_ts(value):
    """ISO timestamp -> aware datetime, or None. Accepts a trailing Z."""
    try:
        dt = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def item_ts(raw, day):
    """Publish timestamp: updatedAt when parseable, else the item's
    date at end-of-day Chicago (an item dated today counts as fresh
    on its own date; it can never look fresher than its date)."""
    ts = parse_ts(raw.get("updatedAt"))
    if ts is not None:
        return ts
    return datetime(day.year, day.month, day.day, 23, 59, 59,
                    tzinfo=CHICAGO_TZ)


def parse_news_item(raw):
    """app.py _news_parse_item strictness, minus HTML rendering."""
    if not isinstance(raw, dict):
        return None
    slug = str(raw.get("slug") or "").strip()
    if not NEWS_SLUG_RE.fullmatch(slug) or len(slug) > 80:
        return None
    date_s = str(raw.get("date") or "")
    try:
        day = datetime.strptime(date_s, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    tag = str(raw.get("tag") or "").strip()
    if tag not in NEWS_TAGS:
        return None
    title = str(raw.get("title") or "").strip()
    summary = str(raw.get("summary") or "").strip()
    if not title or not summary:
        return None
    if str(raw.get("state") or "") != "published":
        return None
    return {
        "slug": slug, "date": date_s, "tag": tag, "title": title,
        "summary": summary,
        "scope": str(raw.get("scope") or "").strip(),
        "url": "/sentinel-news/" + slug,
        "_ts": item_ts(raw, day),
    }


def load_news(news_dir):
    if not Path(news_dir).is_dir():
        return []
    items = []
    for p in sorted(Path(news_dir).glob("*.json")):
        try:
            item = parse_news_item(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            item = None
        if item is None:
            log("skipping malformed news file %s" % p.name)
            continue
        items.append(item)
    items.sort(key=lambda x: x["_ts"], reverse=True)
    return items


DEFCON_NAMES = {5: "ROUTINE", 4: "GUARDED", 3: "ELEVATED", 2: "HIGH", 1: "SEVERE"}
ENGINE_LABELS = {"cyber": "Cyber DEFCON",
                 "geo": "Geopolitical DEFCON (estimate)"}


def load_defcon_changes(queue_path, cutoff):
    """Queued DEFCON changes at/after cutoff — whitelisted fields
    only, validated against the canonical DEFCON names. Read-only:
    the weekly digest drains the queue, this reader never does."""
    out = []
    try:
        lines = Path(queue_path).read_text(encoding="utf-8").splitlines()
    except Exception:
        return out
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
            engine = str(e.get("engine") or "")
            fd, td = int(e.get("from_defcon")), int(e.get("to_defcon"))
            if engine not in ENGINE_LABELS:
                continue
            if DEFCON_NAMES.get(fd) != e.get("from_name"):
                continue
            if DEFCON_NAMES.get(td) != e.get("to_name"):
                continue
            ts = parse_ts(e.get("changed_at"))
            if ts is None or ts < cutoff:
                continue
        except Exception:
            continue
        out.append({
            "engine": engine, "engine_label": ENGINE_LABELS[engine],
            "from_defcon": fd, "from_name": e["from_name"],
            "to_defcon": td, "to_name": e["to_name"],
            "changed_at": e.get("changed_at"),
            "changed_at_ct": str(e.get("changed_at_ct") or ""),
        })
    return out


def public_item(item):
    return {k: item[k] for k in ("slug", "date", "tag", "title",
                                 "summary", "scope", "url")}


def build_brief(now=None, news_dir=None, queue_path=None):
    now = now or datetime.now(timezone.utc)
    cutoff = now - timedelta(hours=WINDOW_HOURS)
    items = [i for i in load_news(news_dir or NEWS_DIR)
             if i["_ts"] >= cutoff]
    broke = [public_item(i) for i in items
             if i["tag"] == "Threat Watch"][:PER_SECTION]
    patched = [public_item(i) for i in items
               if i["tag"] == "Patch Alert"][:PER_SECTION]
    kc = [public_item(i) for i in items
          if i["scope"] == "Kansas City"][:PER_SECTION]
    changes = load_defcon_changes(queue_path or QUEUE_PATH, cutoff)
    today_ct = now.astimezone(CHICAGO_TZ).date()
    quiet = not (broke or patched or kc or changes)
    return {
        "date": today_ct.isoformat(),
        "date_long": "%s %d, %d" % (today_ct.strftime("%B"),
                                    today_ct.day, today_ct.year),
        "generated_at": now.isoformat(timespec="seconds"),
        "window_hours": WINDOW_HOURS,
        "quiet": quiet,
        "broke": broke,
        "patched": patched,
        "kc": kc,
        "defcon_changes": changes,
    }


def write_out(brief, out_path):
    out_path = Path(out_path)
    out_path.parent.mkdir(parents=True, exist_ok=True)
    tmp = out_path.with_name(out_path.name + ".tmp")
    tmp.write_text(json.dumps(brief, indent=1, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, out_path)


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sentinel Morning Brief")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the brief JSON, write nothing")
    args = ap.parse_args(argv)
    try:
        brief = build_brief()
        if args.dry_run:
            print(json.dumps(brief, indent=1, sort_keys=True))
            log("dry-run: date=%s quiet=%s broke=%d patched=%d kc=%d "
                "defcon_changes=%d (nothing written)"
                % (brief["date"], brief["quiet"], len(brief["broke"]),
                   len(brief["patched"]), len(brief["kc"]),
                   len(brief["defcon_changes"])))
            return 0
        write_out(brief, OUT_PATH)
        try:
            FAIL_MARKER.unlink()
        except FileNotFoundError:
            pass
        except Exception:
            pass
        log("wrote %s date=%s quiet=%s broke=%d patched=%d kc=%d "
            "defcon_changes=%d"
            % (OUT_PATH, brief["date"], brief["quiet"],
               len(brief["broke"]), len(brief["patched"]),
               len(brief["kc"]), len(brief["defcon_changes"])))
        return 0
    except Exception as exc:  # LOUD failure: journal + marker + exit 1
        print("morning-brief: FAILED (%s)" % type(exc).__name__,
              file=sys.stderr, flush=True)
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            FAIL_MARKER.write_text(
                "morning brief generation failed: %s at %s\n"
                % (type(exc).__name__,
                   datetime.now(timezone.utc).isoformat(timespec="seconds")),
                encoding="utf-8")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
