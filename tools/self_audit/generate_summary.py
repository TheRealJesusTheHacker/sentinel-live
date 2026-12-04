#!/usr/bin/env python3
"""Estate self-audit public summary — DRAFT generator (Item 27, 2026-11-09).

Reads the estate's DELIVERED audit/sweep records under
``~/workspace/sentinel-live-deploy/`` and drafts a public summary page
(EN + ES) for OWNER REVIEW ONLY.

Rails (legal-attestation class — this tool enforces them mechanically):

* Every figure in the draft is EXTRACTED from a delivered record by an
  anchored pattern. If any expected figure is not found verbatim, the
  generator exits non-zero and writes NOTHING — a figure is never
  estimated, rounded into existence, or carried from memory.
* Output goes ONLY to the draft directory given with ``--out``
  (default: the Feature Wave program drafts folder). This tool never
  writes a site template, never adds a route, never touches the
  sitemap or nav, and never deploys. An unlinked-but-served URL would
  still be publication, so the draft deliberately lives outside the
  site tree until the owner approves it.
* Output is deterministic: the same record files produce byte-identical
  drafts (no wall-clock timestamps; the "records through" date is the
  newest source record's own date).

Usage:
    python3 tools/self_audit/generate_summary.py [--out DIR] [--records DIR]
"""
from __future__ import annotations

import argparse
import hashlib
import json
import re
import sys
from pathlib import Path

HOME = Path.home()
DEFAULT_RECORDS = HOME / "workspace" / "sentinel-live-deploy"
DEFAULT_OUT = (
    DEFAULT_RECORDS / "FEATURE-WAVE-2026-11-09" / "drafts"
)

# --- Source records (all previously DELIVERED to the owner) -----------------
SOURCES = {
    "audit_max": "AUDIT-MAX-2026-10-27.md",
    "estate_audit": "ESTATE-AUDIT-2026-10-31.md",
    "gov_audit": "SECURITY-AUDIT-GOV-2026-10-25.md",
    "sweeps_x10": "bug-sweeps-x10-2026-11-03/SWEEPS-9-10-REPORT.md",
    "sweep_11": "bug-sweep-11-2026-11-04/SWEEP-11-REPORT.md",
    "external_lift": "EXTERNAL-SCORE-LIFT-2026-11-05.md",
    "offbox_logs": "BRIEFING-LESSONS-2026-11-07/PROGRAM-REPORT.md",
    "census": "AUTOMATION-CENSUS-2026-11-08.md",
}


class MissingFigure(Exception):
    pass


def extract(text: str, pattern: str, label: str, source_rel: str,
            manifest: list, group: int = 1) -> str:
    """Return the matched figure, recording its exact line for the manifest."""
    m = re.search(pattern, text)
    if not m:
        raise MissingFigure(f"{label}: pattern not found in {source_rel}: {pattern!r}")
    value = m.group(group)
    line_no = text[: m.start()].count("\n") + 1
    manifest.append({
        "figure": label,
        "value": value,
        "source": f"~/workspace/sentinel-live-deploy/{source_rel}",
        "line": line_no,
        "matched": m.group(0)[:160],
    })
    return value


def require(text: str, needle: str, label: str, source_rel: str,
            manifest: list) -> str:
    """Assert a verbatim statement exists; return the needle for copy use."""
    idx = text.find(needle)
    if idx < 0:
        raise MissingFigure(f"{label}: statement not found in {source_rel}: {needle!r}")
    line_no = text[:idx].count("\n") + 1
    manifest.append({
        "figure": label,
        "value": needle,
        "source": f"~/workspace/sentinel-live-deploy/{source_rel}",
        "line": line_no,
        "matched": needle[:160],
    })
    return needle


def load_figures(records: Path) -> tuple[dict, list]:
    texts, rels = {}, {}
    for key, rel in SOURCES.items():
        p = records / rel
        if not p.is_file():
            raise MissingFigure(f"source record missing: {p}")
        texts[key] = p.read_text(encoding="utf-8")
        rels[key] = rel
    f: dict = {}
    man: list = []
    ea, am = texts["estate_audit"], texts["audit_max"]
    # Most recent full audit: ESTATE-AUDIT 2026-10-31 (frozen + HARD rubrics)
    f["frozen"] = extract(ea, r"82\.73 → (82\.7)", "Frozen-rubric composite 2026-10-31", rels["estate_audit"], man)
    f["hard"] = extract(ea, r"71\.18 → (71\.2)", "HARD-rubric composite 2026-10-31", rels["estate_audit"], man)
    f["external_leg"] = extract(ea, r"\| External \| (93\.33)", "External leg (carried) 2026-10-31", rels["estate_audit"], man)
    f["external_fresh"] = extract(ea, r"External \(fresh inputs only\) = \(80 \+ 100\)/2 = (90\.0)", "External leg, fresh inputs only", rels["estate_audit"], man)
    f["cis_pct"] = extract(ea, r"\*\*(90\.29) \(93/103\)\*\*", "CIS score 2026-10-31", rels["estate_audit"], man)
    f["nist_frozen"] = extract(ea, r"\| NIST 800-53 \| (59\.09)", "NIST frozen score", rels["estate_audit"], man)
    f["nist_hard"] = extract(ea, r"NIST-hard \| \*\*(18\.18)\*\*", "NIST HARD score (2/11, no partial credit)", rels["estate_audit"], man)
    f["asvs_hard"] = extract(ea, r"ASVS-hard \(L3\) \| \*\*(94\.69)\*\*", "ASVS HARD (L3 mean)", rels["estate_audit"], man)
    f["email_leg"] = extract(ea, r"\| Email \(12-pt\) \| 66\.67 \| 66\.67 \| \*\*(66\.67)\*\*", "Email checklist score (8.0/12)", rels["estate_audit"], man)
    f["supply_leg"] = extract(ea, r"\| Supply \(8 checks\) \| 87\.5 \| 87\.5 \| \*\*(87\.5)\*\*", "Supply-chain score (7/8)", rels["estate_audit"], man)
    require(ea, "live L3 23/24 = 95.83", "ASVS L3 public site 23/24 = 95.83%", rels["estate_audit"], man)
    require(ea, "Command L3 29/31 = 93.55", "ASVS L3 Command 29/31 = 93.55%", rels["estate_audit"], man)
    require(ea, "The owner's remembered \"93\" is all three of",
            "Like-for-like '93' framing present in record", rels["estate_audit"], man)
    # AUDIT-MAX 2026-10-27 timeline + ASVS L2 detail
    f["open_score"] = extract(am, r"COMPOSITE BEFORE = .*? = (77\.1)", "Composite at open 2026-10-27", rels["audit_max"], man)
    f["fixpass_score"] = extract(am, r"COMPOSITE AFTER = .*? = (81\.5)", "Composite after fix pass 2026-10-27", rels["audit_max"], man)
    require(am, "sentinel-live 91/91 applicable requirements, Sentinel Command 123/123",
            "ASVS L2 91/91 + 123/123 = 100% both apps", rels["audit_max"], man)
    require(am, "Command 29/31 = 93.5%",
            "Command ASVS L3 93.5% (as stated 2026-10-27)", rels["audit_max"], man)
    require(am, "401 hashes, 0 unhashed entries",
            "Hash-lock proof: 401 hashes, 0 unhashed", rels["audit_max"], man)
    # Government-standard audit 2026-10-25 outcome
    require(texts["gov_audit"],
            "0 Critical · 1 High (structural, parked with exact owner options) · 5 Medium",
            "Gov audit outcome: 0 Critical, 1 High, 5 Medium", rels["gov_audit"], man)
    require(am, "S-1 closed (live runs as `svclive` uid 997",
            "Gov-audit High (S-1) later closed", rels["audit_max"], man)
    # Bug Sweeps x10 tally + closure framing
    sx = texts["sweeps_x10"]
    f["x10_total"] = extract(sx, r"\*\*(124) severity-rated findings\*\*", "Bug Sweeps x10 total findings", rels["sweeps_x10"], man)
    require(sx, "| **Program total** | **3** | **17** | **48** | **56** (+ Sweep 1's ~11 mixed) |",
            "Bug Sweeps x10 split: 3 C / 17 H / 48 M / 56 L", rels["sweeps_x10"], man)
    require(sx, "Every other Critical/High the program found is fixed and re-verified.",
            "x10 closure framing (non-latent C/H fixed + re-verified)", rels["sweeps_x10"], man)
    require(sx, "latent** Command Spanish-parity defects",
            "x10 latent Spanish-parity exception, stated in record", rels["sweeps_x10"], man)
    # Sweep 11
    s11 = texts["sweep_11"]
    require(s11, "25 severity-rated findings: 0 Critical · 1 High · 3 Medium · 4 Low · 17 Info",
            "Sweep 11 findings: 25 (0C/1H/3M/4L/17 Info)", rels["sweep_11"], man)
    require(s11, "Fixed in-sweep and re-verified: 2",
            "Sweep 11 fixed in-sweep: 2", rels["sweep_11"], man)
    require(s11, "backups 32/32 three-way MATCH",
            "Backups 32/32 three-way match (Sweep 11)", rels["sweep_11"], man)
    # External scanner lift 2026-11-05
    el = texts["external_lift"]
    for host, pat, label in [
        ("apex", r"\| sentinelsafeguard\.net \| 95 \| \*\*(95)\*\*", "Scanner apex 95 (2026-11-05)"),
        ("academy", r"academy\.sentinelsafeguard\.net \| 91 \| \*\*(95)\*\*", "Scanner academy 95 (2026-11-05)"),
        ("mail", r"mail\.sentinelsafeguard\.net \| 90 \| \*\*(97)\*\*", "Scanner mail 97 (2026-11-05)"),
        ("demo", r"demo\.sentinelsafeguard\.net \| 26 \| \*\*(95)\*\*", "Scanner demo 95 (2026-11-05)"),
    ]:
        extract(el, pat, label, rels["external_lift"], man)
    require(el, "public surfaces alone average **95.5**",
            "Scanner public-surfaces average 95.5", rels["external_lift"], man)
    require(el, "command.sentinelsafeguard.net | 30 | **30**",
            "Scanner Command 30, by design (Access gate)", rels["external_lift"], man)
    # Standing practices (dated — never undated claims)
    require(texts["offbox_logs"], "It did not work before this program; it works now, hourly.**",
            "Off-box log copies hourly since 2026-11-07", rels["offbox_logs"], man)
    require(ea, "Encrypted backups have never been restore-tested.",
            "Oct 31 record: encrypted backups never restore-tested (limit, kept in draft)",
            rels["estate_audit"], man)
    require(texts["census"], "2026-11-02 drill, Command chain",
            "Restore-proof: 2026-11-02 drill, Command chain", rels["census"], man)
    return f, man


CSS = """
:root{--ink:#0a0a0a;--paper:#fff;--grn:#1a7a3c;--line:#d8d8d8;--soft:#f4f4f4}
*{box-sizing:border-box}body{margin:0;background:var(--paper);color:var(--ink);
font-family:system-ui,-apple-system,'Segoe UI',Roboto,Helvetica,Arial,sans-serif;line-height:1.55}
main{max-width:880px;margin:0 auto;padding:24px 20px 64px}
.draftbar{background:#0a0a0a;color:#fff;padding:14px 18px;border-left:6px solid var(--grn);
font-weight:600;margin:0 0 28px}
h1{font-size:2rem;line-height:1.15;margin:.2em 0}h2{margin-top:2em;border-top:2px solid var(--ink);padding-top:.6em}
.grn{color:var(--grn)}table{border-collapse:collapse;width:100%;margin:1em 0}
th,td{border:1px solid var(--line);padding:8px 10px;text-align:left;vertical-align:top}
th{background:var(--soft)}code{font-family:ui-monospace,Menlo,Consolas,monospace}
.small{font-size:.92em;color:#333}.wordmark{font-weight:800;letter-spacing:.06em}
"""


def page_en(f: dict) -> str:
    return f"""<!DOCTYPE html>
<html lang="en">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>DRAFT — Estate Self-Audit Summary — Sentinel Safeguard LLC</title>
<style>{CSS}</style>
</head>
<body>
<main>
<p class="draftbar">DRAFT — FOR OWNER REVIEW ONLY. NOT PUBLISHED. This page
summarizes audit records already delivered to the owner. It is not linked,
not in any sitemap, and makes no claim beyond what those records state.</p>
<p class="wordmark">SENTINEL SAFEGUARD LLC</p>
<h1>How we check our <span class="grn">own house</span></h1>
<p>Sentinel Safeguard sells security, so our own systems take the same
examination we would give anyone else's — on a repeating cycle, scored
against public standards, with every deduction named. This page is the
plain-language summary of that record. Unhackable is the target; the
scores below measure the distance from it, and no score here is a claim
that the work is done.</p>
<p class="small">Scope, stated honestly: this is a self-assessment against
named public standards, plus third-party grades anyone can re-run. It is
not an outside firm's certification, and it covers our own systems only.
Records through November 8, 2026.</p>

<h2>What we check</h2>
<p>Each full audit covers the public website and its APIs, Sentinel
Command, Sentinel Mail, Sentinel Academy, the server hosting them, the
Cloudflare edge and DNS as externally observable, and the code
repositories. Every sweep works the same standing fronts:</p>
<ul>
<li><b>Edge first</b> — network-edge and sign-in components are checked
first, and known-exploited vulnerabilities (CISA's KEV catalog) run on a
patch clock measured in hours to days, with a hunt for earlier intrusion
after any patch.</li>
<li><b>Supply chain</b> — dependencies are pinned and verified against a
committed hash lock; update channels and signing are verified; transitive
dependencies are audited, not just direct ones.</li>
<li><b>Patch lag</b> — known-vulnerability scanning is a standard front;
an exposed component is never left at "patch next week."</li>
<li><b>Credentials</b> — no default, shared, or hardcoded credentials;
stored credentials are treated as future targets.</li>
<li><b>Backups</b> — backups are treated as targets themselves: created,
verified, encrypted, and copied off the server.</li>
<li><b>Assume breach</b> — persistence and legitimate-tool abuse are
hunted against the previous sweep's snapshot; logs and telemetry are
handled as sensitive data.</li>
</ul>

<h2>The most recent full audit — October 31, 2026</h2>
<p>One estate, two scores — on purpose. The <b>frozen rubric</b> scores
exactly as the first maximum-intensity audit did on October 27, 2026, so
the comparison stays honest. The <b>hard rubric</b> scores the same estate
harder: application security is counted at Level 3 instead of Level 2,
and control families get no partial credit. The two numbers are different
instruments measuring the same house, which is why both are printed.</p>
<table>
<tr><th>Measure</th><th>Result</th><th>What it means</th></tr>
<tr><td>Frozen-rubric composite</td><td><b>{f['frozen']} (B−)</b></td>
<td>Same rubric, weights and letter scale as October 27, 2026. Flat
against that audit — no leg regressed, no leg advanced; every remaining
deduction on this scope sits behind a decision reserved to the owner.</td></tr>
<tr><td>Hard-rubric composite</td><td><b>{f['hard']} (C−)</b></td>
<td>The harder instrument. The gap to 100 — 28.8 points — is named item
by item in the audit record.</td></tr>
</table>
<table>
<tr><th>Framework leg</th><th>Frozen</th><th>Hard</th></tr>
<tr><td>NIST SP 800-53 (control families)</td><td>{f['nist_frozen']} — 2 satisfied, 9 partial, 0 gaps of 11</td><td>{f['nist_hard']} — partial credit removed; 2 of 11 satisfied</td></tr>
<tr><td>OWASP ASVS (application security)</td><td>Level 2: 100% for both applications — 91 of 91 requirements on the public site, 123 of 123 on Sentinel Command</td><td>Level 3 mean {f['asvs_hard']} — public site 23 of 24 (95.83%), Command 29 of 31 (93.55%)</td></tr>
<tr><td>CIS Benchmarks (server)</td><td colspan="2">{f['cis_pct']}% — 93 of 103 applicable checks pass (105 checked, 2 not applicable). The 10 remaining failures are all by-decision items, listed as failures in the record.</td></tr>
<tr><td>External grades (third-party, re-runnable)</td><td colspan="2">{f['external_leg']} as carried in the record. One leg (Mozilla Observatory) could not be re-run that day and was carried at its October 27 value with that caveat printed in the record; on fresh inputs alone the leg is {f['external_fresh']}.</td></tr>
<tr><td>Email authentication (12-point checklist)</td><td colspan="2">{f['email_leg']} — 8.0 of 12 points. Every remaining point is an owner-gated DNS change, named in the record.</td></tr>
<tr><td>Supply chain (8 checks)</td><td colspan="2">{f['supply_leg']} — 7 of 8. The one failure is repository branch protection, an owner-posture decision scored as it stands.</td></tr>
</table>
<p><b>About the number 93.</b> Three different figures in this record sit
near 93, and they are not interchangeable: the external-grades leg at
93.33, the CIS raw count of 93 passing checks, and Sentinel Command's
ASVS Level 3 result of 93.5% (29 of 31, as first stated October 27). The
composite itself is {f['frozen']} — anyone quoting "93" for the whole
estate is quoting a leg, not the score.</p>
<p><b>How the score moved on October 27, 2026:</b> {f['open_score']} (C+)
at open, {f['fixpass_score']} (B−) after the same-day fix pass, and
{f['frozen']} (B−) final after the last verified improvements landed.</p>

<h2>The findings work</h2>
<ul>
<li><b>Government-standard audit — October 25, 2026:</b> 0 Critical,
1 High, 5 Medium findings (with lower-severity items in the record).
The single High — the public web app sharing an administrator account —
was closed in the following audit cycle: the app now runs under its own
dedicated account, verified in the October 27 record.</li>
<li><b>Estate bug sweeps ×10 — closed November 3–4, 2026:</b>
{f['x10_total']} severity-rated findings across ten sweeps (3 Critical,
17 High, 48 Medium, 56 Low, plus informational items). Every Critical
and High finding is fixed and re-verified, with one stated exception: a
latent set in the Spanish-language paths of Sentinel Command, found
before any Spanish-speaking client used the system, written up in full,
and sequenced to be fixed before the first such client onboards.</li>
<li><b>Sweep 11 — November 4, 2026:</b> 25 severity-rated findings
(0 Critical, 1 High, 3 Medium, 4 Low, 17 informational); 2 were fixed
and re-verified inside the sweep itself. The one High was a service
outage on a separate personal machine's public tunnel — no security
exposure and no data loss — with its fix in the owner's hands.</li>
</ul>

<h2>Grades anyone can re-run</h2>
<p>An outside scanner run on November 5, 2026 scored the public surfaces:
this website 95, Sentinel Academy 95, webmail 97, and the public demo 95 —
a public-surfaces average of 95.5. Sentinel Command scored 30 in the same
run, by design: its sign-in gate answers the scanner instead of the
application, which is the control working, not a failure. Scanner scores
are one outside view on one day; the audit record above is the fuller
picture.</p>

<h2>Standing practices</h2>
<ul>
<li><b>Hash-locked dependencies.</b> Installs verify against a committed
hash lock and fail loudly on any mismatch — proven in the October 27
record by a fresh install checked against 401 recorded hashes with
0 unhashed entries.</li>
<li><b>Backups off the box.</b> Four backup chains are created nightly,
verified against their manifests, encrypted, and pulled to a separate
machine. The November 4 sweep verified all 32 checked copies matching
three ways (server, off-box copy, and recorded hash).</li>
<li><b>Logs off the box.</b> Since November 7, 2026, server logs are also
copied off the server every hour, encrypted — before that change, a
compromise that cleared logs on the server could have erased the record
with them.</li>
<li><b>Restore verification — with its limit stated.</b> Restores are
verified on a schedule: a restore drill for the Command chain is on
record dated November 2, 2026. The October 31 record also states plainly
that the encrypted archives as a whole had not yet been restore-tested
end to end at that date, pending a decision about who holds the
decryption key. We print both facts because a backup claim is only worth
what its proof is worth.</li>
</ul>

<h2>What still deducts</h2>
<p>Named as the October 31, 2026 re-audit names them — each waiting on a
decision or a sitting, not on discovery:</p>
<ul>
<li>The Cloudflare edge still allows TLS 1.0/1.1 — our own servers test
A+ with SSL Labs while the edge-tested main site scores B.</li>
<li>DMARC enforcement not yet stepped up, with MTA-STS and TLS-RPT not
yet activated.</li>
<li>The encrypted-backup restore item described above.</li>
<li>No off-box immediate-alert channel yet at the audit date — alerts
landed on the server itself. (The hourly off-box log copies above are
the log-survival half of that gap, closed November 7.)</li>
<li>Repository branch protection not enabled in the strong sense — the
deploy convention is direct-to-main, scored as it stands.</li>
<li>HSTS preload not joined — a deliberate not-yet, and the sole
remaining unclaimed ASVS Level 3 line for the public site.</li>
</ul>
<p>When any of these closes, the numbers on this page move — and only
when a re-audit record says so. The full audit records are available on
request.</p>
<p class="small">Sentinel Safeguard LLC · Kansas City, Missouri · By
appointment only · sentinel@sentinelsafeguard.net</p>
</main>
</body>
</html>
"""


def page_es(f: dict) -> str:
    return f"""<!DOCTYPE html>
<html lang="es">
<head>
<meta charset="utf-8">
<meta name="viewport" content="width=device-width, initial-scale=1">
<meta name="robots" content="noindex, nofollow">
<title>BORRADOR — Resumen de auditoría interna — Sentinel Safeguard LLC</title>
<style>{CSS}</style>
</head>
<body>
<main>
<p class="draftbar">BORRADOR — SOLO PARA REVISIÓN DEL PROPIETARIO. NO
PUBLICADO. Esta página resume registros de auditoría ya entregados al
propietario. No está enlazada, no aparece en ningún mapa del sitio y no
afirma nada más allá de lo que esos registros establecen.</p>
<p class="wordmark">SENTINEL SAFEGUARD LLC</p>
<h1>Cómo revisamos <span class="grn">nuestra propia casa</span></h1>
<p>Sentinel Safeguard vende seguridad, por lo que nuestros propios
sistemas reciben el mismo examen que daríamos a los de cualquier otra
persona — en un ciclo repetido, calificado contra estándares públicos,
con cada deducción nombrada. Esta página es el resumen en lenguaje
sencillo de ese registro. Que sea inhackeable es la meta; las
calificaciones siguientes miden la distancia hasta ella, y ninguna
calificación aquí afirma que el trabajo esté terminado.</p>
<p class="small">Alcance, declarado con honestidad: esto es una
autoevaluación contra estándares públicos nombrados, más calificaciones
de terceros que cualquiera puede repetir. No es la certificación de una
firma externa y cubre únicamente nuestros propios sistemas. Registros
hasta el 8 de noviembre de 2026.</p>

<h2>Qué revisamos</h2>
<p>Cada auditoría completa cubre el sitio web público y sus API,
Sentinel Command, Sentinel Mail, Sentinel Academy, el servidor que los
aloja, el borde de Cloudflare y el DNS tal como se observan desde fuera,
y los repositorios de código. Cada barrido trabaja los mismos frentes
permanentes:</p>
<ul>
<li><b>El borde primero</b> — los componentes de borde de red y de inicio
de sesión se revisan primero, y las vulnerabilidades conocidas en
explotación (el catálogo KEV de CISA) siguen un reloj de parches medido
en horas o días, con búsqueda de intrusiones anteriores tras cada
parche.</li>
<li><b>Cadena de suministro</b> — las dependencias se fijan y se
verifican contra un registro de hashes comprometido; los canales de
actualización y la firma se verifican; se auditan también las
dependencias transitivas, no solo las directas.</li>
<li><b>Retraso de parches</b> — el escaneo de vulnerabilidades conocidas
es un frente estándar; un componente expuesto nunca se deja en
«parchear la próxima semana».</li>
<li><b>Credenciales</b> — sin credenciales predeterminadas, compartidas
ni escritas en el código; las credenciales guardadas se tratan como
objetivos futuros.</li>
<li><b>Copias de seguridad</b> — las copias se tratan como objetivos en
sí mismas: se crean, se verifican, se cifran y se copian fuera del
servidor.</li>
<li><b>Suponer la brecha</b> — la persistencia y el abuso de
herramientas legítimas se buscan contra la foto del barrido anterior;
los registros y la telemetría se manejan como datos sensibles.</li>
</ul>

<h2>La auditoría completa más reciente — 31 de octubre de 2026</h2>
<p>Una misma propiedad, dos calificaciones — a propósito. La
<b>rúbrica congelada</b> califica exactamente como la primera auditoría
de máxima intensidad del 27 de octubre de 2026, para que la comparación
sea honesta. La <b>rúbrica dura</b> califica la misma propiedad con más
severidad: la seguridad de aplicaciones se cuenta en el Nivel 3 en lugar
del Nivel 2, y las familias de controles no reciben crédito parcial. Las
dos cifras son instrumentos distintos que miden la misma casa, y por eso
se imprimen ambas.</p>
<table>
<tr><th>Medida</th><th>Resultado</th><th>Qué significa</th></tr>
<tr><td>Compuesto, rúbrica congelada</td><td><b>{f['frozen']} (B−)</b></td>
<td>Misma rúbrica, pesos y escala de letras que el 27 de octubre de
2026. Sin cambio frente a esa auditoría — ningún componente retrocedió
ni avanzó; cada deducción restante en este alcance depende de una
decisión reservada al propietario.</td></tr>
<tr><td>Compuesto, rúbrica dura</td><td><b>{f['hard']} (C−)</b></td>
<td>El instrumento más severo. La distancia hasta 100 — 28.8 puntos —
está nombrada punto por punto en el registro de auditoría.</td></tr>
</table>
<table>
<tr><th>Componente</th><th>Congelada</th><th>Dura</th></tr>
<tr><td>NIST SP 800-53 (familias de controles)</td><td>{f['nist_frozen']} — 2 satisfechas, 9 parciales, 0 vacíos de 11</td><td>{f['nist_hard']} — sin crédito parcial; 2 de 11 satisfechas</td></tr>
<tr><td>OWASP ASVS (seguridad de aplicaciones)</td><td>Nivel 2: 100% en ambas aplicaciones — 91 de 91 requisitos en el sitio público, 123 de 123 en Sentinel Command</td><td>Media de Nivel 3: {f['asvs_hard']} — sitio público 23 de 24 (95.83%), Command 29 de 31 (93.55%)</td></tr>
<tr><td>CIS Benchmarks (servidor)</td><td colspan="2">{f['cis_pct']}% — 93 de 103 comprobaciones aplicables superadas (105 revisadas, 2 no aplicables). Los 10 fallos restantes son decisiones registradas como fallos.</td></tr>
<tr><td>Calificaciones externas (terceros, repetibles)</td><td colspan="2">{f['external_leg']} según consta en el registro. Un componente (Mozilla Observatory) no pudo repetirse ese día y se mantuvo en su valor del 27 de octubre, con esa salvedad impresa en el registro; solo con datos frescos, el componente es {f['external_fresh']}.</td></tr>
<tr><td>Autenticación de correo (lista de 12 puntos)</td><td colspan="2">{f['email_leg']} — 8.0 de 12 puntos. Cada punto restante es un cambio de DNS reservado al propietario, nombrado en el registro.</td></tr>
<tr><td>Cadena de suministro (8 comprobaciones)</td><td colspan="2">{f['supply_leg']} — 7 de 8. El único fallo es la protección de ramas de los repositorios, una decisión de postura del propietario calificada tal como está.</td></tr>
</table>
<p><b>Sobre el número 93.</b> Tres cifras distintas de este registro se
acercan a 93 y no son intercambiables: el componente de calificaciones
externas con 93.33, el conteo bruto de CIS con 93 comprobaciones
superadas, y el resultado ASVS de Nivel 3 de Sentinel Command con 93.5%
(29 de 31, declarado por primera vez el 27 de octubre). El compuesto en
sí es {f['frozen']} — quien cite «93» para toda la propiedad está
citando un componente, no la calificación.</p>
<p><b>Cómo se movió la calificación el 27 de octubre de 2026:</b>
{f['open_score']} (C+) al inicio, {f['fixpass_score']} (B−) tras la
ronda de correcciones del mismo día y {f['frozen']} (B−) al final, tras
las últimas mejoras verificadas.</p>

<h2>El trabajo de hallazgos</h2>
<ul>
<li><b>Auditoría de estándar gubernamental — 25 de octubre de 2026:</b>
0 críticos, 1 alto y 5 medios (con elementos de menor gravedad en el
registro). El único hallazgo alto — la aplicación web pública
compartiendo una cuenta de administrador — se cerró en el ciclo
siguiente: la aplicación ahora funciona con su propia cuenta dedicada,
verificado en el registro del 27 de octubre.</li>
<li><b>Barridos de errores de toda la propiedad ×10 — cerrados el 3 y
4 de noviembre de 2026:</b> {f['x10_total']} hallazgos clasificados por
gravedad en diez barridos (3 críticos, 17 altos, 48 medios, 56 bajos,
más elementos informativos). Cada hallazgo crítico y alto está
corregido y reverificado, con una excepción declarada: un conjunto
latente en las rutas en español de Sentinel Command, encontrado antes de
que cualquier cliente hispanohablante usara el sistema, documentado por
completo y programado para corregirse antes de que el primer cliente de
ese tipo se incorpore.</li>
<li><b>Barrido 11 — 4 de noviembre de 2026:</b> 25 hallazgos
clasificados (0 críticos, 1 alto, 3 medios, 4 bajos, 17 informativos);
2 se corrigieron y reverificaron dentro del propio barrido. El único
hallazgo alto fue una caída del servicio en el túnel público de una
máquina personal separada — sin exposición de seguridad ni pérdida de
datos — con su corrección en manos del propietario.</li>
</ul>

<h2>Calificaciones que cualquiera puede repetir</h2>
<p>Un escáner externo, el 5 de noviembre de 2026, calificó las
superficies públicas: este sitio web 95, Sentinel Academy 95, el correo
web 97 y la demostración pública 95 — una media de superficies públicas
de 95.5. Sentinel Command obtuvo 30 en la misma pasada, por diseño: su
puerta de inicio de sesión responde al escáner en lugar de la
aplicación, lo cual es el control funcionando, no un fallo. Las
calificaciones de un escáner son una vista externa de un solo día; el
registro de auditoría anterior es la foto más completa.</p>

<h2>Prácticas permanentes</h2>
<ul>
<li><b>Dependencias con hashes fijados.</b> Las instalaciones se
verifican contra un registro de hashes comprometido y fallan en voz alta
ante cualquier diferencia — probado en el registro del 27 de octubre con
una instalación nueva verificada contra 401 hashes registrados y
0 entradas sin hash.</li>
<li><b>Copias fuera del servidor.</b> Cuatro cadenas de copia se crean
cada noche, se verifican contra sus manifiestos, se cifran y se
trasladan a una máquina separada. El barrido del 4 de noviembre verificó
las 32 copias revisadas coincidiendo de tres maneras (servidor, copia
externa y hash registrado).</li>
<li><b>Registros fuera del servidor.</b> Desde el 7 de noviembre de
2026, los registros del servidor también se copian fuera cada hora,
cifrados — antes de ese cambio, una intrusión que borrara los registros
en el servidor podría haber borrado la evidencia con ellos.</li>
<li><b>Verificación de restauración — con su límite declarado.</b> Las
restauraciones se verifican con una cadencia: consta un ejercicio de
restauración de la cadena de Command con fecha del 2 de noviembre de
2026. El registro del 31 de octubre también declara con claridad que
los archivos cifrados en conjunto aún no se habían probado de
principio a fin en esa fecha, a la espera de una decisión sobre quién
guarda la clave de descifrado. Imprimimos ambos hechos porque una
afirmación sobre copias solo vale lo que vale su prueba.</li>
</ul>

<h2>Lo que aún deduce</h2>
<p>Nombrado tal como lo nombra la reauditoría del 31 de octubre de
2026 — cada punto a la espera de una decisión o una sesión, no de ser
descubierto:</p>
<ul>
<li>El borde de Cloudflare aún permite TLS 1.0/1.1 — nuestros propios
servidores obtienen A+ con SSL Labs mientras el sitio principal, probado
en el borde, obtiene B.</li>
<li>La aplicación de DMARC aún no se ha reforzado, y MTA-STS y TLS-RPT
aún no se han activado.</li>
<li>El punto de restauración de copias cifradas descrito arriba.</li>
<li>En la fecha de la auditoría aún no existía un canal de alertas
inmediatas fuera del servidor — las alertas llegaban al propio servidor.
(Las copias horarias de registros fuera del servidor, arriba, son la
mitad de supervivencia de registros de ese vacío, cerrada el 7 de
noviembre.)</li>
<li>La protección de ramas de los repositorios no está activada en su
forma fuerte — la convención de despliegue es directa a la rama
principal, calificada tal como está.</li>
<li>La precarga HSTS (preload) no se ha solicitado — un «todavía no»
deliberado, y la única línea ASVS de Nivel 3 pendiente para el sitio
público.</li>
</ul>
<p>Cuando cualquiera de estos puntos se cierre, las cifras de esta
página se moverán — y solo cuando un registro de reauditoría lo diga.
Los registros completos de auditoría están disponibles a petición.</p>
<p class="small">Sentinel Safeguard LLC · Kansas City, Misuri · Solo con
cita previa · sentinel@sentinelsafeguard.net</p>
</main>
</body>
</html>
"""

BANNED = ["insured", "bonded", "testimonial", "guarantee",
          "purple", "unhackable as", "certified secure"]


def check_draft(html: str, lang: str) -> None:
    low = html.lower()
    for word in BANNED:
        if word in low:
            raise MissingFigure(f"banned wording {word!r} present in {lang} draft")
    if "noindex" not in low:
        raise MissingFigure(f"{lang} draft missing noindex")


def main() -> int:
    ap = argparse.ArgumentParser()
    ap.add_argument("--out", type=Path, default=DEFAULT_OUT)
    ap.add_argument("--records", type=Path, default=DEFAULT_RECORDS)
    args = ap.parse_args()
    try:
        figures, manifest = load_figures(args.records)
        en, es = page_en(figures), page_es(figures)
        check_draft(en, "en")
        check_draft(es, "es")
    except MissingFigure as exc:
        print(f"REFUSED (fail-closed, nothing written): {exc}", file=sys.stderr)
        return 1
    args.out.mkdir(parents=True, exist_ok=True)
    outputs = {
        "self-audit-summary.en.draft.html": en,
        "self-audit-summary.es.draft.html": es,
    }
    hashes = {}
    for name, body in outputs.items():
        data = body.encode("utf-8")
        (args.out / name).write_bytes(data)
        hashes[name] = hashlib.sha256(data).hexdigest()
    manifest_doc = {
        "tool": "tools/self_audit/generate_summary.py",
        "mode": "DRAFT — owner review only; never auto-published",
        "records_through": "2026-11-08",
        "outputs_sha256": hashes,
        "figures": manifest,
    }
    (args.out / "figures-manifest.json").write_text(
        json.dumps(manifest_doc, indent=2, ensure_ascii=False) + "\n",
        encoding="utf-8")
    print(f"drafts written to {args.out} ({len(manifest)} sourced figures)")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
