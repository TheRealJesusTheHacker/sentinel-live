#!/usr/bin/env python3
"""Checklist PDF hash-watch + regeneration (MORE-CONTENT-2026-11-09).

Box-side, stdlib-only, on the flyer_monthly pattern. The checklist
PDFs in static/downloads/ are generated from checklists/*.md; this
job keeps them from going stale silently:

  * It runs tools/checklists/build_checklists.py --check, which
    compares the sha256 of the current sources against the shipped
    manifest. Unchanged -> one quiet line, exit 0.
  * Changed (or a PDF missing/stale) -> it rebuilds all four PDFs
    in place and verifies the new --check passes.
  * Any failure: loud stderr line, a failure marker at
    data/checklists-regen.failed carrying the error class, exit 1.
    The marker is removed by the next successful run, so a stuck
    failure stays visible instead of being papered over.

Run by sentinel-checklists-regen.timer (every 10 minutes, the
sitemap-regen cadence).

    python3 checklists_regen.py [--force]
Env: SENTINEL_LIVE_DIR (default /opt/sentinel-live).
"""

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
BUILDER = APP_DIR / "tools" / "checklists" / "build_checklists.py"
FAIL_MARKER = APP_DIR / "data" / "checklists-regen.failed"


def log(msg):
    print("checklists-regen: " + msg, flush=True)


def run_builder(*args):
    return subprocess.run(
        [sys.executable, str(BUILDER), *args],
        capture_output=True, text=True, timeout=120)


def main(argv=None):
    force = "--force" in (argv if argv is not None else sys.argv[1:])
    try:
        if not force:
            chk = run_builder("--check")
            if chk.returncode == 0:
                log("sources unchanged; PDFs current, nothing to do")
                FAIL_MARKER.unlink(missing_ok=True)
                return 0
        out = run_builder()
        if out.returncode != 0:
            raise RuntimeError("builder failed: %s"
                               % (out.stderr.strip()[-300:]
                                  or out.stdout.strip()[-300:]))
        chk = run_builder("--check")
        if chk.returncode != 0:
            raise RuntimeError("post-build --check still stale")
        log("PDFs regenerated from changed sources")
        FAIL_MARKER.unlink(missing_ok=True)
        return 0
    except Exception as e:
        msg = "%s: %s" % (type(e).__name__, e)
        print("checklists-regen: FAILED %s" % msg, file=sys.stderr,
              flush=True)
        try:
            FAIL_MARKER.parent.mkdir(parents=True, exist_ok=True)
            FAIL_MARKER.write_text(
                "%s %s\n" % (datetime.now(timezone.utc).isoformat(),
                             msg), encoding="utf-8")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    sys.exit(main())
