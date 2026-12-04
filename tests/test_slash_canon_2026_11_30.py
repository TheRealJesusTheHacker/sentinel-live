"""Trailing-slash canonicalization pins (SLASH-CANON-2026-11-30).

Every application route is registered WITHOUT a trailing slash,
but the slashed variant of a section root (/sentinel-news/,
/support/, ...) answered the 404 page: the root StaticFiles mount
claims every otherwise-unmatched path, so the router's own slash
redirect (which fires only when NO route matches) never fired and
the static fallback 404'd. The _SlashRedirectMiddleware in app.py
canonicalizes instead — the same pure-ASGI pattern as the www-host
layer:

  * a slashed path whose stripped form is claimed by a real
    application route (FULL match for the method, mounts excluded)
    answers 301 (GET) to the stripped path, query preserved;
  * the static pages that NEED their slash (/report-issue/,
    /ticket/ — served by the root mount) are untouched: their
    stripped paths match no application route;
  * unknown slashed paths still 404, and /api keeps its existing
    contract (no redirect);
  * a wrong-method request is never redirected (the match must be
    FULL, so POST to a GET-only page's slashed form is NOT a 301).
"""
import importlib.util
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
def client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-slash-canon")
    mod = _load_app(tmp, "sl_app_slash_canon")
    return TestClient(mod.app, follow_redirects=False)


@pytest.mark.parametrize("slashed,canonical", [
    ("/sentinel-news/", "/sentinel-news"),
    ("/sentinel-news/archive/", "/sentinel-news/archive"),
    ("/support/", "/support"),
    ("/products/", "/products"),
    ("/about/", "/about"),
    ("/trust/", "/trust"),
    ("/book/", "/book"),
    ("/onion/", "/onion"),
    ("/es/noticias/archivo/", "/es/noticias/archivo"),
    ("/sentinel-news/some-story/", "/sentinel-news/some-story"),
])
def test_slashed_route_redirects_to_canonical(client, slashed, canonical):
    r = client.get(slashed)
    assert r.status_code == 301
    assert r.headers["location"] == canonical


def test_query_string_survives_the_redirect(client):
    r = client.get("/sentinel-news/?page=2")
    assert r.status_code == 301
    assert r.headers["location"] == "/sentinel-news?page=2"


def test_redirect_target_serves(client):
    r = client.get("/sentinel-news/", follow_redirects=True)
    assert r.status_code == 200


def test_canonical_paths_unaffected(client):
    assert client.get("/sentinel-news").status_code == 200
    assert client.get("/support").status_code == 200


def test_static_slash_pages_untouched(client):
    # Served by the root mount WITH their slash; the stripped forms
    # match no application route, so nothing may redirect them.
    assert client.get("/report-issue/").status_code == 200
    assert client.get("/ticket/").status_code == 200
    r = client.get("/report-issue")
    assert r.status_code == 307  # the mount's own slash redirect
    assert r.headers["location"].endswith("/report-issue/")


def test_unknown_slashed_path_still_404(client):
    assert client.get("/nope/").status_code == 404


def test_api_carve_out_no_redirect(client):
    r = client.get("/api/app/stripe/status/")
    assert r.status_code != 301
    assert "location" not in r.headers


def test_alias_chain_still_lands(client):
    r = client.get("/downloads/")
    assert r.status_code == 301
    assert r.headers["location"] == "/downloads"
    r2 = client.get("/downloads/", follow_redirects=True)
    assert r2.status_code == 200


def test_wrong_method_never_redirected(client):
    r = client.post("/sentinel-news/")
    assert r.status_code not in (301, 308)
    assert "location" not in r.headers
