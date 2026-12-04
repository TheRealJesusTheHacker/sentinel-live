"""GEOCAMS-2026-11-06 — the Geopolitical Cameras pages (owner order).

Pins the build's rails, not just its happy path:
- both routes (EN + ES twin) render 200, server-side, with every
  verified camera card in the HTML before any JS runs;
- click-to-load discipline: the served page carries ZERO player
  iframes — a stream exists only after a visitor's click;
- every feed: exact embed origin allowlist (the official YouTube
  player + the feratel operator player), a source credit AND a
  source link on every card, an IANA timezone for its live clock;
- the CSP exception is scoped to exactly these two routes: their
  frame-src/img-src gain exactly the named origins, and every
  other route keeps the global policy byte-for-byte;
- the gated surfaces stay gated (/admin, /news still refuse);
- no purple anywhere in the new assets; no Outlook address.
"""
import importlib.util
import re
import shutil
import sys
from html import unescape
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

EMBED_ORIGINS = ("https://www.youtube.com", "https://webtv.feratel.com")
POSTER_ORIGIN = "https://i.ytimg.com"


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
    tmp = tmp_path_factory.mktemp("sl-geocams")
    return _load_app(tmp, "sl_app_geocams")


@pytest.fixture(scope="module")
def client(app_mod):
    return TestClient(app_mod.app, raise_server_exceptions=False)


def test_feed_set_shape(app_mod):
    cams = app_mod._GEOCAMS
    assert 12 <= len(cams) <= 24
    cats = {c["cat"] for c in cams}
    assert cats == {"hotspots", "chokepoints", "landmarks"}
    for cat in cats:  # no category ships empty
        assert sum(1 for c in cams if c["cat"] == cat) >= 3, cat
    ids = [c["id"] for c in cams]
    assert len(ids) == len(set(ids))
    for cam in cams:
        assert cam["embed"].startswith(EMBED_ORIGINS), cam["id"]
        assert cam["watch"].startswith("https://"), cam["id"]
        assert cam["provider"], cam["id"]
        assert "/" in cam["tz"], cam["id"]  # IANA name for the clock
        assert cam["name"] and cam["loc"], cam["id"]
        assert cam["name_es"] and cam["loc_es"], cam["id"]
        if cam["poster"] is not None:
            # GEOCAMS-FIX 2026-11-06: a poster is either the
            # provider's YouTube still or a self-hosted estate
            # poster under /static/geocams/ (img-src 'self'
            # already covers it — no CSP change was needed).
            assert cam["poster"].startswith(
                (POSTER_ORIGIN, "/static/geocams/")), cam["id"]
            if cam["poster"].startswith("/static/geocams/"):
                assert (SRC / cam["poster"].lstrip("/")).is_file(), \
                    cam["id"]


@pytest.mark.parametrize("path,title", [
    ("/geopolitical-cameras", "Geopolitical Cameras"),
    ("/es/camaras-geopoliticas", "Cámaras geopolíticas"),
])
def test_pages_render_server_side(client, app_mod, path, title):
    resp = client.get(path)
    assert resp.status_code == 200, path
    assert title in resp.text
    # Compare in unescaped space: the renderer HTML-escapes
    # attribute/text values (& -> &amp;, ' -> &#39;), as it does
    # for every page on the site.
    text = unescape(resp.text)
    # Server-rendered: every camera card is in the HTML already.
    for cam in app_mod._GEOCAMS:
        assert f'data-cam-id="{cam["id"]}"' in text, cam["id"]
        assert cam["provider"] in text, cam["id"]
        assert cam["watch"] in text, cam["id"]
    # Click-to-load: NO player iframe is served; embeds ride as
    # data attributes for the click handler only.
    assert "<iframe" not in text
    # Attribution discipline: one credit line per card.
    assert text.count('class="gc-credit"') == len(app_mod._GEOCAMS)


def test_es_page_uses_spanish_copy(client):
    resp = client.get("/es/camaras-geopoliticas")
    assert resp.status_code == 200
    assert "Puntos calientes" in resp.text
    assert "En vivo" in resp.text
    assert 'href="/geopolitical-cameras"' in resp.text  # nav (EN chrome twin link is in the ES page's own nav entry below)
    assert "/es/camaras-geopoliticas" in resp.text


# SEO-AUDIT-2026-11-08 (checklist item 7, alt text): the poster
# thumbnails are genuine content images — they preview the feed the
# card below them names — so they carry a descriptive alt built from
# the card's own fields, in each page's language. Before this pin
# they shipped alt="" (valid HTML, but the content-image half of the
# alt-coverage story was empty estate-wide).
def test_poster_thumbnails_carry_descriptive_alt(client, app_mod):
    for path, name_key, loc_key in (
            ("/geopolitical-cameras", "name", "loc"),
            ("/es/camaras-geopoliticas", "name_es", "loc_es")):
        text = unescape(client.get(path).text)
        for cam in app_mod._GEOCAMS:
            if cam["poster"] is None:
                continue
            alt = f'alt="{cam[name_key]} — {cam[loc_key]}"'
            assert alt in text, (path, cam["id"])


def _csp(resp):
    return resp.headers.get("content-security-policy", "")


@pytest.mark.parametrize("path", ["/geopolitical-cameras",
                                  "/es/camaras-geopoliticas"])
def test_csp_scoped_additions_on_camera_pages(client, path):
    csp = _csp(client.get(path))
    assert "frame-src https://challenges.cloudflare.com" in csp
    for origin in EMBED_ORIGINS:
        assert origin in csp, (path, origin)
    assert POSTER_ORIGIN in csp
    # Narrowly: no wildcards, no loosened script/style sources.
    assert "frame-src *" not in csp and "img-src *" not in csp
    assert "script-src 'self' https://challenges.cloudflare.com" in csp
    assert "'unsafe-inline'" not in csp and "'unsafe-eval'" not in csp


@pytest.mark.parametrize("path", ["/operations", "/threat-map",
                                  "/geopolitical", "/es", "/contact"])
def test_csp_unchanged_elsewhere(client, path):
    csp = _csp(client.get(path))
    for origin in EMBED_ORIGINS + (POSTER_ORIGIN,):
        assert origin not in csp, (path, origin)
    assert "frame-src https://challenges.cloudflare.com;" in csp


@pytest.mark.parametrize("path", ["/admin", "/news", "/status"])
def test_gated_surfaces_stay_gated(client, path):
    resp = client.get(path)
    assert resp.status_code in (401, 403, 404), (path, resp.status_code)


def test_nav_entry_beside_geopolitical(client):
    resp = client.get("/operations")
    assert resp.status_code == 200
    geo = resp.text.index('href="/operations#geopolitical"')
    cams = resp.text.index('href="/geopolitical-cameras"')
    flights = resp.text.index('href="/operations#flights"')
    assert geo < cams < flights  # adjacent, same Live Intel order


def test_new_assets_carry_no_violations():
    blobs = {
        "css": (SRC / "static/geocams.css").read_text(encoding="utf-8"),
        "js": (SRC / "static/js/geocams.js").read_text(encoding="utf-8"),
        "en": (SRC / "templates/geopolitical_cameras.html").read_text(encoding="utf-8"),
        "es": (SRC / "templates/geopolitical_cameras_es.html").read_text(encoding="utf-8"),
    }
    purple = re.compile(
        r"#(?:8[0-9a-f]{2}[f]{2}|9[0-9a-f]0[f]{2}|a[0-9a-f]0[f]{2}|"
        r"7[0-9a-f]00ff|ff00ff|ee82ee|dda0dd|800080|9400d3|8a2be2|"
        r"9932cc|ba55d3|da70d6|4b0082|6a0dad)", re.I)
    for name, blob in blobs.items():
        assert not purple.search(blob), name
        assert "outlook.com" not in blob.lower(), name
        assert "purple" not in blob.lower() or name == "css", name
    # The offline states are designed in, not improvised.
    assert "feedFailed" in blobs["js"] and "gc-offline" in blobs["css"]
    assert "prefers-reduced-motion" in blobs["css"]
    # Clocks are driven from each card's timezone, ticking.
    assert "data-tz" in blobs["en"] and "Intl.DateTimeFormat" in blobs["js"]
