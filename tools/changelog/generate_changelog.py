#!/usr/bin/env python3
"""Generate the public estate changelog body for /changelog.

Weekly flow (the whole of it):

  1. Curate new entries by hand in tools/changelog/entries.json —
     user-facing changes only, security work described generically.
     The data file is the public-safe source; this script NEVER
     reads any private record, log, or database.
  2. Run:  python3 tools/changelog/generate_changelog.py
  3. Commit entries.json and the regenerated
     templates/_changelog_entries.html together, and run the test
     suite (tests pin that the committed fragment matches this
     generator's output for the committed data file).

Public-safety lint — generation FAILS (nothing is written) when any
entry carries:
  * an IP address (any entry),
  * a CVE identifier (any entry),
  * an internal hostname / internal name (any entry): .local or
    .internal suffixes, localhost, or a bare internal host name,
  * a version number (Security entries only — a security note that
    names a version tells an attacker exactly what to aim at).

Stdlib only. Dates render in the house long form (America/Chicago
pages use e.g. "October 31, 2026"); entry dates are plain dates, so
no timezone conversion applies.
"""
import html
import json
import re
import sys
from datetime import datetime
from pathlib import Path

HERE = Path(__file__).resolve().parent
REPO = HERE.parent.parent
DEFAULT_DATA = HERE / "entries.json"
DEFAULT_OUT = REPO / "templates" / "_changelog_entries.html"

CATEGORIES = ("New page", "Improvement", "Security", "Service")

_IP_RE = re.compile(r"\b(?:\d{1,3}\.){3}\d{1,3}\b")
_CVE_RE = re.compile(r"CVE-\d{4}-\d{3,}", re.IGNORECASE)
_VERSION_RE = re.compile(r"\bv?\d+\.\d+(?:\.\d+)?\b")
_INTERNAL_RES = (
    re.compile(r"[a-z0-9-]+\.(?:local|internal)\b", re.IGNORECASE),
    re.compile(r"\blocalhost\b", re.IGNORECASE),
    re.compile(r"\bsentinel-live-server\b", re.IGNORECASE),
)


def lint_entries(entries):
    """Return a list of public-safety violations (empty = clean)."""
    problems = []
    for i, e in enumerate(entries):
        where = "entry %d (%r)" % (i, e.get("title", "?"))
        if e.get("category") not in CATEGORIES:
            problems.append("%s: category %r is not one of %s"
                            % (where, e.get("category"), CATEGORIES))
        try:
            datetime.strptime(str(e.get("date", "")), "%Y-%m-%d")
        except ValueError:
            problems.append("%s: date %r is not YYYY-MM-DD"
                            % (where, e.get("date")))
        title = str(e.get("title") or "")
        summary = str(e.get("summary") or "")
        if not title or not summary:
            problems.append("%s: title and summary are required" % where)
        for field, text in (("title", title), ("summary", summary)):
            if _IP_RE.search(text):
                problems.append("%s: %s contains an IP address"
                                % (where, field))
            if _CVE_RE.search(text):
                problems.append("%s: %s contains a CVE identifier"
                                % (where, field))
            for rx in _INTERNAL_RES:
                if rx.search(text):
                    problems.append(
                        "%s: %s contains an internal hostname"
                        % (where, field))
                    break
            if e.get("category") == "Security" and _VERSION_RE.search(text):
                problems.append(
                    "%s: %s contains a version number in a Security "
                    "entry" % (where, field))
    return problems


def _date_long(iso):
    d = datetime.strptime(iso, "%Y-%m-%d").date()
    return "%s %d, %d" % (d.strftime("%B"), d.day, d.year)


def render(entries):
    """Render the entries fragment (newest first). All entry text
    is HTML-escaped — the data file is data, never markup."""
    ordered = sorted(entries, key=lambda e: e["date"], reverse=True)
    parts = []
    for e in ordered:
        parts.append(
            '<section class="svc rv">\n'
            '  <p class="svc-kicker">%s &middot; %s</p>\n'
            "  <h2>%s</h2>\n"
            '  <p class="svc-what">%s</p>\n'
            "</section>"
            % (html.escape(e["category"]), _date_long(e["date"]),
               html.escape(e["title"]), html.escape(e["summary"])))
    return "\n\n".join(parts) + "\n"


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    data_path = Path(argv[0]) if len(argv) > 0 else DEFAULT_DATA
    out_path = Path(argv[1]) if len(argv) > 1 else DEFAULT_OUT
    data = json.loads(data_path.read_text(encoding="utf-8"))
    entries = data["entries"]
    problems = lint_entries(entries)
    if problems:
        for p in problems:
            print("changelog lint: %s" % p, file=sys.stderr)
        print("changelog: refused — fix entries.json; nothing written",
              file=sys.stderr)
        return 1
    out_path.write_text(render(entries), encoding="utf-8")
    print("changelog: wrote %s (%d entries)" % (out_path, len(entries)))
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
