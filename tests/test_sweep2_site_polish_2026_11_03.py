"""SWEEP2-2026-11-03 pins — site metadata + Spanish error pages.

  * Pages that used to fall back to the /operations description
    ("live operations — public threat, geopolitical, and flight
    tracking") now carry their own page-accurate descriptions;
    /operations itself keeps that exact text as its own block.
  * Templated pages carry a canonical link matching og:url.
  * A browser hitting a missing /es/* path gets the Spanish 404
    in the Spanish chrome; the EN 404 shape is unchanged.
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
BROWSER = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}
OPS_DESC = ("Sentinel Safeguard live operations — public threat, "
            "geopolitical, and flight tracking for Kansas City, MO.")


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    shutil.copytree(SRC / "templates", tmp / "templates")
    shutil.copytree(SRC / "static", tmp / "static")
    if (SRC / "insights").is_dir():
        shutil.copytree(SRC / "insights", tmp / "insights")
    (tmp / "config.yaml").write_text("server:\n  port: 8443\n", encoding="utf-8")
    feeds_spec = importlib.util.spec_from_file_location("feeds", tmp / "feeds.py")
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
    tmp = tmp_path_factory.mktemp("sl-sweep2")
    return _load_app(tmp, "sl_app_sweep2")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _desc(body):
    return re.search(r'<meta name="description" content="(.*?)"', body).group(1)


@pytest.mark.parametrize("path", ["/about", "/book", "/contact",
                                  "/services", "/tools", "/faq",
                                  "/how-it-works", "/who-we-protect",
                                  "/sentinel-news", "/insights",
                                  "/kc-scam-alerts"])
def test_pages_have_own_descriptions(app_mod, path):
    body = _client(app_mod).get(path).text
    d = _desc(body)
    assert d != OPS_DESC, path
    assert "live operations — public threat" not in d, path


def test_operations_keeps_its_description(app_mod):
    body = _client(app_mod).get("/operations").text
    assert _desc(body) == OPS_DESC


@pytest.mark.parametrize("path", ["/about", "/operations",
                                  "/es/servicios", "/es/reservar"])
def test_canonical_matches_path(app_mod, path):
    body = _client(app_mod).get(path).text
    assert ('<link rel="canonical" href="https://sentinelsafeguard.net%s">'
            % path) in body, path


def test_spanish_404_for_es_paths(app_mod):
    resp = _client(app_mod).get("/es/no-existe-esto", headers=BROWSER)
    assert resp.status_code == 404
    assert "text/html" in resp.headers["content-type"]
    assert '<html lang="es">' in resp.text
    # NIGHT-WATCH-GNOMES-2026-11-08 (owner copy rule, deliberate
    # re-pin): the ES 404 is now the big code + one short everyday
    # sentence (entity-spelled in source, same rendered text).
    assert '<h1 class="code">404</h1>' in resp.text
    assert "Esa p&aacute;gina se escap&oacute;." in resp.text
    assert 'href="/es/servicios"' in resp.text


def test_english_404_unchanged(app_mod):
    resp = _client(app_mod).get("/no-such-page", headers=BROWSER)
    assert resp.status_code == 404
    assert '<html lang="en">' in resp.text
    assert '<h1 class="code">404</h1>' in resp.text
    assert "That page wandered off." in resp.text


def test_es_pages_have_spanish_descriptions(app_mod):
    for path in ("/es/servicios", "/es/reservar", "/es/contacto"):
        d = _desc(_client(app_mod).get(path).text)
        assert "cita previa" in d, path
