#!/usr/bin/env python3
"""Breach Watch — scheduled corpus diff + watcher notices.

R4-S5-2026-10-31 (item 14). The scheduled half of the Breach
Check domain watch (the subscribe/confirm/unsubscribe half
lives in app.py). Run by sentinel-breach-watch.timer:

    python3 tools/breach_watch_diff.py

Reads the breach corpus through the app's own _breach_corpus
seam — the same cached XposedOrNot /v1/breaches metadata the
/breach-check cards are built from; there is no other
site-side breach store — and diffs it against the
breach_watch_seen ledger in the site database:

  * The FIRST successful run only seeds the ledger and sends
    nothing (the historical corpus is not "new").
  * Each later genuinely new entry whose affected domain
    matches a CONFIRMED watch (exact domain or the same
    registrable domain — see _bw_domains_match in app.py)
    earns that watcher exactly ONE notice; breach_watch_sends
    is the dedupe ledger, so a replay or retry can never mail
    the same watcher twice for the same entry.
  * A notice names the breach, the affected domain, the
    reported breach date, the kinds of data reported exposed,
    the first-seen date, and the reporting source in words.
    It never links to or includes leaked data.

Prints counts only — never an address or a domain. Exits
non-zero when the corpus was unavailable (nothing seeded or
sent in that case) or when any notice send failed (that entry
stays unseen and is retried on the next run).
"""
import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parent.parent))

import app as _app  # noqa: E402


def main(argv):
    if len(argv) != 1:
        print(__doc__)
        return 2
    result = asyncio.run(_app._bw_watch_run())
    print("available=%s baseline=%s entries=%d new=%d sent=%d "
          "skipped=%d failed=%d"
          % (result["available"], result["baseline"],
             result["entries"], result["new"], result["sent"],
             result["skipped"], result["failed"]))
    if not result["available"] or result["failed"]:
        return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv))
