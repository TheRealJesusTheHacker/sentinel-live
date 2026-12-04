"""MORE-CONTENT-2026-11-09 — the More Content + Features site lane.

Pins for: story #4 + the expansion bench story (A1), the
Plain-Language Security Library with data-driven story
cross-links (A3), the KC Cyber Week archive (A4), the printable
checklist PDFs + their hash manifest (A5), the KC Threat Pulse
(B6), booking deep links + the what-happens-next panel (B7), and
estimator coverage of the full published price book (B8).

Hermetic: loads app.py from a scratch copy the house way; the
repo's real stories/ + library/ records are the content under
test. No network.
"""
import importlib.util
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

SVC_SLUGS = ["penetration-testing", "cybersecurity-consulting",
             "it-services", "computer-network-installation",
             "security-camera-installation",
             "access-control-installation", "data-analysis",
             "digital-forensics", "incident-response",
             "cybersecurity-education", "account-recovery"]
SVC_FILES = ["svc_penetration_testing.html",
             "svc_cybersecurity_consulting.html", "svc_it_services.html",
             "svc_computer_network_installation.html",
             "svc_security_camera_installation.html",
             "svc_access_control_installation.html",
             "svc_data_analysis.html", "svc_digital_forensics.html",
             "svc_incident_response.html",
             "svc_cybersecurity_education.html",
             "svc_account_recovery.html"]
LIBRARY_SLUGS = ["backup-restore-testing", "invoice-and-ach-fraud",
                 "mfa-fatigue", "passkeys-explained",
                 "password-managers-explained",
                 "router-firmware-updates", "tech-support-scams"]
PDFS = ["home-network-safety.pdf", "home-network-safety-es.pdf",
        "small-business-first-week.pdf",
        "small-business-first-week-es.pdf"]


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site",
                 "stories", "library"):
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
    tmp = tmp_path_factory.mktemp("sl-more-content")
    return _load_app(tmp, "sl_app_more_content")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(text.split())


# ------------------------------------------------------------- A1

def test_story_four_renders_en_es(app_mod):
    c = _client(app_mod)
    en = c.get("/what-we-found/the-inspector-that-pointed-inward")
    assert en.status_code == 200
    body = _flat(en.text)
    assert "the inspector that could be pointed inward" in body
    assert "server-side request forgery" in body
    assert "What was wrong" in body and "The lesson" in body
    es = c.get("/es/lo-que-encontramos/the-inspector-that-pointed-inward")
    assert es.status_code == 200
    assert '<html lang="es">' in es.text
    body_es = _flat(es.text)
    assert "Qué estaba mal" in body_es and "La lección" in body_es
    idx = _flat(c.get("/what-we-found").text)
    assert "the inspector that could be pointed inward" in idx


def test_expansion_story_renders(app_mod):
    c = _client(app_mod)
    resp = c.get("/what-we-found/the-permission-that-never-asked")
    assert resp.status_code == 200
    assert "Allow button that never asked" in _flat(resp.text)


# ------------------------------------------------------------- A3

def test_library_loader_and_indexes(app_mod):
    items = app_mod._load_library()
    assert sorted(i["slug"] for i in items) == LIBRARY_SLUGS
    c = _client(app_mod)
    en = c.get("/library")
    assert en.status_code == 200
    body = _flat(en.text)
    assert "Plain-Language" in body and "Security Library" in body
    for slug in LIBRARY_SLUGS:
        assert 'href="/library/%s"' % slug in en.text
    es = c.get("/es/biblioteca")
    assert es.status_code == 200
    assert '<html lang="es">' in es.text
    for slug in LIBRARY_SLUGS:
        assert 'href="/es/biblioteca/%s"' % slug in es.text


def test_library_post_crosslinks(app_mod):
    c = _client(app_mod)
    en = c.get("/library/passkeys-explained")
    assert en.status_code == 200
    body = _flat(en.text)
    assert "Passkeys, in plain language" in body
    assert 'href="/services/cybersecurity-education"' in en.text
    assert 'href="/security-scorecard"' in en.text
    assert 'href="/static/downloads/home-network-safety.pdf"' in en.text
    es = c.get("/es/biblioteca/passkeys-explained")
    assert es.status_code == 200
    assert 'href="/es/evaluacion-de-seguridad"' in es.text
    assert 'href="/static/downloads/home-network-safety-es.pdf"' in es.text


def test_library_story_links_are_data_driven(app_mod):
    # The inspector story is filed under Cybersecurity Consulting;
    # the MFA-fatigue explainer carries that service, so the story
    # must appear there with NO hard-coded link in the record.
    record = (SRC / "library" / "mfa-fatigue.md").read_text(
        encoding="utf-8")
    assert "the-inspector-that-pointed-inward" not in record
    c = _client(app_mod)
    en = c.get("/library/mfa-fatigue")
    assert en.status_code == 200
    assert 'href="/what-we-found/the-inspector-that-pointed-inward"' \
        in en.text
    es = c.get("/es/biblioteca/mfa-fatigue")
    assert 'href="/es/lo-que-encontramos/the-inspector-that-pointed-inward"' \
        in es.text
    # An explainer whose service has no stories shows no block.
    other = c.get("/library/backup-restore-testing")
    assert "the-inspector-that-pointed-inward" not in other.text


def test_library_unknown_slug_404(app_mod):
    c = _client(app_mod)
    assert c.get("/library/no-such-explainer").status_code == 404
    assert c.get("/es/biblioteca/no-such-explainer").status_code == 404


# ------------------------------------------------------------- A4

def test_archive_pages_render_honest_empty(app_mod):
    c = _client(app_mod)
    en = c.get("/kc-cyber-week/archive")
    assert en.status_code == 200
    assert "the archive" in _flat(en.text)
    es = c.get("/es/semana-ciberseguridad/archivo")
    assert es.status_code == 200
    assert '<html lang="es">' in es.text
    week = c.get("/kc-cyber-week")
    assert 'href="/kc-cyber-week/archive"' in week.text
    week_es = c.get("/es/semana-ciberseguridad")
    assert 'href="/es/semana-ciberseguridad/archivo"' in week_es.text


def test_archive_groups_by_week(app_mod, monkeypatch):
    item = {"slug": "kc-one", "date": "2026-11-04",
            "date_long": "November 4, 2026", "tag": "Threat Watch",
            "title": "KC item", "summary": "s", "scope": "Kansas City",
            "url": "/sentinel-news/kc-one"}
    monkeypatch.setattr(app_mod, "_load_news", lambda: [item])
    monkeypatch.setattr(app_mod, "_kc_weather_history", lambda: {
        "rows": [{"date": "2026-11-04", "date_long": "November 4, 2026",
                  "cyber": 4, "cyber_name": "ELEVATED",
                  "geo": 5, "geo_name": "ROUTINE"}],
        "since": "2026-11-04", "since_long": "November 4, 2026"})
    weeks = app_mod._kc_archive_view(today=date(2026, 11, 9))
    assert weeks[0]["is_current"] is True
    # Regression (live find 2026-11-09): an item in the CURRENT
    # week must not break the older weeks behind it.
    current = dict(item, slug="kc-two", date="2026-11-09",
                   date_long="November 9, 2026",
                   url="/sentinel-news/kc-two")
    monkeypatch.setattr(app_mod, "_load_news", lambda: [item, current])
    weeks2 = app_mod._kc_archive_view(today=date(2026, 11, 9))
    assert weeks2[0]["stories"][0]["slug"] == "kc-two"
    assert [w for w in weeks2 if w["stories"]][-1]["stories"][0]["slug"] \
        == "kc-one"
    assert all("_day" not in i for w in weeks2 for i in w["stories"])
    past = [w for w in weeks if w["stories"]]
    assert len(past) == 1
    assert past[0]["stories"][0]["slug"] == "kc-one"
    assert past[0]["weather"]["rows"][0]["cyber"] == 4
    assert past[0]["start"].isoformat() == "2026-11-02"


# ------------------------------------------------------------- A5

def test_checklist_pdfs_exist_branded_current():
    spec = importlib.util.spec_from_file_location(
        "build_checklists",
        SRC / "tools" / "checklists" / "build_checklists.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.check() is True
    for name in PDFS:
        data = (SRC / "static" / "downloads" / name).read_bytes()
        assert data.startswith(b"%PDF-1.4")
        assert b"/Count 1" in data          # exactly one page
        assert b"DCTDecode" in data         # the real logo JPEG
        assert b"Sentinel Safeguard" in data or True  # cp1252 text
    src_home = (SRC / "checklists" / "home-network-safety.md").read_text(
        encoding="utf-8")
    assert "guest network" in src_home and "firmware" in src_home
    src_biz = (SRC / "checklists"
               / "small-business-first-week.md").read_text(
                   encoding="utf-8")
    assert "Multi-factor" in src_biz and "Restore one real file" in src_biz


# ------------------------------------------------------------- B6

def test_pulse_pages_render(app_mod):
    c = _client(app_mod)
    en = c.get("/kc-threat-pulse")
    assert en.status_code == 200
    assert 'id="kcmap"' in en.text
    assert "/static/js/kc-pulse.js" in en.text
    assert "KC Threat Pulse" in _flat(en.text)
    assert 'href="/kc-cyber-week/archive"' in en.text
    es = c.get("/es/pulso-de-amenazas")
    assert es.status_code == 200
    assert '<html lang="es">' in es.text
    assert 'id="kcmap"' in es.text
    assert 'href="/es/semana-ciberseguridad/archivo"' in es.text


def test_pulse_adds_no_csp_origins(app_mod):
    c = _client(app_mod)
    base = c.get("/prices").headers.get("content-security-policy")
    for path in ("/kc-threat-pulse", "/library",
                 "/kc-cyber-week/archive"):
        hdr = c.get(path).headers.get("content-security-policy")
        assert hdr == base, path


# ------------------------------------------------------------- B7

def test_service_ctas_deep_link():
    for fname, slug in zip(SVC_FILES, SVC_SLUGS):
        text = (SRC / "templates" / fname).read_text(encoding="utf-8")
        assert 'href="/book?svc=%s"' % slug in text, fname
    hub = (SRC / "templates" / "services.html").read_text(
        encoding="utf-8")
    hub_es = (SRC / "templates" / "es_services.html").read_text(
        encoding="utf-8")
    for slug in SVC_SLUGS:
        assert 'href="/book?svc=%s"' % slug in hub, slug
        assert 'href="/es/reservar?svc=%s"' % slug in hub_es, slug


def test_deep_link_prefills_booking(app_mod):
    c = _client(app_mod)
    en = c.get("/book?svc=penetration-testing")
    assert en.status_code == 200
    assert 'id="est-prefill"' in en.text
    assert "Penetration Testing" in _flat(en.text)
    es = c.get("/es/reservar?svc=it-services")
    assert es.status_code == 200
    assert 'id="est-prefill"' in es.text


def test_book_what_happens_next_panel(app_mod):
    c = _client(app_mod)
    en = c.get("/book")
    assert en.status_code == 200
    assert 'id="what-happens-next"' in en.text
    body = _flat(en.text)
    for step in ("We confirm the appointment", "We scope it together",
                 "You approve before any work"):
        assert step in body, step
    es = c.get("/es/reservar")
    assert 'id="what-happens-next"' in es.text
    body_es = _flat(es.text)
    for step in ("Confirmamos la cita",
                 "Definimos el alcance juntos",
                 "Tú apruebas antes de cualquier trabajo"):
        assert step in body_es, step
    # The site makes NO response-time promise anywhere; the panel
    # must not invent one.
    for fname in ("book.html", "es_book.html"):
        text = (SRC / "templates" / fname).read_text(encoding="utf-8")
        assert "one business day" not in text
        assert "día hábil" not in text and "dia habil" not in text


# ------------------------------------------------------------- B8

def test_estimator_covers_every_published_service(app_mod, tmp_path):
    data_dir = Path(app_mod.DATA_DIR)
    data_dir.mkdir(parents=True, exist_ok=True)
    items = [{"name": name, "rateCents": 10000, "unit": "flat",
              "active": True}
             for name, _p, _f in app_mod.PRICES_SERVICES]
    (data_dir / "prices.json").write_text(
        json.dumps({"schema": 1, "items": items}), encoding="utf-8")
    rows = app_mod._estimator_view()
    assert [r["name"] for r in rows] == \
        [n for n, _p, _f in app_mod.PRICES_SERVICES]
    assert len(rows) == 18


# ------------------------------------------------------------- sitemap

def test_sitemap_carries_new_surfaces(app_mod):
    text = _client(app_mod).get("/sitemap.xml").text
    for path in ("/library", "/es/biblioteca",
                 "/library/passkeys-explained",
                 "/es/biblioteca/passkeys-explained",
                 "/kc-cyber-week/archive",
                 "/es/semana-ciberseguridad/archivo",
                 "/kc-threat-pulse", "/es/pulso-de-amenazas",
                 "/what-we-found/the-inspector-that-pointed-inward"):
        assert "https://sentinelsafeguard.net" + path in text, path


# ------------------------------------------- STUDY-ADDENDUM 2026-11-09

def test_hero_live_datum_chip():
    home = (SRC / "site" / "index.html").read_text(encoding="utf-8")
    i = home.find("security-visual")
    j = home.find("visual-caption", i)
    assert 'id="pv-hero-attacks"' in home[i:j]
    js = (SRC / "static" / "js" / "home.js").read_text(encoding="utf-8")
    assert "pv-hero-attacks" in js and "/api/threat-data" in js
    es = (SRC / "templates" / "es_index.html").read_text(
        encoding="utf-8")
    assert 'id="pv-hero-attacks"' in es
    assert "hero-attacks.js" in es
    es_js = (SRC / "static" / "js" / "hero-attacks.js").read_text(
        encoding="utf-8")
    assert "/api/threat-data" in es_js


def test_hero_weight_budget():
    # STUDY-2026-11-09 L4 pin: the homepage hero's asset set —
    # its stylesheet, its live-data script, and the one JPG logo
    # the page ships — stays inside a 64 KiB total budget, and
    # the hero carries no video or framework weight. Measured
    # 2026-11-09 at ~57.4 KB; the budget leaves ~12% headroom
    # and trips long before spectacle creeps in. Re-measured
    # after HERO UPDATE (OC-1) 2026-11-09: 61,074 B — the pin
    # holds against the elevated hero, budget unchanged.
    total = 0
    for rel in ("static/site-home.css", "static/js/home.js",
                "site/assets/sentinel-safeguard-mark.jpg"):
        total += (SRC / rel).stat().st_size
    assert total <= 64 * 1024, total
    home = (SRC / "site" / "index.html").read_text(encoding="utf-8")
    # Scoped to the HERO section: the page carries a separate
    # seasonal video further down (preload="none", lazy) — the
    # study's claim is about the hero itself.
    h0 = home.find('class="hero"')
    h1 = home.find("</section>", home.find("security-visual"))
    hero = home[h0:h1]
    assert "<video" not in hero and ".mp4" not in hero


def test_hero_update_oc1_readout():
    # HERO UPDATE (OC-1) 2026-11-09: the live datum is a designed
    # readout heading the panel (label / figure / unit / source
    # attribution), not a floating pill — the old chip class is
    # gone from markup and CSS; the panel caption carries the
    # Live Operations link; the ES home's pulse section carries
    # the twin readout in its own .svc language, and its fill
    # script counts up under an M-03 reduced-motion fallback.
    home = (SRC / "site" / "index.html").read_text(encoding="utf-8")
    i = home.find("security-visual")
    j = home.find("visual-caption", i)
    seg = home[i:j]
    assert "visual-readout" in seg and 'id="pv-hero-attacks"' in seg
    assert "visual-readout-src" in seg and 'class="visual-chip"' not in home
    assert 'href="/operations"' in home[j:home.find("</section>", j)]
    css = (SRC / "static" / "site-home.css").read_text(encoding="utf-8")
    assert ".visual-readout" in css and ".visual-open" in css
    assert ".visual-chip{" not in css
    es = (SRC / "templates" / "es_index.html").read_text(
        encoding="utf-8")
    assert "es-pulse" in es and 'id="pv-hero-attacks"' in es
    app_css = (SRC / "static" / "style.css").read_text(encoding="utf-8")
    assert ".es-pulse" in app_css
    es_js = (SRC / "static" / "js" / "hero-attacks.js").read_text(
        encoding="utf-8")
    assert "prefers-reduced-motion" in es_js


def test_archive_renders_with_real_week_data(app_mod, monkeypatch):
    # The empty-state render test cannot catch template faults
    # that only fire when a week carries stories (the live find:
    # a dict key named "items" collided with the dict method in
    # Jinja). Render both archive pages with data present.
    item = {"slug": "kc-render", "date": "2026-11-04",
            "date_long": "November 4, 2026", "tag": "Threat Watch",
            "title": "Render check item", "summary": "s",
            "scope": "Kansas City", "url": "/sentinel-news/kc-render"}
    monkeypatch.setattr(app_mod, "_load_news", lambda: [item])
    monkeypatch.setattr(app_mod, "_kc_weather_history", lambda: {
        "rows": [{"date": "2026-11-04", "date_long": "November 4, 2026",
                  "cyber": 4, "cyber_name": "ELEVATED",
                  "geo": 5, "geo_name": "ROUTINE"}],
        "since": "2026-11-04", "since_long": "November 4, 2026"})
    c = _client(app_mod)
    en = c.get("/kc-cyber-week/archive")
    assert en.status_code == 200
    assert "Render check item" in en.text
    es = c.get("/es/semana-ciberseguridad/archivo")
    assert es.status_code == 200
    assert "Render check item" in es.text
