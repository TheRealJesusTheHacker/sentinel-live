#!/usr/bin/env python3
"""Sentinel DEFCON change detector — ROUND 3 item 8 (2026-10-31).

Box-side, stdlib-only, timer-driven every ~10 minutes. Reads the
two DEFCON state files the app's engines maintain
(data/cyber_defcon.json, data/geo_defcon.json — each
{"current": {"defcon": N, "name": NAME, "computed_at": ...}, ...})
and compares each engine's current level with this detector's OWN
last-seen state:

    data/r3/defcon_watch_state.json     (detector state — data/r3/
                                         is the Round-3 state dir,
                                         inside the app's existing
                                         backed-up data tree and
                                         writable by svclive under
                                         the service's hardening)

On a REAL change (level differs from last-seen) it:
  (a) rewrites data/defcon_notice.json — the banner state the app
      renders in base.html. Banner content is built ONLY from
      whitelisted parts: engine label, from/to DEFCON numbers and
      their canonical names, and a Chicago timestamp. Raw state-file
      content is never copied anywhere near the banner.
  (b) appends one JSON line per change to
      data/defcon_changes_queue.jsonl — consumed (read) by the
      morning brief and included + drained by the weekly digest.
  (c) updates its last-seen state.

The banner shows until the next change replaces it or 72 hours
pass, whichever first — the expiry is stamped into the banner file
and enforced again by the app's loader.

BASELINE RULE: the first run (no last-seen state) syncs silently to
the CURRENT levels and fires nothing — a pre-existing level is not
news. --dry-run never writes anything, including the baseline.

Failure mode (LOUD): a missing or corrupt DEFCON state file (or a
level/name pair that fails the canonical-name check) prints to
stderr (journal), writes data/r3/defcon_watch.failed, exits 1,
and leaves the banner and queue untouched — corrupt input can
never become a banner.

Modes:
  python3 defcon_watch.py             # detect + record
  python3 defcon_watch.py --dry-run   # report what would happen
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
STATE_DIR = DATA_DIR / "r3"
LAST_SEEN_PATH = STATE_DIR / "defcon_watch_state.json"
NOTICE_PATH = DATA_DIR / "defcon_notice.json"
QUEUE_PATH = DATA_DIR / "defcon_changes_queue.jsonl"
FAIL_MARKER = STATE_DIR / "defcon_watch.failed"

CHICAGO_TZ = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc
DEFCON_NAMES = {5: "ROUTINE", 4: "GUARDED", 3: "ELEVATED", 2: "HIGH", 1: "SEVERE"}
ENGINES = (
    ("cyber", "Cyber DEFCON", "cyber_defcon.json"),
    ("geo", "Geopolitical DEFCON (estimate)", "geo_defcon.json"),
)
BANNER_MAX_AGE = timedelta(hours=72)


def log(msg):
    print("defcon-watch: " + msg, flush=True)


def ct_label(dt):
    """'October 31, 2026, 6:42 AM CT' — built by hand so no platform
    strftime flags are needed."""
    hour = dt.hour % 12 or 12
    ampm = "AM" if dt.hour < 12 else "PM"
    return "%s %d, %d, %d:%02d %s CT" % (
        dt.strftime("%B"), dt.day, dt.year, hour, dt.minute, ampm)


def read_current(path):
    """(defcon, name) from a DEFCON state file, strictly validated.
    Raises ValueError on anything off-shape — the caller treats that
    as the loud corrupt-state path."""
    data = json.loads(Path(path).read_text(encoding="utf-8"))
    if not isinstance(data, dict):
        raise ValueError("state file is not an object")
    cur = data.get("current")
    if not isinstance(cur, dict):
        raise ValueError("state file has no current object")
    defcon = cur.get("defcon")
    if isinstance(defcon, bool) or not isinstance(defcon, int):
        raise ValueError("defcon is not an int")
    if DEFCON_NAMES.get(defcon) != cur.get("name"):
        raise ValueError("defcon/name pair fails the canonical check")
    return defcon, cur["name"]


def load_last_seen(path):
    try:
        data = json.loads(Path(path).read_text(encoding="utf-8"))
        if isinstance(data, dict):
            return data
    except Exception:
        pass
    return None


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def detect(now=None, data_dir=None, dry_run=False):
    """One detection pass. Returns (exit_code, events) where events
    is the list of change dicts recorded (or, dry-run, would-be)."""
    now = now or datetime.now(timezone.utc)
    data_dir = Path(data_dir) if data_dir else DATA_DIR
    state_dir = data_dir / "r3"
    last_seen_path = state_dir / "defcon_watch_state.json"
    notice_path = data_dir / "defcon_notice.json"
    queue_path = data_dir / "defcon_changes_queue.jsonl"

    currents = {}
    for engine, _label, fname in ENGINES:
        currents[engine] = read_current(data_dir / fname)

    last = load_last_seen(last_seen_path)
    if last is None:
        baseline = {e: {"defcon": currents[e][0], "name": currents[e][1]}
                    for e, _l, _f in ENGINES}
        if dry_run:
            log("dry-run: no baseline yet — would sync to %s, "
                "no notice fired" % baseline)
            return 0, []
        atomic_write(last_seen_path, json.dumps(
            {"engines": baseline,
             "synced_at": now.isoformat(timespec="seconds")},
            indent=1, sort_keys=True))
        log("baseline sync: %s — no notice for pre-existing levels"
            % baseline)
        return 0, []

    seen = last.get("engines") if isinstance(last.get("engines"), dict) else {}
    events = []
    for engine, label, _fname in ENGINES:
        cur_defcon, cur_name = currents[engine]
        prev = seen.get(engine) if isinstance(seen.get(engine), dict) else None
        if prev is None:
            # Engine absent from an existing baseline: sync it in
            # silently (same rule as the first run — not news).
            seen[engine] = {"defcon": cur_defcon, "name": cur_name}
            continue
        if int(prev.get("defcon") or 0) == cur_defcon:
            continue
        ev = {
            "id": "%s-%s-%d-%d" % (engine,
                                   now.strftime("%Y%m%dT%H%M%SZ"),
                                   int(prev["defcon"]), cur_defcon),
            "engine": engine,
            "engine_label": label,
            "from_defcon": int(prev["defcon"]),
            "from_name": DEFCON_NAMES[int(prev["defcon"])],
            "to_defcon": cur_defcon,
            "to_name": cur_name,
            "changed_at": now.isoformat(timespec="seconds"),
            "changed_at_ct": ct_label(now.astimezone(CHICAGO_TZ)),
            "expires_at": (now + BANNER_MAX_AGE).isoformat(timespec="seconds"),
        }
        events.append(ev)
        seen[engine] = {"defcon": cur_defcon, "name": cur_name}

    if not events:
        log("no change (cyber=%s geo=%s)"
            % (currents["cyber"], currents["geo"]))
        return 0, []

    for ev in events:
        log("CHANGE %s: DEFCON %d %s -> %d %s"
            % (ev["engine_label"], ev["from_defcon"], ev["from_name"],
               ev["to_defcon"], ev["to_name"]))
    if dry_run:
        log("dry-run: %d change(s) would be recorded; nothing written"
            % len(events))
        return 0, events

    # (a) banner state — latest change per engine, newest last.
    existing = []
    try:
        prev_notice = json.loads(notice_path.read_text(encoding="utf-8"))
        if isinstance(prev_notice, dict):
            existing = [n for n in prev_notice.get("notices", [])
                        if isinstance(n, dict)
                        and n.get("engine") not in
                        {e["engine"] for e in events}]
    except Exception:
        existing = []
    notices = existing + [{k: ev[k] for k in (
        "engine", "engine_label", "from_defcon", "from_name",
        "to_defcon", "to_name", "changed_at", "changed_at_ct",
        "expires_at")} for ev in events]
    atomic_write(notice_path, json.dumps(
        {"notices": notices,
         "generated_at": now.isoformat(timespec="seconds")},
        indent=1, sort_keys=True))
    # (b) digest/morning-brief queue.
    queue_path.parent.mkdir(parents=True, exist_ok=True)
    with open(queue_path, "a", encoding="utf-8") as fh:
        for ev in events:
            fh.write(json.dumps(ev, sort_keys=True) + "\n")
    # (c) last-seen.
    atomic_write(last_seen_path, json.dumps(
        {"engines": seen, "synced_at": now.isoformat(timespec="seconds")},
        indent=1, sort_keys=True))
    return 0, events


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sentinel DEFCON change detector")
    ap.add_argument("--dry-run", action="store_true",
                    help="report changes, write nothing (no baseline)")
    args = ap.parse_args(argv)
    try:
        code, _events = detect(dry_run=args.dry_run)
        if code == 0:
            try:
                FAIL_MARKER.unlink()
            except FileNotFoundError:
                pass
            except Exception:
                pass
        return code
    except Exception as exc:  # LOUD: journal + marker, banner untouched
        print("defcon-watch: FAILED (%s) — banner and queue untouched"
              % type(exc).__name__, file=sys.stderr, flush=True)
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            FAIL_MARKER.write_text(
                "defcon watch failed: %s at %s\n"
                % (type(exc).__name__,
                   datetime.now(timezone.utc).isoformat(timespec="seconds")),
                encoding="utf-8")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
