#!/usr/bin/env python3
"""Printable referral card PDFs (FEATURE-WAVE-2026-11-09, item 19).

Stdlib-only, in the estate's checklist-PDF tradition
(tools/checklists/build_checklists.py): a minimal PDF 1.4
writer, Helvetica text, the REAL Sentinel Safeguard logo
embedded as the shipped JPEG (site/assets/
sentinel-safeguard-logo.jpg, DCTDecode passthrough — the asset
itself, never a redraw).

One letter page per language, a clean hand-out card:
the one-line plain pitch, the referral URL, a blank
"referred by" line (the referral attribution, handwritten —
the same attribution the share link's ?ref= carries), and
the owner's business-card contact block verbatim:

    SENTINEL SAFEGUARD LLC / Kansas City, Missouri /
    (816) 533-8418 / sentinel@sentinelsafeguard.net /
    sentinelsafeguard.net / By appointment only

Copy rail (owner correction 2026-11-09): the card promises NO
discount and NO pricing; it states plainly that Friends and
Family status are assigned only by the owner personally.

    python3 build_referral_card.py           # rebuild both + manifest
    python3 build_referral_card.py --check   # exit 0 iff current
"""

import hashlib
import json
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent.parent
OUT_DIR = ROOT / "static" / "downloads"
LOGO = ROOT / "site" / "assets" / "sentinel-safeguard-logo.jpg"
MANIFEST = OUT_DIR / "referral-card-manifest.json"

_W = {" ": 278, "i": 222, "l": 222, "j": 222, "I": 278, "f": 278,
      "t": 278, "r": 333, "m": 833, "w": 722, "M": 833, "W": 944,
      ".": 278, ",": 278, ":": 278, ";": 278, "'": 222, "-": 333,
      "(": 333, ")": 333, "/": 278, "á": 556, "é": 556, "í": 278,
      "ó": 556, "ú": 556, "ñ": 556, "ü": 556, "¡": 333, "¿": 556,
      "@": 1015, "?": 556, "=": 584, "_": 556}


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


CARDS = {
    "en": {
        "file": "referral-card.pdf",
        "pitch": ("Cybersecurity, IT, and security help for Kansas "
                  "City metro businesses and homes — pointed your "
                  "way by someone who trusts the work."),
        "refer_label": "Refer a business:",
        "refer_url": "sentinelsafeguard.net/refer",
        "share": ("Or share the link with your name on it: "
                  "sentinelsafeguard.net/refer?ref=YourName"),
        "by": "Referred by:",
        "contact": ("SENTINEL SAFEGUARD LLC / Kansas City, Missouri / "
                    "(816) 533-8418 / sentinel@sentinelsafeguard.net / "
                    "sentinelsafeguard.net / By appointment only"),
        "note": ("This card promises no discount and no pricing. "
                 "Friends and Family status are assigned only by "
                 "Skyler Henderson, Sentinel's owner, personally, "
                 "per client record — a referral never assigns them."),
    },
    "es": {
        "file": "referral-card-es.pdf",
        "pitch": ("Ayuda de ciberseguridad, TI y seguridad para "
                  "negocios y hogares del área metropolitana de "
                  "Kansas City — recomendada por alguien que "
                  "confía en el trabajo."),
        "refer_label": "Recomienda un negocio:",
        "refer_url": "sentinelsafeguard.net/refer",
        "share": ("O comparte el enlace con tu nombre: "
                  "sentinelsafeguard.net/refer?ref=TuNombre"),
        "by": "Recomendado por:",
        "contact": ("SENTINEL SAFEGUARD LLC / Kansas City, Missouri / "
                    "(816) 533-8418 / sentinel@sentinelsafeguard.net / "
                    "sentinelsafeguard.net / Solo con cita previa"),
        "note": ("Esta tarjeta no promete ningún descuento ni "
                 "ningún precio. El estatus Friends y Family lo "
                 "asigna solo Skyler Henderson, el dueño de "
                 "Sentinel, personalmente, por cada registro de "
                 "cliente — una recomendación nunca lo asigna."),
    },
}


def build_pdf(card):
    ops = []
    # Header band: estate black, real logo at the right.
    ops.append("0.024 0.031 0.024 rg")
    ops.append("0 736 612 56 re f")
    ops.append("q 34 0 0 40 524 744 cm /Im1 Do Q")
    ops.append("1 1 1 rg")
    ops.append("BT /F2 15 Tf 36 762 Td (%s) Tj ET"
               % _enc("SENTINEL SAFEGUARD LLC"))
    ops.append("0.62 0.72 0.64 rg")
    ops.append("BT /F1 9 Tf 36 748 Td (%s) Tj ET"
               % _enc("Kansas City, Missouri"))
    ops.append("0 0.78 0.33 rg")
    ops.append("0 733.5 612 2.5 re f")
    y = 690.0
    ops.append("0.08 0.09 0.08 rg")
    for line in _wrap(card["pitch"], 13, 540):
        ops.append("BT /F1 13 Tf 36 %.1f Td (%s) Tj ET"
                   % (y, _enc(line)))
        y -= 19
    y -= 22
    ops.append("0 0.55 0.25 rg")
    ops.append("BT /F2 12 Tf 36 %.1f Td (%s) Tj ET"
               % (y, _enc(card["refer_label"])))
    y -= 24
    ops.append("0.08 0.09 0.08 rg")
    ops.append("BT /F2 16 Tf 36 %.1f Td (%s) Tj ET"
               % (y, _enc(card["refer_url"])))
    y -= 26
    for line in _wrap(card["share"], 10.5, 540):
        ops.append("BT /F1 10.5 Tf 36 %.1f Td (%s) Tj ET"
                   % (y, _enc(line)))
        y -= 15
    y -= 30
    ops.append("BT /F1 12 Tf 36 %.1f Td (%s) Tj ET"
               % (y, _enc(card["by"] + "  " + "_" * 38)))
    y -= 44
    ops.append("0 0.78 0.33 rg")
    ops.append("36 %.1f 540 1 re f" % y)
    y -= 20
    ops.append("0.25 0.28 0.25 rg")
    for line in _wrap(card["contact"], 9.5, 540):
        ops.append("BT /F2 9.5 Tf 36 %.1f Td (%s) Tj ET"
                   % (y, _enc(line)))
        y -= 14
    y -= 12
    for line in _wrap(card["note"], 9, 540):
        ops.append("BT /F1 9 Tf 36 %.1f Td (%s) Tj ET"
                   % (y, _enc(line)))
        y -= 13
    if y < 60:
        raise ValueError("card content does not fit one page")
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


def _sha_bytes(data):
    return hashlib.sha256(data).hexdigest()


def build_all():
    OUT_DIR.mkdir(parents=True, exist_ok=True)
    manifest = {"logo_sha256": _sha_bytes(LOGO.read_bytes()),
                "pdfs": {}}
    for lang, card in CARDS.items():
        data = build_pdf(card)
        (OUT_DIR / card["file"]).write_bytes(data)
        manifest["pdfs"][card["file"]] = _sha_bytes(data)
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
    if manifest.get("logo_sha256") != _sha_bytes(LOGO.read_bytes()):
        return False
    for card in CARDS.values():
        pdf = OUT_DIR / card["file"]
        if not pdf.exists() or manifest.get("pdfs", {}).get(
                card["file"]) != _sha_bytes(pdf.read_bytes()):
            return False
    return True


if __name__ == "__main__":
    if "--check" in sys.argv:
        ok = check()
        print("referral-card: %s" % ("current" if ok else "STALE"))
        sys.exit(0 if ok else 1)
    m = build_all()
    for name, h in sorted(m["pdfs"].items()):
        print("built %s sha256=%s" % (name, h))
