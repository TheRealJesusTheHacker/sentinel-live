#!/usr/bin/env python3
"""Ask a Hacker — desk draft tool, ROUND 4 item 13 (2026-10-31).

Takes one submitted question and produces ONE Insights DRAFT for
the owner to answer and publish. The tool NEVER publishes.

How publishing actually works here (discovered, not assumed):
Insights posts are DATA — one Markdown file per post in the
repo's insights/ directory, YAML front matter (slug, date, title,
dek, optional weight — and, added with this item, an optional
category) over a body in the site's small Markdown subset.
_load_insights() parses every insights/*.md; a file's presence in
that directory IS publication. There is no draft state in the
Insights model, so drafts live OUTSIDE it:

    insights-drafts/            (repo root, beside insights/)

Owner publish move — exactly one step:

    mv insights-drafts/<slug>.md insights/<slug>.md

and deploy as usual. Only then can the post appear anywhere,
including the public archive at /ask-a-hacker, which lists
published Insights whose front matter carries
category: ask-a-hacker (the marker this tool stamps on every
draft it writes, together with an ask-a-hacker- slug prefix).

The question sources:
  --contact-id N [--db PATH]   a row of the site contacts store
                               (data/sentinel-live.db by default) —
                               the row must carry the contact
                               form's category marker
                               "Ask a Hacker" (see app.py
                               CONTACT_CATEGORIES); the question
                               is the row's message
  --question "TEXT"            pasted text (the desk fallback for
                               a question that arrived by phone or
                               email); --asked-by NAME is optional
                               context for the draft only and is
                               never rendered publicly by default

The draft template:
  front matter — slug ask-a-hacker-<words>, today's date
                 (America/Chicago; --date overrides), title =
                 the question (trimmed), dek, category marker
  body — ## The question (the question as asked, lightly
         trimmed: whitespace collapsed, length capped),
         ## The answer with a clearly-marked OWNER placeholder,
         and the standard honesty footer used across Insights.

Usage:
  python3 ask_a_hacker.py --contact-id 42
  python3 ask_a_hacker.py --question "Is public wifi safe?"
  python3 ask_a_hacker.py --question "..." --drafts-dir PATH
"""

import argparse
import json
import re
import sqlite3
import sys
from datetime import datetime, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
except ImportError:  # pragma: no cover
    ZoneInfo = None

REPO_DIR = Path(__file__).resolve().parents[2]
DRAFTS_DIR = REPO_DIR / "insights-drafts"
PUBLISHED_DIR = REPO_DIR / "insights"
DEFAULT_DB = Path("/opt/sentinel-live/data/sentinel-live.db")
CATEGORY = "ask-a-hacker"
CONTACT_CATEGORY = "Ask a Hacker"
QUESTION_CAP = 600
ANSWER_PLACEHOLDER = (
    "[OWNER: write the answer here, in plain language, before "
    "publishing. Delete this bracketed line. Do not publish the "
    "question unanswered.]")
HONESTY_FOOTER = (
    "Ask a Hacker answers are general, plain-language guidance "
    "from Sentinel Safeguard in Kansas City, Missouri — "
    "educational, not a promise that any single step fits every "
    "system, and not compliance or legal advice. When a setting "
    "is one other people depend on, ask before you change it.")


def log(msg):
    print("ask-a-hacker: " + msg, flush=True)


def today_chicago():
    tz = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc
    return datetime.now(timezone.utc).astimezone(tz).strftime("%Y-%m-%d")


def clean_question(text):
    """The question as asked, lightly trimmed: whitespace
    collapsed to single spaces, ends trimmed, capped — the words
    themselves are never rewritten."""
    q = " ".join(str(text or "").split())
    if len(q) > QUESTION_CAP:
        q = q[:QUESTION_CAP].rstrip() + "…"
    return q


def slugify(question):
    words = re.sub(r"[^a-z0-9 ]", "", question.lower()).split()
    slug = "-".join(words[:8]) or "question"
    return ("ask-a-hacker-" + slug)[:80].rstrip("-")


def _yaml_scalar(text):
    """A front-matter scalar the site's yaml.safe_load reads back
    as exactly this string (JSON strings are valid YAML)."""
    return json.dumps(str(text), ensure_ascii=False)


def build_draft(question, date, asked_by=""):
    """The draft file's full text. Pure function of its inputs."""
    q = clean_question(question)
    if not q:
        raise ValueError("the question is empty")
    slug = slugify(q)
    title = q if q.endswith((".", "?", "!")) else q + ""
    dek = ("A reader asked. Sentinel answers in plain language — "
           "the question as it was asked, and what to actually do.")
    lines = [
        "---",
        "slug: " + slug,
        "date: " + date,
        "title: " + _yaml_scalar(title),
        "dek: " + _yaml_scalar(dek),
        "category: " + CATEGORY,
        "---",
        "",
        "## The question",
        "",
        q,
    ]
    if asked_by:
        lines += ["", "Asked by " + " ".join(str(asked_by).split()) + "."]
    lines += [
        "",
        "## The answer",
        "",
        ANSWER_PLACEHOLDER,
        "",
        HONESTY_FOOTER,
        "",
    ]
    return slug, "\n".join(lines)


def question_from_contact(db_path, contact_id):
    """(question, asked_by) from one contacts row. Refuses a row
    that does not carry the Ask a Hacker category marker — a
    general contact message is not a public Q&A submission."""
    conn = sqlite3.connect("file:%s?mode=ro" % db_path, uri=True)
    conn.row_factory = sqlite3.Row
    try:
        row = conn.execute(
            "SELECT name, message, category FROM contacts WHERE id=?",
            (contact_id,)).fetchone()
    finally:
        conn.close()
    if row is None:
        raise ValueError("no contact record with id %s" % contact_id)
    if str(row["category"] or "") != CONTACT_CATEGORY:
        raise ValueError(
            "contact record %s is not marked %r (category is %r) — "
            "refusing to draft it as an Ask a Hacker post"
            % (contact_id, CONTACT_CATEGORY, row["category"]))
    return row["message"], str(row["name"] or "")


def write_draft(question, date, drafts_dir=DRAFTS_DIR,
                published_dir=PUBLISHED_DIR, asked_by=""):
    """Write the draft into the drafts location ONLY. Returns the
    draft path. Refuses to overwrite an existing draft or to
    reuse a slug that is already published."""
    slug, text = build_draft(question, date, asked_by=asked_by)
    drafts_dir = Path(drafts_dir)
    target = drafts_dir / (slug + ".md")
    if target.exists():
        raise ValueError("a draft already exists at %s — edit it "
                         "or pick it up from there" % target)
    if (Path(published_dir) / (slug + ".md")).exists():
        raise ValueError("a published post already uses slug %s" % slug)
    drafts_dir.mkdir(parents=True, exist_ok=True)
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(text, encoding="utf-8")
    tmp.replace(target)
    return target


def main(argv=None):
    ap = argparse.ArgumentParser(
        description="Ask a Hacker — draft one Insights Q&A post "
                    "(never publishes)")
    src = ap.add_mutually_exclusive_group(required=True)
    src.add_argument("--contact-id", type=int, default=None,
                     help="id of a contacts row marked 'Ask a Hacker'")
    src.add_argument("--question", default=None,
                     help="the question text, pasted")
    ap.add_argument("--db", default=str(DEFAULT_DB),
                    help="site contacts DB (with --contact-id)")
    ap.add_argument("--asked-by", default="",
                    help="asker name for the draft (with --question)")
    ap.add_argument("--date", default=None,
                    help="draft date YYYY-MM-DD (default: today, "
                         "America/Chicago)")
    ap.add_argument("--drafts-dir", default=str(DRAFTS_DIR))
    ap.add_argument("--published-dir", default=str(PUBLISHED_DIR))
    args = ap.parse_args(argv)
    try:
        if args.contact_id is not None:
            question, asked_by = question_from_contact(
                args.db, args.contact_id)
        else:
            question, asked_by = args.question, args.asked_by
        date = args.date or today_chicago()
        datetime.strptime(date, "%Y-%m-%d")
        path = write_draft(question, date,
                           drafts_dir=Path(args.drafts_dir),
                           published_dir=Path(args.published_dir),
                           asked_by=asked_by)
    except Exception as exc:
        print("ask-a-hacker: FAILED (%s: %s)" % (type(exc).__name__, exc),
              file=sys.stderr, flush=True)
        return 1
    log("draft written: %s" % path)
    log("NOT published. Owner publish move: mv %s %s"
        % (path, Path(args.published_dir) / path.name))
    return 0


if __name__ == "__main__":
    sys.exit(main())
