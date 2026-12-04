"""Estate additions wave 4 pins (ADDITIONS4-2026-10-31, owner order).

Item 11 — three vertical landing pages in the established
service-detail pattern (the /services detail pages: pagehead,
What it is, How an engagement runs, Who it is for / What you
walk away with, the house pricing block, Areas served, and the
booking closer at /book; JSON-LD business + service graph like
their peers). Discoverability follows the peer pattern exactly:
a section on the /services index links each detail page (as
Account Recovery did in wave 3), Who We Protect cross-links the
two verticals it already names, and NO vertical joins the header
nav (peer detail pages are not header destinations — the
canonical set stays 26).

  (a) /services/landlords-property-managers — cameras for common
      areas, access control, smart-lock re-keying between
      tenants, tenant-data hygiene; common areas only, never
      inside a home.
  (b) /services/churches — building security and cameras, the
      secured office, member-data basics (donation records,
      directories), safety during services and events in
      general terms only.
  (c) /services/small-medical-offices — HIPAA-AWARE basics
      only (workstation hardening, access controls, backups,
      email security, staff training). Binding: services are
      described, nothing more — no HIPAA certification is
      claimed, no compliance outcome is promised.

Item 16 — /protect-your-data, "How We Protect Your Data": the
plain-language companion to /privacy. Every claim traces to
ESTATE-AUDIT-2026-10-31 and its lane records (age-encrypted
backups with off-box copies, 01-host; dedicated service users,
01-host/02-live; Command owner-only + invite-only behind the
Access gate, 03-command/06-edge + the About page; published
audit scores at /audit-scores; self-hosted mail with retention
OFF — mail is kept, 04-mail §6) or to /privacy itself (never
sold, no trackers, demo fictional data only). Integration
follows /privacy's placement: the footer legal row (canonical
footer 2 -> 3, pinned in test_nav_consistency.py) plus
cross-links from /services and /about. The page must never
contradict /privacy; it defers to it for the site inventory.
"""
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
    (tmp / "config.yaml").write_text("server:\n  port: 8443\n",
                                     encoding="utf-8")
    feeds_spec = importlib.util.spec_from_file_location(
        "feeds", tmp / "feeds.py")
    feeds_mod = importlib.util.module_from_spec(feeds_spec)
    sys.modules["feeds"] = feeds_mod
    feeds_spec.loader.exec_module(feeds_mod)
    spec = importlib.util.spec_from_file_location(name, tmp / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-additions4")
    return _load_app(tmp, "sl_app_additions4")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(text.split())
def _main(html: str) -> str:
    """The page's <main> content, lowercased.

    NAV-COVERAGE-2026-11-29: the prohibited-claims scans govern
    page COPY. Since the navigation fix, the shared chrome names
    every product (Products menu + the sitemap footer) on every
    page, so a whole-document scan would ban the chrome itself,
    not the copy. The BANNED scans below read <main> only; the
    chrome's contents stay pinned exactly by
    test_nav_consistency."""
    return html.split('<main id="main">', 1)[1].split(
        "</main>", 1)[0].lower()


BANNED = ("trusted by", "testimonial", "our clients",
          "clients include", "satisfied clients",
          "businesses served", "starting at", "$",
          "our experts", "our team of", "cyberdogs", "offleash",
          "private security guard", "private investigation")

VERTICALS = {
    "/services/landlords-property-managers": (
        "Security for Landlords and Property Managers",
        ("cameras for common areas", "access control",
         "smart-lock", "between tenants", "tenant-data hygiene",
         "never inside a home")),
    "/services/churches": (
        "Security for Churches",
        ("Building security and cameras", "donation records",
         "member directory", "services and events",
         "Member-data basics")),
    "/services/small-medical-offices": (
        "IT and Security Basics for Small Medical Offices",
        ("HIPAA-aware", "Workstation hardening", "Access controls",
         "Backups", "Email security", "Staff training",
         "not HIPAA certified")),
}


# ------------------------------------------------------- item 11
@pytest.mark.parametrize("path", list(VERTICALS))
def test_vertical_pages_follow_detail_pattern(app_mod, path):
    name, phrases = VERTICALS[path]
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    body, flat = resp.text, _flat(resp.text)
    for section in ("What it is", "How an engagement runs",
                    "Who it is for", "What you walk away with",
                    "Areas served"):
        assert section in flat, (path, section)
    for phrase in phrases:
        assert phrase in flat, (path, phrase)
    # house pricing pattern, verbatim like the peers
    assert "estimate only" in flat, path
    assert "final quote is confirmed after the assessment" in flat, path
    assert "by appointment only" in flat.lower(), path
    assert "816-533-8418" in flat, path
    assert ('class="btn-link" href="/book">Book an appointment'
            in body), path
    # JSON-LD: business + this service, no street address
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>',
                  body, re.S)
    assert m, (path, "JSON-LD block present")
    graph = {g["@type"]: g for g in json.loads(m.group(1))["@graph"]}
    assert graph["Service"]["name"] == name, path
    assert graph["Service"]["url"] == (
        "https://sentinelsafeguard.net" + path), path
    assert "streetAddress" not in graph["ProfessionalService"]["address"]
    low = _main(body)
    for banned in BANNED:
        assert banned not in low, (path, banned)


def test_medical_page_claims_nothing_beyond_hipaa_aware(app_mod):
    body = _client(app_mod).get("/services/small-medical-offices").text
    flat, low = _flat(body), body.lower()
    # the strongest framing allowed, and the limits beside it
    assert "HIPAA-aware" in flat
    assert "Sentinel is not HIPAA certified" in flat
    assert "does not promise any compliance outcome" in flat
    for banned in ("hipaa certified", "hipaa compliant",
                   "compliance guarantee", "guarantee",
                   "certified compliance", "we ensure compliance",
                   "fully compliant"):
        if banned == "hipaa certified":
            # the only permitted occurrence is the denial itself
            assert low.count(banned) == low.count(
                "not hipaa certified"), banned
        else:
            assert banned not in low, banned


def test_verticals_on_services_index(app_mod):
    body = _client(app_mod).get("/services").text
    flat = _flat(body)
    assert 'id="built-for"' in body
    for path in VERTICALS:
        assert 'href="%s"' % path in body, path
    for phrase in ("Landlords &amp; property managers", "Churches",
                   "Small medical offices", "HIPAA-aware",
                   "no certification claimed"):
        assert phrase in flat, phrase
    # the index cross-links the data-protection page here too
    assert 'href="/protect-your-data"' in body


def test_verticals_crosslinked_from_who_we_protect(app_mod):
    body = _client(app_mod).get("/who-we-protect").text
    assert 'href="/services/landlords-property-managers"' in body
    assert 'href="/services/churches"' in body


def test_new_pages_in_sitemap_visitor_paths_and_nav_apps(app_mod):
    body = _client(app_mod).get("/sitemap.xml").text
    for path in list(VERTICALS) + ["/protect-your-data"]:
        assert ("https://sentinelsafeguard.net" + path) in body, path
        assert path in app_mod._SITEMAP_PATHS, path
        assert path in app_mod._VISITOR_PUBLIC_PATHS, path


# ------------------------------------------------------- item 16
def test_protect_page_renders_traced_claims(app_mod):
    resp = _client(app_mod).get("/protect-your-data")
    assert resp.status_code == 200
    body, flat = resp.text, _flat(resp.text)
    for section in ('id="backups"', 'id="access"', 'id="scores"',
                    'id="mail"', 'id="never"', 'id="scope"',
                    # ESTATE-SIMPLIFY-2026-11-02: this page also
                    # absorbed the self-check (/assessment) and the
                    # phishing training (/training/phishing) as
                    # in-page sections in the same merge
                    'id="self-check"', 'id="assess-form"',
                    'id="phishing-training"'):
        assert section in body, section
    for claim in (
        # backups: age-encrypted at creation, off-box copies,
        # fingerprint record, key not on the protected server
        "encrypted as it is created",
        "age encryption",
        "SHA-256 fingerprint",
        "pulled to storage off that server",
        "not kept on the server the backups protect",
        # least privilege + the gated, invite-only Command
        "its own dedicated user",
        "cannot be signed into",
        "owner-only and invite-only",
        "no public sign-up",
        "behind an access gate",
        # published scores — ESTATE-SIMPLIFY-2026-11-02: Audit
        # Scores moved into the /trust hub, so the framing link
        # now points at the in-page anchor on /trust
        'href="/trust#audit-scores"',
        "publishes the results",
        # self-hosted mail, kept — no automatic deletion timer
        "self-hosted",
        "Sentinel's own server",
        "does not run an automatic deletion timer",
        "Messages are kept",
        # the never list
        "never sold, rented, or traded",
        "no advertising trackers",
        "no third-party analytics",
        "fictional, made-up data only",
        "No real client information",
        # scope: companion to /privacy, paperwork governs work
        'href="/privacy"',
        'href="/how-it-works"',
        "Last updated: October 31, 2026.",
    ):
        assert claim in flat or claim in body, claim
    low = _main(body)
    for banned in BANNED + ("anonymous", "we collect nothing",
                            "no cookies"):
        assert banned not in low, banned


def test_protect_page_never_contradicts_privacy(app_mod):
    # The reconciliation pins: nothing on the new page may claim
    # an absence /privacy discloses, and the retention story must
    # match (kept until removed by hand, owner handles requests).
    body = _client(app_mod).get("/protect-your-data").text.lower()
    for banned in ("deleted after", "automatically deleted",
                   "auto-deleted", "30 days", "90 days",
                   "we delete", "retention policy deletes"):
        assert banned not in body, banned
    flat = _flat(_client(app_mod).get("/protect-your-data").text)
    assert "removed by hand" in flat
    assert "handled by the owner personally" in flat


def test_protect_page_in_footer_and_crosslinks(app_mod):
    client = _client(app_mod)
    # footer legal row, on the new page and on an old peer alike
    for path in ("/protect-your-data", "/privacy", "/services"):
        foot = client.get(path).text.split("<footer>", 1)[1]
        assert 'href="/protect-your-data"' in foot, path
    # cross-links in: /services index section + /about house block
    assert 'href="/protect-your-data"' in client.get("/about").text
