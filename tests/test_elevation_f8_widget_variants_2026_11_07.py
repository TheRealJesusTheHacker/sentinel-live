"""ELEVATION-F8-2026-11-07 — KC Cyber Weather widget SIZE
VARIANTS (compact + full) on the growth program's widget.

Contract pinned here:
  * the DEFAULT (no ?size=, or an unrecognized value) renders
    byte-identically to the pre-F8 widget: same body as the
    full rendering of the same data, and the same semantic
    ETag the growth lane's _widget_etag produced (the default
    hash inputs are unchanged);
  * ?size=full renders the complete existing presentation
    (both levels, latest alert with summary, computed stamps,
    attribution link) — full IS today's widget content;
  * ?size=compact renders the reduced form (label + level +
    link only: no alert block, no summary, no computed-stamp
    paragraph) and is strictly smaller;
  * both variants exist in Spanish (query + /es path);
  * ETags differ per variant, and each variant revalidates
    (304) against its own tag;
  * posture intact per variant: scoped widget CSP, no
    X-Frame-Options, ACAO *, Cache-Control public max-age=300,
    no Set-Cookie, no scripts, brand colors, same per-IP rate
    limit;
  * Get-the-Widget pages (EN + ES) offer the size choice with
    picker-driven preview/snippet, static compact + full
    snippets, and plain-language placement guidance.
"""
import importlib.util
import json
import shutil
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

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
    tmp = tmp_path_factory.mktemp("sl-elev-f8")
    mod = _load_app(tmp, "sl_app_elev_f8",
                    'admin_key: "sekrit"\n')
    mod._b_tmp = tmp
    return mod


def _client(mod, ip="192.0.2.40"):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=(ip, 50000))


def _flat(text):
    return " ".join(text.split())


def _seed(bapp, monkeypatch, tmp_path):
    monkeypatch.setitem(
        bapp.store, "cyber_defcon",
        {"defcon": 3, "name": "ELEVATED",
         "computed_at": "2026-11-07T12:00:00+00:00"})
    monkeypatch.setitem(
        bapp.store, "geo_defcon",
        {"defcon": 4, "name": "GUARDED",
         "computed_at": "2026-11-07T12:00:00+00:00"})
    news = tmp_path / "news"
    news.mkdir(exist_ok=True)
    (news / "kc-f8-alert.json").write_text(json.dumps({
        "slug": "kc-f8-alert", "date": "2026-11-07",
        "tag": "Threat Watch", "title": "F8 KC alert title",
        "summary": "F8 KC summary text.", "body": "Body.",
        "state": "published", "scope": "Kansas City",
        "sourceName": "", "sourceUrl": "",
        "updatedAt": "2026-11-07T12:00:00+00:00"}),
        encoding="utf-8")
    monkeypatch.setattr(bapp, "_NEWS_DIR", news)
    monkeypatch.setattr(bapp, "_news_cache",
                        {"key": None, "items": []})


# ------------------------------------------------------ default

def test_default_is_byte_identical_contract(bapp, monkeypatch,
                                            tmp_path):
    _seed(bapp, monkeypatch, tmp_path)
    client = _client(bapp, "192.0.2.41")
    default = client.get("/widget/kc-weather")
    full = client.get("/widget/kc-weather?size=full")
    assert default.status_code == 200 and full.status_code == 200
    # Full IS the complete existing presentation; the default
    # renders exactly those bytes.
    assert default.content == full.content
    # The default's ETag is the pre-F8 semantic tag: the legacy
    # 4-argument _widget_etag computation.
    legacy = bapp._widget_etag(
        "en", bapp._get_cyber_defcon(), bapp._get_geo_defcon(),
        (bapp._kc_scam_alerts() or [None])[0])
    assert default.headers.get("etag") == legacy
    # Full is cache-keyed separately (its bytes are the same,
    # its variant tag is not the default's).
    assert full.headers.get("etag") != legacy


def test_bad_size_degrades_to_default(bapp, monkeypatch, tmp_path):
    _seed(bapp, monkeypatch, tmp_path)
    client = _client(bapp, "192.0.2.42")
    default = client.get("/widget/kc-weather")
    for bad in ("huge", "", "COMPACTLY", "0"):
        page = client.get("/widget/kc-weather?size=" + bad)
        assert page.status_code == 200, bad
        assert page.content == default.content, bad
        assert page.headers.get("etag") == default.headers.get(
            "etag"), bad


# --------------------------------------------------------- full

def test_full_renders_complete_shape(bapp, monkeypatch, tmp_path):
    _seed(bapp, monkeypatch, tmp_path)
    page = _client(bapp, "192.0.2.43").get(
        "/widget/kc-weather?size=full")
    assert page.status_code == 200
    assert "3 &mdash; ELEVATED" in page.text
    assert "4 &mdash; GUARDED" in page.text
    assert "Latest Kansas City scam alert" in page.text
    assert "F8 KC alert title" in page.text
    assert "F8 KC summary text." in page.text
    assert "Level computed" in page.text
    assert "Full KC Cyber Weather at Sentinel Safeguard" in page.text


# ------------------------------------------------------ compact

def test_compact_renders_reduced_shape(bapp, monkeypatch,
                                       tmp_path):
    _seed(bapp, monkeypatch, tmp_path)
    client = _client(bapp, "192.0.2.44")
    compact = client.get("/widget/kc-weather?size=compact")
    full = client.get("/widget/kc-weather?size=full")
    assert compact.status_code == 200
    # Level + label + link are present.
    assert "Cyber Weather" in compact.text
    assert "3 &mdash; ELEVATED" in compact.text
    assert ('href="https://sentinelsafeguard.net/kc-cyber-weather"'
            in compact.text)
    # The reduced form drops the alert block, its summary, and
    # the computed-stamp paragraph.
    assert "Latest Kansas City scam alert" not in compact.text
    assert "F8 KC alert title" not in compact.text
    assert "F8 KC summary text." not in compact.text
    assert "Level computed" not in compact.text
    assert len(compact.content) < len(full.content)


def test_compact_posture_and_cache(bapp, monkeypatch, tmp_path):
    _seed(bapp, monkeypatch, tmp_path)
    client = _client(bapp, "192.0.2.45")
    compact = client.get("/widget/kc-weather?size=compact")
    default = client.get("/widget/kc-weather")
    assert compact.headers.get(
        "content-security-policy") == WIDGET_CSP
    assert compact.headers.get("x-frame-options") is None
    assert compact.headers.get("set-cookie") is None
    assert compact.headers.get(
        "access-control-allow-origin") == "*"
    assert compact.headers.get(
        "cache-control") == "public, max-age=300"
    assert "<script" not in compact.text
    assert "#060806" in compact.text and "#00e676" in compact.text
    # Distinct bytes -> distinct ETag; own-tag revalidation 304.
    etag = compact.headers.get("etag")
    assert etag and etag != default.headers.get("etag")
    second = client.get("/widget/kc-weather?size=compact",
                        headers={"If-None-Match": etag})
    assert second.status_code == 304
    assert second.headers.get("etag") == etag
    # The default's tag does NOT revalidate the compact variant.
    cross = client.get(
        "/widget/kc-weather?size=compact",
        headers={"If-None-Match": default.headers.get("etag")})
    assert cross.status_code == 200


def test_compact_rate_limited_same_handler(bapp):
    ip = "192.0.2.46"
    now = time.time()
    bapp._hits[ip] = [now] * 240
    try:
        page = _client(bapp, ip).get(
            "/widget/kc-weather?size=compact")
        assert page.status_code == 429
    finally:
        bapp._hits.pop(ip, None)


# ----------------------------------------------------------- ES

def test_spanish_both_variants(bapp, monkeypatch, tmp_path):
    _seed(bapp, monkeypatch, tmp_path)
    client = _client(bapp, "192.0.2.47")
    es_default = client.get("/widget/kc-weather?lang=es")
    es_full = client.get("/widget/kc-weather?lang=es&size=full")
    assert es_full.status_code == 200
    assert es_default.content == es_full.content
    assert '<html lang="es">' in es_full.text
    assert "Última alerta de estafa en Kansas City" in es_full.text
    assert "F8 KC summary text." in es_full.text
    for url in ("/widget/kc-weather?lang=es&size=compact",
                "/widget/kc-weather/es?size=compact"):
        page = client.get(url)
        assert page.status_code == 200, url
        assert '<html lang="es">' in page.text
        assert "Cibernético de KC" in page.text
        assert "3 &mdash; ELEVATED" in page.text
        assert "Última alerta de estafa" not in page.text
        assert "F8 KC summary text." not in page.text
        assert page.headers.get(
            "content-security-policy") == WIDGET_CSP
        assert page.headers.get("set-cookie") is None
        assert page.headers.get("etag") != es_default.headers.get(
            "etag")
    es_bad = client.get("/widget/kc-weather?lang=es&size=huge")
    assert es_bad.content == es_default.content


def test_variants_share_the_site_data_source(bapp, monkeypatch,
                                              tmp_path):
    _seed(bapp, monkeypatch, tmp_path)
    client = _client(bapp, "192.0.2.48")
    site = client.get("/kc-cyber-weather")
    assert "ELEVATED" in site.text
    for url in ("/widget/kc-weather?size=compact",
                "/widget/kc-weather?size=full",
                "/widget/kc-weather"):
        page = client.get(url)
        assert "3 &mdash; ELEVATED" in page.text, url


# -------------------------------------------------- get-widget

def test_get_widget_pages_offer_sizes_en(bapp):
    page = _client(bapp, "192.0.2.49").get("/get-the-widget")
    assert page.status_code == 200
    flat = _flat(page.text)
    assert 'id="wg-size"' in page.text
    assert 'data-lang="en"' in page.text
    assert 'id="wg-size-preview"' in page.text
    assert 'id="wg-size-snippet"' in page.text
    assert "/static/js/widget_get.js" in page.text
    # Static snippets for both named sizes (no-JS fallback).
    assert "widget/kc-weather?size=compact" in flat
    assert "widget/kc-weather?size=full" in flat
    # Honest placement guidance.
    assert "sidebar or a footer" in flat
    assert "content" in flat and "page" in flat
    assert "compact simply shows less" in flat


def test_get_widget_pages_offer_sizes_es(bapp):
    page = _client(bapp, "192.0.2.50").get("/es/obtener-el-widget")
    assert page.status_code == 200
    flat = _flat(page.text)
    assert 'id="wg-size"' in page.text
    assert 'data-lang="es"' in page.text
    assert 'id="wg-size-preview"' in page.text
    assert 'id="wg-size-snippet"' in page.text
    assert "/static/js/widget_get.js" in page.text
    assert "size=compact" in flat
    assert "size=full" in flat
    assert "barra lateral" in flat
    assert "el compacto simplemente muestra menos" in flat
