#!/usr/bin/env python3
"""KC Week one-pager — weekly generation job (FEATURE-WAVE
2026-11-09, item 17), on the checklists_regen pattern.

Box-side, stdlib-only. Runs tools/kcweek/build_kcweek.py for the
prior completed Mon-Sun (America/Chicago) week:

  * Items found -> the builder writes (or confirms) the week's
    PDF under static/downloads/kc-week/ and updates the manifest;
    this job logs the builder's line and exits 0.
  * ZERO Kansas City items -> the builder exits 3 (its hard
    rule: no hollow artifact). This job logs the SKIP with the
    count and exits 0 — a quiet week is a normal outcome, not a
    failure, and it must stay visible in the journal as a skip.
  * Any other failure: loud stderr line, a failure marker at
    data/kcweek-pdf.failed carrying the error class, exit 1.
    The marker is removed by the next non-failure run.

Run by sentinel-kcweek-pdf.timer (Mondays 06:15 CT).

    python3 kcweek_regen.py [--week YYYY-MM-DD] [--force]
Env: SENTINEL_LIVE_DIR (default /opt/sentinel-live).
"""

import os
import subprocess
import sys
from datetime import datetime, timezone
from pathlib import Path

APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
BUILDER = APP_DIR / "tools" / "kcweek" / "build_kcweek.py"
FAIL_MARKER = APP_DIR / "data" / "kcweek-pdf.failed"


def log(msg):
    print("kcweek-regen: " + msg, flush=True)


def main(argv=None):
    args = list(sys.argv[1:] if argv is None else argv)
    try:
        out = subprocess.run(
            [sys.executable, str(BUILDER), *args],
            capture_output=True, text=True, timeout=300)
        line = (out.stdout.strip().splitlines() or [""])[-1]
        if out.returncode == 3:
            log("SKIP — %s" % line)
            FAIL_MARKER.unlink(missing_ok=True)
            return 0
        if out.returncode != 0:
            raise RuntimeError("builder failed: %s"
                               % (out.stderr.strip()[-300:]
                                  or line[-300:]))
        log(line or "builder completed")
        FAIL_MARKER.unlink(missing_ok=True)
        return 0
    except Exception as e:
        msg = "%s: %s" % (type(e).__name__, e)
        print("kcweek-regen: FAILED %s" % msg, file=sys.stderr,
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
