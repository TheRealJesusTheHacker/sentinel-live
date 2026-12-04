"""M-18 icon state-morph pins (ICON-MORPH-2026-11-07), SITE lane.

Shipped: (a) play/pause morph on the Sentinel News Audio Cyber
Brief player — a real button beside each episode's native
<audio> element; one SVG shape morphs triangle <-> two bars in
300 ms (CSS transforms/opacity only), driven by and mirroring
the media element's genuine play/pause/ended state, with
aria-pressed + Play:/Pause: labels as the semantics and an
instant swap under prefers-reduced-motion.

Skipped by the honest-fit rule (pinned here so a later edit
cannot quietly bolt a morph onto a control that does not
genuinely change that state): download story-arc (the only
download surfaces are plain-text links with the download
attribute — no icon, no button state, no observable progress),
theme switch (estate is dark-only, no theme toggle exists),
search<->X (the archive search is a plain always-visible GET
form — no toggle, no clear control), send arc (every submit on
the site is a text-only button with no icon), unlock spring
(the public site has no login or lock state).
"""
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

MP3_BYTES = b"ID3\x03\x00\x00\x00\x00\x00\x00\x00fake-mp3-for-tests"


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
    tmp = tmp_path_factory.mktemp("sl-icon-morph")
    return _load_app(tmp, "sl_app_icon_morph")


@pytest.fixture()
def audio_dir(app_mod, tmp_path):
    d = tmp_path / "audio-brief"
    d.mkdir()
    app_mod._AUDIO_DIR = d
    return d


# ---------------------------------------------------------- assets

def test_m18_css_playpause_morph():
    css = (SRC / "static/motion.css").read_text(encoding="utf-8")
    assert ".m18-playpause" in css
    assert ".m18-pp-tri" in css and ".m18-pp-bar-l" in css
    assert ".m18-pp-bar-r" in css
    assert ".m18-playpause.is-playing .m18-pp-tri" in css
    assert ".m18-playpause.is-playing .m18-pp-bar" in css
    # The morph is 300 ms, transforms/opacity only (M-18 sanction).
    assert "transform 300ms" in css and "opacity 300ms" in css
    # Palette rail: no new hex colors beyond the estate set the
    # motion suite already pins for this file.
    hexes = set(re.findall(r"#[0-9a-fA-F]{6}\b", css))
    assert hexes <= {"#00e676", "#060806", "#00c853", "#0a0d0a",
                     "#0e130e", "#f2f7f2", "#ff8a80", "#ff5252",
                     "#ffb300", "#04150a", "#9db8a4"}, hexes


def test_m18_css_reduced_motion_collapses_morph():
    css = (SRC / "static/motion.css").read_text(encoding="utf-8")
    reduced = css[css.rindex("@media (prefers-reduced-motion: reduce)"):]
    assert ".m18-playpause" in reduced
    assert ".m18-pp-icon path" in reduced
    assert "transition: none" in reduced


def test_m18_js_wires_real_media_state():
    js = (SRC / "static/js/icon-morph.js").read_text(encoding="utf-8")
    assert "data-m18-playpause" in js
    assert "audio.play()" in js and "audio.pause()" in js
    # State mirrors the media element, not just the click.
    for ev in ("'play'", "'pause'", "'ended'"):
        assert ev in js
    assert "aria-pressed" in js and "is-playing" in js


def test_m18_cache_busts():
    for tpl in ("base.html", "base_es.html"):
        t = (SRC / "templates" / tpl).read_text(encoding="utf-8")
        assert "/static/motion.css?v=20261107-1" in t, tpl
    home = (SRC / "site/index.html").read_text(encoding="utf-8")
    assert "/static/motion.css?v=20261107-1" in home
    news = (SRC / "templates/sentinel_news.html").read_text(
        encoding="utf-8")
    assert "/static/js/icon-morph.js?v=20261107-1" in news


# ---------------------------------------------------------- template

def test_m18_template_button_shape():
    t = (SRC / "templates/sentinel_news.html").read_text(
        encoding="utf-8")
    assert 'class="m18-episode"' in t
    assert "data-m18-playpause" in t
    assert 'aria-pressed="false"' in t
    assert 'aria-label="Play: {{ ep.title }}"' in t
    assert 'class="m18-pp-tri"' in t
    assert 'class="m18-pp-bar m18-pp-bar-l"' in t
    assert 'class="m18-pp-bar m18-pp-bar-r"' in t
    # The native player stays — seek/volume are not taken away.
    assert "<audio controls" in t


def test_m18_rendered_with_published_episode(app_mod, audio_dir):
    entry = {"slug": "episode-001",
             "title": "Sentinel Audio Cyber Brief — Episode 1",
             "date": "2026-10-31", "state": "published",
             "audio_file": "episode-001.mp3",
             "duration_seconds": 213.4}
    (audio_dir / "episodes.json").write_text(
        json.dumps({"episodes": [entry]}), encoding="utf-8")
    (audio_dir / "episode-001.mp3").write_bytes(MP3_BYTES)
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    r = client.get("/sentinel-news")
    assert r.status_code == 200
    assert "data-m18-playpause" in r.text
    assert 'aria-label="Play: Sentinel Audio Cyber Brief' in r.text
    assert "/static/js/icon-morph.js?v=20261107-1" in r.text
    assert "<audio controls" in r.text


def test_m18_no_player_no_button(app_mod, audio_dir):
    (audio_dir / "episodes.json").write_text(
        json.dumps({"episodes": []}), encoding="utf-8")
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    r = client.get("/sentinel-news")
    assert r.status_code == 200
    assert "data-m18-playpause" not in r.text


# ------------------------------------------------- honest-fit skips

def test_m18_skipped_patterns_not_bolted_on():
    # No M-18 classes/handlers for the five skipped sub-patterns
    # anywhere in the shipped templates or static JS/CSS.
    haystacks = []
    for p in (SRC / "templates").glob("*.html"):
        haystacks.append(p.read_text(encoding="utf-8"))
    for p in (SRC / "static/js").glob("*.js"):
        haystacks.append(p.read_text(encoding="utf-8"))
    haystacks.append(
        (SRC / "static/motion.css").read_text(encoding="utf-8"))
    blob = "\n".join(haystacks)
    for marker in ("m18-download", "m18-theme", "m18-search",
                   "m18-send", "m18-unlock", "theme-toggle"):
        assert marker not in blob, marker


def test_m18_search_stays_a_plain_form():
    # The archive search has no toggle/clear control to morph:
    # pinning its plain shape documents the search<->X skip.
    t = (SRC / "templates/sentinel_news_search.html").read_text(
        encoding="utf-8")
    assert 'type="search"' in t
    assert "m18" not in t
