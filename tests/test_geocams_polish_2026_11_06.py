"""GEOCAMS-POLISH 2026-11-06 — polish pass after the 09:27 CST
rendered verification of the fix pass (record §11).

Two items pinned:

- ITEM 1 ("undefined" in the Times Square — Duffy Square viewer):
  the text is the PROVIDER's, burned into AE Signage's own video
  signal — it is visible in the provider's own live still served
  by i.ytimg (fetched with no Sentinel page involved), over the
  camera picture itself. Nothing on our side can put it there:
  the viewer meta bar sits below the stage in normal flow, and
  the only element the script ever lays over the stage is the
  centered loading note, whose text comes solely from the
  localized string table and is removed on the player's load
  event. These tests pin that our side stays that way: neither
  template carries the word, the script assigns the overlay's
  text from the string table only, and no served page emits an
  "undefined" text node.

- ITEM 2 (Kyiv poster honesty): the designed poster's own label
  line is printed on the image file, but the card thumb is a
  16:9 frame with object-fit: cover and the poster is 4:3, so
  the label sits below the rendered crop — a visitor never sees
  it. The designed-poster fact therefore also rides in the card
  anatomy as a visible caption (gc-poster-note) under exactly
  the one designed poster in the set, in both languages.
"""
import importlib.util
import shutil
import sys
from html import unescape
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

EN_NOTE = "Designed poster — this provider offers no still image."
ES_NOTE = "Póster diseñado — este proveedor no ofrece imagen fija."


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
    tmp = tmp_path_factory.mktemp("sl-geocams-polish")
    return _load_app(tmp, "sl_app_geocams_polish")


@pytest.fixture(scope="module")
def client(app_mod):
    return TestClient(app_mod.app, raise_server_exceptions=False)


def test_designed_poster_flag_is_unique_to_kyiv(app_mod):
    flagged = [c for c in app_mod._GEOCAMS if c.get("poster_designed")]
    assert len(flagged) == 1
    assert flagged[0]["id"] == "kyiv-multi"
    assert flagged[0]["poster"] == "/static/geocams/kyiv-multi.jpg"
    # The other self-hosted poster (Berlin) is the operator's own
    # real camera still — it must NOT carry the designed note.
    berlin = next(c for c in app_mod._GEOCAMS
                  if c["id"] == "berlin-brandenburg")
    assert not berlin.get("poster_designed")


@pytest.mark.parametrize("path,note", [
    ("/geopolitical-cameras", EN_NOTE),
    ("/es/camaras-geopoliticas", ES_NOTE),
])
def test_poster_note_renders_once_per_page(client, path, note):
    resp = client.get(path)
    assert resp.status_code == 200, path
    text = unescape(resp.text)
    assert text.count('class="gc-poster-note"') == 1, path
    assert text.count(note) == 1, path


def test_poster_note_style_and_cache_bust():
    css = (SRC / "static/geocams.css").read_text(encoding="utf-8")
    body = css.split(".gc-poster-note {", 1)[1].split("}", 1)[0]
    assert "font-family: var(--font-mono)" in body
    for tpl in ("templates/geopolitical_cameras.html",
                "templates/geopolitical_cameras_es.html"):
        html = (SRC / tpl).read_text(encoding="utf-8")
        assert "gc-poster-note" in html, tpl
        assert "geocams.css?v=20261106-3" in html, tpl


def test_viewer_side_never_renders_undefined(client):
    # The templates carry no such string at all.
    for tpl in ("templates/geopolitical_cameras.html",
                "templates/geopolitical_cameras_es.html"):
        html = (SRC / tpl).read_text(encoding="utf-8")
        assert "undefined" not in html, tpl
    # The script's only stage overlay is the loading note, and its
    # text is assigned from the localized string table only —
    # there is no code path that writes a data value into the
    # stage (where the provider's burned-in text was seen).
    js = (SRC / "static/js/geocams.js").read_text(encoding="utf-8")
    assert js.count("opening.textContent") == 2
    assert "opening.textContent = T.loading" in js
    assert "opening.textContent = T.slow" in js
    # And no served page emits an "undefined" text node.
    for path in ("/geopolitical-cameras", "/es/camaras-geopoliticas"):
        resp = client.get(path)
        assert resp.status_code == 200, path
        assert ">undefined<" not in unescape(resp.text), path
