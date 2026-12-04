"""Round 2 additions pins (ROUND2-2026-10-31, owner order).

Item 2 — the Spanish core site: /es/servicios, /es/reservar,
/es/contacto and the three vertical pages under /es/, at full
parity with their English twins (same claims, structure, CTAs;
the forms keep the English element ids and the SAME English
option values the APIs validate against, with Spanish labels).
Load-bearing lines pinned in BOTH languages: the medical
not-certified line and "by appointment only" / "solo con cita
previa". The EN | ES switcher is pinned on both versions.

Item 3 — vertical starter kits: /kits/landlords, /kits/churches,
/kits/medical-offices render a 10–14 item checklist, link from
their vertical pages, carry a screen booking CTA + a print
short-URL line, and the print sheet lives in static/round2.css.
The medical kit keeps the HIPAA-aware / not-certified discipline.

Item 4 — the KC lens on /threat-map: KC-relevant means ONLY an
explicit scope of "Kansas City" in an estate source (the news
store's scope field, or a scope a threat-feed entry already
carries). No keyword inference, no relabeling. A mixed-scope
fixture must filter to exactly the KC-scoped subset, and a
lens view with no KC items renders the honest empty state.
"""
import html as html_lib
import importlib.util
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
    tmp = tmp_path_factory.mktemp("sl-round2")
    return _load_app(tmp, "sl_app_round2")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(html_lib.unescape(text).split())


ES_PAGES = {
    "/es/servicios": "/services",
    "/es/reservar": "/book",
    "/es/contacto": "/contact",
    "/es/servicios/propietarios-y-administradores":
        "/services/landlords-property-managers",
    "/es/servicios/iglesias": "/services/churches",
    "/es/servicios/consultorios-medicos-pequenos":
        "/services/small-medical-offices",
}

BANNED_BOTH = ("trusted by", "testimonial", "our clients",
               "clients include", "satisfied clients",
               "businesses served", "starting at",
               "testimonios", "nuestros clientes",
               "clientes satisfechos", "empresas atendidas")


# --------------------------------------------------------- item 2
@pytest.mark.parametrize("path,en", list(ES_PAGES.items()))
def test_spanish_pages_render_in_spanish(app_mod, path, en):
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    assert '<html lang="es">' in resp.text, path
    # the language switcher, pointing at the page's own twin
    assert 'class="lang-switch"' in resp.text, path
    assert 'href="%s">EN</a>' % en in resp.text, path
    assert 'href="%s">ES</a>' % path in resp.text, path
    low = resp.text.lower()
    for banned in BANNED_BOTH:
        assert banned not in low, (path, banned)


@pytest.mark.parametrize("path", ["/services", "/book", "/contact",
                                  "/services/churches"])
def test_english_pages_switcher_points_at_spanish_twin(app_mod, path):
    body = _client(app_mod).get(path).text
    assert 'class="lang-switch"' in body, path
    es = {v: k for k, v in ES_PAGES.items()}[path]
    assert 'href="%s">ES</a>' % es in body, path


def test_spanish_by_appointment_only_line_pinned(app_mod):
    # "by appointment only" (EN) == "solo con cita previa" (ES),
    # on every translated page, exactly as on the English twins.
    client = _client(app_mod)
    for path in ES_PAGES:
        flat = _flat(client.get(path).text).lower()
        assert "con cita previa" in flat, path
    for path in ES_PAGES.values():
        flat = _flat(client.get(path).text).lower()
        assert "by appointment only" in flat, path


def test_medical_not_certified_line_pinned_in_both_languages(app_mod):
    client = _client(app_mod)
    en = _flat(client.get("/services/small-medical-offices").text)
    assert "HIPAA-aware" in en
    assert "Sentinel is not HIPAA certified" in en
    assert "does not promise any compliance outcome" in en
    es_body = client.get(
        "/es/servicios/consultorios-medicos-pequenos").text
    es = _flat(es_body)
    assert "con conocimiento de HIPAA" in es
    assert "Sentinel no tiene certificación HIPAA" in es
    assert "no promete ningún resultado de cumplimiento" in es
    low = es_body.lower()
    for banned in ("cumplimiento garantizado", "garantiza el cumplimiento",
                   "certificado por hipaa", "certificación hipaa garantizada"):
        assert banned not in low, banned


def test_spanish_services_structure_matches_english(app_mod):
    client = _client(app_mod)
    en_ids = re.findall(r'<section class="svc[^"]*" id="([^"]+)"',
                        client.get("/services").text)
    es_ids = re.findall(r'<section class="svc[^"]*" id="([^"]+)"',
                        client.get("/es/servicios").text)
    assert es_ids == en_ids
    flat = _flat(client.get("/es/servicios").text)
    for phrase in ("Pruebas de penetración", "Recuperación de cuentas",
                   "Hecho para tu tipo de edificio",
                   "sin afirmar ninguna certificación"):
        assert phrase in flat, phrase


@pytest.mark.parametrize("path,form_id,script", [
    ("/es/reservar", "book-form", "/static/js/book.js"),
    ("/es/contacto", "contact-form", "/static/js/contact.js"),
])
def test_spanish_forms_post_to_same_machinery(app_mod, path, form_id,
                                              script):
    body = _client(app_mod).get(path).text
    assert 'id="%s"' % form_id in body
    assert script in body
    # F-02 (2026-11-08): the Turnstile widget renders only while
    # turnstile_enabled; disabled in this fixture's config.
    assert "cf-turnstile" not in body
    # option VALUES stay the English canonical values the APIs
    # validate against (CONTACT_SERVICES / CONTACT_TIME_WINDOWS);
    # only the visible labels are Spanish.
    for value in app_mod.CONTACT_SERVICES:
        assert 'value="%s"' % value.replace("&", "&amp;") in body, value
    for value in app_mod.CONTACT_TIME_WINDOWS:
        assert 'value="%s"' % value in body, value


def test_spanish_verticals_follow_detail_pattern(app_mod):
    client = _client(app_mod)
    for path in ("/es/servicios/propietarios-y-administradores",
                 "/es/servicios/iglesias",
                 "/es/servicios/consultorios-medicos-pequenos"):
        body, flat = client.get(path).text, None
        flat = _flat(body)
        for section in ("Qué es", "Cómo se desarrolla un encargo",
                        "Para quién es", "Qué te llevas",
                        "Zonas atendidas"):
            assert section in flat, (path, section)
        assert "solo una estimación" in flat, path
        assert "cotización final se confirma después de la evaluación" in flat, path
        assert "816-533-8418" in flat, path
        assert 'href="/es/reservar"' in body, path
        assert "application/ld+json" in body, path


def test_spanish_and_kit_paths_in_sitemap_and_visitor_sets(app_mod):
    body = _client(app_mod).get("/sitemap.xml").text
    for path in list(ES_PAGES) + ["/kits/landlords", "/kits/churches",
                                  "/kits/medical-offices"]:
        assert ("https://sentinelsafeguard.net" + path) in body, path
        assert path in app_mod._SITEMAP_PATHS, path
        assert path in app_mod._VISITOR_PUBLIC_PATHS, path


# --------------------------------------------------------- item 3
KITS = {
    "/kits/landlords": "/services/landlords-property-managers",
    "/kits/churches": "/services/churches",
    "/kits/medical-offices": "/services/small-medical-offices",
}


@pytest.mark.parametrize("path,vertical", list(KITS.items()))
def test_kit_pages_render_checklist(app_mod, path, vertical):
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    body = resp.text
    checks = body.count("<li><strong>")
    assert 10 <= checks <= 14, (path, checks)
    # booking CTA on screen + short URL line for print
    assert 'class="kit-cta"' in body, path
    assert 'href="/book"' in body, path
    assert 'class="kit-print-url"' in body, path
    assert ("sentinelsafeguard.net" + path) in body, path
    # linked from its vertical page, with the house label
    vbody = _client(app_mod).get(vertical).text
    assert 'href="%s"' % path in vbody, path
    assert "Print the one-page checklist" in _flat(vbody), path


def test_medical_kit_keeps_discipline(app_mod):
    flat = _flat(_client(app_mod).get("/kits/medical-offices").text)
    assert "HIPAA-aware" in flat
    assert "Sentinel is not HIPAA certified" in flat
    assert "does not promise any compliance outcome" in flat
    assert "not a compliance assessment" in flat


def test_kit_print_css_present():
    css = (SRC / "static" / "round2.css").read_text(encoding="utf-8")
    assert "@media print" in css
    assert ".kit-print-url" in css
    assert ".kit-cta" in css
    print_block = css.split("@media print", 1)[1]
    assert "display: none" in print_block  # screen CTA hidden in print
    assert "@page" in print_block


# --------------------------------------------------------- item 4
def _mixed_fixture():
    threat = {
        "markers": [
            {"ip": "1.1.1.1", "scope": "Kansas City"},
            {"ip": "2.2.2.2", "scope": "World"},
            {"ip": "3.3.3.3"},  # no scope at all — never KC
            # a Kansas City TITLE with no KC scope: keyword
            # inference is forbidden, this must NOT pass
            {"ip": "4.4.4.4", "country": "Kansas City"}],
        "feed": [{"ip": "5.5.5.5", "scope": "National"},
                 {"ip": "6.6.6.6", "scope": "Kansas City"}],
        "countries": [{"code": "US", "count": 9}],
        "attack_types": [{"name": "SSH brute force", "count": 3}],
        "families": [], "arcs": [],
    }
    news = [
        {"slug": "kc-one", "scope": "Kansas City", "title": "A"},
        {"slug": "nat", "scope": "National", "title": "B"},
        {"slug": "kc-title-only", "scope": "World",
         "title": "Kansas City mentioned in the title"},
        {"slug": "unscoped", "title": "D"},
    ]
    return threat, news


def test_kc_lens_subset_is_exactly_the_kc_scoped_items(app_mod):
    threat, news = _mixed_fixture()
    out = app_mod._kc_lens_subset(threat, news)
    assert [m["ip"] for m in out["markers"]] == ["1.1.1.1"]
    assert [f["ip"] for f in out["feed"]] == ["6.6.6.6"]
    assert [n["slug"] for n in out["news"]] == ["kc-one"]
    # unscoped categories empty rather than relabel
    assert out["countries"] == []
    assert out["attack_types"] == []
    assert out["families"] == []
    assert out["total"] == 3


def test_kc_lens_empty_subset(app_mod):
    out = app_mod._kc_lens_subset({"markers": [], "feed": []}, [])
    assert out["total"] == 0


def test_kc_lens_route_renders_honest_empty_state(app_mod):
    # the fixture app has an empty news store and an unscoped
    # threat store, so the lens honestly empties
    resp = _client(app_mod).get("/threat-map?lens=kc")
    assert resp.status_code == 200
    assert 'id="kc-lens"' in resp.text
    assert ("No Kansas City–specific items in the current feed "
            "— see the full map") in _flat(resp.text)
    # the global map is not displayed under the lens
    assert 'id="map"' not in resp.text
    assert 'href="/threat-map"' in resp.text  # way back to full map


def test_threat_map_full_view_keeps_map_and_toggle(app_mod):
    resp = _client(app_mod).get("/threat-map")
    assert resp.status_code == 200
    assert 'id="map"' in resp.text
    assert 'href="/threat-map?lens=kc"' in resp.text
    assert 'id="kc-lens"' not in resp.text
