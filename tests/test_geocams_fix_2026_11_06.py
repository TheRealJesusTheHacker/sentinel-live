"""GEOCAMS-FIX 2026-11-06 — fix pass after the rendered QA pass.

The real-browser QA (2026-11-06 09:09–09:13 CST) found three
feeds dead in the featured viewer, two cards with blank posters,
one flag-graphic poster, and a wrapping credit line. These tests
pin the resolutions so none of it can silently regress:

- the dead video IDs (Singapore p39VVXzGdwI, Hong Kong
  7XT3EY_1NPU, EarthCam Times Square z-jYdOIKcTQ) are gone from
  the feed set entirely — Singapore and Hong Kong were REMOVED
  (no verified-playing replacement existed), Times Square was
  REPLACED with AE Signage's own Duffy Square 4K stream;
- every card now carries a poster (no None, no blank gradient);
- the Kyiv featured card's poster is the estate-designed stream
  poster, not the provider's flag graphic;
- the credit line is a flex row whose provider span truncates
  and whose source link can never wrap.
"""
import importlib.util
import shutil
import sys
from html import unescape
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

DEAD_IDS = ("p39VVXzGdwI", "7XT3EY_1NPU", "z-jYdOIKcTQ",
            # LAUNCH-CHECKLIST-2026-12-01: two more streams died.
            "nGmDNck8upA", "-Uq9P6xOi6s")
DEAD_CAM_IDS = ("singapore-strait", "hong-kong-harbour",
                "ukraine-live-now", "yerevan-north-station")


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
    tmp = tmp_path_factory.mktemp("sl-geocams-fix")
    return _load_app(tmp, "sl_app_geocams_fix")


@pytest.fixture(scope="module")
def client(app_mod):
    return TestClient(app_mod.app, raise_server_exceptions=False)


def test_dead_feeds_never_come_back(app_mod):
    ids = {c["id"] for c in app_mod._GEOCAMS}
    assert not (ids & set(DEAD_CAM_IDS))
    blob = " ".join(
        f'{c["embed"]} {c["watch"]} {c["poster"]}'
        for c in app_mod._GEOCAMS)
    for dead in DEAD_IDS:
        assert dead not in blob
    # The count is the new reality: 21 shipped, 2 removed in the
    # 2026-11-06 fix, 2 more removed 2026-12-01 (dead streams).
    assert len(app_mod._GEOCAMS) == 17
    # Chokepoints keep a real bench after the removals.
    assert sum(1 for c in app_mod._GEOCAMS
               if c["cat"] == "chokepoints") >= 3


def test_times_square_replacement(app_mod):
    ts = next(c for c in app_mod._GEOCAMS
              if c["id"] == "nyc-times-square")
    assert ts["embed"].endswith("/pv-2pVViNwc")
    assert ts["provider"].startswith("AE Signage")
    assert "Duffy Square" in ts["name"]
    assert "Duffy Square" in ts["name_es"]


def test_every_card_has_a_real_poster(app_mod):
    for cam in app_mod._GEOCAMS:
        assert cam["poster"], cam["id"]
    by_id = {c["id"]: c for c in app_mod._GEOCAMS}
    # Berlin: self-hosted still from the operator's own player.
    assert by_id["berlin-brandenburg"]["poster"] == \
        "/static/geocams/berlin-brandenburg.jpg"
    # Hamburg: the channel's current live-stream still.
    assert by_id["hamburg-elbe"]["poster"].startswith(
        "https://i.ytimg.com/vi/P1A1b3R3Se4/")
    # Kyiv featured: estate-designed poster, not the flag graphic.
    assert by_id["kyiv-multi"]["poster"] == \
        "/static/geocams/kyiv-multi.jpg"
    for rel in ("static/geocams/berlin-brandenburg.jpg",
                "static/geocams/kyiv-multi.jpg"):
        f = SRC / rel
        assert f.is_file() and f.stat().st_size > 10_000, rel


@pytest.mark.parametrize("path,count_line", [
    ("/geopolitical-cameras", "17 cameras"),
    ("/es/camaras-geopoliticas", "17 cámaras"),
])
def test_pages_state_the_new_count(client, path, count_line):
    resp = client.get(path)
    assert resp.status_code == 200, path
    text = unescape(resp.text)
    assert count_line in text, path
    assert 'data-cam-id="singapore-strait"' not in text
    assert 'data-cam-id="hong-kong-harbour"' not in text
    for dead in DEAD_IDS:
        assert dead not in text, (path, dead)
    # Every card renders a poster image now — no fallback spans.
    assert "gc-thumb-fallback" not in text
    assert text.count("<img src=") >= 17


def test_credit_line_cannot_wrap():
    css = (SRC / "static/geocams.css").read_text(encoding="utf-8")
    assert ".gc-credit {" in css
    body = css.split(".gc-credit {", 1)[1].split("}", 1)[0]
    assert "display: flex" in body
    src = css.split(".gc-credit .gc-credit-src {", 1)[1].split("}", 1)[0]
    assert "text-overflow: ellipsis" in src
    assert "white-space: nowrap" in src
    link = css.split(".gc-credit a {", 1)[1].split("}", 1)[0]
    assert "white-space: nowrap" in link
    for tpl in ("templates/geopolitical_cameras.html",
                "templates/geopolitical_cameras_es.html"):
        html = (SRC / tpl).read_text(encoding="utf-8")
        assert 'class="gc-credit-src"' in html, tpl
        assert "geocams.css?v=20261106-3" in html, tpl
