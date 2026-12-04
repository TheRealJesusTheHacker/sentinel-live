"""GROWTH-SITE-B-2026-11-07 — Item 5 (KC Cyber Weather widget
completion) and Item 7 (Refer-a-Business program).

Item 5: the R4-S5 widget already existed (route, fragment, the
scoped frame-ancestors * CSP exception). This lane completes it:
  * cache-friendly — Cache-Control: public, max-age=300 and a
    semantic ETag with If-None-Match revalidation (304);
  * Access-Control-Allow-Origin: * on the widget routes only;
  * per-IP rate limiting on the widget handler;
  * localization — ?lang=es and the /widget/kc-weather/es path
    variant render the Spanish fragment from the SAME getters
    (one data source: the level the widget renders equals the
    level the site's own /kc-cyber-weather renders, pinned at
    the data layer);
  * public Get-the-Widget pages (EN /get-the-widget, ES
    /es/obtener-el-widget) with the copy-paste snippets, a live
    preview iframe, and the honest terms. The preview is the
    reason those two routes — and only those two — carry a
    scoped frame-src 'self' CSP adjustment.
The rest of the site's CSP is pinned byte-for-byte below: the
widget exceptions stay scoped to the widget routes.

Item 7: /refer already existed with its form wired into the
existing /api/refer intake (tickets table, Command's
migration-0024 vocabulary — see test_additions_round2). This
lane replaces the Round-2 thanks-only copy with the honest
program copy — confirmed referrals receive Friends pricing
(20% off, an explicit line on the quote); confirmation and the
Friends marking happen by hand in Command, never automatically
on submission; no payout of any kind — and adds the Spanish
twin /es/recomendar on the same form contract and intake.
"""
import importlib.util
import json
import re
import shutil
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

GLOBAL_CSP = (
    "default-src 'none'; "
    "script-src 'self' https://challenges.cloudflare.com; "
    "style-src 'self'; "
    "img-src 'self' data: https://server.arcgisonline.com; "
    "font-src 'self'; "
    "connect-src 'self' https://challenges.cloudflare.com; "
    "frame-src https://challenges.cloudflare.com; "
    "frame-ancestors 'none'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "worker-src 'self'; "
    "manifest-src 'self'; "
    "media-src 'self'")

WIDGET_CSP = (
    "default-src 'none'; "
    "style-src 'unsafe-inline'; "
    "frame-ancestors *; "
    "base-uri 'none'; "
    "form-action 'none'")


def _load_app(tmp: Path, name: str, config_text: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site",
                 "stories"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
    (tmp / "config.yaml").write_text(config_text, encoding="utf-8")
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
def bapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-growth-b")
    mod = _load_app(tmp, "sl_app_growth_b",
                    'admin_key: "sekrit"\n')
    mod._b_tmp = tmp
    return mod


def _client(mod, ip="192.0.2.20"):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=(ip, 50000))


def _flat(text):
    return " ".join(text.split())


# ------------------------------------------------------------ widget

def test_widget_embedding_headers_cache_and_no_cookie(bapp):
    page = _client(bapp, "192.0.2.21").get("/widget/kc-weather")
    assert page.status_code == 200
    assert page.headers.get(
        "content-security-policy") == WIDGET_CSP
    assert page.headers.get("x-frame-options") is None
    assert page.headers.get("set-cookie") is None
    assert page.headers.get(
        "access-control-allow-origin") == "*"
    assert page.headers.get(
        "cache-control") == "public, max-age=300"
    assert page.headers.get("etag")
    # Brand: black / white / green, self-contained, script-free.
    assert "#060806" in page.text and "#00e676" in page.text
    assert "<script" not in page.text


def test_widget_etag_revalidation_304(bapp):
    client = _client(bapp, "192.0.2.22")
    first = client.get("/widget/kc-weather")
    assert first.status_code == 200
    etag = first.headers.get("etag")
    assert etag
    second = client.get("/widget/kc-weather",
                        headers={"If-None-Match": etag})
    assert second.status_code == 304
    assert second.headers.get("etag") == etag
    assert second.headers.get(
        "cache-control") == "public, max-age=300"


def test_widget_rate_limited_per_ip(bapp):
    ip = "192.0.2.23"
    now = time.time()
    bapp._hits[ip] = [now] * 240
    try:
        page = _client(bapp, ip).get("/widget/kc-weather")
        assert page.status_code == 429
    finally:
        bapp._hits.pop(ip, None)


def test_widget_level_matches_site_at_data_layer(bapp, monkeypatch,
                                                 tmp_path):
    monkeypatch.setitem(
        bapp.store, "cyber_defcon",
        {"defcon": 3, "name": "ELEVATED",
         "computed_at": "2026-11-07T12:00:00+00:00"})
    news = tmp_path / "news"
    news.mkdir(exist_ok=True)
    (news / "kc-b-alert.json").write_text(json.dumps({
        "slug": "kc-b-alert", "date": "2026-11-07",
        "tag": "Threat Watch", "title": "Site B KC alert title",
        "summary": "Site B KC summary.", "body": "Body.",
        "state": "published", "scope": "Kansas City",
        "sourceName": "", "sourceUrl": "",
        "updatedAt": "2026-11-07T12:00:00+00:00"}),
        encoding="utf-8")
    monkeypatch.setattr(bapp, "_NEWS_DIR", news)
    monkeypatch.setattr(bapp, "_news_cache",
                        {"key": None, "items": []})
    client = _client(bapp, "192.0.2.24")
    widget = client.get("/widget/kc-weather")
    site = client.get("/kc-cyber-weather")
    assert widget.status_code == 200 and site.status_code == 200
    # Same source, same moment: both surfaces render the level
    # the shared getter returns.
    level = bapp._get_cyber_defcon()
    assert level["defcon"] == 3 and level["name"] == "ELEVATED"
    assert "3 &mdash; ELEVATED" in widget.text
    assert "ELEVATED" in site.text
    assert "Site B KC alert title" in widget.text
    # The semantic ETag is a pure function of the same values.
    assert widget.headers.get("etag") == bapp._widget_etag(
        "en", bapp._get_cyber_defcon(), bapp._get_geo_defcon(),
        (bapp._kc_scam_alerts() or [None])[0])


def test_widget_spanish_variants_same_data(bapp, monkeypatch):
    monkeypatch.setitem(
        bapp.store, "cyber_defcon",
        {"defcon": 3, "name": "ELEVATED",
         "computed_at": "2026-11-07T12:00:00+00:00"})
    client = _client(bapp, "192.0.2.25")
    for url in ("/widget/kc-weather?lang=es",
                "/widget/kc-weather/es"):
        page = client.get(url)
        assert page.status_code == 200, url
        assert '<html lang="es">' in page.text
        assert "Clima" in page.text and "Cibernético de KC" in page.text
        assert "3 &mdash; ELEVATED" in page.text
        assert page.headers.get(
            "content-security-policy") == WIDGET_CSP
        assert page.headers.get("x-frame-options") is None
        assert page.headers.get("set-cookie") is None
        assert page.headers.get(
            "access-control-allow-origin") == "*"
    en = client.get("/widget/kc-weather")
    assert '<html lang="en">' in en.text


# ------------------------------------------------------- get-widget

@pytest.mark.parametrize("path,snippet_src,preview_src", [
    ("/get-the-widget",
     "https://sentinelsafeguard.net/widget/kc-weather",
     "/widget/kc-weather"),
    ("/es/obtener-el-widget",
     "https://sentinelsafeguard.net/widget/kc-weather?lang=es",
     "/widget/kc-weather?lang=es"),
])
def test_get_widget_pages_en_es(bapp, path, snippet_src,
                                preview_src):
    page = _client(bapp, "192.0.2.26").get(path)
    assert page.status_code == 200
    flat = _flat(page.text)
    # Copy-paste snippet (escaped) naming the real widget URL.
    assert "&lt;iframe" in page.text
    assert ('src="%s"' % snippet_src) in flat
    # Live preview: a real iframe of the widget as embedders
    # will see it.
    assert ('<iframe src="%s"' % preview_src) in page.text
    # Honest terms: free; the attribution link stays; no data
    # collected from embedder sites or their visitors.
    assert "sentinelsafeguard.net" in flat


def test_get_widget_page_terms_wording(bapp):
    en = _flat(_client(bapp, "192.0.2.27").get(
        "/get-the-widget").text)
    assert "Free." in en
    assert "attribution link stays" in en
    assert "sets no cookies" in en
    assert "collects no data from your site or your visitors" in en
    es = _flat(_client(bapp, "192.0.2.27").get(
        "/es/obtener-el-widget").text)
    assert "Gratis." in es
    assert "enlace de atribución se queda" in es
    assert "no recopila ningún dato de tu sitio ni de tus" in es


def test_get_widget_csp_scoped_frame_src_self_only(bapp):
    client = _client(bapp, "192.0.2.28")
    for path in ("/get-the-widget", "/es/obtener-el-widget"):
        page = client.get(path)
        assert page.status_code == 200
        csp = page.headers.get("content-security-policy")
        assert csp == GLOBAL_CSP.replace(
            "frame-src https://challenges.cloudflare.com;",
            "frame-src 'self' https://challenges.cloudflare.com;")
        assert page.headers.get("x-frame-options") == "DENY"


@pytest.mark.parametrize("path", ["/", "/services",
                                  "/kc-cyber-weather", "/refer"])
def test_global_csp_unchanged_elsewhere(bapp, path):
    page = _client(bapp, "192.0.2.29").get(path)
    assert page.status_code == 200
    assert page.headers.get(
        "content-security-policy") == GLOBAL_CSP
    assert page.headers.get("x-frame-options") == "DENY"


def test_new_pages_in_sitemap_and_visitor_paths(bapp):
    for path in ("/get-the-widget", "/es/obtener-el-widget",
                 "/es/recomendar"):
        assert path in bapp._SITEMAP_PATHS, path
        assert path in bapp._VISITOR_PUBLIC_PATHS, path
    sitemap = _client(bapp, "192.0.2.30").get("/sitemap.xml")
    assert sitemap.status_code == 200
    for path in ("/get-the-widget", "/es/obtener-el-widget",
                 "/es/recomendar"):
        assert path in sitemap.text, path


def test_language_switcher_pairs_new_twins(bapp):
    assert bapp._lang_paths("/refer") == (
        "/refer", "/es/recomendar")
    assert bapp._lang_paths("/es/recomendar") == (
        "/refer", "/es/recomendar")
    assert bapp._lang_paths("/get-the-widget") == (
        "/get-the-widget", "/es/obtener-el-widget")
    assert bapp._lang_paths("/es/obtener-el-widget") == (
        "/get-the-widget", "/es/obtener-el-widget")


# ------------------------------------------------------------- refer

def test_refer_program_copy_en(bapp):
    body = _client(bapp, "192.0.2.31").get("/refer").text
    flat = _flat(body)
    # FEATURE-WAVE-2026-11-09 (tier-copy audit, owner correction
    # 2026-11-09: "Only I issue friends and family status."):
    # the GROWTH-era pin below was superseded by the owner —
    # a referral, confirmed or not, does NOT bring Friends
    # pricing. The corrected pins follow.
    assert "Confirmed referrals receive Friends pricing" not in flat
    assert "confirmed referrals receive Friends pricing" not in flat
    assert "A referral by itself brings no discount" in flat
    assert "20% off" in flat
    assert "explicit line on the quote" in flat
    assert "Tell us who sent you" in flat
    assert "personally marked Friends" in flat
    assert "He alone assigns Friends and Family status" in flat
    # Not automatic: the never-automatic qualifier is on the
    # page, and the old thanks-only claim is gone.
    assert "never automatic" in flat
    assert "Thanks is the whole of it" not in flat
    low = body.lower()
    for banned in ("gift card", "referral fee", "cash back",
                   "promo code", "coupon", "earn $"):
        assert banned not in low, banned


def test_refer_program_copy_es_twin(bapp):
    resp = _client(bapp, "192.0.2.32").get("/es/recomendar")
    assert resp.status_code == 200
    flat = _flat(resp.text)
    assert "precios Friends" in flat
    assert "20% de descuento" in flat
    assert "línea" in flat and "cotización" in flat
    assert "Dinos quién te envió" in flat
    # FEATURE-WAVE-2026-11-09 tier correction (see the EN pin):
    assert "confirmadas reciben precios" not in flat
    assert "no trae ningún descuento" in flat
    assert "Solo él asigna el estatus Friends" in flat
    assert "nunca es automático" in flat
    # Same form contract as the English page: same ids, same JS,
    # same intake endpoint.
    for snippet in (
            '<form class="contact-form" id="refer-form">',
            '<input id="rf-name" name="referrer_name"',
            '<input id="rf-contact" name="referrer_contact"',
            '<input id="rf-business" name="business"',
            '<textarea id="rf-details" name="details"',
            "/static/js/refer.js"):
        assert snippet in resp.text, snippet
    # F-02 (2026-11-08): the Turnstile sitekey + api.js join the
    # contract only while turnstile_enabled (disabled here).
    assert 'data-sitekey="0x4AAAAAAFuAUo_GmKdNKvjF"' not in resp.text
    assert "https://challenges.cloudflare.com/turnstile/v0/api.js" not in resp.text


def test_refer_form_still_wired_to_existing_intake(bapp):
    # The program copy changed; the wiring did not: the form
    # still posts through refer.js to the existing /api/refer.
    js = _client(bapp, "192.0.2.33").get("/static/js/refer.js")
    assert js.status_code == 200
    assert "fetch('/api/refer'" in js.text
    app_src = (SRC / "app.py").read_text(encoding="utf-8")
    assert app_src.count('@app.post("/api/refer")') == 1
    assert 'REFERRAL_SOURCE = "Referral — person"' in app_src
