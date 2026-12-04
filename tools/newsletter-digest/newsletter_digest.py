#!/usr/bin/env python3
"""Sentinel News weekly digest — compiler + sender (EXPANSION-
2026-11-03, item 7, owner order; SEND HALF added 2026-11-08 under
the automation-first operating order, census item F-02).

Builds the week-in-review issue for the Sentinel News NEWSLETTER
subscriber list (the double-opt-in store behind /sentinel-news —
data/newsletter/subscribers.json) and stages it as a DRAFT in the
newsletter machinery's own store:

    data/newsletter/drafts/<issue-key>.json

Run with --send (the wired Sunday unit's mode), the same run then
SENDS the staged issue to the store's CONFIRMED subscribers only,
in the tools/sentinel_digest.py pattern (the KC Scam Alerts
digest, whose send path is live):

  * Per-recipient multipart copies (the draft's own rendered
    text + HTML) through the estate transport: SMTP to
    127.0.0.1:25 first, the local sendmail binary as fallback.
  * An idempotent send ledger (data/newsletter/send-ledger.json,
    keyed by issue key + a SHA-256 of the address) makes a re-run
    or a timer re-fire unable to mail the same subscriber the
    same issue twice.
  * The send REFUSES while SENTINEL_NEWSLETTER_UNSUB_URL is
    unset — a bulk edition without a working unsubscribe
    mechanism is never sent. The /newsletter/unsubscribe page is
    live in app.py and the wired unit sets the env, so the
    refusal is a guard, not the operating state.
  * A zero-audience week (store missing, or no confirmed rows)
    is a quiet no-op: compile, stage, log counts, send nothing.

Without --send the tool is the original compiler: stage the
draft, count-only log lines, nothing sent. (History: from
2026-11-03 to 2026-11-08 the tool contained no sending code path
at all and the first send was a parked owner flip; the
automation-first order retired that flip — the machinery now
runs itself, preference-gated to confirmed/opted-in subscribers
only.)

    python3 newsletter_digest.py            # compile + stage draft
    python3 newsletter_digest.py --send     # compile + stage + send
    python3 newsletter_digest.py --stdout   # also print the text part

Issue assembly (all from the real item store, nothing invented):
  * Candidates: PUBLISHED Sentinel News items dated within the
    trailing 7 Chicago days (today included), parsed with the
    same strictness as the site's _news_parse_item / the weekly
    digest's parse_news_item (slug shape, YYYY-MM-DD date, tag
    whitelist, title+summary required, state='published' only).
  * Ranking: by CORROBORATION, then recency. Corroboration is
    computed from the store itself — the number of DISTINCT other
    outlets (sourceName) whose in-window items share a CVE id
    with the item (same story, independently reported), plus one
    for an authoritative source (CISA / IC3 — an official source
    is corroboration-grade on its own, the automation's tier
    rule). Ties break by date, then the store's updatedAt, then
    slug — the site's own ordering.
  * At most TOP_N items are featured.

Draft metadata states the audience honestly: the confirmed-
subscriber count read from the store at compile time (a missing
store is ZERO subscribers, not an error), the store's total row
count, and "send_armed": true (the send half exists in this tool
and is wired in the Sunday unit; sending itself stays gated by
--send, the confirmed-only rule, the unsubscribe-env refusal,
and the ledger). Addresses are never read into the draft and
never logged — counts only, the estate's rule. Delivery is
recorded in the send ledger, never by mutating the staged draft.

The rendering mirrors the estate email template (tools/digest/
sentinel_digest.py): the same black/green header, section rules,
and footer discipline, with the newsletter's own unsubscribe
instruction (the /newsletter/unsubscribe page, live in app.py).

Stdlib only, so the system python3 runs it with no venv.
"""

import argparse
import hashlib
import html
import json
import os
import re
import smtplib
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

# --- estate constants (mirror app.py / tools/digest) ----------------------
APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
DATA_DIR = APP_DIR / "data"
NEWS_DIR = Path(os.environ.get("SENTINEL_LIVE_NEWS_DIR",
                               str(DATA_DIR / "news")))
NEWSLETTER_DIR = Path(os.environ.get(
    "SENTINEL_NEWSLETTER_DIR", str(DATA_DIR / "newsletter")))
NEWSLETTER_STORE = NEWSLETTER_DIR / "subscribers.json"
DRAFTS_DIR = NEWSLETTER_DIR / "drafts"
SEND_LEDGER = NEWSLETTER_DIR / "send-ledger.json"
SENDMAIL = os.environ.get("SL_SENDMAIL_PATH", "/usr/sbin/sendmail")
# The unsubscribe endpoint env (mirrors tools/sentinel_digest.py):
# the wired unit sets it to the live /newsletter/unsubscribe page.
# While it is unset, --send refuses rather than mailing a bulk
# edition with no working unsubscribe mechanism.
NEWSLETTER_UNSUB_URL = os.environ.get(
    "SENTINEL_NEWSLETTER_UNSUB_URL", "")
SITE_BASE = "https://sentinelsafeguard.net"  # app.py: _SITE_BASE
DIGEST_FROM = "noreply@sentinelsafeguard.net"  # app.py: KC_ALERTS_FROM
CHICAGO_TZ = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc

NEWS_TAGS = ("Announcement", "Threat Watch", "Patch Alert",
             "From the House", "Correction")
NEWS_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
CVE_RE = re.compile(r"CVE-\d{4}-\d{4,7}", re.IGNORECASE)
AUTHORITATIVE_SOURCES = {"CISA", "IC3 (FBI)", "IC3"}
TOP_N = 10
UNSUB_INSTRUCTION = (
    "To unsubscribe, visit " + SITE_BASE + "/newsletter/unsubscribe"
    " and enter the address this email was sent to.")


def log(msg):
    print("newsletter-digest: " + msg, flush=True)


def chicago_today():
    return datetime.now(timezone.utc).astimezone(CHICAGO_TZ).date()


def issue_key(today=None):
    """One issue per Chicago ISO week, e.g. '2026-W45'."""
    day = today or chicago_today()
    iso = day.isocalendar()
    return "%04d-W%02d" % (iso[0], iso[1])


def date_long(day):
    return "%s %d, %d" % (day.strftime("%B"), day.day, day.year)


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- news store (mirrors _news_parse_item / _load_news) ---------------------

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
        "date_long": "%s %d, %d" % (day.strftime("%B"), day.day,
                                    day.year),
        "tag": tag,
        "title": title,
        "summary": summary,
        "body": str(raw.get("body") or ""),
        "scope": str(raw.get("scope") or "").strip(),
        "source_name": str(raw.get("sourceName") or "").strip(),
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
            item = parse_news_item(
                json.loads(p.read_text(encoding="utf-8")))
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


# --- corroboration (from the store itself) ---------------------------------

def item_cves(item):
    text = " ".join([item.get("title") or "", item.get("summary") or "",
                     item.get("body") or ""])
    return {m.upper() for m in CVE_RE.findall(text)}


def corroboration_rank(items):
    """Annotate each item with 'corroboration': the count of
    DISTINCT other outlets in the set whose items share a CVE id
    with it, +1 when the item's own source is authoritative.
    Returns the items sorted by (corroboration desc, then the
    store's recency order — the input is already newest-first and
    the sort is stable)."""
    cves = {it["slug"]: item_cves(it) for it in items}
    for it in items:
        outlets = set()
        mine = cves[it["slug"]]
        if mine:
            for other in items:
                if other["slug"] == it["slug"]:
                    continue
                if not (mine & cves[other["slug"]]):
                    continue
                name = other.get("source_name") or ""
                if name and name != it.get("source_name"):
                    outlets.add(name)
        score = len(outlets)
        if it.get("source_name") in AUTHORITATIVE_SOURCES:
            score += 1
        it["corroboration"] = score
    return sorted(items, key=lambda x: -x["corroboration"])


# --- subscriber store (counts only — addresses never read out) --------------

def subscriber_counts():
    """(confirmed, total, store_state) — the load_newsletter_
    subscribers contract from tools/digest, counts only. A
    missing store is zero subscribers, not an error."""
    try:
        raw = json.loads(NEWSLETTER_STORE.read_text(encoding="utf-8"))
    except FileNotFoundError:
        return 0, 0, "missing"
    except Exception:
        return 0, 0, "unparseable"
    if not isinstance(raw, list):
        return 0, 0, "unparseable"
    confirmed = 0
    for row in raw:
        if isinstance(row, dict) and \
                str(row.get("state") or "") == "confirmed" and \
                str(row.get("email") or "").strip():
            confirmed += 1
    return confirmed, len(raw), "ok"


# --- issue assembly ----------------------------------------------------------

def build_issue(today=None):
    """This week's issue: the top published items of the trailing
    7 Chicago days, ranked by corroboration then recency."""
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
    ranked = corroboration_rank(in_window)
    return {
        "today": day,
        "window_start": window_start,
        "window_count": len(in_window),
        "top": ranked[:TOP_N],
        "key": issue_key(day),
    }


def subject_for(issue):
    return ("Sentinel News — Week in Review: "
            + date_long(issue["today"]))


# --- rendering (the estate email template discipline) ------------------------

def render_text(issue):
    lines = []
    lines.append("SENTINEL NEWS — WEEK IN REVIEW")
    lines.append("Sentinel Safeguard — Kansas City, Missouri")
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
            lines.append("   %s — %s" % (item["tag"],
                                         item["date_long"]))
            lines.append("   %s" % item["summary"])
            lines.append("   Read: %s" % item["url"])
    else:
        lines.append("")
        lines.append("No new Sentinel News items were published "
                     "this week.")
    lines.append("")
    lines.append("=" * 60)
    lines.append("Sentinel News: %s/sentinel-news" % SITE_BASE)
    lines.append("Search the archive: %s/sentinel-news/search"
                 % SITE_BASE)
    lines.append("")
    lines.append("You are receiving this because you subscribed to "
                 "Sentinel News")
    lines.append("from Sentinel Safeguard and confirmed your address.")
    lines.append(UNSUB_INSTRUCTION)
    lines.append("")
    return "\n".join(lines) + "\n"


def render_html(issue):
    esc = html.escape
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
    return """<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>Sentinel News — Week in Review</title>
</head>
<body style="margin:0;padding:0;background-color:#f4f4f4;">
<div style="max-width:600px;margin:0 auto;background-color:#ffffff;
font-family:Arial,Helvetica,sans-serif;">
<div style="background-color:#0a0a0a;padding:22px 24px;">
<div style="color:#ffffff;font-size:22px;font-weight:bold;
letter-spacing:2px;">SENTINEL <span style="color:#2ecc71;">NEWS</span></div>
<div style="color:#cccccc;font-size:13px;margin-top:5px;">Week in
Review &mdash; Sentinel Safeguard, Kansas City, Missouri</div>
<div style="color:#888888;font-size:12px;margin-top:2px;">Week of
%s to %s</div>
</div>
<div style="padding:24px;">
<div style="font-size:13px;font-weight:bold;letter-spacing:1.5px;
color:#0a0a0a;border-bottom:3px solid #2ecc71;padding-bottom:6px;
margin-bottom:18px;">TOP STORIES THIS WEEK</div>
%s
</div>
<div style="background-color:#0a0a0a;padding:18px 24px;">
<div style="font-size:12px;line-height:1.6;color:#aaaaaa;">You are
receiving this because you subscribed to Sentinel News from
Sentinel Safeguard and confirmed your address. %s</div>
<div style="font-size:12px;color:#777777;margin-top:8px;">
<a href="%s/sentinel-news" style="color:#aaaaaa;">Sentinel News</a>
&middot; <a href="%s/sentinel-news/search" style="color:#aaaaaa;">Search
the archive</a> &middot; Sentinel Safeguard, Kansas City, Missouri</div>
</div>
</div>
</body>
</html>
""" % (esc(date_long(issue["window_start"])),
       esc(date_long(issue["today"])), top_html,
       esc(UNSUB_INSTRUCTION), SITE_BASE, SITE_BASE)


# --- draft staging (the ONLY output path) -------------------------------------

def stage_draft(issue, today=None):
    """Write the compiled issue as a DRAFT in the newsletter
    store and return the draft dict. Atomic tmp+rename, one file
    per issue key (a re-run in the same week refreshes the same
    week's draft — it can never create a second, divergent one).
    The draft itself addresses NOBODY: no recipient data is ever
    written into it. Addressing happens only in the send phase,
    from the subscriber store, at send time."""
    confirmed, total, state = subscriber_counts()
    draft = {
        "kind": "sentinel-news-weekly-digest-draft",
        "state": "draft",
        "send_armed": True,
        "issue_key": issue["key"],
        "compiled_at": utcnow(),
        "window": {"start": issue["window_start"].isoformat(),
                   "end": issue["today"].isoformat()},
        "from": DIGEST_FROM,
        "subject": subject_for(issue),
        "audience": {
            "store": "newsletter/subscribers.json",
            "store_state": state,
            "store_rows": total,
            "confirmed_subscribers": confirmed,
            "recipient_count": confirmed,
        },
        "window_published_items": issue["window_count"],
        "items": [{"slug": it["slug"], "title": it["title"],
                   "tag": it["tag"], "date": it["date"],
                   "scope": it["scope"],
                   "source_name": it["source_name"],
                   "corroboration": it["corroboration"],
                   "url": it["url"]} for it in issue["top"]],
        "text": render_text(issue),
        "html": render_html(issue),
    }
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    target = DRAFTS_DIR / (issue["key"] + ".json")
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(draft, indent=1, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, target)
    return draft, target


# --- send half (2026-11-08, census F-02 — sentinel_digest.py pattern) -------

def load_confirmed_subscribers():
    """The addresses the send phase may mail: ONLY rows whose
    state is "confirmed" (double opt-in completed) with a
    non-empty address. A missing/unparseable store is an empty
    audience, not an error. Addresses are returned for addressing
    only — never logged, never written into the draft."""
    try:
        raw = json.loads(NEWSLETTER_STORE.read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(raw, list):
        return []
    out = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        if str(row.get("state") or "") != "confirmed":
            continue
        addr = str(row.get("email") or "").strip()
        if addr:
            out.append(addr)
    return out


def _addr_key(addr):
    """Ledger key for one address: a SHA-256 of the normalised
    address, so the send ledger proves idempotency without
    duplicating the subscriber list into a second file."""
    return hashlib.sha256(
        addr.strip().lower().encode("utf-8")).hexdigest()


def load_send_ledger():
    try:
        raw = json.loads(SEND_LEDGER.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def save_send_ledger(ledger):
    NEWSLETTER_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SEND_LEDGER.with_name(SEND_LEDGER.name + ".tmp")
    tmp.write_text(json.dumps(ledger, indent=1, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, SEND_LEDGER)


def build_message(to_addr, draft):
    """One recipient's copy of the staged issue: the draft's own
    rendered text + HTML, the estate header discipline (From,
    RFC 2047-safe Subject via EmailMessage, Date), and the
    List-Unsubscribe pair — emitted only because send_issue has
    already refused to run while the endpoint env is unset."""
    msg = EmailMessage()
    msg["From"] = draft["from"]
    msg["To"] = to_addr
    msg["Subject"] = draft["subject"]
    msg["Date"] = formatdate(localtime=True)
    if NEWSLETTER_UNSUB_URL:
        msg["List-Unsubscribe"] = "<" + NEWSLETTER_UNSUB_URL + ">"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(draft["text"])
    msg.add_alternative(draft["html"], subtype="html")
    return msg


def send_message(to_addr, msg):
    """Transport, the _kc_send_email / sentinel_digest.py order:
    SMTP to 127.0.0.1:25 first, the local sendmail binary as
    fallback. True only when Postfix accepted it. Failures log a
    class only; never an address."""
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


def send_issue(draft):
    """Send the staged draft to the confirmed audience.
    Returns (outcome, sent, skipped, failed):
      "noop"    — zero confirmed subscribers; nothing sent, and
                  that is the honest weekly state while the
                  audience is empty (checked FIRST, so a
                  zero-audience week is quiet even before the
                  unsubscribe guard is consulted);
      "refused" — subscribers exist but SENTINEL_NEWSLETTER_
                  UNSUB_URL is unset: zero sends, exit-2 class;
      "sent"    — every un-ledgered confirmed subscriber mailed;
      "partial" — at least one transport failure (the failed
                  addresses stay un-ledgered, so a later run
                  retries exactly them).
    The ledger is saved after EACH successful send, so a crash
    mid-list can never re-mail the subscribers already served."""
    confirmed = load_confirmed_subscribers()
    if not confirmed:
        log("send: confirmed_subscribers=0 — quiet no-op, sent=0")
        return "noop", 0, 0, 0
    if not NEWSLETTER_UNSUB_URL:
        log("send REFUSED: SENTINEL_NEWSLETTER_UNSUB_URL unset — "
            "a bulk edition without a working unsubscribe "
            "mechanism is never sent. confirmed=%d sent=0"
            % len(confirmed))
        return "refused", 0, 0, 0
    ledger = load_send_ledger()
    entry = ledger.setdefault(draft["issue_key"], {"sent": []})
    already = set(entry.get("sent") or [])
    sent = skipped = failed = 0
    for addr in confirmed:
        key = _addr_key(addr)
        if key in already:
            skipped += 1
            continue
        if send_message(addr, build_message(addr, draft)):
            already.add(key)
            entry["sent"] = sorted(already)
            entry["updated_at"] = utcnow()
            save_send_ledger(ledger)
            sent += 1
        else:
            failed += 1
    log("send: issue_key=%s confirmed=%d sent=%d skipped=%d "
        "failed=%d" % (draft["issue_key"], len(confirmed), sent,
                       skipped, failed))
    return ("sent" if failed == 0 else "partial"), sent, skipped, failed


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Sentinel News weekly digest compiler + "
                    "sender (sends only with --send, to confirmed "
                    "subscribers only)")
    ap.add_argument("--stdout", action="store_true",
                    help="also print the rendered text part")
    ap.add_argument("--send", action="store_true",
                    help="after staging, send the issue to the "
                         "confirmed subscribers (the wired unit's "
                         "mode); zero audience is a quiet no-op")
    args = ap.parse_args(argv)
    issue = build_issue()
    draft, target = stage_draft(issue)
    log("draft staged: %s issue_key=%s window=%s..%s "
        "window_items=%d featured=%d confirmed_subscribers=%d "
        "store_state=%s send_armed=true"
        % (target, draft["issue_key"], draft["window"]["start"],
           draft["window"]["end"], draft["window_published_items"],
           len(draft["items"]),
           draft["audience"]["confirmed_subscribers"],
           draft["audience"]["store_state"]))
    if args.stdout:
        print(draft["text"])
    if args.send:
        outcome, _sent, _skipped, _failed = send_issue(draft)
        if outcome == "refused":
            return 2
        if outcome == "partial":
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
