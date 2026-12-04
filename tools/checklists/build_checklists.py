#!/usr/bin/env python3
"""Printable checklist PDFs (MORE-CONTENT-2026-11-09, item A5).

Stdlib-only, in the estate's flyer_pdf tradition: a minimal PDF 1.4
writer, Helvetica text, the REAL Sentinel Safeguard logo embedded
as the shipped JPEG (site/assets/sentinel-safeguard-logo.jpg,
DCTDecode passthrough — the asset itself, never a redraw).

Sources are the single source of truth: checklists/*.md, one file
per checklist, with <!-- en --> / <!-- es --> sections shaped as:

    <title line>
    <subtitle line>
    ## <group heading>
    - <checklist item>
    ...
    <closing note paragraph>

Each source renders TWO one-page letter PDFs (EN + ES) into
static/downloads/. A build that would spill past one page FAILS
loudly (exit 1) instead of silently producing a two-page sheet.

Modes:
  python3 build_checklists.py           # rebuild all + manifest
  python3 build_checklists.py --check   # exit 0 iff the shipped
      PDFs match the current sources (the hash-watch the regen
      job runs first); exit 1 when a rebuild is due or a PDF is
      missing/stale.
The manifest (static/downloads/checklists-manifest.json) records
sha256 of every source and every PDF it produced.
"""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
SRC_DIR = ROOT / "checklists"
OUT_DIR = ROOT / "static" / "downloads"
LOGO = ROOT / "site" / "assets" / "sentinel-safeguard-logo.jpg"
MANIFEST = OUT_DIR / "checklists-manifest.json"

CHECKLISTS = ("home-network-safety", "small-business-first-week")

# Helvetica advance widths (per 1000 em) for the common glyphs;
# anything unlisted uses 556. Enough for honest line wrapping.
_W = {" ": 278, "i": 222, "l": 222, "j": 222, "I": 278, "f": 278,
      "t": 278, "r": 333, "m": 833, "w": 722, "M": 833, "W": 944,
      ".": 278, ",": 278, ":": 278, ";": 278, "'": 222, "-": 333,
      "(": 333, ")": 333, "/": 278, "á": 556, "é": 556, "í": 278,
      "ó": 556, "ú": 556, "ñ": 556, "ü": 556, "¡": 333, "¿": 556}


def _width(text, size):
    return sum(_W.get(c, 556) for c in text) * size / 1000.0


def _wrap(text, size, max_w):
    words, out, cur = text.split(), [], ""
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


def _esc(text):
    return (text.replace("\\", "\\\\").replace("(", "\\(")
            .replace(")", "\\)"))


def _enc(text):
    return _esc(text).encode("cp1252", "replace").decode("latin-1")


def parse_source(text):
    sections, cur = {}, None
    for raw in text.splitlines():
        line = raw.strip()
        if line in ("<!-- en -->", "<!-- es -->"):
            cur = line[5:7]
            sections[cur] = []
            continue
        sections[cur].append(raw)
    out = {}
    for lang, lines in sections.items():
        lines = [l.rstrip() for l in lines]
        while lines and not lines[0].strip():
            lines.pop(0)
        title, subtitle = lines[0].strip(), lines[1].strip()
        groups, note = [], ""
        for raw in lines[2:]:
            line = raw.strip()
            if line.startswith("## "):
                groups.append((line[3:].strip(), []))
            elif line.startswith("- "):
                groups[-1][1].append(line[2:].strip())
            elif line:
                note = line
        out[lang] = {"title": title, "subtitle": subtitle,
                     "groups": groups, "note": note}
    return out


def build_pdf(doc):
    """One letter page (bytes) for one parsed language section."""
    ops = []
    # Header band: estate black #060806, real logo at the right.
    ops.append("0.024 0.031 0.024 rg")
    ops.append("0 736 612 56 re f")
    ops.append("q 34 0 0 40 524 744 cm /Im1 Do Q")
    ops.append("1 1 1 rg")
    ops.append("BT /F2 13.5 Tf 36 762 Td (%s) Tj ET"
               % _enc(doc["title"]))
    ops.append("0.62 0.72 0.64 rg")
    ty = 748.0
    for line in _wrap(doc["subtitle"], 8.5, 470):
        ops.append("BT /F1 8.5 Tf 36 %.1f Td (%s) Tj ET"
                   % (ty, _enc(line)))
        ty -= 10.5
    # Green rule under the band.
    ops.append("0 0.78 0.33 rg")
    ops.append("0 733.5 612 2.5 re f")
    y = 712.0
    for heading, items in doc["groups"]:
        ops.append("0 0.55 0.25 rg")
        ops.append("BT /F2 11.5 Tf 36 %.1f Td (%s) Tj ET"
                   % (y, _enc(heading)))
        y -= 17
        ops.append("0.08 0.09 0.08 rg")
        for item in items:
            lines = _wrap(item, 10.5, 612 - 66 - 36)
            # checkbox at the first line of the item
            ops.append("0 0.55 0.25 rg")
            ops.append("48 %.1f 9 9 re S" % (y - 1.5))
            ops.append("0.08 0.09 0.08 rg")
            for line in lines:
                ops.append("BT /F1 10.5 Tf 66 %.1f Td (%s) Tj ET"
                           % (y, _enc(line)))
                y -= 13.5
            y -= 3.5
        y -= 6
    note_lines = _wrap(doc["note"], 8.5, 612 - 72)
    # Footer anchored to the foot of the page: rule above the
    # note, note lines stacked upward from the bottom margin.
    # Content that would reach the rule fails the build loudly.
    rule_y = 44 + len(note_lines) * 10.5
    if y < rule_y + 22:
        raise ValueError("content does not fit one page "
                         "(content ends y=%.1f, footer rule at "
                         "%.1f)" % (y, rule_y))
    ops.append("0 0.78 0.33 rg")
    ops.append("36 %.1f 540 1 re f" % rule_y)
    ops.append("0.25 0.28 0.25 rg")
    ny = rule_y - 14.5
    for line in note_lines:
        ops.append("BT /F1 8.5 Tf 36 %.1f Td (%s) Tj ET"
                   % (ny, _enc(line)))
        ny -= 10.5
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
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica-Bold "
        b"/Encoding /WinAnsiEncoding >>")
    objects.append(
        b"<< /Type /XObject /Subtype /Image /Width 390 /Height 475 "
        b"/ColorSpace /DeviceRGB /BitsPerComponent 8 "
        b"/Filter /DCTDecode /Length " + str(len(logo)).encode()
        + b" >>\nstream\n" + logo + b"\nendstream")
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
    out += ("trailer\n<< /Size %d /Root 1 0 R >>\nstartxref\n%d\n"
            "%%%%EOF\n" % (len(objects) + 1, xref)).encode()
    return bytes(out)


def _sha(path):
    return hashlib.sha256(Path(path).read_bytes()).hexdigest()


def build_all():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {"sources": {}, "pdfs": {}}
    for slug in CHECKLISTS:
        src = SRC_DIR / (slug + ".md")
        manifest["sources"][slug + ".md"] = _sha(src)
        doc = parse_source(src.read_text(encoding="utf-8"))
        for lang, suffix in (("en", ""), ("es", "-es")):
            name = "%s%s.pdf" % (slug, suffix)
            data = build_pdf(doc[lang])
            (OUT_DIR / name).write_bytes(data)
            manifest["pdfs"][name] = hashlib.sha256(data).hexdigest()
    MANIFEST.write_text(json.dumps(manifest, indent=1, sort_keys=True)
                        + "\n", encoding="utf-8")
    return manifest


def check():
    if not MANIFEST.exists():
        return False
    try:
        manifest = json.loads(MANIFEST.read_text(encoding="utf-8"))
    except Exception:
        return False
    for slug in CHECKLISTS:
        src = SRC_DIR / (slug + ".md")
        if manifest.get("sources", {}).get(slug + ".md") != _sha(src):
            return False
        for suffix in ("", "-es"):
            pdf = OUT_DIR / ("%s%s.pdf" % (slug, suffix))
            if not pdf.exists() or manifest.get("pdfs", {}).get(
                    pdf.name) != _sha(pdf):
                return False
    return True


if __name__ == "__main__":
    if "--check" in sys.argv:
        ok = check()
        print("checklists: %s" % ("current" if ok else "STALE"))
        sys.exit(0 if ok else 1)
    m = build_all()
    for name, h in sorted(m["pdfs"].items()):
        print("built %s sha256=%s" % (name, h))
