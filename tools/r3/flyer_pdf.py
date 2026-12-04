#!/usr/bin/env python3
"""Printable PDF edition of the KC Scam Alert flyer
(ESTATE-PROGRAM-2026-11-02, Item 13).

Stdlib-only. Two parts:

  * The QR encoder below is copied VERBATIM from app.py's
    vendored encoder (byte mode, EC level M, versions 1-10,
    ISO/IEC 18004) — the same code the web flyer's inline SVG
    is built from, verified module-for-module against the
    reference `qrcode` library during its original development.
    The PDF's QR code is drawn from this matrix as filled
    rectangles in the PDF content stream, so the printed code
    is exactly the encoded payload — no external service, no
    image dependency.

  * A minimal PDF 1.4 writer: one letter page, Helvetica text
    wrapped from the flyer snapshot's own words (the monthly
    job passes the snapshot HTML; this module only lays it
    out), plus the QR block. The payload the QR encodes is
    always https://sentinelsafeguard.net/scam-check.
"""

import html as _html
import re

QR_PAYLOAD = "https://sentinelsafeguard.net/scam-check"


# (ec codewords per block, [(blocks, data codewords per block), ...])
_QR_M_TABLE = (
    (10, ((1, 16),)),
    (16, ((1, 28),)),
    (26, ((1, 44),)),
    (18, ((2, 32),)),
    (24, ((2, 43),)),
    (16, ((4, 27),)),
    (18, ((4, 31),)),
    (22, ((2, 38), (2, 39))),
    (22, ((3, 36), (2, 37))),
    (26, ((4, 43), (1, 44))),
)
_QR_TOTAL_CW = (26, 44, 70, 100, 134, 172, 196, 242, 292, 346)
_QR_ALIGN = {
    1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30),
    6: (6, 34), 7: (6, 22, 38), 8: (6, 24, 42), 9: (6, 26, 46),
    10: (6, 28, 50),
}

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_v = 1
for _i in range(255):
    _GF_EXP[_i] = _v
    _GF_LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(x, y):
    if x == 0 or y == 0:
        return 0
    return _GF_EXP[_GF_LOG[x] + _GF_LOG[y]]


def _rs_divisor(degree):
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(len(result)):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < len(result):
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 0x02)
    return result


def _rs_remainder(data, divisor):
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i in range(len(divisor)):
            result[i] ^= _gf_mul(divisor[i], factor)
    return result


class _BitBuffer:
    def __init__(self):
        self.bits = []

    def append(self, val, length):
        for i in range(length - 1, -1, -1):
            self.bits.append((val >> i) & 1)

    def __len__(self):
        return len(self.bits)


def _qr_data_codewords(payload, version):
    ec_per_block, groups = _QR_M_TABLE[version - 1]
    data_total = sum(n * d for n, d in groups)
    capacity_bits = data_total * 8
    bb = _BitBuffer()
    bb.append(0x4, 4)  # byte mode
    bb.append(len(payload), 8 if version <= 9 else 16)
    for b in payload:
        bb.append(b, 8)
    terminator = min(capacity_bits - len(bb), 4)
    bb.append(0, terminator)
    bb.append(0, (-len(bb)) % 8)
    pad = (0xEC, 0x11)
    i = 0
    while len(bb) < capacity_bits:
        bb.append(pad[i % 2], 8)
        i += 1
    out = []
    for i in range(0, len(bb.bits), 8):
        byte = 0
        for bit in bb.bits[i:i + 8]:
            byte = (byte << 1) | bit
        out.append(byte)
    return out, ec_per_block, groups


def _qr_interleave(data, version):
    ec_per_block, groups = _QR_M_TABLE[version - 1]
    divisor = _rs_divisor(ec_per_block)
    blocks = []
    eccs = []
    k = 0
    for count, dcw in groups:
        for _ in range(count):
            block = data[k:k + dcw]
            k += dcw
            blocks.append(block)
            eccs.append(_rs_remainder(block, divisor))
    result = []
    for i in range(max(len(b) for b in blocks)):
        for b in blocks:
            if i < len(b):
                result.append(b[i])
    for i in range(ec_per_block):
        for e in eccs:
            result.append(e[i])
    # remainder bits
    remainder = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7, 7: 0,
                 8: 0, 9: 0, 10: 0}[version]
    bits = []
    for b in result:
        for i in range(7, -1, -1):
            bits.append((b >> i) & 1)
    bits.extend([0] * remainder)
    return bits


def _qr_matrix(payload, version, mask):
    size = version * 4 + 17
    modules = [[None] * size for _ in range(size)]

    def set_fn(x, y, dark):
        if 0 <= x < size and 0 <= y < size:
            modules[y][x] = bool(dark)

    # timing
    for i in range(size):
        set_fn(i, 6, i % 2 == 0)
        set_fn(6, i, i % 2 == 0)
    # finders + separators
    for dx, dy in ((0, 0), (size - 7, 0), (0, size - 7)):
        for dy2 in range(-1, 8):
            for dx2 in range(-1, 8):
                xx, yy = dx + dx2, dy + dy2
                if 0 <= xx < size and 0 <= yy < size:
                    dist = max(abs(dx2 - 3), abs(dy2 - 3))
                    modules[yy][xx] = (dist != 2 and dist != 4)
    # alignment patterns
    coords = _QR_ALIGN[version]
    combos = [(x, y) for x in coords for y in coords]
    for x, y in combos:
        if (x == coords[0] and y == coords[0]) or \
                (x == coords[-1] and y == coords[0]) or \
                (x == coords[0] and y == coords[-1]):
            continue  # overlaps a finder pattern
        for dy2 in range(-2, 3):
            for dx2 in range(-2, 3):
                modules[y + dy2][x + dx2] = (
                    max(abs(dx2), abs(dy2)) != 1)
    # dark module + format reservations
    set_fn(8, size - 8, True)
    # reserve format areas (mark as function, value filled later)
    def reserve(x, y):
        if 0 <= x < size and 0 <= y < size and modules[y][x] is None:
            modules[y][x] = False
    for i in range(9):
        reserve(8, i)
        reserve(i, 8)
    for i in range(8):
        reserve(8, size - 1 - i)
        reserve(size - 1 - i, 8)
    modules[size - 8][8] = True
    # version info areas
    if version >= 7:
        rem = version
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = (version << 12) | rem
        for i in range(18):
            bit = ((bits >> i) & 1) != 0
            modules[i // 3][size - 11 + i % 3] = bit
            modules[size - 11 + i % 3][i // 3] = bit

    data_bits = _qr_interleave(
        _qr_data_codewords(payload, version)[0], version)
    # place data, zigzag from bottom right, skipping column 6
    i = 0
    col = size - 1
    upward = True
    while col >= 1:
        if col == 6:
            col = 5
        rows = range(size - 1, -1, -1) if upward else range(size)
        for y in rows:
            for dx in (0, 1):
                x = col - dx
                if modules[y][x] is None:
                    bit = data_bits[i] if i < len(data_bits) else 0
                    i += 1
                    if _qr_mask(mask, x, y):
                        bit ^= 1
                    modules[y][x] = bool(bit)
        col -= 2
        upward = not upward
    # format information (level M = 00)
    data_fmt = (0b00 << 3) | mask
    rem = data_fmt
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    fmt = ((data_fmt << 10) | rem) ^ 0x5412
    for i in range(6):
        modules[i][8] = ((fmt >> i) & 1) != 0
    modules[7][8] = ((fmt >> 6) & 1) != 0
    modules[8][8] = ((fmt >> 7) & 1) != 0
    modules[8][7] = ((fmt >> 8) & 1) != 0
    for i in range(9, 15):
        modules[8][14 - i] = ((fmt >> i) & 1) != 0
    for i in range(8):
        modules[8][size - 1 - i] = ((fmt >> i) & 1) != 0
    for i in range(8, 15):
        modules[size - 15 + i][8] = ((fmt >> i) & 1) != 0
    modules[size - 8][8] = True
    return modules


def _qr_mask(mask, x, y):
    if mask == 0:
        return (x + y) % 2 == 0
    if mask == 1:
        return y % 2 == 0
    if mask == 2:
        return x % 3 == 0
    if mask == 3:
        return (x + y) % 3 == 0
    if mask == 4:
        return (x // 3 + y // 2) % 2 == 0
    if mask == 5:
        return (x * y) % 2 + (x * y) % 3 == 0
    if mask == 6:
        return ((x * y) % 2 + (x * y) % 3) % 2 == 0
    return ((x + y) % 2 + (x * y) % 3) % 2 == 0


def _qr_penalty(m):
    size = len(m)
    score = 0
    # rule 1: runs
    for horiz in (True, False):
        for i in range(size):
            line = [m[i][j] if horiz else m[j][i] for j in range(size)]
            run_color, run_len = line[0], 1
            for j in range(1, size):
                if line[j] == run_color:
                    run_len += 1
                else:
                    if run_len >= 5:
                        score += run_len - 2
                    run_color, run_len = line[j], 1
            if run_len >= 5:
                score += run_len - 2
    # rule 2: 2x2 blocks
    for y in range(size - 1):
        for x in range(size - 1):
            c = m[y][x]
            if m[y][x + 1] == c and m[y + 1][x] == c \
                    and m[y + 1][x + 1] == c:
                score += 3
    # rule 3: finder-like patterns
    pat1 = (True, False, True, True, True, False, True,
            False, False, False, False)
    pat2 = (False, False, False, False, True, False, True,
            True, True, False, True)
    for horiz in (True, False):
        for i in range(size):
            line = [m[i][j] if horiz else m[j][i] for j in range(size)]
            for j in range(size - 10):
                seg = tuple(line[j:j + 11])
                if seg == pat1 or seg == pat2:
                    score += 40
    # rule 4: dark ratio
    dark = sum(sum(1 for c in row if c) for row in m)
    total = size * size
    k = abs(dark * 20 - total * 10) // total
    score += k * 10
    return score


def _qr_matrix_build(text):
    """Module grid (list of rows of bools) for `text`, smallest
    fitting version 1-10 at level M, best-penalty mask."""
    payload = text.encode("utf-8")
    version = None
    for v in range(1, 11):
        _, groups = _QR_M_TABLE[v - 1]
        data_total = sum(n * d for n, d in groups)
        ccbits = 8 if v <= 9 else 16
        if 4 + ccbits + 8 * len(payload) <= data_total * 8:
            version = v
            break
    if version is None:
        raise ValueError("text too long for QR version 10-M")
    best, best_score = None, None
    for mask in range(8):
        m = _qr_matrix(payload, version, mask)
        s = _qr_penalty(m)
        if best_score is None or s < best_score:
            best, best_score = m, s
    return best


# ------------------------------------------------------------ text out
_BLOCK_TAGS = ("p", "h1", "h2", "h3", "li", "section", "header",
               "footer", "article", "div", "ul")


def flyer_lines(snapshot_html):
    """Plain-text lines from the flyer poster's own HTML, in
    reading order: block elements become line breaks, inline
    markup drops away, entities are unescaped. The monthly job
    snapshots the live flyer page; this keeps the PDF's words
    exactly the page's words."""
    m = re.search(r'<article class="flyer-poster".*?</article>',
                  snapshot_html, re.DOTALL)
    frag = m.group(0) if m else snapshot_html
    frag = re.sub(r"<svg\b.*?</svg>", " ", frag, flags=re.DOTALL)
    frag = re.sub(r"</?(?:" + "|".join(_BLOCK_TAGS) + r")\b[^>]*>",
                  "\n", frag)
    frag = re.sub(r"<[^>]+>", "", frag)
    text = _html.unescape(frag)
    lines = []
    for raw in text.splitlines():
        line = " ".join(raw.split())
        if line:
            lines.append(line)
    return lines


def _wrap(line, width=88):
    words, out, cur = line.split(), [], ""
    for w in words:
        if cur and len(cur) + 1 + len(w) > width:
            out.append(cur)
            cur = w
        else:
            cur = (cur + " " + w) if cur else w
    if cur:
        out.append(cur)
    return out or [""]


def _esc(text):
    return (text.replace("\\", "\\\\").replace("(", "\\(")
            .replace(")", "\\)"))


def _latin(text):
    return text.encode("latin-1", "replace").decode("latin-1")


def build_pdf(lines, qr_payload=QR_PAYLOAD):
    """One-page letter PDF (bytes): the flyer's lines as text,
    the QR code drawn as module rectangles near the foot of the
    page with its destination printed beside it."""
    matrix = _qr_matrix_build(qr_payload)
    n = len(matrix)
    quiet = 4
    qr_pt = 118.0
    cell = qr_pt / (n + quiet * 2)
    qr_x, qr_y = 54.0, 96.0

    wrapped = []
    for line in lines:
        wrapped.extend(_wrap(line))
    # Keep the page one sheet: cap the body, the flyer is a poster.
    wrapped = wrapped[:52]

    ops = []
    ops.append("0 0.35 0 rg")  # Sentinel green title
    y = 738.0
    body_started = False
    for i, line in enumerate(wrapped):
        if i == 0:
            ops.append("BT /F2 13 Tf 54 %.1f Td (%s) Tj ET"
                       % (y, _esc(_latin(line))))
            y -= 34
        elif i == 1:
            ops.append("BT /F2 26 Tf 54 %.1f Td (%s) Tj ET"
                       % (y, _esc(_latin(line))))
            y -= 22
            ops.append("0 0 0 rg")
            body_started = True
        else:
            ops.append("BT /F1 10.5 Tf 54 %.1f Td (%s) Tj ET"
                       % (y, _esc(_latin(line))))
            y -= 14.5
        if y < qr_y + qr_pt + 26:
            break
    # QR white quiet field + modules
    ops.append("1 1 1 rg")
    ops.append("%.1f %.1f %.1f %.1f re f" % (qr_x, qr_y, qr_pt, qr_pt))
    ops.append("0 0 0 rg")
    for row in range(n):
        for col in range(n):
            if matrix[row][col]:
                x = qr_x + (col + quiet) * cell
                yy = qr_y + qr_pt - (row + quiet + 1) * cell
                ops.append("%.2f %.2f %.2f %.2f re f"
                           % (x, yy, cell + 0.4, cell + 0.4))
    ops.append("BT /F1 10.5 Tf %.1f %.1f Td (%s) Tj ET"
               % (qr_x + qr_pt + 16, qr_y + qr_pt - 24,
                  _esc("Not sure if something is a scam?")))
    ops.append("BT /F1 10.5 Tf %.1f %.1f Td (%s) Tj ET"
               % (qr_x + qr_pt + 16, qr_y + qr_pt - 40,
                  _esc("Scan the code, or visit:")))
    ops.append("BT /F2 11 Tf %.1f %.1f Td (%s) Tj ET"
               % (qr_x + qr_pt + 16, qr_y + qr_pt - 58,
                  _esc("sentinelsafeguard.net/scam-check")))
    ops.append("BT /F1 10.5 Tf %.1f %.1f Td (%s) Tj ET"
               % (qr_x + qr_pt + 16, qr_y + qr_pt - 82,
                  _esc("Sentinel Safeguard LLC - Kansas City, Missouri")))
    ops.append("BT /F1 10.5 Tf %.1f %.1f Td (%s) Tj ET"
               % (qr_x + qr_pt + 16, qr_y + qr_pt - 96,
                  _esc("By appointment only - 816-533-8418")))

    content = "\n".join(ops).encode("latin-1", "replace")
    objects = []
    objects.append(b"<< /Type /Catalog /Pages 2 0 R >>")
    objects.append(b"<< /Type /Pages /Kids [3 0 R] /Count 1 >>")
    objects.append(
        b"<< /Type /Page /Parent 2 0 R /MediaBox [0 0 612 792] "
        b"/Resources << /Font << /F1 4 0 R /F2 5 0 R >> >> "
        b"/Contents 6 0 R >>")
    objects.append(
        b"<< /Type /Font /Subtype /Type1 /BaseFont /Helvetica >>")
    objects.append(
        b"<< /Type /Font /Subtype /Type1 "
        b"/BaseFont /Helvetica-Bold >>")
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
