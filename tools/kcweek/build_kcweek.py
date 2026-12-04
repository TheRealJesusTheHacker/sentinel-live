#!/usr/bin/env python3
"""KC Week one-pager PDF (FEATURE-WAVE-2026-11-09, item 17).

Every Monday, the PRIOR week's (Mon-Sun, America/Chicago)
PUBLISHED Kansas City-scoped Sentinel News items become a clean
ONE-PAGE letter PDF in static/downloads/kc-week/, named
kc-week-<monday>.pdf. Past weeks are kept; the file for a week,
once written, is never rewritten (except --force).

Source of truth: the SAME news store the site renders —
data/news/*.json (SENTINEL_LIVE_NEWS_DIR overrides), filtered
exactly as app.py's _load_news + _kc_week_items do: state ==
"published", scope == "Kansas City", the item's own strict
parser shape (slug/tag/title/summary/date), date inside the
week. Headlines and summaries are carried EXACTLY as published
(headline attribution was applied at filing; nothing is
rewritten here). Source attribution (sourceName) is carried.

HARD RULE: a week with ZERO qualifying items produces NO PDF.
The builder exits 3 and records the skip (count 0) in the
manifest; the wrapper logs the skip. No hollow artifact, ever.

PDF machinery: stdlib-only, the estate's flyer/checklist
tradition — a minimal PDF 1.4 writer, Helvetica text, the REAL
Sentinel Safeguard logo embedded as the shipped JPEG
(site/assets/sentinel-safeguard-logo.jpg, DCTDecode passthrough
— the asset itself, never a redraw). Estate palette only:
black / white / greens. One page is a HARD constraint: density
tiers (full brief -> compact brief -> headline list) are tried
in order and a week that fits no tier fails loudly (exit 1)
instead of spilling to a second page.

OVERFLOW RULE (implemented): tier A (<=8 items) headline +
summary (each wrapped, <=3 lines) + source line; tier B
(9-18) headline <=2 lines + summary <=2 lines; tier C (>18, or
a lower tier that still does not fit): headlines only, as many
as fit, then a pointer line "the full week stands at
sentinelsafeguard.net/kc-cyber-week". Where a wrapped headline
or summary exceeds its tier's line budget the last shown line
ends with an ellipsis — presentation truncation only; the
published text itself is never altered anywhere it is stored.

Modes:
  python3 build_kcweek.py                 # prior completed week
  python3 build_kcweek.py --week 2026-11-02   # that Mon-Sun week
  python3 build_kcweek.py --today 2026-11-09  # clock override
  python3 build_kcweek.py --force         # rebuild an existing week
Exit codes: 0 built / already present; 3 zero-count skip; 1 error.
Env: SENTINEL_LIVE_DIR, SENTINEL_LIVE_NEWS_DIR,
     SENTINEL_LIVE_KCWEEK_DIR (output dir override, tests).
"""

import hashlib
import json
import os
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

try:
    from zoneinfo import ZoneInfo
    _CT = ZoneInfo("America/Chicago")
except Exception:  # pragma: no cover
    _CT = timezone.utc

ROOT = Path(__file__).resolve().parent.parent.parent
_LIVE = os.environ.get("SENTINEL_LIVE_DIR")
NEWS_DIR = Path(os.environ.get("SENTINEL_LIVE_NEWS_DIR")
                or (Path(_LIVE) / "data" / "news" if _LIVE
                    else ROOT / "data" / "news"))
OUT_DIR = Path(os.environ.get("SENTINEL_LIVE_KCWEEK_DIR")
               or ROOT / "static" / "downloads" / "kc-week")
LOGO = ROOT / "site" / "assets" / "sentinel-safeguard-logo.jpg"
MANIFEST = OUT_DIR / "kc-week-manifest.json"

_NEWS_TAGS = ("Announcement", "Threat Watch", "Patch Alert",
              "From the House", "Correction")

# Helvetica advance widths (per 1000 em) — the checklist
# builder's table, verbatim; anything unlisted uses 556.
_W = {" ": 278, "i": 222, "l": 222, "j": 222, "I": 278, "f": 278,
      "t": 278, "r": 333, "m": 833, "w": 722, "M": 833, "W": 944,
      ".": 278, ",": 278, ":": 278, ";": 278, "'": 222, "-": 333,
      "(": 333, ")": 333, "/": 278, "á": 556, "é": 556, "í": 278,
      "ó": 556, "ú": 556, "ñ": 556, "ü": 556, "¡": 333, "¿": 556}


def _width(text, size):
    return sum(_W.get(c, 556) for c in text) * size / 1000.0


def _wrap(text, size, max_w):
    words, out, cur = str(text).split(), [], ""
    for w in words:
        trial = (cur + " " + w) if cur else w
        if cur and _width(trial, size) > max_w:
            out.append(cur)
            cur = w
        else:
            cur = trial
    if cur:
        out.append(cur)
    return out or [""]


def _cap(lines, n):
    """At most n wrapped lines; the last shown line gains an
    ellipsis when text was cut (presentation truncation)."""
    if len(lines) <= n:
        return lines
    out = lines[:n]
    out[-1] = out[-1].rstrip(" .,;:") + " …"
    return out


def _esc(text):
    return (text.replace("\\", "\\\\").replace("(", "\\(")
            .replace(")", "\\)"))


def _enc(text):
    return _esc(str(text)).encode("cp1252", "replace").decode("latin-1")


def _long(day):
    return "%s %d, %d" % (day.strftime("%B"), day.day, day.year)


def load_week_items(monday):
    """Published Kansas City items dated Mon..Sun of `monday`'s
    week, newest first — the site's own filter and ordering."""
    sunday = monday + timedelta(days=6)
    out = []
    if not NEWS_DIR.is_dir():
        return out
    for p in sorted(NEWS_DIR.glob("*.json")):
        try:
            raw = json.loads(p.read_text(encoding="utf-8"))
        except Exception:
            continue
        if not isinstance(raw, dict):
            continue
        if str(raw.get("state") or "") != "published":
            continue
        if str(raw.get("scope") or "").strip() != "Kansas City":
            continue
        if str(raw.get("tag") or "").strip() not in _NEWS_TAGS:
            continue
        title = str(raw.get("title") or "").strip()
        summary = str(raw.get("summary") or "").strip()
        if not title or not summary:
            continue
        try:
            day = datetime.strptime(
                str(raw.get("date") or ""), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        if not (monday <= day <= sunday):
            continue
        out.append({
            "date": day, "title": title, "summary": summary,
            "tag": str(raw.get("tag") or "").strip(),
            "source_name": str(raw.get("sourceName") or "").strip(),
            "updated_at": str(raw.get("updatedAt") or ""),
            "slug": str(raw.get("slug") or ""),
        })
    out.sort(key=lambda x: (x["date"].isoformat(), x["updated_at"],
                            x["slug"]), reverse=True)
    return out


def _item_ops(item, tier, y):
    """Content ops for one item at cursor y; returns new y."""
    ops = []
    max_w = 612 - 72
    if tier == "C":
        line = "%s — %s" % (_long(item["date"]), item["title"])
        for ln in _cap(_wrap(line, 10, max_w), 1):
            ops.append("BT /F1 10 Tf 36 %.1f Td (%s) Tj ET"
                       % (y, _enc(ln)))
            y -= 12.5
        return ops, y - 2
    hsize, ssize = (10.5, 9.5) if tier == "A" else (10, 9)
    hcap, scap = (3, 3) if tier == "A" else (2, 2)
    meta = "%s · %s" % (_long(item["date"]), item["tag"])
    if item["source_name"]:
        meta += " · Source: %s" % item["source_name"]
    ops.append("0.25 0.28 0.25 rg")
    ops.append("BT /F1 8 Tf 36 %.1f Td (%s) Tj ET" % (y, _enc(meta)))
    y -= 12
    ops.append("0.08 0.09 0.08 rg")
    for ln in _cap(_wrap(item["title"], hsize, max_w), hcap):
        ops.append("BT /F2 %.1f Tf 36 %.1f Td (%s) Tj ET"
                   % (hsize, y, _enc(ln)))
        y -= 13
    ops.append("0.25 0.28 0.25 rg")
    for ln in _cap(_wrap(item["summary"], ssize, max_w), scap):
        ops.append("BT /F1 %.1f Tf 36 %.1f Td (%s) Tj ET"
                   % (ssize, y, _enc(ln)))
        y -= 12
    return ops, y - 7


def build_pdf(monday, items, generated_on):
    """One letter page (bytes) for the week. Raises ValueError
    when no density tier fits — the build fails loudly rather
    than producing a two-page sheet."""
    sunday = monday + timedelta(days=6)
    note = ("Drawn only from what Sentinel News published that "
            "week — headlines and summaries exactly as published. "
            "Full week: sentinelsafeguard.net/kc-cyber-week · "
            "Sentinel Safeguard LLC · Kansas City, Missouri · "
            "816-533-8418 · sentinel@sentinelsafeguard.net")
    note_lines = _wrap(note, 8.5, 612 - 72)
    rule_y = 40 + len(note_lines) * 10.5 + 12
    tiers = ("A", "B", "C") if len(items) > 8 else ("A", "B", "C")
    for tier in tiers:
        if tier == "A" and len(items) > 8:
            continue
        if tier == "B" and len(items) > 18:
            continue
        ops = []
        # Header band: estate black #060806, real logo at right.
        ops.append("0.024 0.031 0.024 rg")
        ops.append("0 736 612 56 re f")
        ops.append("q 34 0 0 40 524 744 cm /Im1 Do Q")
        ops.append("1 1 1 rg")
        ops.append("BT /F2 13.5 Tf 36 762 Td (%s) Tj ET"
                   % _enc("KC Cyber Week — One-Pager"))
        ops.append("0.62 0.72 0.64 rg")
        ops.append("BT /F1 8.5 Tf 36 748 Td (%s) Tj ET" % _enc(
            "Sentinel Safeguard LLC — Kansas City, Missouri · "
            "Sentinel News, as published. No email required."))
        ops.append("0 0.78 0.33 rg")
        ops.append("0 733.5 612 2.5 re f")
        y = 714.0
        ops.append("0 0.55 0.25 rg")
        ops.append("BT /F2 12.5 Tf 36 %.1f Td (%s) Tj ET"
                   % (y, _enc("Week of %s – %s"
                              % (_long(monday), _long(sunday)))))
        y -= 16
        ops.append("0.25 0.28 0.25 rg")
        ops.append("BT /F1 9.5 Tf 36 %.1f Td (%s) Tj ET"
                   % (y, _enc("%d published Kansas City item%s "
                              "this week."
                              % (len(items),
                                 "" if len(items) == 1 else "s"))))
        y -= 20
        overflow = 0
        body = []
        for idx, item in enumerate(items):
            iops, ny = _item_ops(item, tier, y)
            if ny < rule_y + 26:
                overflow = len(items) - idx
                break
            body.extend(iops)
            y = ny
        if overflow and tier != "C":
            continue  # try the denser tier
        ops.extend(body)
        if overflow:
            ops.append("0 0.55 0.25 rg")
            ops.append("BT /F1 9.5 Tf 36 %.1f Td (%s) Tj ET"
                       % (y, _enc("…and %d more item%s this week — "
                                  "the full week stands at "
                                  "sentinelsafeguard.net/kc-cyber-week"
                                  % (overflow,
                                     "" if overflow == 1 else "s"))))
            y -= 14
        if y < rule_y + 14:
            if tier == "C":
                raise ValueError(
                    "content does not fit one page even at tier C "
                    "(%d items)" % len(items))
            continue
        ops.append("0 0.78 0.33 rg")
        ops.append("36 %.1f 540 1 re f" % rule_y)
        ops.append("0.25 0.28 0.25 rg")
        ny = rule_y - 14.5
        for ln in note_lines:
            ops.append("BT /F1 8.5 Tf 36 %.1f Td (%s) Tj ET"
                       % (ny, _enc(ln)))
            ny -= 10.5
        ops.append("BT /F1 8 Tf 36 %.1f Td (%s) Tj ET"
                   % (ny - 2, _enc("Generated %s · Week of %s"
                                   % (_long(generated_on),
                                      _long(monday)))))
        content = "\n".join(ops).encode("latin-1", "replace")
        logo = LOGO.read_bytes()
        objects = []
        objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
        objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
        objects.append(
            b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
            b"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> "
            b"/XObject << /Im1 6 0 R >> >> /Contents 7 0 R >>")
        objects.append(
            b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica "
            b"/Encoding /WinAnsiEncoding >>")
        objects.append(
            b"<< /Type /Font /Subtype /Type1 /BaseFont "
            b"/Helvetica-Bold /Encoding /WinAnsiEncoding >>")
        objects.append(
            b"<< /Type /XObject /Subtype /Image /Width 390 "
            b"/Height 475 /ColorSpace /DeviceRGB "
            b"/BitsPerComponent 8 /Filter /DCTDecode /Length "
            + str(len(logo)).encode() + b" >>\nstream\n" + logo
            + b"\nendstream")
        objects.append(b"<< /Length " + str(len(content)).encode()
                       + b" >>\nstream\n" + content + b"\nendstream")
        out = bytearray(b"%PDF-1.4\n")
        offsets = []
        for i, obj in enumerate(objects, start=1):
            offsets.append(len(out))
            out += ("%d 0 obj\n" % i).encode() + obj + b"\nendobj\n"
        xref = len(out)
        out += ("xref\n0 %d\n" % (len(objects) + 1)).encode()
        out += b"0000000000 65535 f \n"
        for off in offsets:
            out += ("%010d 00000 n \n" % off).encode()
        out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n"
                "%d\n%%%%EOF\n" % (len(objects) + 1, xref)).encode()
        return bytes(out)
    raise ValueError("content does not fit one page (%d items)"
                     % len(items))


def _load_manifest():
    try:
        data = json.loads(MANIFEST.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            data.setdefault("weeks", {})
            data.setdefault("skips", {})
            return data
    except Exception:
        pass
    return {"weeks": {}, "skips": {}}


def _save_manifest(manifest):
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = MANIFEST.with_suffix(".json.tmp")
    tmp.write_text(json.dumps(manifest, indent=1, sort_keys=True)
                   + "\n", encoding="utf-8")
    os.replace(tmp, MANIFEST)


def run(monday, force=False, today=None):
    """Returns (status, detail): status in built/exists/skip."""
    today = today or datetime.now(_CT).date()
    items = load_week_items(monday)
    key = monday.isoformat()
    name = "kc-week-%s.pdf" % key
    target = OUT_DIR / name
    manifest = _load_manifest()
    if not items:
        manifest["skips"][key] = {
            "count": 0, "checked_at": today.isoformat()}
        manifest["weeks"].pop(key, None)
        _save_manifest(manifest)
        return "skip", "week of %s: 0 published Kansas City items" % key
    if target.exists() and not force:
        return "exists", "%s already present (%d items on record)" \
            % (name, len(items))
    data = build_pdf(monday, items, today)
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    tmp = target.with_suffix(".pdf.tmp")
    tmp.write_bytes(data)
    os.replace(tmp, target)
    manifest["weeks"][key] = {
        "file": name, "count": len(items),
        "sha256": hashlib.sha256(data).hexdigest(),
        "generated_at": today.isoformat()}
    manifest["skips"].pop(key, None)
    _save_manifest(manifest)
    return "built", "%s built: %d items, sha256=%s" \
        % (name, len(items), manifest["weeks"][key]["sha256"])


def _parse_date(text):
    return datetime.strptime(text, "%Y-%m-%d").date()


def main(argv=None):
    argv = list(sys.argv[1:] if argv is None else argv)
    force = "--force" in argv
    today = datetime.now(_CT).date()
    monday = None
    i = 0
    while i < len(argv):
        if argv[i] == "--week" and i + 1 < len(argv):
            day = _parse_date(argv[i + 1])
            monday = day - timedelta(days=day.weekday())
            i += 2
        elif argv[i] == "--today" and i + 1 < len(argv):
            today = _parse_date(argv[i + 1])
            i += 2
        else:
            i += 1
    if monday is None:
        monday = today - timedelta(days=today.weekday() + 7)
    try:
        status, detail = run(monday, force=force, today=today)
    except Exception as e:
        print("kcweek: FAILED %s: %s" % (type(e).__name__, e),
              file=sys.stderr, flush=True)
        return 1
    if status == "skip":
        print("kcweek: SKIP %s — no PDF produced" % detail, flush=True)
        return 3
    print("kcweek: %s" % detail, flush=True)
    return 0


if __name__ == "__main__":
    sys.exit(main())
