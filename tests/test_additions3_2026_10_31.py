"""Estate additions wave 3 pins (ADDITIONS3-2026-10-31, owner order).

Item 9 — the "Is this a scam?" checker at /scam-check, a sibling
of /breach-check: the visitor pastes a suspicious message and gets
a banded plain-English read (strong scam signals / some warning
signs / nothing flagged — never a fake-precision percentage), the
specific tells identified, and their own message rendered back
with the flagged phrases highlighted. ALL analysis runs in the
browser: the pasted text is never transmitted or stored, the
checker's script makes no network calls at all (grepped, in the
self-check's pin style), there is no POST endpoint behind the
page, and results are built with textContent/createElement only.
The page states the privacy promise and the honesty caveat (no
checker can bless a message as safe) in plain words, and closes
softly at the 10-Minute Self-Check and Sentinel Academy.

Item 10 — Account Recovery joins /services in the established
pattern (index section + its own detail page like the other
canonical services): recovery runs through each provider's own
process, timelines and outcomes cannot be promised, and what
Sentinel does is work the process with the client and then harden
(password manager, MFA, recovery codes stored safely, session
review). Pricing follows the house pattern exactly: estimate
only, final quote confirmed after the assessment, in writing.

Item 17 — the Monthly Security Clinic at /clinic, PREPARATION
ONLY: a free monthly hour for Kansas City residents and small
businesses, with the first date shown exactly as "to be
announced" (no date is invented anywhere on the page). The
interest form is the site's existing contact form replicated —
same fields, same Turnstile widget, same contact.js, same
/api/contact endpoint — with the subject pre-marked as clinic
interest. No new endpoint, no new store, no handler change.

Nav: the canonical set grows 24 -> 26 (Scam Check + Security
Clinic after Audit Scores); the pins live in
tests/test_nav_consistency.py and tests/test_design_pass.py.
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
    tmp = tmp_path_factory.mktemp("sl-additions3")
    return _load_app(tmp, "sl_app_additions3")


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
          "businesses served", "starting at", "$", "guarantee",
          "our experts", "our team of", "cyberdogs", "offleash",
          "private security guard", "private investigation")


# ------------------------------------------------------ item 9: scam
def test_scam_check_page_structure_and_promises(app_mod):
    # ESTATE-SIMPLIFY-2026-11-02: /scam-check was retired into the
    # /tools hub — the retired URL 301s to the in-page section and
    # every pin below now runs against that section of /tools
    # (sliced hub-section to hub-section, so the specificity is
    # the same as when it was a standalone page).
    client = _client(app_mod)
    redir = client.get("/scam-check", follow_redirects=False)
    assert redir.status_code == 301
    assert redir.headers["location"] == "/tools#scam-check"
    resp = client.get("/tools")
    assert resp.status_code == 200
    page = resp.text
    start = page.index('id="scam-check"')
    body = page[start:page.index('id="domain-check"', start)]
    flat = _flat(body)
    # the checker: a paste box and a button — NOT a form; nothing
    # in this section can submit anything anywhere
    assert "<form" not in body
    assert 'id="sk-text"' in body and "<textarea" in body
    assert 'id="sk-check"' in body and 'type="button"' in body
    assert "<noscript>" in body
    # the privacy promise, in plain words
    assert "Your text never leaves this page." in flat
    assert "never sent to Sentinel" in flat
    assert "never stored" in flat
    assert "makes no network calls at all" in flat
    # the results scaffolding: band, tells list, highlighted copy
    assert 'id="sk-results" hidden' in body
    assert 'id="sk-band"' in body
    assert 'id="sk-tells"' in body
    assert 'id="sk-copy"' in body
    # the honesty caveat: no checker can bless a message as safe
    assert "can bless a message as safe" in flat
    # the seven tells, explained on the page itself
    for tell in ("Urgency pressure", "gift card, crypto, or wire",
                 "Look-alike sender", "Too good to be true",
                 "Authority used as pressure",
                 "Unexpected links and attachments",
                 "Secrecy demands"):
        assert tell in flat, tell
    # the soft CTA: self-check + Academy, nothing sold — the
    # self-check itself moved into /protect-your-data in the same
    # simplification, so the CTA now points at its hub anchor
    assert 'href="/protect-your-data#self-check"' in body
    assert "10-Minute Self-Check" in flat
    assert "https://academy.sentinelsafeguard.net" in body
    # the hub page's script is external (strict CSP) and versioned
    # (page-level: hub scripts load at the end of /tools)
    # FEATURE-WAVE-2026-11-09 (Item 2): the checker script was
    # extended (Spanish rule set + remote-access tell + the
    # wave's verdict wording), so the version pin moves with it.
    assert "/static/js/scam-check.js?v=20261109-1" in page
    # the hub's own nav entry carries the active marker now
    assert 'href="/tools" class="active"' in page
    # (body here is the sliced scam-check SECTION of /tools —
    # already chrome-free, so the scan keeps the raw fragment;
    # the _main scoping applies to the whole-page scans below.)
    low = body.lower()
    for banned in BANNED:
        assert banned not in low, banned


def test_scam_check_script_is_local_only_and_safe(app_mod):
    js = (SRC / "static" / "js" / "scam-check.js").read_text(
        encoding="utf-8")
    # no network calls of any kind — the self-check's grep pin
    for token in ("fetch(", "XMLHttpRequest", "sendBeacon",
                  "WebSocket", "EventSource", "/api/", "import(",
                  "navigator.send", "axios"):
        assert token not in js, token
    # no HTML sink anywhere: user text is data, never markup
    assert "innerHTML" not in js
    assert "outerHTML" not in js
    assert "document.write" not in js
    # results and highlights are built with safe DOM APIs
    assert "textContent" in js
    assert 'createElement("mark")' in js
    assert "createTextNode" in js
    # all seven tell categories are implemented
    for key in ("urgency", "payment", "lookalike", "toogood",
                "authority", "links", "secrecy"):
        assert 'key: "%s"' % key in js, key
    # the read is banded plain language — three bands, and no
    # percentage is ever computed or shown.
    # FEATURE-WAVE-2026-11-09 (Item 2): the bands now use the
    # wave's honest verdict register — "shows signs of a scam"
    # / "no scam signs found in what you pasted", never "safe".
    for band in ("shows signs of a scam",
                 "shows some signs of a scam",
                 "No scam signs found in what you pasted"):
        assert band in js, band
    assert "%" not in js.replace("%%", "")


def test_scam_check_has_no_post_endpoint(app_mod):
    client = _client(app_mod)
    resp = client.post("/scam-check", json={"text": "urgent"})
    assert resp.status_code in (404, 405)
    src = (SRC / "app.py").read_text(encoding="utf-8")
    assert '"/api/scam' not in src and "/api/clinic" not in src


# --------------------------------------------- item 10: account recovery
def test_account_recovery_on_services_index(app_mod):
    body = _client(app_mod).get("/services").text
    flat = _flat(body)
    assert 'id="account-recovery"' in body
    # the offering's own words, verbatim
    assert ("Locked out or hacked? We recover your accounts and "
            "harden them so it doesn't happen again.") in flat
    # honest scope + the hardening set, on the index too
    assert "each provider's own process" in flat
    assert "password manager" in flat
    assert "multi-factor authentication" in flat
    assert "recovery codes stored safely" in flat
    assert "session review" in flat
    # detail page + booking CTA, like its peers
    assert 'href="/services/account-recovery"' in body
    section = body[body.index('id="account-recovery"'):]
    section = section[:section.index("</section>")]
    assert 'href="/book"' in section


def test_account_recovery_detail_page(app_mod):
    resp = _client(app_mod).get("/services/account-recovery")
    assert resp.status_code == 200
    body, flat = resp.text, _flat(resp.text)
    for section in ("What it is", "How an engagement runs",
                    "Who it is for", "What you walk away with",
                    "Areas served"):
        assert section in flat, section
    # honest scope: the provider's process decides; nothing promised
    assert "recovery runs through each provider's own process" in flat
    assert "Sentinel cannot promise either" in flat
    # the hardening set, named in the engagement steps
    assert "password manager" in flat
    assert "multi-factor authentication" in flat
    assert "recovery codes" in flat
    assert "session review" in flat
    # house pricing pattern, verbatim like its peers
    assert "estimate only" in flat
    assert "final quote is confirmed after the assessment" in flat
    assert "by appointment only" in flat.lower()
    assert "816-533-8418" in flat
    # MORE-CONTENT-2026-11-09 (item B7a): the CTA deep-links to
    # the booking page with this service pre-selected.
    assert ('class="btn-link" href="/book?svc=account-recovery">'
            'Book an appointment' in body)
    # JSON-LD: business + this service, no street address
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>',
                  body, re.S)
    assert m, "JSON-LD block present"
    graph = {g["@type"]: g for g in json.loads(m.group(1))["@graph"]}
    assert graph["Service"]["name"] == "Account Recovery"
    assert "streetAddress" not in graph["ProfessionalService"]["address"]
    low = _main(body)
    for banned in BANNED:
        assert banned not in low, banned


# ---------------------------------------------------- item 17: clinic
def test_clinic_page_preparation_only(app_mod):
    resp = _client(app_mod).get("/clinic")
    assert resp.status_code == 200
    body, flat = resp.text, _flat(resp.text)
    # what it is: a free monthly hour for KC residents + businesses
    assert "free monthly hour" in flat
    assert "Kansas City residents and small businesses" in flat
    # the first date, exactly as specified — and no date invented
    assert "First clinic date: to be announced." in flat
    assert "to be announced" in flat
    assert not re.search(r"\b(January|February|March|April|May|June|"
                         r"July|August|September|October|November|"
                         r"December) \d", flat)
    # what to bring + ground rules in plain language
    assert "What to bring" in flat
    assert "General guidance only." in flat
    assert "No account access, ever." in flat
    assert "Nothing private gets shared in the room." in flat
    assert 'href="/clinic" class="active"' in body
    low = _main(body)
    for banned in BANNED:
        assert banned not in low, banned


def test_clinic_form_is_the_existing_contact_machinery(app_mod):
    body = _client(app_mod).get("/clinic").text
    # the existing form, replicated field-for-field (the contact
    # page's own markup is the pattern; ids are how contact.js
    # finds them), Turnstile widget and all
    assert '<form class="contact-form" id="contact-form">' in body
    for field in ('id="cf-name"', 'id="cf-email"', 'id="cf-subject"',
                  'id="cf-service"', 'id="cf-pref-date"',
                  'id="cf-pref-window"', 'id="cf-message"',
                  'id="cf-submit"', 'id="cf-status"'):
        assert field in body, field
    # F-02 (2026-11-08): the widget markup renders only while
    # turnstile_enabled — this fixture's config leaves Turnstile
    # disabled, so the sitekey is absent by design; the enabled
    # shape is pinned in tests/test_f02_turnstile_gating_2026_11_08.py.
    assert body.count(
        'data-sitekey="0x4AAAAAAFuAUo_GmKdNKvjF"') == 0
    # the submission is marked as clinic interest in the subject —
    # the field the existing pattern supports for exactly this
    assert 'value="Monthly Security Clinic — interest"' in body
    # driven by the existing script against the existing endpoint
    assert "/static/js/contact.js?v=20261031-1" in body
    contact_js = (SRC / "static" / "js" / "contact.js").read_text(
        encoding="utf-8")
    assert "fetch('/api/contact'" in contact_js
    # and there is no clinic-specific plumbing anywhere
    src = (SRC / "app.py").read_text(encoding="utf-8")
    assert "/api/clinic" not in src
    assert "clinic_rsvp" not in src and "clinic-rsvp" not in src


def test_new_pages_in_sitemap_and_visitor_paths(app_mod):
    body = _client(app_mod).get("/sitemap.xml").text
    for path in ("/clinic", "/services/account-recovery"):
        assert ("https://sentinelsafeguard.net" + path) in body, path
        assert path in app_mod._SITEMAP_PATHS, path
        assert path in app_mod._VISITOR_PUBLIC_PATHS, path
    # ESTATE-SIMPLIFY-2026-11-02: /scam-check retired into its hub
    # /tools#scam-check — out of the sitemap (and the served body),
    # the hub listed in both sets instead, and the retired URL
    # itself 301s to the hub anchor.
    assert "/scam-check" not in app_mod._SITEMAP_PATHS
    assert "https://sentinelsafeguard.net/scam-check" not in body
    assert "/tools" in app_mod._SITEMAP_PATHS
    assert "/tools" in app_mod._VISITOR_PUBLIC_PATHS
    assert "https://sentinelsafeguard.net/tools" in body
    resp = _client(app_mod).get("/scam-check", follow_redirects=False)
    assert resp.status_code == 301
    assert resp.headers["location"] == "/tools#scam-check"
