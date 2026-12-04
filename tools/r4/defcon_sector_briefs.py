#!/usr/bin/env python3
"""Sentinel DEFCON sector briefs — ROUND 4 item 12 (2026-10-31).

Box-side, stdlib-only, timer-driven. Consumes the RECORDED DEFCON
change events the Round 3 detector (tools/r3/defcon_watch.py)
appends to data/defcon_changes_queue.jsonl — and ONLY those. This
job never reads the live DEFCON state files and never invents a
change: no recorded change in the queue means no briefs, and the
run is a clean no-op.

For each unconsumed change event it files THREE one-pager briefs
— landlords/property managers, churches, small medical offices —
into the site's News Desk store (data/news/*.json, the box-local
JSON store the site renders from) as PUBLISHED items:

    state:  "published"   (the site store's field — _load_news
                       renders published only)
    status: "published"   (the desk's own vocabulary, intake.py
                       style)
    origin: "defcon-brief"  (origin marking: these are defcon-brief
                       items, filed AND published by automation)

CHANGE 2026-11-08 (automation-first operating order): briefs
publish on file, going forward only. The original Round 4 design
filed drafts for the owner to publish from the desk; that manual
step is retired — the owner removes from the desk anything he
dislikes, after the fact. The flip is NOT retroactive: briefs
already sitting in the store as drafts from before this change
stay exactly as they are (they describe past DEFCON states).

Desk conventions honoured (studied from the news automation's
intake.py and the Round 2 "Scam of the Week" lane): the desk tag
set is CLOSED (NEWS_TAGS), so the briefs carry tag "Threat Watch"
and the series name rides in the headline, the summary, the body,
and collector_id ("defcon-brief:<event id>:<sector>").

Each event is consumed exactly once: consumed event ids live in
this job's OWN state file (data/r4/defcon_sector_briefs_state.json
— data/ is writable by svclive under the service hardening and
rides the nightly backup, the Round 3 state-dir reasoning). The
shared queue file itself is NEVER modified: the morning brief
reads it and the Sunday digest drains it on its own schedule.
Replay-safety: briefs are written BEFORE the event is marked
consumed, and a brief's filename/content are a pure function of
the event + sector, so a crash between the two steps replays into
byte-identical files, never duplicates.

Queue events are whitelist-validated exactly like the detector
validates its own state (engine in cyber/geo, DEFCON numbers in
1..5, canonical names matching the numbers). An invalid line is
logged loudly and left unconsumed — it can never become a brief.

Modes:
  python3 defcon_sector_briefs.py             # publish + consume
  python3 defcon_sector_briefs.py --dry-run   # report, write nothing

Overrides (tests / rehearsal):
  --queue PATH  --news-dir PATH  --state PATH
  or SENTINEL_LIVE_DATA_DIR / SENTINEL_LIVE_NEWS_DIR env.
"""

import argparse
import json
import os
import re
import sys
from pathlib import Path

APP_DIR = Path(os.environ.get("SENTINEL_LIVE_DIR", "/opt/sentinel-live"))
DATA_DIR = Path(os.environ.get("SENTINEL_LIVE_DATA_DIR",
                               str(APP_DIR / "data")))
QUEUE_PATH = DATA_DIR / "defcon_changes_queue.jsonl"
NEWS_DIR = Path(os.environ.get("SENTINEL_LIVE_NEWS_DIR",
                               str(DATA_DIR / "news")))
STATE_PATH = DATA_DIR / "r4" / "defcon_sector_briefs_state.json"

DEFCON_NAMES = {5: "ROUTINE", 4: "GUARDED", 3: "ELEVATED",
                2: "HIGH", 1: "SEVERE"}
ENGINES = {"cyber": "Cyber DEFCON",
           "geo": "Geopolitical DEFCON (estimate)"}
ORIGIN = "defcon-brief"
TAG = "Threat Watch"          # closed desk tag set — see docstring
SCOPE = "Kansas City"         # the briefs are for KC audiences
SLUG_RE = re.compile(r"[^a-z0-9-]+")


def log(msg):
    print("defcon-sector-briefs: " + msg, flush=True)


# ---------------------------------------------------------------- sectors
# Plain language, sector-shaped. Medical wording is HIPAA-AWARE at
# most: it names the kind of care patient records deserve and says
# plainly that a brief is not compliance advice and promises no
# compliance outcome.
SECTORS = (
    {
        "key": "landlords",
        "headline_for": "landlords and property managers",
        "means_up": (
            "For landlords and property managers in the Kansas City "
            "metro, a higher threat posture mostly means the everyday "
            "systems a property runs on — rent-payment pages, tenant "
            "portals, smart locks and cameras, and the email account "
            "everything resets through — are more likely to be probed "
            "and imitated this week. Scam messages that borrow a real "
            "property's name are the usual shape of it."),
        "means_down": (
            "For landlords and property managers in the Kansas City "
            "metro, a lower threat posture means the background level "
            "of probing and imitation has eased. The everyday systems "
            "a property runs on — rent-payment pages, tenant portals, "
            "smart locks and cameras — still deserve the same care; "
            "this is a change in the weather, not the end of it."),
        "actions": (
            "Turn on two-step sign-in (multi-factor authentication) "
            "for the property-management portal, the rent-payment "
            "account, and the email account those resets go to — "
            "and change any password those systems share.",
            "Remind tenants, in your normal channel, that rent is "
            "only ever paid the way it has always been paid: a "
            "message asking for rent by a new link, gift cards, or "
            "a wire is a scam, whatever name it uses.",
            "Check the smart locks, cameras, and building systems: "
            "change any default or shared access code, and make "
            "sure a departed employee's or vendor's access is off.",
        ),
    },
    {
        "key": "churches",
        "headline_for": "churches",
        "means_up": (
            "For churches in the Kansas City metro, a higher threat "
            "posture mostly means the public, trust-based systems a "
            "church runs on — the online giving page, the livestream "
            "and social accounts, and staff and volunteer email — "
            "are more likely to be imitated this week. The common "
            "shape is a message in a pastor's name asking for gift "
            "cards or an urgent, quiet favour."),
        "means_down": (
            "For churches in the Kansas City metro, a lower threat "
            "posture means the background level of imitation and "
            "probing has eased. The public, trust-based systems a "
            "church runs on — the online giving page, the livestream "
            "and social accounts, and staff and volunteer email — "
            "still deserve the same care; this is a change in the "
            "weather, not the end of it."),
        "actions": (
            "Turn on two-step sign-in (multi-factor authentication) "
            "for the giving platform, the church email accounts, "
            "and the social and livestream accounts — and change "
            "any password those accounts share.",
            "Tell the congregation, from the pulpit and in the "
            "normal bulletin, that no pastor or staff member will "
            "ever ask for gift cards, cash apps, or urgent secret "
            "help by text or email — verify any such ask out loud, "
            "with a phone call to a number you already have.",
            "Review who can sign in to the giving and membership "
            "systems, remove anyone who has moved on, and change "
            "the building alarm and door codes if they have been "
            "shared widely.",
        ),
    },
    {
        "key": "medical",
        "headline_for": "small medical offices",
        "means_up": (
            "For small medical offices in the Kansas City metro, a "
            "higher threat posture mostly means practices of this "
            "size are more likely to be probed and sent convincing "
            "fake sign-in pages this week, because patient records "
            "are valuable to criminals. This brief is general "
            "information only — it is not compliance advice, and "
            "following it does not by itself meet HIPAA or any "
            "other requirement."),
        "means_down": (
            "For small medical offices in the Kansas City metro, a "
            "lower threat posture means the background level of "
            "probing has eased. Patient records remain valuable to "
            "criminals whatever the level says, so the same care "
            "applies. This brief is general information only — it "
            "is not compliance advice, and following it does not "
            "by itself meet HIPAA or any other requirement."),
        "actions": (
            "Make sure every account that can reach patient records "
            "— the records system itself, email, and remote sign-in "
            "— requires two-step sign-in (multi-factor "
            "authentication), and that no password is shared between "
            "staff or systems.",
            "Confirm the backup of patient records actually "
            "restores: run the restore check you already have, or "
            "ask whoever runs your systems to prove a recent backup "
            "opens — a backup that has never been restored is a "
            "hope, not a backup.",
            "Brief the front desk: treat any message asking staff "
            "to sign in again, open an attachment about a patient, "
            "or change where payments go as suspect until it is "
            "verified by a phone call to a number you already have "
            "— and limit who can open patient records to the people "
            "whose work needs them.",
        ),
    },
)


# ---------------------------------------------------------------- queue
def validate_event(raw):
    """One queue line -> a clean event dict, or None when the
    shape is off. Same whitelist discipline as the detector:
    canonical engine, canonical number/name pairs, a real id and
    timestamps. Raw queue content is never copied into a brief —
    the brief is rebuilt from these validated parts only."""
    if not isinstance(raw, dict):
        return None
    engine = str(raw.get("engine") or "").strip()
    if engine not in ENGINES:
        return None
    try:
        from_defcon = int(raw.get("from_defcon"))
        to_defcon = int(raw.get("to_defcon"))
    except (TypeError, ValueError):
        return None
    if isinstance(raw.get("from_defcon"), bool) \
            or isinstance(raw.get("to_defcon"), bool):
        return None
    if DEFCON_NAMES.get(from_defcon) != raw.get("from_name"):
        return None
    if DEFCON_NAMES.get(to_defcon) != raw.get("to_name"):
        return None
    if from_defcon == to_defcon:
        return None
    event_id = str(raw.get("id") or "").strip()
    changed_at = str(raw.get("changed_at") or "").strip()
    changed_at_ct = str(raw.get("changed_at_ct") or "").strip()
    if not event_id or not changed_at or not changed_at_ct:
        return None
    date = changed_at[:10]
    try:
        from datetime import datetime
        datetime.strptime(date, "%Y-%m-%d")
    except ValueError:
        return None
    return {
        "id": event_id,
        "engine": engine,
        "engine_label": ENGINES[engine],
        "from_defcon": from_defcon,
        "from_name": DEFCON_NAMES[from_defcon],
        "to_defcon": to_defcon,
        "to_name": DEFCON_NAMES[to_defcon],
        "changed_at": changed_at,
        "changed_at_ct": changed_at_ct,
        "date": date,
    }


def read_queue(queue_path):
    """(valid events in file order, invalid line count). A missing
    queue is an empty queue — no recorded change is a normal,
    quiet state, not an error."""
    events, invalid = [], 0
    try:
        lines = Path(queue_path).read_text(encoding="utf-8").splitlines()
    except FileNotFoundError:
        return events, invalid
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            ev = validate_event(json.loads(line))
        except Exception:
            ev = None
        if ev is None:
            invalid += 1
        else:
            events.append(ev)
    return events, invalid


# ---------------------------------------------------------------- state
def load_consumed(state_path):
    try:
        data = json.loads(Path(state_path).read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("consumed"), list):
            return [str(x) for x in data["consumed"]]
    except Exception:
        pass
    return []


def atomic_write(path, text):
    path = Path(path)
    path.parent.mkdir(parents=True, exist_ok=True)
    tmp = path.with_name(path.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    os.replace(tmp, path)


def save_consumed(state_path, consumed):
    atomic_write(state_path, json.dumps(
        {"consumed": consumed}, indent=1, sort_keys=True) + "\n")


# ---------------------------------------------------------------- briefs
def _slug(text):
    return SLUG_RE.sub("-", str(text).lower()).strip("-")


def build_brief(event, sector):
    """One published item (site news-store shape) for one event +
    sector. A pure function of the validated event — replaying it
    reproduces the same file byte for byte."""
    raised = event["to_defcon"] < event["from_defcon"]
    verb = "raised" if raised else "lowered"
    means = sector["means_up"] if raised else sector["means_down"]
    title = ("%s %s to %d — what it means for %s"
             % (event["engine_label"], verb, event["to_defcon"],
                sector["headline_for"]))
    summary = (
        "Sector DEFCON Brief — a Sentinel News Desk series. "
        "%s moved from %d (%s) to %d (%s) on %s. What that means "
        "for %s in the Kansas City metro, and three concrete "
        "things to do now."
        % (event["engine_label"], event["from_defcon"],
           event["from_name"], event["to_defcon"], event["to_name"],
           event["changed_at_ct"], sector["headline_for"]))
    if len(summary) > 400:  # the desk's card-summary cap (intake)
        summary = summary[:397].rstrip() + "…"
    body = "\n\n".join([
        "Sector DEFCON Brief — filed automatically from "
        "Sentinel's recorded DEFCON change log.",
        "## What changed",
        "%s moved from %d (%s) to %d (%s) on %s."
        % (event["engine_label"], event["from_defcon"],
           event["from_name"], event["to_defcon"], event["to_name"],
           event["changed_at_ct"]),
        "## What it means for %s" % sector["headline_for"],
        means,
        "## Three things to do now",
        "\n".join("- " + a for a in sector["actions"]),
        "Sentinel Safeguard is based in Kansas City, Missouri and "
        "works by appointment only. If something already looks "
        "wrong — a locked account, a payment that went somewhere "
        "new — say so plainly through the contact page and it "
        "will be looked at.",
    ])
    slug = _slug("defcon-brief-%s-%s" % (sector["key"], event["id"]))[:80]
    return {
        "slug": slug,
        "date": event["date"],
        "tag": TAG,
        "title": title,
        "summary": summary,
        "body": body,
        "scope": SCOPE,
        "sourceName": "",
        "sourceUrl": "",
        "state": "published",
        "status": "published",
        "origin": ORIGIN,
        "collector_id": "defcon-brief:%s:%s" % (event["id"],
                                                sector["key"]),
        "updatedAt": event["changed_at"],
    }


# ---------------------------------------------------------------- run
def run(queue_path=QUEUE_PATH, news_dir=NEWS_DIR,
        state_path=STATE_PATH, dry_run=False):
    """One pass. Returns (exit_code, filed) where filed is the
    list of (event_id, sector_key, slug) briefs written (or, in
    dry-run, that would be written)."""
    events, invalid = read_queue(queue_path)
    if invalid:
        log("WARNING: %d queue line(s) failed validation and were "
            "left unconsumed — they can never become briefs" % invalid)
    consumed = load_consumed(state_path)
    seen = set(consumed)
    pending = [e for e in events if e["id"] not in seen]
    if not pending:
        log("no unconsumed DEFCON change events — no briefs filed "
            "(queue events=%d, already consumed=%d)"
            % (len(events), len(events) - len(pending)))
        return 0, []
    filed = []
    for event in pending:
        for sector in SECTORS:
            item = build_brief(event, sector)
            filed.append((event["id"], sector["key"], item["slug"]))
            if dry_run:
                continue
            atomic_write(Path(news_dir) / (item["slug"] + ".json"),
                         json.dumps(item, indent=1, sort_keys=True) + "\n")
        if not dry_run:
            # Mark consumed only after all three briefs are on
            # disk; a crash before this line replays into the same
            # byte-identical files (see the module docstring).
            consumed.append(event["id"])
            seen.add(event["id"])
            save_consumed(state_path, consumed)
        log("%s %s: %d -> %d (%s) — %s 3 sector briefs (published)"
            % ("would publish" if dry_run else "published",
               event["engine_label"], event["from_defcon"],
               event["to_defcon"], event["to_name"],
               event["changed_at_ct"]))
    return 0, filed


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Sentinel DEFCON sector briefs "
                    "(publishes on file)")
    ap.add_argument("--dry-run", action="store_true",
                    help="report what would be published; write nothing")
    ap.add_argument("--queue", default=None)
    ap.add_argument("--news-dir", default=None)
    ap.add_argument("--state", default=None)
    args = ap.parse_args(argv)
    try:
        code, filed = run(
            queue_path=Path(args.queue) if args.queue else QUEUE_PATH,
            news_dir=Path(args.news_dir) if args.news_dir else NEWS_DIR,
            state_path=Path(args.state) if args.state else STATE_PATH,
            dry_run=args.dry_run)
        log("done: %d brief(s)%s"
            % (len(filed), " (dry-run)" if args.dry_run else ""))
        return code
    except Exception as exc:  # LOUD: journal via stderr + exit 1
        print("defcon-sector-briefs: FAILED (%s: %s) — no event "
              "was marked consumed by this run beyond the briefs "
              "already reported" % (type(exc).__name__, exc),
              file=sys.stderr, flush=True)
        return 1


if __name__ == "__main__":
    sys.exit(main())
