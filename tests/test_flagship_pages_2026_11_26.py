"""FLAGSHIP-PAGES-2026-11-26 (SITE FEATURES CREW WS2) pins.

A product page per installable flagship, EN + ES, rendered from
the same DOWNLOADS_PRODUCTS / PRODUCTS_CATALOG literals as
/products (no second copy of the figures), and the verified-
build mark rendered ONLY where the release record proves all
three legs (custody-signed Android APK + pull-verified SHA-256 +
hosted source pair — re-verified first-hand 2026-11-26 from the
served bytes). NitroCore is the standing counterexample: its
Windows builds are unsigned (PE certificate table empty), so it
gets NO mark and its page says why.
"""
import importlib.util
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
SIGNER = ("e30cf3915a9a8774025d04bf3625748219ca4b9ea67bf5779cbca0a8b1f1e28d")
PAGES = ["command-app", "hermes", "sentinel-mail", "sentinel-academy",
         "aegis", "offleash-music", "ogre-browser", "nitrocore"]
VERIFIED = [p for p in PAGES if p != "nitrocore"]
SHOTS = {"nitrocore": ["nitrocore-standalone.png",
                       "nitrocore-portable.png"],
         "ogre-browser": ["ogre-shields-panel.png",
                          "ogre-desktop-proof.png"]}


@pytest.fixture(scope="module")
def client(tmp_path_factory):
    spec = importlib.util.spec_from_file_location(
        "sl_app_flagship", SRC / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["sl_app_flagship"] = mod
    spec.loader.exec_module(mod)
    with TestClient(mod.app, raise_server_exceptions=False) as c:
        yield c, mod


def test_all_flagship_pages_render_en_es(client):
    c, _mod = client
    for page in PAGES:
        r = c.get(f"/products/{page}")
        assert r.status_code == 200, (page, r.status_code)
        assert "System requirements" in r.text
        assert "Install steps" in r.text
        r = c.get(f"/es/productos/{page}")
        assert r.status_code == 200, (page, r.status_code)
        assert "Requisitos del sistema" in r.text
        assert "Pasos de instalación" in r.text


def test_unknown_flagship_page_is_404(client):
    c, _mod = client
    assert c.get("/products/nope-not-a-product").status_code == 404
    assert c.get("/es/productos/nope").status_code == 404


def test_mark_only_where_all_three_legs_proven(client):
    c, _mod = client
    for page in VERIFIED:
        r = c.get(f"/products/{page}")
        assert "vb-mark" in r.text, page
        assert SIGNER in r.text, page
        r = c.get(f"/es/productos/{page}")
        assert "vb-mark" in r.text, page
    # NitroCore: no mark, no signer claim, and the page states
    # the unsigned fact instead.
    r = c.get("/products/nitrocore")
    assert "vb-mark" not in r.text
    assert SIGNER not in r.text
    assert "not code-signed" in r.text
    r = c.get("/es/productos/nitrocore")
    assert "vb-mark" not in r.text
    assert "no llevan firma de código" in r.text


def test_products_cards_carry_mark_and_page_links(client):
    c, _mod = client
    r = c.get("/products")
    assert r.status_code == 200
    assert r.text.count("vb-mark") == len(VERIFIED)
    for page in PAGES:
        assert f'href="/products/{page}"' in r.text
    # The NitroCore card itself carries no mark: split the page
    # on card boundaries and inspect its card.
    cards = r.text.split('<article class="dl-card"')
    nitro = [x for x in cards if 'id="nitrocore"' in x]
    assert len(nitro) == 1
    assert "vb-mark" not in nitro[0]


def test_pages_render_the_live_download_literals(client):
    c, mod = client
    by_dl = {spec["dl"]: page
             for page, spec in mod._FLAGSHIP_PAGES.items()}
    for prod in mod._downloads_view():
        if prod["slug"] not in by_dl:
            continue
        r = c.get(f"/products/{by_dl[prod['slug']]}")
        assert r.status_code == 200
        for e in prod["editions"]:
            assert e["file"] in r.text, (prod["slug"], e["file"])
            assert e["sha256"][:16] in r.text
            assert e["size_display"] in r.text
        # The source pair renders with its snapshot stamp.
        assert "Source archive (.zip)" in r.text
        assert "Full git bundle" in r.text


def test_screenshots_only_honest_captures(client):
    c, _mod = client
    for page in PAGES:
        r = c.get(f"/products/{page}")
        for f in SHOTS.get(page, []):
            assert f"/static/img/products/{f}" in r.text, (page, f)
        if page not in SHOTS:
            assert "fp-shots" not in r.text, page
    # The shipped image files exist in the static tree.
    for files in SHOTS.values():
        for f in files:
            assert (SRC / "static" / "img" / "products" / f).exists()


def test_android_minimums_stated_from_the_artifacts(client):
    c, _mod = client
    expect = {"command-app": "Android 8.0 (API 26)",
              "hermes": "Android 9 (API 28)",
              "sentinel-mail": "Android 8.0 (API 26)",
              "sentinel-academy": "Android 8.0 (API 26)",
              "aegis": "Android 9 (API 28)",
              "offleash-music": "Android 8.0 (API 26)",
              "ogre-browser": "Android 8.0 (API 26)"}
    for page, label in expect.items():
        r = c.get(f"/products/{page}")
        assert label in r.text, page
    r = c.get("/products/nitrocore")
    assert "no Android or Linux edition" in r.text


def test_flagship_pages_in_sitemap(client):
    c, _mod = client
    r = c.get("/sitemap.xml")
    assert r.status_code == 200
    for page in PAGES:
        assert f"/products/{page}" in r.text
        assert f"/es/productos/{page}" in r.text
