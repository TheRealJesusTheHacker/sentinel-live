"""FEATURE-WAVE-2026-11-09 (Site lane) pins — items 1, 2, 3,
20, 24, 25, 30, plus the owner's Friends/Family correction as
it applies to this lane's copy.

Item 1 — Instant First Step on both homepages: three plain
questions whose only output is the ELEVATION-F1 deep link
(/book?svc=<slug>, ES /es/reservar?svc=<slug>); slugs from the
price-book vocabulary only; the script makes no network calls
and stores nothing.
Item 2 — the scam checker: the estate's existing client-side
checker gains a Spanish twin page, the remote-access tell, the
wave's honest verdict wording, and the library-explainer +
booking closers. No server endpoint, no retention, by
construction and by grep.
Item 3 — the KC Cyber Weather strip under both heroes, filled
from /api/pulse (the widget's own public feed); the hero
weight budget (site-home.css + home.js + the mark) stays
inside 64 KiB, measured exactly.
Item 20 — the scam archive by type: classification derived
from the published columns' own content; drafts (the W45
draft included) can never appear; ES index is honest that the
columns are English.
Item 24 — We Work While You Sleep: only the cadences from the
estate's own records; the wave's public status page linked;
no invented figures.
Item 25 — Password-Health Checkup: NO password field anywhere
(the hard rule), stateless and client-side, guidance register
(no score).
Item 30 — the breach explainer: no lookup, no email field at
all, the two verified free routes named and linked.
Correction — no copy in this lane promises or defaults anyone
into Family/Friends status.
"""
import importlib.util
import json
import re
import shutil
import subprocess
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
        "feeds_fw", tmp / "feeds.py")
    feeds_mod = importlib.util.module_from_spec(feeds_spec)
    sys.modules["feeds_fw"] = feeds_mod
    feeds_spec.loader.exec_module(feeds_mod)
    spec = importlib.util.spec_from_file_location(name, tmp / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-feature-wave")
    return _load_app(tmp, "sl_app_feature_wave")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(text.split())


GLOBAL_CSP = (
    "default-src 'none'; script-src 'self' "
    "https://challenges.cloudflare.com; style-src 'self'; "
    "img-src 'self' data: https://server.arcgisonline.com; "
    "font-src 'self'; connect-src 'self' "
    "https://challenges.cloudflare.com; "
    "frame-src https://challenges.cloudflare.com; "
    "frame-ancestors 'none'; object-src 'none'; base-uri 'self'; "
    "form-action 'self'; worker-src 'self'; manifest-src 'self'; "
    "media-src 'self'")


# ------------------------------------------------------- item 1
def test_first_step_on_both_homepages(app_mod):
    client = _client(app_mod)
    home = client.get("/").text
    for marker in ('id="fs-problem"', 'id="fs-device"',
                   'id="fs-urgency"', 'id="fs-go"',
                   "/static/js/first-step.js?v=20261109-1",
                   'href="/book"'):
        assert marker in home, marker
    es = client.get("/es")
    assert es.status_code == 200
    for marker in ('id="fs-problem"', 'id="fs-device"',
                   'id="fs-urgency"', 'id="fs-go"',
                   "/static/js/first-step.js?v=20261109-1",
                   'href="/es/reservar"'):
        assert marker in es.text, marker


def test_first_step_script_is_state_only(app_mod):
    js = (SRC / "static" / "js" / "first-step.js").read_text(
        encoding="utf-8")
    for token in ("fetch(", "XMLHttpRequest", "sendBeacon",
                  "localStorage", "sessionStorage",
                  "document.cookie", "/api/"):
        assert token not in js, token
    # the F1 contract: svc slug is the ONLY state it builds
    assert "?svc=" in js and "encodeURIComponent" in js
    # every slug the mapping can emit is in the server's own
    # price-book vocabulary (ESTIMATOR_PREFILL_BY_SLUG)
    slugs = set(re.findall(r'"([a-z0-9-]+)"\s*(?=[,}])', js))
    mapped = set(re.findall(r':\s*"([a-z0-9-]+)"', js))
    vocab = set(app_mod.ESTIMATOR_PREFILL_BY_SLUG)
    assert mapped <= vocab, mapped - vocab
    assert slugs  # the option values were found too


def test_first_step_deep_link_prefills_booking(app_mod):
    client = _client(app_mod)
    r = client.get("/book?svc=virus-malware-removal")
    assert r.status_code == 200
    assert 'id="est-prefill"' in r.text
    assert "Virus &amp; Malware Removal" in r.text
    r = client.get("/es/reservar?svc=incident-response")
    assert r.status_code == 200
    assert 'id="est-prefill"' in r.text


# ------------------------------------------------------- item 2
def test_scam_check_es_twin(app_mod):
    client = _client(app_mod)
    r = client.get("/es/es-una-estafa")
    assert r.status_code == 200
    flat = _flat(r.text)
    assert 'id="sk-text"' in r.text and 'id="sk-check"' in r.text
    assert "nunca se envía a Sentinel" in flat
    assert "nunca se guarda" in flat
    # the explainer link (+ the booking CTA) close the page
    assert 'href="/es/biblioteca/tech-support-scams"' in r.text
    assert 'href="/es/reservar"' in r.text
    # the switcher points back at the EN hub section exactly
    assert 'href="/tools#scam-check"' in r.text
    # no POST endpoint exists behind the twin either
    resp = client.post("/es/es-una-estafa", json={"text": "x"})
    assert resp.status_code in (404, 405)


def test_scam_check_en_hub_gains_closers(app_mod):
    page = _client(app_mod).get("/tools").text
    start = page.index('id="scam-check"')
    body = page[start:page.index('id="domain-check"', start)]
    assert 'href="/library/tech-support-scams"' in body
    assert 'href="/book"' in body
    # the eighth tell is explained on the page
    assert "Remote-access ask" in _flat(body)
    assert "AnyDesk" in body


def test_scam_check_verdict_wording_is_honest(app_mod):
    js = (SRC / "static" / "js" / "scam-check.js").read_text(
        encoding="utf-8")
    assert "shows signs of a scam" in js
    assert "No scam signs found in what you pasted" in js
    assert "muestra señales de una estafa" in js
    for banned in ("this is safe", "is safe.", "AI-powered",
                   "powered by AI"):
        assert banned not in js, banned
    assert 'key: "remote"' in js


# ------------------------------------------------------- item 3
def test_kc_weather_strip_on_both_homepages(app_mod):
    client = _client(app_mod)
    home = client.get("/").text
    assert 'class="kcw-strip"' in home
    assert 'id="kcw-line"' in home
    assert 'href="/kc-cyber-weather"' in home
    # the strip sits directly under the hero, before the
    # proof strip — composition, not hero bloat
    assert home.index('class="kcw-strip"') < \
        home.index('class="proof-strip"')
    es = client.get("/es").text
    assert 'id="kcw-line"' in es and 'id="clima-cibernetico"' in es
    # both fills read the widget's own public feed
    for rel in ("static/js/home.js", "static/js/hero-attacks.js"):
        js = (SRC / rel).read_text(encoding="utf-8")
        assert "/api/pulse" in js and "kcw-line" in js, rel


def test_hero_weight_budget_still_holds():
    total = 0
    for rel in ("static/site-home.css", "static/js/home.js",
                "site/assets/sentinel-safeguard-mark.jpg"):
        total += (SRC / rel).stat().st_size
    # DISCORD-FOOTER-2026-12-02: site-home.css gained the
    # labeled Discord pill rules (+343 bytes) — exact figure
    # re-pinned; the 64 KB cap below is unchanged and holds.
    # DISCORD-FOOTER-RESTYLE-2026-12-03: the pill rules were
    # replaced by the smaller captioned-icon rules (-26 bytes)
    # — exact figure re-pinned; the cap is unchanged and holds.
    assert total == 63959, total
    assert total <= 64 * 1024, total


# ------------------------------------------------------ item 20
def _write_news(mod, d, slug, **kw):
    item = {"slug": slug, "date": "2026-11-02",
            "tag": "Threat Watch", "title": "Title " + slug,
            "summary": "Summary " + slug, "body": "Body " + slug,
            "state": "published", "scope": "Kansas City",
            "sourceName": "", "sourceUrl": "",
            "updatedAt": "2026-11-02T12:00:00+00:00"}
    item.update(kw)
    (d / (slug + ".json")).write_text(json.dumps(item),
                                      encoding="utf-8")
    return item


@pytest.fixture()
def news_dir(app_mod, tmp_path):
    d = tmp_path / "news-fw"
    d.mkdir()
    app_mod._NEWS_DIR = d
    app_mod._news_cache = {"key": None, "items": []}
    return d


def test_scam_classifier_derives_from_content(app_mod):
    base = {"title": "", "summary": "", "body_text": ""}
    cases = [
        ({"title": "Scam of the Week: Gift-card drain calls"},
         "gift-card"),
        ({"title": "Scam of the Week: The pop-up that wants "
                   "remote access"}, "tech-support"),
        ({"title": "Scam of the Week: The invoice with new "
                   "bank details"}, "invoice-ach"),
        ({"title": "Scam of the Week: A wallet, a seed phrase, "
                   "a goodbye"}, "crypto"),
        ({"title": "Scam of the Week: The spoofed sign-in page"},
         "phishing"),
        ({"title": "Scam of the Week: Tow trucks at the curb"},
         "other"),
    ]
    for over, want in cases:
        item = dict(base)
        item.update(over)
        assert app_mod._scam_type_of(item) == want, over


def test_scam_archive_index_and_types(app_mod, news_dir):
    _write_news(app_mod, news_dir, "sotw-gift",
                title="Scam of the Week: Gift-card drain calls",
                date="2026-11-02")
    _write_news(app_mod, news_dir, "sotw-pop",
                title="Scam of the Week: The pop-up that wants "
                      "remote access", date="2026-10-26")
    _write_news(app_mod, news_dir, "sotw-w45-draft",
                title="Scam of the Week: W45 unpublished draft",
                state="draft")
    _write_news(app_mod, news_dir, "plain-alert",
                title="Kansas City police warn about tow scams")
    client = _client(app_mod)
    idx = client.get("/scam-archive")
    assert idx.status_code == 200
    for slug in ("tech-support", "gift-card", "invoice-ach",
                 "phishing", "crypto", "other"):
        assert "/scam-archive/" + slug in idx.text, slug
    gift = client.get("/scam-archive/gift-card")
    assert "Gift-card drain calls" in gift.text
    assert "remote access" not in gift.text
    tech = client.get("/scam-archive/tech-support")
    assert "remote access" in tech.text
    # the W45 draft appears NOWHERE (index + every shelf)
    for path in ("/scam-archive", "/es/archivo-de-estafas",
                 "/scam-archive/other",
                 "/es/archivo-de-estafas/other"):
        assert "W45 unpublished draft" not in \
            client.get(path).text, path
    # a non-series published item never reaches the index
    assert "tow scams" not in idx.text
    # unknown type is a plain 404
    assert client.get("/scam-archive/nope").status_code == 404
    assert client.get(
        "/es/archivo-de-estafas/nope").status_code == 404


def test_scam_archive_es_language_honesty(app_mod, news_dir):
    _write_news(app_mod, news_dir, "sotw-gift",
                title="Scam of the Week: Gift-card drain calls")
    client = _client(app_mod)
    idx = client.get("/es/archivo-de-estafas")
    assert idx.status_code == 200
    assert "se publican en inglés" in _flat(idx.text)
    gift = client.get("/es/archivo-de-estafas/gift-card")
    assert "Gift-card drain calls" in gift.text
    assert "(en inglés)" in _flat(gift.text)


def test_scam_archive_empty_state_is_honest(app_mod, news_dir):
    client = _client(app_mod)
    idx = client.get("/scam-archive")
    assert idx.status_code == 200
    assert "honestly empty" in _flat(idx.text)
    shelf = client.get("/scam-archive/crypto")
    assert "No published column on this shelf yet" in \
        _flat(shelf.text)


# ------------------------------------------------------ item 24
def test_while_you_sleep_pages(app_mod):
    client = _client(app_mod)
    en = client.get("/while-you-sleep")
    assert en.status_code == 200
    flat = _flat(en.text)
    for fact in ("every ten minutes", "twenty-minute",
                 "restore", "audio brief", "parity probe",
                 "estate-health collector"):
        assert fact in flat, fact
    # Re-pinned 2026-11-09: the page links the wave's PUBLIC status
    # page (/system-status); the gated operator /status (403 to the
    # public) is deliberately NOT the target. Assertion not weakened —
    # it still pins the exact href present on the page.
    assert 'href="/system-status"' in en.text
    # no invented figures: no uptime percentage, no SLA number
    assert not re.search(r"\b\d{2}(\.\d+)?%", en.text)
    assert "SLA" not in flat
    es = client.get("/es/mientras-duermes")
    assert es.status_code == 200
    esflat = _flat(es.text)
    assert "cada diez minutos" in esflat
    assert "veinte minutos" in esflat
    # ES twin of the same re-pin: the public /es/estado-del-sistema,
    # not the gated operator /status.
    assert 'href="/es/estado-del-sistema"' in es.text


# ------------------------------------------------------ item 25
def test_password_checkup_pages(app_mod):
    client = _client(app_mod)
    for path, rule in (("/password-checkup",
                        "never asks for a password"),
                       ("/es/revision-de-contrasenas",
                        "nunca pide una contraseña")):
        r = client.get(path)
        assert r.status_code == 200, path
        # THE HARD RULE: no password field, no email field, no
        # text field of any kind in the tool — radios only
        assert 'type="password"' not in r.text, path
        assert 'name="password"' not in r.text, path
        assert 'type="text"' not in r.text, path
        assert 'type="email"' not in r.text, path
        assert rule in _flat(r.text), path
        for name in ("pw-reuse", "pw-manager", "pw-written",
                     "pw-mfa", "pw-passkey"):
            assert 'name="%s"' % name in r.text, (path, name)
        # guidance register: the tool itself hands out no score
        assert "your score" not in _flat(r.text).lower(), path
    js = (SRC / "static" / "js" / "password-checkup.js").read_text(
        encoding="utf-8")
    for token in ("fetch(", "XMLHttpRequest", "sendBeacon",
                  "localStorage", "document.cookie", "/api/"):
        assert token not in js, token
    # the fixes align with the library explainers they cite
    en = client.get("/password-checkup").text
    assert "/library/password-managers-explained" in en
    assert "/library/passkeys-explained" in en


# ------------------------------------------------------ item 30
def test_email_breach_pages(app_mod):
    client = _client(app_mod)
    en = client.get("/email-in-a-breach")
    assert en.status_code == 200
    flat = _flat(en.text)
    assert "not proof" in flat.lower()
    assert "there is no email field on it at all" in flat
    assert 'href="https://haveibeenpwned.com"' in en.text
    assert 'href="https://monitor.mozilla.org"' in en.text
    # NO field of any kind on the page's own sections
    body = en.text[en.text.index("pagehead"):]
    assert "<input" not in body and "<textarea" not in body
    # no invented breach statistics
    assert not re.search(r"\b\d+(\.\d+)? (billion|million) "
                         r"(records|accounts|people)", flat)
    es = client.get("/es/correo-en-una-filtracion")
    assert es.status_code == 200
    assert "No es prueba" in _flat(es.text)
    assert 'href="https://haveibeenpwned.com"' in es.text


# --------------------------------------- correction + CSP sweep
def test_lane_copy_never_promises_friends_status():
    mine = ["templates/scam_archive.html",
            "templates/scam_archive_es.html",
            "templates/scam_type.html",
            "templates/scam_type_es.html",
            "templates/while_you_sleep.html",
            "templates/while_you_sleep_es.html",
            "templates/password_checkup.html",
            "templates/password_checkup_es.html",
            "templates/email_breach.html",
            "templates/email_breach_es.html",
            "templates/es_scam_check.html",
            "static/js/first-step.js",
            "static/js/password-checkup.js"]
    for rel in mine:
        text = (SRC / rel).read_text(encoding="utf-8")
        assert "Friends" not in text, rel
        assert "Family" not in text, rel


def test_new_surfaces_carry_the_global_csp(app_mod):
    client = _client(app_mod)
    for path in ("/scam-archive", "/scam-archive/gift-card",
                 "/es/archivo-de-estafas",
                 "/es/archivo-de-estafas/crypto",
                 "/while-you-sleep", "/es/mientras-duermes",
                 "/password-checkup",
                 "/es/revision-de-contrasenas",
                 "/email-in-a-breach",
                 "/es/correo-en-una-filtracion",
                 "/es/es-una-estafa", "/es", "/"):
        r = client.get(path)
        assert r.status_code == 200, path
        assert r.headers["content-security-policy"] == \
            GLOBAL_CSP, path


def test_node_rehearsal_battery():
    node = shutil.which("node")
    if not node:
        pytest.skip("node is not installed on this host (the "
                    "rehearsal pattern's own skip)")
    out = subprocess.run(
        [node, str(SRC / "tests" / "feature_wave_rehearsal.js")],
        capture_output=True, text=True, timeout=120)
    assert out.returncode == 0, out.stdout + out.stderr
    assert "REHEARSAL OK" in out.stdout
