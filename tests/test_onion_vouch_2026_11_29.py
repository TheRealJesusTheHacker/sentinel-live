"""ONION-VOUCH-2026-11-29 pins (owner order 2026-11-29, Dark web chat).

The clearnet half of the two-way vouch for the Sentinel onion
service (live since 2026-11-29): /onion publishes the mirror's
.onion address + the PGP fingerprint, the homepage carries the
Onion-Location header naming the same address, and /onion joins
the sitemap + visitor public set + llms.txt so the mirror's
daily sync absorbs it. Copy is the prepared package of record
(workspace/sentinel-onion-site/clearnet-vouching/) under the
site's factual-only discipline.
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
PAGE = "/onion"
ONION_URL = ("http://v5bfgcjle4jgt7ie6jr7xx6my2igirxs2wq5"
             "zxgvsk54b3vavszk7had.onion/")
FINGERPRINT = "FBC7 563D 577F 7C28 742E 84DC 9929 DA58 007C F29B"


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
    tmp = tmp_path_factory.mktemp("sl-onion-vouch")
    return _load_app(tmp, "sl_app_onion_vouch")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _visible(html):
    text = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def test_onion_page_serves_200(app_mod):
    resp = _client(app_mod).get(PAGE)
    assert resp.status_code == 200


def test_onion_page_publishes_address_and_fingerprint(app_mod):
    html = _client(app_mod).get(PAGE).text
    # The address as text AND as the outbound link.
    assert html.count(ONION_URL) >= 2
    assert FINGERPRINT in html
    vis = _visible(html)
    assert "Sentinel Safeguard on Tor" in vis
    assert "Verify it before you trust it" in vis
    # The public contact block, exactly as published site-wide.
    assert "sentinel@sentinelsafeguard.net" in vis
    assert "(816) 533-8418" in vis
    assert "Kansas City, Missouri" in vis
    assert "By appointment only" in vis


def test_onion_page_honesty_rails(app_mod):
    vis = _visible(_client(app_mod).get(PAGE).text).lower()
    assert "security+" not in vis
    assert "insured" not in vis
    assert "testimonial" not in vis


def test_onion_in_sitemap_and_visitor_set(app_mod):
    assert PAGE in app_mod._SITEMAP_PATHS
    assert PAGE in app_mod._VISITOR_PUBLIC_PATHS
    body = _client(app_mod).get("/sitemap.xml").text
    assert "https://sentinelsafeguard.net/onion" in body


def test_homepage_carries_onion_location_header(app_mod):
    resp = _client(app_mod).get("/")
    assert resp.status_code == 200
    assert resp.headers.get("onion-location") == ONION_URL


def test_onion_location_is_homepage_only(app_mod):
    client = _client(app_mod)
    for path in ("/onion", "/trust", "/products", "/about"):
        resp = client.get(path)
        assert resp.status_code == 200, path
        assert "onion-location" not in resp.headers, path


def test_llms_txt_links_the_onion_page(app_mod):
    body = _client(app_mod).get("/llms.txt").text
    assert "https://sentinelsafeguard.net/onion" in body
