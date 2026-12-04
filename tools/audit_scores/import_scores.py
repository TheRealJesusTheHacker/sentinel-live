#!/usr/bin/env python3
"""EXPANSION-20 (2026-11-03): import a program's scores.json sidecar
into the site's audit-programs store, which the /audit-scores hub
section renders as its auto-refreshed "latest program" block.

Usage:
    python3 import_scores.py <records_dir> [--out <path>]

<records_dir> is the program's records directory; it must contain
scores.json conforming to the contract in README.md (same dir).
Default --out: <repo>/data/audit_programs.json.

Discipline:
- STRICT validation. Any contract violation -> exit 2, a message
  naming the problem, and the existing store is left BYTE-IDENTICAL
  (the page keeps serving the last-good data).
- Scores are carried EXACTLY as recorded. The importer never
  averages, blends, weights, or recomputes any figure
  (like-for-like discipline is law), and never overwrites a
  previous program's entry: entries are keyed by (program, date),
  re-importing the same program+date replaces only that entry, and
  the store keeps every program, newest first. History is appended,
  never overwritten.
- The write is atomic (temp file + os.replace).
"""
import json
import os
import sys
from datetime import datetime, timezone

SCHEMA = 1
TOP_KEYS = {"schema", "program", "date", "kind", "composites", "legs",
            "surfaces", "findings", "findings_note", "summary",
            "source_records"}
ENTRY_KEYS = {"label", "score", "grade", "note"}
SEVERITIES = ("critical", "high", "medium", "low", "info")


class ContractError(Exception):
    pass


def _fail(msg):
    raise ContractError(msg)


def _check_score_entries(raw, field):
    if raw is None:
        return []
    if not isinstance(raw, list):
        _fail("%s must be a list" % field)
    out = []
    for i, e in enumerate(raw):
        where = "%s[%d]" % (field, i)
        if not isinstance(e, dict):
            _fail("%s must be an object" % where)
        extra = set(e) - ENTRY_KEYS
        if extra:
            _fail("%s has unknown keys: %s" % (where, sorted(extra)))
        label, score = e.get("label"), e.get("score")
        if not isinstance(label, str) or not label.strip():
            _fail("%s.label must be a non-empty string" % where)
        if len(label) > 120:
            _fail("%s.label too long (>120 chars)" % where)
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            _fail("%s.score must be a number" % where)
        if not (0 <= float(score) <= 100):
            _fail("%s.score out of range 0..100" % where)
        entry = {"label": label, "score": score}
        for opt in ("grade", "note"):
            if e.get(opt) is not None:
                if not isinstance(e[opt], str) or len(e[opt]) > 300:
                    _fail("%s.%s must be a string <=300 chars" % (where, opt))
                entry[opt] = e[opt]
        out.append(entry)
    return out


def validate_sidecar(data):
    """Validate a parsed scores.json; return the clean store entry."""
    if not isinstance(data, dict):
        _fail("scores.json must be a JSON object")
    extra = set(data) - TOP_KEYS
    if extra:
        _fail("unknown top-level keys: %s" % sorted(extra))
    if data.get("schema") != SCHEMA:
        _fail("schema must be %d" % SCHEMA)
    program = data.get("program")
    if not isinstance(program, str) or not program.strip():
        _fail("program must be a non-empty string")
    if len(program) > 120:
        _fail("program too long (>120 chars)")
    date = data.get("date")
    try:
        datetime.strptime(date, "%Y-%m-%d")
    except Exception:
        _fail("date must be YYYY-MM-DD")
    kind = data.get("kind")
    if kind is not None and (not isinstance(kind, str) or len(kind) > 40):
        _fail("kind must be a string <=40 chars")
    composites = _check_score_entries(data.get("composites"), "composites")
    legs = _check_score_entries(data.get("legs"), "legs")
    surfaces = _check_score_entries(data.get("surfaces"), "surfaces")
    if not (composites or legs or surfaces):
        _fail("at least one of composites/legs/surfaces must be non-empty")
    findings = None
    if data.get("findings") is not None:
        f = data["findings"]
        if not isinstance(f, dict):
            _fail("findings must be an object")
        extra_f = set(f) - set(SEVERITIES)
        if extra_f:
            _fail("findings has unknown severities: %s" % sorted(extra_f))
        findings = {}
        for sev, v in f.items():
            if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                _fail("findings.%s must be a non-negative integer" % sev)
            findings[sev] = v
    findings_note = data.get("findings_note")
    if findings_note is not None and (
            not isinstance(findings_note, str) or len(findings_note) > 600):
        _fail("findings_note must be a string <=600 chars")
    summary = data.get("summary")
    if summary is not None and (
            not isinstance(summary, str) or len(summary) > 600):
        _fail("summary must be a string <=600 chars")
    src = data.get("source_records")
    if not isinstance(src, list) or not src:
        _fail("source_records must be a non-empty list of filenames")
    for name in src:
        if (not isinstance(name, str) or not name
                or os.path.basename(name) != name):
            _fail("source_records entries must be plain filenames: %r" % name)
    entry = {"program": program, "date": date,
             "composites": composites, "legs": legs, "surfaces": surfaces,
             "source_records": list(src)}
    if kind is not None:
        entry["kind"] = kind
    if findings is not None:
        entry["findings"] = findings
    if findings_note is not None:
        entry["findings_note"] = findings_note
    if summary is not None:
        entry["summary"] = summary
    return entry


def import_sidecar(records_dir, out_path):
    """Import records_dir/scores.json into the store at out_path.

    Returns the imported entry. Raises ContractError (store
    untouched) on any problem."""
    sidecar_path = os.path.join(records_dir, "scores.json")
    try:
        with open(sidecar_path, encoding="utf-8") as f:
            data = json.load(f)
    except FileNotFoundError:
        _fail("no scores.json in %s" % records_dir)
    except Exception as e:
        _fail("scores.json unreadable: %s" % e)
    entry = validate_sidecar(data)
    store = {"schema": SCHEMA, "programs": []}
    if os.path.exists(out_path):
        try:
            with open(out_path, encoding="utf-8") as f:
                existing = json.load(f)
            if isinstance(existing, dict) and existing.get("schema") == SCHEMA \
                    and isinstance(existing.get("programs"), list):
                store = existing
        except Exception:
            _fail("existing store at %s is unreadable/malformed — "
                  "refusing to overwrite last-good data" % out_path)
    programs = [p for p in store["programs"]
                if not (isinstance(p, dict)
                        and p.get("program") == entry["program"]
                        and p.get("date") == entry["date"])]
    programs.append(entry)
    programs.sort(key=lambda p: (p.get("date", ""), p.get("program", "")),
                  reverse=True)
    store["programs"] = programs
    store["updated_utc"] = datetime.now(timezone.utc).strftime(
        "%Y-%m-%dT%H:%M:%SZ")
    os.makedirs(os.path.dirname(os.path.abspath(out_path)), exist_ok=True)
    tmp = out_path + ".tmp"
    with open(tmp, "w", encoding="utf-8") as f:
        json.dump(store, f, indent=1, ensure_ascii=False)
        f.write("\n")
    os.replace(tmp, out_path)
    return entry


def main(argv):
    args = [a for a in argv[1:] if a != "--out"]
    out = None
    if "--out" in argv:
        i = argv.index("--out")
        try:
            out = argv[i + 1]
        except IndexError:
            print("import_scores: --out needs a path", file=sys.stderr)
            return 2
        args = [a for a in argv[1:] if a not in ("--out", out)]
    if len(args) != 1:
        print(__doc__.strip().splitlines()[3], file=sys.stderr)
        return 2
    if out is None:
        repo = os.path.dirname(os.path.dirname(os.path.dirname(
            os.path.abspath(__file__))))
        out = os.path.join(repo, "data", "audit_programs.json")
    try:
        entry = import_sidecar(args[0], out)
    except ContractError as e:
        print("import_scores: REFUSED: %s (store untouched)" % e,
              file=sys.stderr)
        return 2
    print("import_scores: ok — %s (%s) -> %s"
          % (entry["program"], entry["date"], out))
    return 0


if __name__ == "__main__":
    sys.exit(main(sys.argv))
