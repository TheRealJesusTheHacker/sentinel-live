#!/usr/bin/env python3
"""Sentinel Clinic RSVP digest — ROUND 3 item 10 (2026-10-31).

Weekly (Mondays 09:00 America/Chicago) plumbing for the Monthly
Security Clinic. DORMANT BY DESIGN while no clinic date is set:

  * The single source of truth for the date is clinic_config.json
    next to app.py ({"clinic_date": null} as shipped). This job
    reads the same file the app reads — there is no second copy
    of the date anywhere.
  * Date unset, unreadable-as-a-date, already past, or more than
    6 weeks out -> one log line and exit 0. No mail, no marker,
    no noise. That silence IS the designed dormant state.
  * Date set AND within 6 weeks -> count the clinic-interest
    submissions in the site's existing store and mail ONE digest
    to sentinel@sentinelsafeguard.net (the only address this job
    ever mails).

The count source is the store clinic RSVPs have always landed in:
the contacts table of the site's SQLite database
(data/sentinel-live.db), rows whose subject is exactly the clinic
form's pre-marked subject, "Monthly Security Clinic — interest"
(the form rides /api/contact — there is no clinic endpoint and no
clinic table, by design since ADDITIONS3-2026-10-31). The digest
carries COUNTS ONLY — never a name, address, or message text.

The week-over-week delta is computed from the rows' own
created_at timestamps (total now vs total as of 7 days ago), so
it needs no state of its own and cannot drift.

Transport mirrors the estate mailers: envelope/header sender
noreply@sentinelsafeguard.net, SMTP to 127.0.0.1:25 first, the
local sendmail binary as fallback.

Failure mode (LOUD) — only reachable in the ACTIVE state: a
missing database or a failed send prints to stderr (journal),
writes data/r3/clinic_digest.failed, and exits 1.

Modes:
  python3 clinic_rsvp_digest.py            # dormant check / send
  python3 clinic_rsvp_digest.py --dry-run  # print the digest, send nothing
"""

import argparse
import json
import os
import smtplib
import sqlite3
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from email.message import EmailMessage
from email.utils import formatdate
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
DATA_DIR = Path(os.environ.get("SENTINEL_LIVE_DATA_DIR", str(APP_DIR / "data")))
DB_PATH = Path(os.environ.get("SENTINEL_LIVE_DB", str(DATA_DIR / "sentinel-live.db")))
CONFIG_PATH = Path(os.environ.get("SENTINEL_CLINIC_CONFIG",
                                   str(APP_DIR / "clinic_config.json")))
STATE_DIR = DATA_DIR / "r3"
FAIL_MARKER = STATE_DIR / "clinic_digest.failed"

RECIPIENT = "sentinel@sentinelsafeguard.net"  # the ONLY recipient, ever
DIGEST_FROM = "noreply@sentinelsafeguard.net"
SENDMAIL = os.environ.get("SL_SENDMAIL_PATH", "/usr/sbin/sendmail")
CLINIC_SUBJECT = "Monthly Security Clinic — interest"
ACTIVE_WINDOW_DAYS = 42  # 6 weeks

CHICAGO_TZ = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc


def log(msg):
    print("clinic-digest: " + msg, flush=True)


def load_clinic_date(config_path=None):
    """The clinic date from the single config source, or None when
    unset/missing/unparseable — all of which mean dormant."""
    try:
        data = json.loads(Path(config_path or CONFIG_PATH).read_text(
            encoding="utf-8"))
        raw = data.get("clinic_date") if isinstance(data, dict) else None
        if not raw:
            return None
        return datetime.strptime(str(raw), "%Y-%m-%d").date()
    except Exception:
        return None


def count_rsvps(db_path, now):
    """(total, total_as_of_7_days_ago) for clinic-interest rows.
    created_at is stored as an ISO UTC string by /api/contact."""
    conn = sqlite3.connect(str(db_path), timeout=30)
    try:
        total = conn.execute(
            "SELECT COUNT(*) FROM contacts WHERE subject=?",
            (CLINIC_SUBJECT,)).fetchone()[0]
        cutoff = (now - timedelta(days=7)).isoformat(timespec="seconds")
        prior = conn.execute(
            "SELECT COUNT(*) FROM contacts WHERE subject=? "
            "AND created_at<=?", (CLINIC_SUBJECT, cutoff)).fetchone()[0]
    finally:
        conn.close()
    return int(total), int(prior)


def date_long(day):
    return "%s %d, %d" % (day.strftime("%B"), day.day, day.year)


def render_digest(clinic_date, total, prior, today):
    delta = total - prior
    sign = "+" if delta >= 0 else ""
    lines = [
        "Monthly Security Clinic — RSVP digest",
        "Sentinel Safeguard — Kansas City, Missouri",
        "",
        "Clinic date: %s" % date_long(clinic_date),
        "Days away: %d" % (clinic_date - today).days,
        "Clinic-interest submissions (all time): %d" % total,
        "Change in the last 7 days: %s%d (was %d a week ago)"
        % (sign, delta, prior),
        "",
        "Counts only, by design: names and messages stay in the",
        "site's contact store and are never mailed in this digest.",
        "Submissions land via the /clinic page's contact form with",
        "the subject \"%s\"." % CLINIC_SUBJECT,
        "",
    ]
    return "\n".join(lines)


def send_message(to_addr, subject, body):
    """SMTP 127.0.0.1:25 first, sendmail fallback — the estate order.
    True only when Postfix accepted the message."""
    msg = EmailMessage()
    msg["From"] = DIGEST_FROM
    msg["To"] = to_addr
    msg["Subject"] = subject
    msg["Date"] = formatdate(localtime=True)
    msg.set_content(body)
    raw = msg.as_bytes()
    try:
        with smtplib.SMTP("127.0.0.1", 25, timeout=20) as smtp:
            refused = smtp.sendmail(DIGEST_FROM, [str(to_addr)], raw)
        if not refused:
            return True
        log("smtp submission refused the recipient (class=smtp)")
    except Exception:
        log("smtp submission failed (class=smtp)")
    try:
        p = subprocess.run([SENDMAIL, "-f", DIGEST_FROM, str(to_addr)],
                           input=raw, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        log("sendmail unavailable or failed (class=os)")
        return False
    if p.returncode != 0:
        log("sendmail exit %s" % p.returncode)
        return False
    return True


def run(now=None, dry_run=False, config_path=None, db_path=None):
    now = now or datetime.now(timezone.utc)
    today = now.astimezone(CHICAGO_TZ).date()
    clinic_date = load_clinic_date(config_path)
    if clinic_date is None:
        log("clinic date unset in %s — dormant, no digest"
            % (config_path or CONFIG_PATH))
        return 0
    if clinic_date < today:
        log("clinic date %s is past — dormant, no digest" % clinic_date)
        return 0
    if (clinic_date - today).days > ACTIVE_WINDOW_DAYS:
        log("clinic date %s is more than 6 weeks out — dormant, "
            "no digest" % clinic_date)
        return 0
    total, prior = count_rsvps(db_path or DB_PATH, now)
    body = render_digest(clinic_date, total, prior, today)
    subject = "Clinic RSVP digest — %d interested — clinic %s" % (
        total, date_long(clinic_date))
    if dry_run:
        print(body)
        log("dry-run: digest rendered for %s, NOT sent" % RECIPIENT)
        return 0
    if not send_message(RECIPIENT, subject, body):
        raise RuntimeError("digest send failed")
    log("digest sent to %s: clinic=%s total=%d delta7d=%+d"
        % (RECIPIENT, clinic_date, total, total - prior))
    return 0


def main(argv=None):
    ap = argparse.ArgumentParser(description="Sentinel Clinic RSVP digest")
    ap.add_argument("--dry-run", action="store_true",
                    help="print the digest (when active), send nothing")
    args = ap.parse_args(argv)
    try:
        code = run(dry_run=args.dry_run)
        if code == 0:
            try:
                FAIL_MARKER.unlink()
            except FileNotFoundError:
                pass
            except Exception:
                pass
        return code
    except Exception as exc:  # LOUD failure (active state only)
        print("clinic-digest: FAILED (%s)" % type(exc).__name__,
              file=sys.stderr, flush=True)
        try:
            STATE_DIR.mkdir(parents=True, exist_ok=True)
            FAIL_MARKER.write_text(
                "clinic rsvp digest failed: %s at %s\n"
                % (type(exc).__name__,
                   datetime.now(timezone.utc).isoformat(timespec="seconds")),
                encoding="utf-8")
        except Exception:
            pass
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
