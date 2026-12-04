#!/usr/bin/env python3
"""KC Cyber Alerts — weekly digest compiler + sender
(FEATURE-WAVE-2026-11-09, item 11).

The weekly email for the KC Cyber Alerts list — a double-opt-in
list DISTINCT from the general Sentinel News newsletter, with
its own sibling store following the newsletter store's contract:

    data/newsletter/kc-cyber-subscribers.json
    [{email, state: "pending"|"confirmed", token_hash,
      created_at, confirmed_at, lang}]

Built as a sibling of tools/newsletter-digest/newsletter_digest.py
and following its exact rails:

  * CONFIRMED subscribers only (double opt-in completed);
    pending rows are never addressed.
  * The send REFUSES with exit 2 and zero sends while the
    unsubscribe env is unset. The env here is the KC-specific
    SENTINEL_KC_CYBER_ALERTS_UNSUB_URL — a deliberate choice over
    reusing SENTINEL_NEWSLETTER_UNSUB_URL: that env points at
    /newsletter/unsubscribe, which operates on the GENERAL
    list's store only. A KC Cyber Alerts email whose
    List-Unsubscribe pointed there could not unsubscribe its
    reader from this list. The KC env points at the live
    /kc-cyber-alerts/unsubscribe page in app.py, which operates
    on this list's own store. Same rail, correct target.
  * An idempotent send ledger
    (data/newsletter/kc-cyber-send-ledger.json, keyed by issue
    key + a SHA-256 of the address) makes a re-run unable to
    mail the same subscriber the same issue twice; the ledger
    is saved after EACH successful send.
  * SEND RULE (this list's own): an issue is sent ONLY when
    KC-scoped published items exist in the trailing 7 Chicago
    days. The item set is the union of (a) published Sentinel
    News items with scope "Kansas City" (any tag — this already
    includes the KC scam alerts, scope Kansas City + tag
    "Threat Watch", the _kc_scam_alerts definition in app.py)
    and (b) published Scam of the Week columns (title prefix
    "Scam of the Week:", the _scam_of_week_archive definition),
    deduplicated by slug. Zero KC items in the window = zero
    sends, logged — even with confirmed subscribers waiting.
  * A zero-audience week (store missing, or no confirmed rows)
    is likewise a quiet no-op: compile, stage, log, send
    nothing. That is the current live state — zero subscribers.
  * Language: the store carries each subscriber's lang ("en" /
    "es", captured at signup). Sends render per-subscriber in
    that language; item titles/summaries stand exactly as
    published (the desk publishes in English), and the ES
    rendering says so and links the Spanish KC Cyber Week twin.
    (The general newsletter store carries NO lang field today;
    its digest is EN-only. This store's lang is the extension.)

Drafts stage at data/newsletter/kc-cyber-drafts/<issue-key>.json,
one per Chicago ISO week, addresses never written into them.

    python3 kc_cyber_alerts_digest.py            # compile+stage
    python3 kc_cyber_alerts_digest.py --send     # + send (wired unit)
    python3 kc_cyber_alerts_digest.py --send --capture-dir DIR
        # TEST SEAM ONLY: write each recipient's message as an
        # .eml file in DIR instead of using the mail transport,
        # still ledgering exactly as a real send would. Used by
        # the fixture proof; the wired unit never passes it.

Transport (real sends): SMTP to 127.0.0.1:25 first, the local
sendmail binary as fallback — the estate pattern. Stdlib only.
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
except ImportError:  # pragma: no cover
    ZoneInfo = None

APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
DATA_DIR = APP_DIR / "data"
NEWS_DIR = Path(os.environ.get("SENTINEL_LIVE_NEWS_DIR",
                               str(DATA_DIR / "news")))
KC_DIR = Path(os.environ.get(
    "SENTINEL_KC_CYBER_ALERTS_DIR", str(DATA_DIR / "newsletter")))
KC_STORE = KC_DIR / "kc-cyber-subscribers.json"
DRAFTS_DIR = KC_DIR / "kc-cyber-drafts"
SEND_LEDGER = KC_DIR / "kc-cyber-send-ledger.json"
SENDMAIL = os.environ.get("SL_SENDMAIL_PATH", "/usr/sbin/sendmail")
KC_UNSUB_URL = os.environ.get(
    "SENTINEL_KC_CYBER_ALERTS_UNSUB_URL", "")
SITE_BASE = "https://sentinelsafeguard.net"
DIGEST_FROM = "noreply@sentinelsafeguard.net"
CHICAGO_TZ = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc

NEWS_TAGS = ("Announcement", "Threat Watch", "Patch Alert",
             "From the House", "Correction")
NEWS_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
SCAM_WEEK_PREFIX = "Scam of the Week:"
TOP_N = 10


def log(msg):
    print("kc-cyber-alerts-digest: " + msg, flush=True)


def chicago_today():
    return datetime.now(timezone.utc).astimezone(CHICAGO_TZ).date()


def issue_key(today=None):
    day = today or chicago_today()
    iso = day.isocalendar()
    return "%04d-W%02d" % (iso[0], iso[1])


def date_long(day):
    return "%s %d, %d" % (day.strftime("%B"), day.day, day.year)


def utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# --- news store (mirrors newsletter_digest.parse_news_item) ----------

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
        "slug": slug, "date": date_s,
        "date_long": "%s %d, %d" % (day.strftime("%B"), day.day,
                                    day.year),
        "tag": tag, "title": title, "summary": summary,
        "scope": str(raw.get("scope") or "").strip(),
        "source_name": str(raw.get("sourceName") or "").strip(),
        "state": str(raw.get("state") or ""),
        "updated_at": str(raw.get("updatedAt") or ""),
        "url": SITE_BASE + "/sentinel-news/" + slug,
    }


def load_news():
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


def is_kc_item(item):
    """This list's item rule: Kansas City scope (any tag — the
    KC scam alerts, scope + Threat Watch, are a subset), OR a
    published Scam of the Week column (title prefix)."""
    if item.get("scope") == "Kansas City":
        return True
    return str(item.get("title") or "").startswith(SCAM_WEEK_PREFIX)


def build_issue(today=None):
    day = today or chicago_today()
    window_start = day - timedelta(days=6)
    in_window = []
    for item in load_news():
        try:
            d = datetime.strptime(item["date"], "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        if window_start <= d <= day and is_kc_item(item):
            in_window.append(item)
    return {
        "today": day, "window_start": window_start,
        "window_count": len(in_window),
        "top": in_window[:TOP_N],
        "key": issue_key(day),
    }


# --- subscriber store -------------------------------------------------

def load_rows():
    try:
        raw = json.loads(KC_STORE.read_text(encoding="utf-8"))
    except Exception:
        return None
    return raw if isinstance(raw, list) else None


def subscriber_counts():
    raw = load_rows()
    if raw is None:
        try:
            KC_STORE.read_text(encoding="utf-8")
            return 0, 0, "unparseable"
        except FileNotFoundError:
            return 0, 0, "missing"
        except Exception:
            return 0, 0, "unparseable"
    confirmed = sum(
        1 for r in raw if isinstance(r, dict)
        and str(r.get("state") or "") == "confirmed"
        and str(r.get("email") or "").strip())
    return confirmed, len(raw), "ok"


def load_confirmed_subscribers():
    """[(email, lang)] — confirmed rows only, lang defaulting
    to "en" for any row that predates the field."""
    raw = load_rows() or []
    out = []
    for row in raw:
        if not isinstance(row, dict):
            continue
        if str(row.get("state") or "") != "confirmed":
            continue
        addr = str(row.get("email") or "").strip()
        if addr:
            lang = str(row.get("lang") or "en").strip().lower()
            out.append((addr, lang if lang in ("en", "es")
                        else "en"))
    return out


# --- rendering (estate black/white/green discipline, per-lang) --------

def subject_for(issue, lang):
    if lang == "es":
        return ("KC Cyber Alerts — Semana del "
                + date_long(issue["window_start"]))
    return ("KC Cyber Alerts — Week of "
            + date_long(issue["window_start"]))


def unsub_instruction(lang):
    if lang == "es":
        return ("Para cancelar, visita " + SITE_BASE
                + "/kc-cyber-alerts/unsubscribe y escribe la "
                  "dirección a la que llegó este correo.")
    return ("To unsubscribe, visit " + SITE_BASE
            + "/kc-cyber-alerts/unsubscribe and enter the "
              "address this email was sent to.")


def render_text(issue, lang):
    es = lang == "es"
    lines = []
    lines.append("KC CYBER ALERTS")
    lines.append("Sentinel Safeguard — Kansas City, Missouri")
    lines.append(("Semana del %s al %s" if es else
                  "Week of %s to %s")
                 % (date_long(issue["window_start"]),
                    date_long(issue["today"])))
    lines.append("=" * 60)
    lines.append("")
    lines.append("KANSAS CITY — ESTA SEMANA" if es else
                 "KANSAS CITY THIS WEEK")
    lines.append("-" * 60)
    if es:
        lines.append("")
        lines.append("Los titulares y resúmenes se mantienen "
                     "exactamente como se publicaron — la "
                     "redacción publica en inglés.")
    for i, item in enumerate(issue["top"], 1):
        lines.append("")
        lines.append("%d. %s" % (i, item["title"]))
        lines.append("   %s — %s" % (item["tag"],
                                     item["date_long"]))
        lines.append("   %s" % item["summary"])
        lines.append("   %s: %s" % ("Leer" if es else "Read",
                                    item["url"]))
    lines.append("")
    lines.append("=" * 60)
    if es:
        lines.append("Semana Cibernética de KC: %s/es/"
                     "semana-ciberseguridad" % SITE_BASE)
        lines.append("Alertas de estafas en KC: %s/kc-scam-alerts"
                     % SITE_BASE)
        lines.append("")
        lines.append("Recibes esto porque te suscribiste a KC "
                     "Cyber Alerts de Sentinel Safeguard y "
                     "confirmaste tu dirección.")
    else:
        lines.append("KC Cyber Week: %s/kc-cyber-week" % SITE_BASE)
        lines.append("KC Scam Alerts: %s/kc-scam-alerts"
                     % SITE_BASE)
        lines.append("")
        lines.append("You are receiving this because you "
                     "subscribed to KC Cyber Alerts from "
                     "Sentinel Safeguard and confirmed your "
                     "address.")
    lines.append(unsub_instruction(lang))
    lines.append("")
    return "\n".join(lines) + "\n"


def render_html(issue, lang):
    es = lang == "es"
    esc = html.escape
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
            'style="color:#0b6e2f;font-size:14px;">%s</a></div>'
            '</div>'
            % (esc(item["tag"]), esc(item["date_long"]),
               esc(item["title"]), esc(item["summary"]),
               esc(item["url"]),
               "Leer el artículo" if es else "Read the story"))
    top_html = "".join(blocks)
    return """<!DOCTYPE html>
<html lang="%s">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<title>KC Cyber Alerts</title>
</head>
<body style="margin:0;padding:0;background-color:#f4f4f4;">
<div style="max-width:600px;margin:0 auto;background-color:#ffffff;
font-family:Arial,Helvetica,sans-serif;">
<div style="background-color:#0a0a0a;padding:22px 24px;">
<div style="color:#ffffff;font-size:22px;font-weight:bold;
letter-spacing:2px;">KC CYBER <span style="color:#2ecc71;">ALERTS</span></div>
<div style="color:#cccccc;font-size:13px;margin-top:5px;">Sentinel
Safeguard, Kansas City, Missouri</div>
<div style="color:#888888;font-size:12px;margin-top:2px;">%s
%s %s %s</div>
</div>
<div style="padding:24px;">
<div style="font-size:13px;font-weight:bold;letter-spacing:1.5px;
color:#0a0a0a;border-bottom:3px solid #2ecc71;padding-bottom:6px;
margin-bottom:18px;">%s</div>
%s
</div>
<div style="background-color:#0a0a0a;padding:18px 24px;">
<div style="font-size:12px;line-height:1.6;color:#aaaaaa;">%s %s</div>
<div style="font-size:12px;color:#777777;margin-top:8px;">
<a href="%s" style="color:#aaaaaa;">%s</a>
&middot; <a href="%s/kc-scam-alerts" style="color:#aaaaaa;">KC Scam
Alerts</a> &middot; Sentinel Safeguard, Kansas City, Missouri</div>
</div>
</div>
</body>
</html>
""" % ("es" if es else "en",
       "Semana del" if es else "Week of",
       esc(date_long(issue["window_start"])),
       "al" if es else "to",
       esc(date_long(issue["today"])),
       "KANSAS CITY — ESTA SEMANA" if es else
       "KANSAS CITY THIS WEEK",
       top_html,
       ("Recibes esto porque te suscribiste a KC Cyber Alerts "
        "de Sentinel Safeguard y confirmaste tu dirección."
        if es else
        "You are receiving this because you subscribed to KC "
        "Cyber Alerts from Sentinel Safeguard and confirmed "
        "your address."),
       esc(unsub_instruction(lang)),
       SITE_BASE + ("/es/semana-ciberseguridad" if es
                    else "/kc-cyber-week"),
       "Semana Cibernética de KC" if es else "KC Cyber Week",
       SITE_BASE)


# --- draft staging ------------------------------------------------------

def stage_draft(issue):
    confirmed, total, state = subscriber_counts()
    draft = {
        "kind": "kc-cyber-alerts-weekly-digest-draft",
        "state": "draft",
        "send_armed": True,
        "issue_key": issue["key"],
        "compiled_at": utcnow(),
        "window": {"start": issue["window_start"].isoformat(),
                   "end": issue["today"].isoformat()},
        "from": DIGEST_FROM,
        "subject_en": subject_for(issue, "en"),
        "subject_es": subject_for(issue, "es"),
        "audience": {
            "store": "newsletter/kc-cyber-subscribers.json",
            "store_state": state,
            "store_rows": total,
            "confirmed_subscribers": confirmed,
            "recipient_count": confirmed,
        },
        "window_kc_items": issue["window_count"],
        "items": [{"slug": it["slug"], "title": it["title"],
                   "tag": it["tag"], "date": it["date"],
                   "scope": it["scope"],
                   "source_name": it["source_name"],
                   "url": it["url"]} for it in issue["top"]],
        "text_en": render_text(issue, "en"),
        "html_en": render_html(issue, "en"),
        "text_es": render_text(issue, "es"),
        "html_es": render_html(issue, "es"),
    }
    DRAFTS_DIR.mkdir(parents=True, exist_ok=True)
    target = DRAFTS_DIR / (issue["key"] + ".json")
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(draft, indent=1, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, target)
    return draft, target


# --- send half (newsletter_digest.py rails, verbatim in shape) ---------

def _addr_key(addr):
    return hashlib.sha256(
        addr.strip().lower().encode("utf-8")).hexdigest()


def load_send_ledger():
    try:
        raw = json.loads(SEND_LEDGER.read_text(encoding="utf-8"))
    except Exception:
        return {}
    return raw if isinstance(raw, dict) else {}


def save_send_ledger(ledger):
    KC_DIR.mkdir(parents=True, exist_ok=True)
    tmp = SEND_LEDGER.with_name(SEND_LEDGER.name + ".tmp")
    tmp.write_text(json.dumps(ledger, indent=1, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, SEND_LEDGER)


def build_message(to_addr, issue, lang):
    msg = EmailMessage()
    msg["From"] = DIGEST_FROM
    msg["To"] = to_addr
    msg["Subject"] = subject_for(issue, lang)
    msg["Date"] = formatdate(localtime=True)
    if KC_UNSUB_URL:
        msg["List-Unsubscribe"] = "<" + KC_UNSUB_URL + ">"
        msg["List-Unsubscribe-Post"] = "List-Unsubscribe=One-Click"
    msg.set_content(render_text(issue, lang))
    msg.add_alternative(render_html(issue, lang), subtype="html")
    return msg


def send_message(to_addr, msg):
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
        p = subprocess.run([SENDMAIL, "-f", DIGEST_FROM,
                            str(to_addr)],
                           input=raw, stdout=subprocess.PIPE,
                           stderr=subprocess.PIPE, timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        log("sendmail unavailable or failed (class=os)")
        return False
    if p.returncode != 0:
        log("sendmail exit %s" % p.returncode)
        return False
    return True


def send_issue(issue, capture_dir=None):
    """Returns (outcome, sent, skipped, failed):
      "noop-empty" — zero KC items in the window: zero sends,
                     logged (this list's own send rule, checked
                     FIRST — a week with nothing to send never
                     consults the audience or the guard);
      "noop"       — zero confirmed subscribers: zero sends;
      "refused"    — subscribers + items exist but
                     SENTINEL_KC_CYBER_ALERTS_UNSUB_URL is unset:
                     zero sends, exit-2 class;
      "sent"/"partial" — per-recipient sends, ledgered after
                     each success (capture mode writes .eml
                     files instead of using the transport)."""
    if not issue["top"]:
        log("send: window_kc_items=0 — zero sends (KC Cyber "
            "Alerts is sent only when Kansas City items were "
            "published this week)")
        return "noop-empty", 0, 0, 0
    confirmed = load_confirmed_subscribers()
    if not confirmed:
        log("send: confirmed_subscribers=0 — quiet no-op, sent=0")
        return "noop", 0, 0, 0
    if not KC_UNSUB_URL:
        log("send REFUSED: SENTINEL_KC_CYBER_ALERTS_UNSUB_URL "
            "unset — a bulk edition without a working "
            "unsubscribe mechanism is never sent. "
            "confirmed=%d sent=0" % len(confirmed))
        return "refused", 0, 0, 0
    ledger = load_send_ledger()
    entry = ledger.setdefault(issue["key"], {"sent": []})
    already = set(entry.get("sent") or [])
    sent = skipped = failed = 0
    for addr, lang in confirmed:
        key = _addr_key(addr)
        if key in already:
            skipped += 1
            continue
        msg = build_message(addr, issue, lang)
        if capture_dir is not None:
            try:
                Path(capture_dir).mkdir(parents=True, exist_ok=True)
                (Path(capture_dir) / (key[:16] + ".eml")).write_bytes(
                    msg.as_bytes())
                ok = True
            except Exception:
                ok = False
        else:
            ok = send_message(addr, msg)
        if ok:
            already.add(key)
            entry["sent"] = sorted(already)
            entry["updated_at"] = utcnow()
            save_send_ledger(ledger)
            sent += 1
        else:
            failed += 1
    log("send: issue_key=%s confirmed=%d sent=%d skipped=%d "
        "failed=%d capture=%s" % (issue["key"], len(confirmed),
                                  sent, skipped, failed,
                                  bool(capture_dir)))
    return ("sent" if failed == 0 else "partial"), sent, skipped, failed


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="KC Cyber Alerts weekly digest compiler + "
                    "sender (sends only with --send, only when "
                    "KC items exist, to confirmed subscribers "
                    "only)")
    ap.add_argument("--stdout", action="store_true",
                    help="also print the EN text part")
    ap.add_argument("--send", action="store_true",
                    help="after staging, send the issue (the "
                         "wired unit's mode)")
    ap.add_argument("--capture-dir", default=None,
                    help="TEST SEAM: write messages as .eml "
                         "files here instead of sending")
    args = ap.parse_args(argv)
    issue = build_issue()
    draft, target = stage_draft(issue)
    log("draft staged: %s issue_key=%s window=%s..%s "
        "window_kc_items=%d featured=%d "
        "confirmed_subscribers=%d store_state=%s send_armed=true"
        % (target, draft["issue_key"], draft["window"]["start"],
           draft["window"]["end"], draft["window_kc_items"],
           len(draft["items"]),
           draft["audience"]["confirmed_subscribers"],
           draft["audience"]["store_state"]))
    if args.stdout:
        print(draft["text_en"])
    if args.send:
        outcome, _s, _sk, _f = send_issue(
            issue, capture_dir=args.capture_dir)
        if outcome == "refused":
            return 2
        if outcome == "partial":
            return 1
    return 0


if __name__ == "__main__":
    raise SystemExit(main(sys.argv[1:]))
