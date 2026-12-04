#!/usr/bin/env python3
"""Sentinel KC Scam Alert Flyer — monthly snapshot generator
(ROUND 4 item 5, 2026-10-31).

Box-side, stdlib-only. On the 1st of each month (~06:15
America/Chicago, systemd timer) this job snapshots the CURRENT
month's flyer from the running site — GET
http://127.0.0.1:8443/kc-scam-alerts/flyer, the same render a
visitor gets — and makes it a single self-contained,
PDF-friendly HTML file:

  data/flyers/flyer-YYYY-MM.html

Self-contained means: every same-origin stylesheet the page
links is inlined into a <style> block and every <script> is
stripped, so the snapshot prints identically offline, forever,
with no server. The flyer route is the single source of truth
for the poster's content (the month's real KC Scam Alerts, or
the honest empty edition) — this job never writes poster copy
of its own.

Every run appends one JSON line to data/flyers/editions.jsonl:
the month, the edition ("alerts" or "empty"), the alert count
(read from the poster's own data attributes, never recounted
from another source), the snapshot filename, and its sha256.
An empty month is a valid edition and is logged as one — the
EMPTY MONTH RULE is decided by the flyer itself, and this job
records it, never skips it.

Failure mode (LOUD): any exception prints to stderr (journal),
writes data/r3/flyer_monthly.failed with the error class, and
exits 1. A failed month leaves no snapshot and no log line —
absence is visible, never papered over.

ESTATE-PROGRAM-2026-11-02 (Item 13): every run ALSO builds the
printable PDF edition (tools/r3/flyer_pdf.py) from the same
snapshot: an archive copy at data/flyers/flyer-YYYY-MM.pdf and
the stable public copy at static/downloads/scam-alert-flyer.pdf
(served at /static/downloads/scam-alert-flyer.pdf). The PDF's QR
code encodes https://sentinelsafeguard.net/scam-check. The
editions.jsonl record gains the PDF's file name and sha256.

Modes:
  python3 flyer_monthly.py            # fetch + snapshot + log
  python3 flyer_monthly.py --dry-run  # print the snapshot, write nothing
"""

import argparse
import hashlib
import importlib.util
import json
import os
import re
import sys
import urllib.request
from datetime import datetime, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
DATA_DIR = Path(os.environ.get("SENTINEL_LIVE_DATA_DIR", str(APP_DIR / "data")))
BASE_URL = os.environ.get("SENTINEL_LIVE_BASE_URL",
                          "http://127.0.0.1:8443").rstrip("/")
FLYERS_DIR = DATA_DIR / "flyers"
LOG_PATH = FLYERS_DIR / "editions.jsonl"
STATE_DIR = DATA_DIR / "r3"
FAIL_MARKER = STATE_DIR / "flyer_monthly.failed"

CHICAGO_TZ = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc

_LINK_RE = re.compile(r'<link rel="stylesheet" href="([^"]+)">')
_SCRIPT_RE = re.compile(r"<script\b[^>]*>.*?</script>", re.DOTALL)
_EDITION_RE = re.compile(r'data-edition="(alerts|empty)"')
_COUNT_RE = re.compile(r'data-alert-count="(\d+)"')


def log(msg):
    print("flyer-monthly: " + msg, flush=True)


def fetch(url):
    req = urllib.request.Request(url, headers={
        "User-Agent": "sentinel-flyer-monthly/1.0"})
    with urllib.request.urlopen(req, timeout=30) as resp:
        if resp.status != 200:
            raise RuntimeError("GET %s -> HTTP %s" % (url, resp.status))
        return resp.read().decode("utf-8")


def make_self_contained(html_text):
    """Inline same-origin stylesheets, strip scripts. Anything
    not same-origin is left exactly as fetched (the flyer page
    links none, and a surprise here should stay visible)."""
    def _inline(match):
        href = match.group(1)
        if not href.startswith("/"):
            return match.group(0)
        css = fetch(BASE_URL + href)
        return "<style>\n/* inlined: %s */\n%s\n</style>" % (href, css)
    out = _LINK_RE.sub(_inline, html_text)
    out = _SCRIPT_RE.sub("", out)
    return out


def main(argv=None):
    ap = argparse.ArgumentParser(description=__doc__)
    ap.add_argument("--dry-run", action="store_true",
                    help="print the snapshot HTML, write nothing")
    args = ap.parse_args(argv)
    try:
        html_text = fetch(BASE_URL + "/kc-scam-alerts/flyer")
        edition_m = _EDITION_RE.search(html_text)
        count_m = _COUNT_RE.search(html_text)
        if not edition_m or not count_m:
            raise RuntimeError(
                "flyer page is missing its edition markers — "
                "refusing to snapshot an unmarked page")
        edition = edition_m.group(1)
        count = int(count_m.group(1))
        snapshot = make_self_contained(html_text)

        now_ct = datetime.now(CHICAGO_TZ)
        month = "%04d-%02d" % (now_ct.year, now_ct.month)
        if args.dry_run:
            print(snapshot)
            log("dry-run: %s edition, %d alert(s), nothing written"
                % (edition, count))
            return 0

        # ESTATE-PROGRAM-2026-11-02 (Item 13): the PDF edition,
        # built from the same snapshot before anything is filed,
        # so a PDF failure fails the run loudly like any other.
        _spec = importlib.util.spec_from_file_location(
            "flyer_pdf", Path(__file__).with_name("flyer_pdf.py"))
        _pdf_mod = importlib.util.module_from_spec(_spec)
        _spec.loader.exec_module(_pdf_mod)
        pdf_bytes = _pdf_mod.build_pdf(
            _pdf_mod.flyer_lines(snapshot))
        pdf_digest = hashlib.sha256(pdf_bytes).hexdigest()
        pdf_name = "flyer-%s.pdf" % month

        FLYERS_DIR.mkdir(parents=True, exist_ok=True)
        name = "flyer-%s.html" % month
        target = FLYERS_DIR / name
        tmp = target.with_suffix(".html.tmp")
        tmp.write_text(snapshot, encoding="utf-8")
        tmp.replace(target)
        digest = hashlib.sha256(
            snapshot.encode("utf-8")).hexdigest()
        pdf_target = FLYERS_DIR / pdf_name
        pdf_tmp = pdf_target.with_suffix(".pdf.tmp")
        pdf_tmp.write_bytes(pdf_bytes)
        pdf_tmp.replace(pdf_target)
        stable_dir = DATA_DIR.parent / "static" / "downloads"
        stable_dir.mkdir(parents=True, exist_ok=True)
        stable_tmp = stable_dir / ".scam-alert-flyer.pdf.tmp"
        stable_tmp.write_bytes(pdf_bytes)
        stable_tmp.replace(stable_dir / "scam-alert-flyer.pdf")
        record = {
            "month": month,
            "edition": edition,
            "alerts": count,
            "file": name,
            "sha256": digest,
            "pdf_file": pdf_name,
            "pdf_sha256": pdf_digest,
            "generated_at": datetime.now(timezone.utc).isoformat(),
        }
        with LOG_PATH.open("a", encoding="utf-8") as fh:
            fh.write(json.dumps(record, sort_keys=True) + "\n")
        STATE_DIR.mkdir(parents=True, exist_ok=True)
        FAIL_MARKER.unlink(missing_ok=True)
        log("snapshot %s: %s edition, %d alert(s), sha256 %s"
            % (name, edition, count, digest[:12]))
        return 0
    except Exception as exc:  # LOUD failure, morning-brief pattern
        print("flyer-monthly: FAILED: %s: %s"
              % (type(exc).__name__, exc), file=sys.stderr, flush=True)
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            FAIL_MARKER.write_text(
                "%s: %s\n" % (type(exc).__name__, exc),
                encoding="utf-8")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
