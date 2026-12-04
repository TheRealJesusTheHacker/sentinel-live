#!/usr/bin/env python3
"""KC Scam Alerts — manual alert send / re-send tool.

KC-SUBSCRIPTIONS-2026-10-31. The normal path is automatic: when a
Kansas City Threat Watch item is published through the news push
endpoint (POST /internal/news), sentinel-live emails every
confirmed subscriber once (kc_alert_sends is the dedupe ledger).
This tool is the operator's manual lever for the same send — for
example after a send failure during a publish, or to verify the
pipeline by hand:

    python3 tools/send_kc_alert.py <slug> [--force]

Reads the item from data/news/<slug>.json (it must be a published
Kansas City Threat Watch item), sends it to confirmed subscribers
who have not already received that slug, and prints counts only —
never an address. --force re-sends even to subscribers already in
the ledger (use sparingly; it still updates nothing else).
Exits non-zero when the slug is not a live KC alert.
"""
import json
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as _app  # noqa: E402


def main(argv):
    args = [a for a in argv[1:] if not a.startswith("--")]
    force = "--force" in argv
    if len(args) != 1:
        print(__doc__)
        return 2
    slug = args[0]
    path = _app._NEWS_DIR / (slug + ".json")
    if not path.is_file():
        print("no such news item: %s" % slug)
        return 1
    item = json.loads(path.read_text(encoding="utf-8"))
    if str(item.get("state") or "") != "published" \
            or str(item.get("scope") or "") != "Kansas City" \
            or str(item.get("tag") or "") != "Threat Watch":
        print("not a published Kansas City Threat Watch item: %s"
              % slug)
        return 1
    result = _app._kc_dispatch_sync(item, force=force)
    print("slug=%s sent=%d skipped=%d failed=%d"
          % (slug, result["sent"], result["skipped"],
             result["failed"]))
    return 0 if result["failed"] == 0 else 1


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
