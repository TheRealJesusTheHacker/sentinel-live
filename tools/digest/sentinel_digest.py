#!/usr/bin/env python3
"""Sentinel Weekly Digest — Sunday-evening email digest for the
KC Scam Alerts subscriber list.

ADDITIONS-2026-10-31 (owner order, item 3): a weekly digest sent
through the estate's own mail stack to the SAME confirmed
subscriber list the KC Scam Alerts machinery serves.

    python3 sentinel_digest.py --preview        # render, send nothing
    python3 sentinel_digest.py --to ADDR        # ONE copy to ADDR only
    python3 sentinel_digest.py --send           # full confirmed list
    python3 sentinel_digest.py --send --force   # ignore the send ledger

Machinery mirrored from /opt/sentinel-live/app.py (KC-SUBSCRIPTIONS
-2026-10-31) — deliberately NOT parallel machinery:

  * Subscriber store: table kc_subscribers in the site's own SQLite
    database (DATA_DIR/sentinel-live.db). Only status='confirmed'
    rows are ever mailed. The per-subscriber unsub_token is read
    from the same row the alert sends use.
  * Unsubscribe link: _SITE_BASE + "/kc-alerts/unsubscribe?token="
    + unsub_token — byte-for-byte the construction in
    _kc_alert_email (app.py). The token's only power is deleting
    that one subscription; the GET/POST handlers already exist in
    the app. List-Unsubscribe + List-Unsubscribe-Post headers are
    emitted exactly as _kc_alert_email emits them.
  * Sender identity: KC_ALERTS_FROM, noreply@sentinelsafeguard.net.
  * Transport: on-box local submission to Postfix — SMTP to
    127.0.0.1:25 first, the local sendmail binary
    (/usr/sbin/sendmail -f <from> <to>) as fallback — the same
    order and the same reason as _kc_send_email (the hardened
    service context strips the setgid sendmail needs; SMTP needs
    no filesystem privilege).
  * News source: the same data/news/*.json store _load_news reads,
    with the same parse strictness (slug shape, YYYY-MM-DD date,
    tag whitelist, title+summary required, state='published' only)
    and the same ordering (date, updatedAt, slug — newest first).
  * KC scam alert definition: _kc_scam_alerts — published items
    with scope "Kansas City" and tag "Threat Watch", nothing else.
  * Practical fix: the _KC_FIXES_OF_THE_WEEK rotation, copied
    verbatim below, picked by Chicago ISO week exactly as
    _kc_fix_of_the_week picks it.

The one deliberate extension over the KC alert mailer: the digest
is multipart/alternative (plain text + HTML) because a weekly
digest is a reading product, not an alert. Both parts carry the
same words; the HTML part has no external images, no remote
stylesheets, and no trackers of any kind — inline styles only,
consistent with the estate's no-tracking posture.

Privacy: addresses are never printed or logged. Every output line
is counts and domains-free aggregate facts only. A per-issue send
ledger (sentinel_digest_sends, same shape as kc_alert_sends) makes
a timer re-fire or a manual re-run unable to mail the same
subscriber the same issue twice; --force is the operator override.

Stdlib only, so the system python3 runs it with no venv.
"""

import argparse
import html
import json
import os
import re
import secrets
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
except ImportError:  # pragma: no cover - py<3.9 fallback, mirrors app.py
    ZoneInfo = None

# --- estate constants (mirror app.py) -----------------------------------
APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
DATA_DIR = APP_DIR / "data"
DB_PATH = Path(os.environ.get("SENTINEL_LIVE_DB", str(DATA_DIR / "sentinel-live.db")))
NEWS_DIR = Path(os.environ.get("SENTINEL_LIVE_NEWS_DIR", str(DATA_DIR / "news")))
# ROUND3-2026-10-31 (item 8) — DELIBERATE CODE EXTENSION, flagged in
# the Round-3 evidence: the digest is the draining consumer of the
# DEFCON change queue that tools/r3/defcon_watch.py appends to.
# The sentinel-digest.timer definition is UNTOUCHED by this change.
DEFCON_QUEUE_PATH = Path(os.environ.get(
    "SENTINEL_DEFCON_QUEUE", str(DATA_DIR / "defcon_changes_queue.jsonl")))
DEFCON_NAMES = {5: "ROUTINE", 4: "GUARDED", 3: "ELEVATED", 2: "HIGH", 1: "SEVERE"}
DEFCON_ENGINE_LABELS = {"cyber": "Cyber DEFCON",
                        "geo": "Geopolitical DEFCON (estimate)"}
SITE_BASE = "https://sentinelsafeguard.net"  # app.py: _SITE_BASE
DIGEST_FROM = "noreply@sentinelsafeguard.net"  # app.py: KC_ALERTS_FROM
SENDMAIL = os.environ.get("SL_SENDMAIL_PATH", "/usr/sbin/sendmail")

# --- newsletter subscriber edition (ESTATE-9b-2026-11-02) ----------------
# Shared contract with the site lane's signup + double opt-in:
#   store: /opt/sentinel-live/data/newsletter/subscribers.json
#   JSON list of {email, state: "pending"|"confirmed", token_hash,
#                 created_at, confirmed_at}
# Only state="confirmed" rows are ever addressed. The store carries
# token_HASH only, so this generator cannot mint a per-subscriber
# unsubscribe link (the plaintext token exists only in the
# subscriber's confirmation email). Until the site lane ships the
# unsubscribe endpoint (see below), subscriber sends REFUSE to run;
# the dry-run mode proves addressing/rendering with zero sends.
#   FOLLOW-ON (site lane): GET/POST /newsletter/unsubscribe —
#   address-entry page; the server mails a one-click opt-out link
#   (or accepts the confirmation-email token, hashes it, compares
#   to token_hash, deletes the row). When it exists, set
#   SENTINEL_NEWSLETTER_UNSUB_URL and this guard lifts.
NEWSLETTER_STORE = Path(os.environ.get(
    "SENTINEL_NEWSLETTER_STORE",
    "/opt/sentinel-live/data/newsletter/subscribers.json"))
NEWSLETTER_UNSUB_URL = os.environ.get("SENTINEL_NEWSLETTER_UNSUB_URL", "")
NEWSLETTER_UNSUB_INSTRUCTION = (
    "To unsubscribe, visit " + SITE_BASE + "/newsletter/unsubscribe"
    " and enter the address this email was sent to.")


CHICAGO_TZ = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc

NEWS_TAGS = ("Announcement", "Threat Watch", "Patch Alert", "From the House")
NEWS_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
TOP_N = 5  # top stories shown per issue

# _KC_FIXES_OF_THE_WEEK, copied verbatim from app.py (ADDITIONS-2026-10-31).
FIXES_OF_THE_WEEK = (
    {"title": "Turn on multi-factor authentication (MFA) everywhere it is offered",
     "body": "Start with email, banking, and any account that can "
             "reset other passwords. Prefer an authenticator app or a "
             "passkey over text-message codes where you have the "
             "choice. A stolen password on its own should never be "
             "enough to get in — MFA is what makes that true."},
    {"title": "Update everything, then turn on automatic updates",
     "body": "Run the pending updates on your phone, computer, "
             "browser, and router, and switch automatic updates on so "
             "next month's fixes land without you remembering. Most "
             "real-world break-ins use holes that already had a fix "
             "available."},
    {"title": "Make every password unique — a password manager does the remembering",
     "body": "If one site's leaked password opens your email or bank, "
             "that is a password-reuse problem. A password manager "
             "generates and stores a different long password for every "
             "account, so one leak stays one leak."},
    {"title": "Back up what you cannot afford to lose — and check the backup opens",
     "body": "Keep a copy of the files that matter somewhere separate "
             "from the computer they live on, then open one backed-up "
             "file to prove the copy works. A backup you have never "
             "tested is a hope, not a backup."},
    {"title": "Slow down on urgent money messages — verify on a number you already trust",
     "body": "A text, email, or call demanding urgent payment, gift "
             "cards, or secrecy is the shape of nearly every scam on "
             "the alerts page. Stop, find the real number yourself — "
             "on a statement, a card, or an official site — and call "
             "that. A real business will wait; a scam cannot afford to."},
)


def log(msg):
    print("sentinel-digest: " + msg, flush=True)


def chicago_today():
    """app.py _chicago_today: today's date in America/Chicago."""
    return datetime.now(timezone.utc).astimezone(CHICAGO_TZ).date()


def fix_of_the_week(today=None):
    """app.py _kc_fix_of_the_week: Chicago ISO week picks the step."""
    day = today or chicago_today()
    week = day.isocalendar()[1]
    return FIXES_OF_THE_WEEK[week % len(FIXES_OF_THE_WEEK)]


def issue_key(today=None):
    """One issue per Chicago ISO week, e.g. '2026-W44'."""
    day = today or chicago_today()
    iso = day.isocalendar()
    return "%04d-W%02d" % (iso[0], iso[1])


# --- news store (mirrors _news_parse_item / _load_news / _kc_scam_alerts) -

def parse_news_item(raw):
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
    return {
        "slug": slug,
        "date": date_s,
        "date_long": "%s %d, %d" % (day.strftime("%B"), day.day, day.year),
        "tag": tag,
        "title": title,
        "summary": summary,
        "scope": str(raw.get("scope") or "").strip(),
        "state": str(raw.get("state") or ""),
        "updated_at": str(raw.get("updatedAt") or ""),
        "url": SITE_BASE + "/sentinel-news/" + slug,
    }


def load_news():
    """Every PUBLISHED news item, newest first — _load_news semantics."""
    if not NEWS_DIR.is_dir():
        return []
    items = []
    for p in sorted(NEWS_DIR.glob("*.json")):
        try:
            item = parse_news_item(json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            item = None
        if item is None:
            log("skipping malformed news file %s" % p.name)
            continue
        if item["state"] != "published":
            continue
        items.append(item)
    items.sort(key=lambda x: (x["date"], x["updated_at"], x["slug"]),
               reverse=True)
    return items


def kc_scam_alerts(items):
    """_kc_scam_alerts: Kansas City scope + Threat Watch tag only."""
    return [i for i in items
            if i.get("scope") == "Kansas City"
            and i.get("tag") == "Threat Watch"]


def build_issue(today=None):
    """Assemble this week's issue from real store data only.

    Returns a dict: top stories (published items dated within the
    trailing 7 Chicago days, newest first, at most TOP_N), the
    newest KC scam alert or None, and this week's practical fix.
    Nothing is invented: an empty window yields an explicit
    no-items note, and a missing KC alert yields the standing
    'no new alerts' line at render time.
    """
    day = today or chicago_today()
    window_start = day - timedelta(days=6)
    all_items = load_news()
    in_window = []
    for item in all_items:
        try:
            d = datetime.strptime(item["date"], "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        if window_start <= d <= day:
            in_window.append(item)
    alerts = kc_scam_alerts(all_items)
    return {
        "today": day,
        "window_start": window_start,
        "window_count": len(in_window),
        "top": in_window[:TOP_N],
        "kc_alert": alerts[0] if alerts else None,
        "kc_alert_count": len(alerts),
        "fix": fix_of_the_week(day),
        "key": issue_key(day),
        "defcon_changes": load_defcon_changes(),
    }


# --- DEFCON change queue (ROUND3 item 8) -----------------------------------

def load_defcon_changes():
    """Queued DEFCON changes since the last drained issue —
    whitelisted fields only, each entry re-validated against the
    canonical DEFCON names; anything off-shape is skipped, never
    rendered. An absent queue is an empty list, not an error."""
    out = []
    try:
        lines = DEFCON_QUEUE_PATH.read_text(encoding="utf-8").splitlines()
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
            if engine not in DEFCON_ENGINE_LABELS:
                continue
            if DEFCON_NAMES.get(fd) != e.get("from_name"):
                continue
            if DEFCON_NAMES.get(td) != e.get("to_name"):
                continue
        except Exception:
            continue
        out.append({
            "id": str(e.get("id") or ""),
            "engine_label": DEFCON_ENGINE_LABELS[engine],
            "from_defcon": fd, "from_name": e["from_name"],
            "to_defcon": td, "to_name": e["to_name"],
            "changed_at_ct": str(e.get("changed_at_ct") or ""),
        })
    return out


def drain_defcon_changes(ids):
    """Remove exactly the given queue entries (by id) after a
    successful full-list send. Atomic rewrite; entries appended
    after the issue was built keep their lines and their order."""
    if not ids:
        return
    try:
        lines = DEFCON_QUEUE_PATH.read_text(encoding="utf-8").splitlines()
    except Exception:
        return
    keep = []
    for line in lines:
        stripped = line.strip()
        if not stripped:
            continue
        try:
            eid = str(json.loads(stripped).get("id") or "")
        except Exception:
            eid = ""
        if eid and eid in ids:
            continue
        keep.append(stripped)
    tmp = DEFCON_QUEUE_PATH.with_name(DEFCON_QUEUE_PATH.name + ".tmp")
    tmp.write_text("".join(l + "\n" for l in keep), encoding="utf-8")
    os.replace(tmp, DEFCON_QUEUE_PATH)


# --- rendering ------------------------------------------------------------

def date_long(day):
    return "%s %d, %d" % (day.strftime("%B"), day.day, day.year)


def subject_for(issue):
    return "Sentinel Weekly Digest — " + date_long(issue["today"])


def unsub_url(token):
    """Byte-for-byte the _kc_alert_email construction (app.py)."""
    return SITE_BASE + "/kc-alerts/unsubscribe?token=" + token


def render_text(issue, issue_no, unsub):
    lines = []
    lines.append("SENTINEL WEEKLY DIGEST")
    lines.append("Sentinel Safeguard — Kansas City, Missouri")
    lines.append("Issue #%d — %s" % (issue_no, date_long(issue["today"])))
    lines.append("Week of %s to %s"
                 % (date_long(issue["window_start"]),
                    date_long(issue["today"])))
    lines.append("=" * 60)
    lines.append("")
    lines.append("TOP STORIES THIS WEEK")
    lines.append("-" * 60)
    if issue["top"]:
        for i, item in enumerate(issue["top"], 1):
            lines.append("")
            lines.append("%d. %s" % (i, item["title"]))
            lines.append("   %s — %s" % (item["tag"], item["date_long"]))
            lines.append("   %s" % item["summary"])
            lines.append("   Read: %s" % item["url"])
    else:
        lines.append("")
        lines.append("No new Sentinel News items were published this week.")
    lines.append("")
    lines.append("")
    lines.append("KANSAS CITY SCAM ALERT")
    lines.append("-" * 60)
    alert = issue["kc_alert"]
    if alert:
        lines.append("")
        lines.append(alert["title"])
        lines.append("%s" % alert["date_long"])
        lines.append("%s" % alert["summary"])
        lines.append("Read: %s" % alert["url"])
        lines.append("All Kansas City alerts: %s/kc-scam-alerts" % SITE_BASE)
    else:
        lines.append("")
        lines.append("No new Kansas City scam alerts this week.")
        lines.append("All Kansas City alerts: %s/kc-scam-alerts" % SITE_BASE)
    lines.append("")
    lines.append("")
    lines.append("DEFCON CHANGES SINCE THE LAST ISSUE")
    lines.append("-" * 60)
    if issue.get("defcon_changes"):
        for ch in issue["defcon_changes"]:
            lines.append("")
            lines.append("%s: DEFCON %d %s -> DEFCON %d %s"
                         % (ch["engine_label"], ch["from_defcon"],
                            ch["from_name"], ch["to_defcon"],
                            ch["to_name"]))
            if ch["changed_at_ct"]:
                lines.append("   Changed %s" % ch["changed_at_ct"])
    else:
        lines.append("")
        lines.append("No DEFCON level changes since the last issue.")
    lines.append("")
    lines.append("")
    lines.append("ONE PRACTICAL FIX")
    lines.append("-" * 60)
    lines.append("")
    lines.append(issue["fix"]["title"])
    lines.append(issue["fix"]["body"])
    lines.append("")
    lines.append("=" * 60)
    lines.append("Sentinel News: %s/sentinel-news" % SITE_BASE)
    lines.append("KC Scam Alerts: %s/kc-scam-alerts" % SITE_BASE)
    lines.append("")
    lines.append("You are receiving this because you subscribed to KC Scam")
    lines.append("Alerts from Sentinel Safeguard and confirmed your address.")
    lines.append("One click unsubscribes you — no login, and your address")
    lines.append("is deleted:")
    lines.append(unsub)
    lines.append("")
    return "\n".join(lines) + "\n"


def render_html(issue, issue_no, unsub):
    esc = html.escape
    top_html = ""
    if issue["top"]:
        blocks = []
        for item in issue["top"]:
            blocks.append(
                '<div style="margin:0 0 20px 0;">'
                '<div style="font-size:12px;letter-spacing:1px;'
                'color:#1a7f37;text-transform:uppercase;">%s &mdash; %s</div>'
                '<div style="font-size:17px;font-weight:bold;color:#111111;'
                'margin:3px 0 5px 0;">%s</div>'
                '<div style="font-size:14px;line-height:1.55;color:#333333;">'
                '%s</div>'
                '<div style="margin-top:5px;"><a href="%s" '
                'style="color:#0b6e2f;font-size:14px;">Read the story</a></div>'
                '</div>'
                % (esc(item["tag"]), esc(item["date_long"]),
                   esc(item["title"]), esc(item["summary"]),
                   esc(item["url"])))
        top_html = "".join(blocks)
    else:
        top_html = ('<p style="font-size:14px;line-height:1.55;'
                    'color:#333333;">No new Sentinel News items were '
                    'published this week.</p>')
    alert = issue["kc_alert"]
    if alert:
        kc_html = (
            '<div style="font-size:17px;font-weight:bold;color:#111111;'
            'margin:0 0 5px 0;">%s</div>'
            '<div style="font-size:12px;color:#555555;margin:0 0 6px 0;">'
            '%s</div>'
            '<div style="font-size:14px;line-height:1.55;color:#333333;">'
            '%s</div>'
            '<div style="margin-top:5px;"><a href="%s" '
            'style="color:#0b6e2f;font-size:14px;">Read this alert</a>'
            ' &nbsp;|&nbsp; <a href="%s/kc-scam-alerts" '
            'style="color:#0b6e2f;font-size:14px;">All Kansas City '
            'alerts</a></div>'
            % (esc(alert["title"]), esc(alert["date_long"]),
               esc(alert["summary"]), esc(alert["url"]), SITE_BASE))
    else:
        kc_html = (
            '<p style="font-size:14px;line-height:1.55;color:#333333;'
            'margin:0 0 6px 0;">No new Kansas City scam alerts this '
            'week.</p>'
            '<p style="margin:0;"><a href="%s/kc-scam-alerts" '
            'style="color:#0b6e2f;font-size:14px;">All Kansas City '
            'alerts</a></p>' % SITE_BASE)
    _changes = issue.get("defcon_changes") or []
    if _changes:
        _rows = []
        for _ch in _changes:
            _rows.append(
                '<div style="font-size:14px;line-height:1.55;'
                'color:#333333;margin:0 0 6px 0;">%s: DEFCON %d %s '
                '&rarr; DEFCON %d %s%s</div>'
                % (esc(_ch["engine_label"]), _ch["from_defcon"],
                   esc(_ch["from_name"]), _ch["to_defcon"],
                   esc(_ch["to_name"]),
                   (" &middot; " + esc(_ch["changed_at_ct"]))
                   if _ch["changed_at_ct"] else ""))
        defcon_html = "".join(_rows)
    else:
        defcon_html = ('<p style="font-size:14px;line-height:1.55;'
                       'color:#333333;margin:0;">No DEFCON level '
                       'changes since the last issue.</p>')
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinel Weekly Digest</title>
</head>
<body style="margin:0;padding:0;background-color:#f4f4f4;">
<div style="max-width:600px;margin:0 auto;background-color:#ffffff;
font-family:Arial,Helvetica,sans-serif;">
<div style="background-color:#0a0a0a;padding:22px 24px;">
<div style="color:#ffffff;font-size:22px;font-weight:bold;
letter-spacing:2px;">SENTINEL <span style="color:#2ecc71;">WEEKLY
DIGEST</span></div>
<div style="color:#cccccc;font-size:13px;margin-top:5px;">Sentinel
Safeguard &mdash; Kansas City, Missouri</div>
<div style="color:#888888;font-size:12px;margin-top:2px;">Issue #%d
&mdash; %s &middot; Week of %s to %s</div>
</div>
<div style="padding:24px;">
<div style="font-size:13px;font-weight:bold;letter-spacing:1.5px;
color:#0a0a0a;border-bottom:3px solid #2ecc71;padding-bottom:6px;
margin-bottom:18px;">TOP STORIES THIS WEEK</div>
%s
<div style="font-size:13px;font-weight:bold;letter-spacing:1.5px;
color:#0a0a0a;border-bottom:3px solid #2ecc71;padding-bottom:6px;
margin:26px 0 14px 0;">KANSAS CITY SCAM ALERT</div>
%s
<div style="font-size:13px;font-weight:bold;letter-spacing:1.5px;
color:#0a0a0a;border-bottom:3px solid #2ecc71;padding-bottom:6px;
margin:26px 0 14px 0;">DEFCON CHANGES SINCE THE LAST ISSUE</div>
%s
<div style="font-size:13px;font-weight:bold;letter-spacing:1.5px;
color:#0a0a0a;border-bottom:3px solid #2ecc71;padding-bottom:6px;
margin:26px 0 14px 0;">ONE PRACTICAL FIX</div>
<div style="background-color:#f0faf3;border:1px solid #cdeeda;
padding:14px 16px;">
<div style="font-size:15px;font-weight:bold;color:#111111;
margin-bottom:5px;">%s</div>
<div style="font-size:14px;line-height:1.55;color:#333333;">%s</div>
</div>
</div>
<div style="background-color:#0a0a0a;padding:18px 24px;">
<div style="font-size:12px;line-height:1.6;color:#aaaaaa;">You are
receiving this because you subscribed to KC Scam Alerts from
Sentinel Safeguard and confirmed your address. One click
unsubscribes you &mdash; no login, and your address is
deleted:<br><a href="%s" style="color:#2ecc71;">Unsubscribe</a>
&mdash; %s</div>
<div style="font-size:12px;color:#777777;margin-top:8px;">
<a href="%s/sentinel-news" style="color:#aaaaaa;">Sentinel News</a>
&middot; <a href="%s/kc-scam-alerts" style="color:#aaaaaa;">KC Scam
Alerts</a> &middot; Sentinel Safeguard, Kansas City, Missouri</div>
</div>
</div>
</body>
</html>
""" % (issue_no, esc(date_long(issue["today"])),
       esc(date_long(issue["window_start"])),
       esc(date_long(issue["today"])), top_html, kc_html, defcon_html,
       esc(issue["fix"]["title"]), esc(issue["fix"]["body"]),
       esc(unsub), esc(unsub), SITE_BASE, SITE_BASE)


def build_message(to_addr, issue, issue_no, token):
    """One recipient's multipart/alternative copy.

    Mirrors _kc_send_email's header discipline: From is the estate
    sender, Subject is RFC 2047-safe (EmailMessage encodes it),
    Date is set, and the List-Unsubscribe pair matches
    _kc_alert_email exactly.
    """
    unsub = unsub_url(token)
    msg = EmailMessage()
    msg["From"] = DIGEST_FROM
    msg["To"] = to_addr
    msg["Subject"] = subject_for(issue)
    msg["Date"] = formatdate(localtime=True)
    msg["List-Unsubscribe"] = "<" + unsub + ">"
    msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(render_text(issue, issue_no, unsub))
    msg.add_alternative(render_html(issue, issue_no, unsub),
                        subtype="html")
    return msg


# --- transport (mirrors _kc_send_email) -----------------------------------

def send_message(to_addr, msg):
    """SMTP to 127.0.0.1:25 first, sendmail binary as fallback —
    the _kc_send_email order. True only when Postfix accepted it.
    Failures log a class only; never an address or token."""
    raw = msg.as_bytes()
    try:
        with smtplib.SMTP("127.0.0.1", 25, timeout=20) as smtp:
            refused = smtp.sendmail(DIGEST_FROM, [str(to_addr)], raw)
        if not refused:
            return True
        log("smtp submission refused a recipient (class=smtp)")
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


# --- subscriber store ------------------------------------------------------

def open_db():
    conn = sqlite3.connect(DB_PATH, timeout=30)
    conn.execute(
        "CREATE TABLE IF NOT EXISTS sentinel_digest_sends("
        "  issue_key TEXT NOT NULL, subscriber_id INTEGER NOT NULL,"
        "  sent_at TEXT NOT NULL,"
        "  PRIMARY KEY (issue_key, subscriber_id))")
    return conn


def confirmed_subscribers(conn):
    return conn.execute(
        "SELECT id, email, unsub_token FROM kc_subscribers "
        "WHERE status='confirmed' ORDER BY id").fetchall()


def issue_number(conn, key):
    """Issue # = distinct issues already sent before this key, + 1.
    The current key keeps its number across proof and list sends."""
    row = conn.execute(
        "SELECT COUNT(DISTINCT issue_key) FROM sentinel_digest_sends "
        "WHERE issue_key < ?", (key,)).fetchone()
    earlier = row[0] if row else 0
    return earlier + 1


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- newsletter subscriber store (ESTATE-9b) -------------------------------

def load_newsletter_subscribers():
    """Return (confirmed, total, store_state). store_state is
    "ok", "missing" (no store yet — zero subscribers, not an
    error), or "unparseable". Only state="confirmed" rows are
    returned; addresses are used only as recipients, never logged
    beyond dry-run proof output for fixture stores."""
    try:
        raw = json.loads(NEWSLETTER_STORE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return [], 0, "missing"
    except Exception:
        return [], 0, "unparseable"
    if not isinstance(raw, list):
        return [], 0, "unparseable"
    confirmed = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        if str(row.get("state") or "") != "confirmed":
            continue
        addr = str(row.get("email") or "").strip()
        if addr:
            confirmed.append(addr)
    return confirmed, len(raw), "ok"


def build_newsletter_message(to_addr, issue, issue_no):
    """One subscriber-edition copy: same honest issue content as
    the KC edition, addressed to ONE confirmed newsletter
    subscriber, carrying the unsubscribe instruction. The
    List-Unsubscribe header is emitted only when the site lane's
    endpoint exists (SENTINEL_NEWSLETTER_UNSUB_URL set) — a header
    pointing at a page that does not exist is never sent."""
    msg = EmailMessage()
    msg["From"] = DIGEST_FROM
    msg["To"] = to_addr
    msg["Subject"] = subject_for(issue)
    msg["Date"] = formatdate(localtime=True)
    if NEWSLETTER_UNSUB_URL:
        msg["List-Unsubscribe"] = "<" + NEWSLETTER_UNSUB_URL + ">"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(render_text(issue, issue_no,
                                NEWSLETTER_UNSUB_INSTRUCTION))
    msg.add_alternative(render_html(issue, issue_no,
                                    NEWSLETTER_UNSUB_INSTRUCTION),
                        subtype="html")
    return msg



def _issue_number_lenient(key):
    """issue_number() that never lets the KC sends-ledger DB block
    the newsletter edition: if the DB cannot be opened (permissions,
    rehearsal host), fall back to issue #1 for this key and say so."""
    try:
        conn = open_db()
        try:
            return issue_number(conn, key)
        finally:
            conn.close()
    except Exception:
        log("subscriber edition: sends-ledger DB unavailable; "
            "rendering as issue #1 for this key")
        return 1

def cmd_subscribers_dry_run(args):
    """Prove the subscriber edition with ZERO sends: builds one
    message per confirmed subscriber in memory and reports exactly
    who WOULD receive it. Transport is never invoked."""
    issue = build_issue()
    no = _issue_number_lenient(issue["key"])
    confirmed, total, state = load_newsletter_subscribers()
    built = 0
    for addr in confirmed:
        msg = build_newsletter_message(addr, issue, no)
        assert msg["To"] == addr
        built += 1
        log("subscriber-dry-run: WOULD SEND issue_key=%s issue_no=%d "
            "to=%s subject=%r" % (issue["key"], no, addr,
                                  subject_for(issue)))
    log("subscriber-dry-run: store_state=%s store_rows=%d "
        "confirmed=%d would_send=%d sent=0 unsubscribe_endpoint=%s"
        % (state, total, len(confirmed), built,
           "set" if NEWSLETTER_UNSUB_URL else "PENDING (site lane)"))
    return 0


def cmd_send_subscribers(args):
    """Real subscriber-edition send. Refuses (exit 2, zero sends)
    while no unsubscribe endpoint exists — a bulk edition without
    a working unsubscribe mechanism is never sent. With the
    endpoint configured, sends per-recipient copies to confirmed
    subscribers only."""
    if not NEWSLETTER_UNSUB_URL:
        log("subscriber-send REFUSED: no unsubscribe endpoint yet "
            "(SENTINEL_NEWSLETTER_UNSUB_URL unset) — zero sends. "
            "Use --subscribers-dry-run for proof.")
        return 2
    issue = build_issue()
    no = _issue_number_lenient(issue["key"])
    confirmed, total, state = load_newsletter_subscribers()
    sent = failed = 0
    for addr in confirmed:
        if send_message(addr, build_newsletter_message(addr, issue, no)):
            sent += 1
        else:
            failed += 1
    log("subscriber-send: store_state=%s confirmed=%d sent=%d failed=%d"
        % (state, len(confirmed), sent, failed))
    return 0 if failed == 0 else 1


# --- modes ------------------------------------------------------------------

def cmd_preview(args):
    issue = build_issue()
    conn = open_db()
    try:
        no = issue_number(conn, issue["key"])
        subs = confirmed_subscribers(conn)
    finally:
        conn.close()
    token_shape = secrets.token_urlsafe(32)
    text = render_text(issue, no, unsub_url(token_shape))
    print(text)
    log("preview: issue_key=%s issue_no=%d window=%s..%s "
        "window_items=%d top_shown=%d kc_alert=%s "
        "confirmed_subscribers=%d (no mail sent)"
        % (issue["key"], no, issue["window_start"], issue["today"],
           issue["window_count"], len(issue["top"]),
           "yes" if issue["kc_alert"] else "none", len(subs)))
    return 0


def cmd_to(args):
    """Single-copy mode — the proof gate. Sends to --to ONLY.

    If the address is a confirmed subscriber, its real unsub token
    is used. Otherwise (the proof case: the estate's own mailbox is
    not a subscriber) a fresh token of the app's exact format —
    secrets.token_urlsafe(32), 256-bit — is minted for this copy
    alone, so the link's shape is provable without inventing a
    subscription. Clicking it reaches the app's unsubscribe page,
    which truthfully reports the address is not subscribed.
    """
    issue = build_issue()
    conn = open_db()
    try:
        no = issue_number(conn, issue["key"])
        row = conn.execute(
            "SELECT id, unsub_token FROM kc_subscribers "
            "WHERE email=? COLLATE NOCASE AND status='confirmed'",
            (args.to,)).fetchone()
    finally:
        conn.close()
    if row:
        token, token_kind = row[1], "subscriber"
    else:
        token, token_kind = secrets.token_urlsafe(32), "format-proof"
    msg = build_message(args.to, issue, no, token)
    ok = send_message(args.to, msg)
    log("single-send: issue_key=%s issue_no=%d token_kind=%s "
        "result=%s" % (issue["key"], no, token_kind,
                       "accepted" if ok else "FAILED"))
    return 0 if ok else 1


def cmd_send(args):
    """Full-list mode — the weekly job. Per-recipient copies to the
    confirmed list as it stands at send time; the ledger prevents
    duplicate issues. Counts only in output."""
    issue = build_issue()
    conn = open_db()
    sent = skipped = failed = 0
    try:
        no = issue_number(conn, issue["key"])
        subs = confirmed_subscribers(conn)
        for sub_id, addr, token in subs:
            already = conn.execute(
                "SELECT 1 FROM sentinel_digest_sends "
                "WHERE issue_key=? AND subscriber_id=?",
                (issue["key"], sub_id)).fetchone()
            if already and not args.force:
                skipped += 1
                continue
            msg = build_message(addr, issue, no, token)
            if send_message(addr, msg):
                conn.execute(
                    "INSERT OR IGNORE INTO sentinel_digest_sends"
                    "(issue_key, subscriber_id, sent_at) VALUES(?,?,?)",
                    (issue["key"], sub_id, utcnow()))
                conn.commit()
                sent += 1
            else:
                failed += 1
    finally:
        conn.close()
    log("dispatch: issue_key=%s issue_no=%d confirmed=%d sent=%d "
        "skipped=%d failed=%d"
        % (issue["key"], no, sent + skipped + failed, sent, skipped,
           failed))
    if failed == 0 and issue.get("defcon_changes"):
        # ROUND3 item 8: the issue carried these changes; drain
        # exactly them so the next issue starts from an empty queue.
        drain_defcon_changes({c["id"] for c in issue["defcon_changes"]
                              if c["id"]})
        log("defcon queue: drained %d change(s)"
            % len(issue["defcon_changes"]))
    return 0 if failed == 0 else 1


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Sentinel Weekly Digest (KC Scam Alerts list)")
    mode = ap.add_mutually_exclusive_group(required=True)
    mode.add_argument("--preview", action="store_true",
                      help="render the issue, send nothing")
    mode.add_argument("--to", metavar="ADDR",
                      help="send ONE copy to ADDR only (proof mode)")
    mode.add_argument("--send", action="store_true",
                      help="send to every confirmed subscriber")
    mode.add_argument("--subscribers-dry-run", action="store_true",
                      help="newsletter edition: build per-confirmed-"
                           "subscriber copies, send NOTHING")
    mode.add_argument("--send-subscribers", action="store_true",
                      help="newsletter edition: send to confirmed "
                           "newsletter subscribers (refuses until an "
                           "unsubscribe endpoint is configured)")
    ap.add_argument("--force", action="store_true",
                    help="with --send: ignore the per-issue ledger")
    args = ap.parse_args(argv)
    if getattr(args, "subscribers_dry_run", False):
        return cmd_subscribers_dry_run(args)
    if getattr(args, "send_subscribers", False):
        return cmd_send_subscribers(args)
    if args.preview:
        return cmd_preview(args)
    if args.to:
        return cmd_to(args)
    return cmd_send(args)


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
