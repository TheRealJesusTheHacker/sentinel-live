# Audit-scores auto-refresh — the scores.json contract

EXPANSION-20 (2026-11-03). The /audit-scores section of the Trust
hub carries an auto-refreshed **"Latest program results"** block.
It renders the newest entry of the audit-programs store
(`data/audit_programs.json` on the site; env override
`SENTINEL_LIVE_AUDIT_PROGRAMS_FILE`). The store is written **only**
by `import_scores.py` in this directory, from a program's
`scores.json` sidecar. The 2026-10-27 / 2026-10-31 audit sections on
the page are static record and are never touched by this mechanism;
new programs are appended, never overwritten over history.

## How a program activates it

1. The program's coordinator writes ONE file, `scores.json`, into
   the program's records directory, following the contract below.
2. Someone runs:
   `python3 tools/audit_scores/import_scores.py <records_dir>`
   (default output `<repo>/data/audit_programs.json`; `--out` to
   override, e.g. a scratch path for a rehearsal).
3. The resulting store file is placed in the site's data dir on the
   box (same handling as `verifications.json`). The page picks it
   up on its own; no deploy is needed for a data refresh.

## The contract — scores.json

One JSON object. Unknown top-level keys are **refused** (a typo
must not silently drop data).

| Field | Required | Shape |
|---|---|---|
| `schema` | yes | integer `1` |
| `program` | yes | string, 1–120 chars — the program's name as recorded |
| `date` | yes | `YYYY-MM-DD` — the date the results were recorded |
| `kind` | no | string ≤40 chars, e.g. `"audit"`, `"bug-sweep"` |
| `composites` | one of these three must be a non-empty list | list of score entries (below) |
| `legs` | " | framework/leg scores, as recorded |
| `surfaces` | " | per-surface scores, as recorded |
| `findings` | no | object: any of `critical`/`high`/`medium`/`low`/`info` → non-negative integer counts **as recorded**; severities the program did not record are omitted, never zero-filled |
| `findings_note` | no | string ≤600 chars — the counting basis, when it needs stating |
| `summary` | no | string ≤600 chars, plain text — one short paragraph as recorded |
| `source_records` | yes | non-empty list of plain filenames (no paths) inside the records dir that the figures trace to |

Score entry: `{"label": str (1–120), "score": number 0–100,
"grade": str ≤300 (optional), "note": str ≤300 (optional)}`.

## Rules that are law

- **Like-for-like discipline:** figures are carried and rendered
  exactly as recorded. Nothing is averaged, blended, weighted, or
  recomputed — not by the importer, not by the page. If a program
  recorded two composites (e.g. a frozen-rubric and a hard-rubric
  number), both are listed, labeled as recorded.
- **Last-good persists:** a malformed sidecar makes the importer
  exit non-zero with the store byte-identical; the page keeps
  serving the previous program. A malformed store likewise renders
  as "no latest program" rather than breaking the page.
- **Honesty:** no sidecar, no section. The block appears only when
  a real program's recorded results have been imported.
