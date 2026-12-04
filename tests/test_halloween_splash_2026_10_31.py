"""Halloween splash pins (2026-10-31, owner order).

Inside October 30 - November 1 (visitor-local), the public homepage's
front door is the seasonal Night Watch video splash instead of the
welcome splash: the Sentinel watchman under a full moon, with an
animated HAPPY HALLOWEEN greeting composited into the video itself in
clear space below the art's own name block (the name is never covered).
Outside the window the seasonal overlay removes itself and the welcome
splash runs exactly as before. These pins inspect the shipped static
sources and the rendered homepage; every other public surface stays
splash-free, and no asset beyond the same-origin video/poster is
introduced.
"""
import re
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_splash_screen_2026_10_26 import _load_app

SRC = Path(__file__).resolve().parent.parent
HOME = SRC / "site" / "index.html"
VIDEO = "/assets/halloween-night-watch.mp4"
POSTER = "/assets/halloween-night-watch-poster.jpg"


def _home() -> str:
    return HOME.read_text(encoding="utf-8")


def _halloween_js() -> str:
    return (SRC / "static" / "js" / "home-halloween.js").read_text(
        encoding="utf-8")


def _halloween_css() -> str:
    return (SRC / "static" / "halloween-splash.css").read_text(
        encoding="utf-8")


def _halloween_block(html: str) -> str:
    start = html.index('id="sentinel-halloween"')
    end = html.index('<div class="page">', start)
    return html[start:end]


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-halloween")
    return _load_app(tmp, "sl_app_halloween")


def test_homepage_has_one_halloween_splash_with_video_and_poster():
    html = _home()
    assert html.count('id="sentinel-halloween"') == 1
    block = _halloween_block(html)
    assert f'data-src="{VIDEO}"' in block
    assert f'data-poster="{POSTER}"' in block
    # The greeting is composited into the video art; the page must not
    # carry a competing text rendering of it.
    assert "HAPPY HALLOWEEN" not in block
    assert (SRC / "site" / "assets" / "halloween-night-watch.mp4").is_file()
    assert (SRC / "site" / "assets" / "halloween-night-watch-poster.jpg").is_file()


def test_halloween_splash_is_homepage_only():
    for rel in ("site/report-issue/index.html", "site/ticket/index.html",
                "templates/base.html", "templates/index.html"):
        assert 'id="sentinel-halloween"' not in (
            SRC / rel).read_text(encoding="utf-8"), rel


def test_halloween_controller_loads_before_the_welcome_controller():
    html = _home()
    assert html.index("/static/js/home-halloween.js") < html.index(
        "/static/js/home-splash.js")
    assert 'id="sentinel-halloween"' in html
    assert re.search(r'id="sentinel-halloween"[^>]*\bhidden\b', html)


@pytest.mark.parametrize("path", ["/", "/index.html"])
def test_rendered_homepage_carries_the_halloween_splash_once(app_mod, path):
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get(path)
    assert resp.status_code == 200
    assert resp.text.count('id="sentinel-halloween"') == 1
    assert VIDEO in _halloween_block(resp.text)


@pytest.mark.parametrize("path", ["/report-issue", "/ticket", "/operations",
                                  "/contact", "/sentinel-news"])
def test_other_public_surfaces_do_not_carry_the_halloween_splash(app_mod, path):
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get(path)
    assert resp.status_code == 200, path
    assert 'id="sentinel-halloween"' not in resp.text, path


def test_date_gate_is_visitor_local_oct30_to_nov1():
    js = _halloween_js()
    # Visitor-local clock only: month is 0-based (9 = October,
    # 10 = November); no network, no server date, no stored date.
    assert "(month===9&&day>=30)||(month===10&&day===1)" in js
    assert "new Date()" in js
    assert "getMonth()" in js and "getDate()" in js
    for forbidden in ("fetch(", "XMLHttpRequest", "Date.UTC", "getUTC"):
        assert forbidden not in js, forbidden


def test_outside_the_window_the_welcome_splash_is_untouched():
    js = _halloween_js()
    # The seasonal overlay removes itself and returns before touching
    # anything else; the welcome controller is not modified at all.
    assert "if(!inWindow){overlay.remove();return;}" in js
    welcome_js = (SRC / "static" / "js" / "home-splash.js").read_text(
        encoding="utf-8")
    assert "sentinel-splash-welcome-v1" in welcome_js


def test_once_per_session_skip_and_fallback_logic_are_present():
    js = _halloween_js()
    for token in (
        "sentinel-splash-halloween-v1",
        "window.sessionStorage.getItem(storageKey)",
        "window.sessionStorage.setItem(storageKey,'1')",
        "overlay.addEventListener('pointerdown',dismiss",
        "overlay.addEventListener('click',dismiss)",
        "window.addEventListener('keydown',dismiss,true)",
        # Greeting settles ~3.6s in the video; fade at 6.4s, hard
        # release at 7.3s, watchdog at 9.0s. Reduced motion is brief.
        "dismissTimer=window.setTimeout(dismiss,reduced?1400:6400)",
        "hardTimer=window.setTimeout(removeSplash,reduced?2100:7300)",
        "},9000);",
    ):
        assert token in js, token


def test_reduced_motion_shows_the_poster_still_without_the_video():
    js = _halloween_js()
    assert "window.matchMedia('(prefers-reduced-motion: reduce)').matches" in js
    assert "data-poster" in js
    css = _halloween_css()
    reduced = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    assert "animation:none" in reduced


def test_halloween_css_stays_inside_the_site_palette():
    css = _halloween_css()
    assert "#060806" in css
    assert ".sentinel-halloween[hidden]{display:none!important}" in css
    for forbidden in ("purple", "violet", "magenta", "fuchsia", "rainbow",
                      "#ff0000", "#0000ff", "orange"):
        assert forbidden not in css.lower(), forbidden


def test_video_asset_is_self_hosted_mp4_with_faststart_shape():
    data = (SRC / "site" / "assets" / "halloween-night-watch.mp4").read_bytes()
    assert data[4:8] == b"ftyp"
    # moov before mdat (faststart) so the intro streams immediately.
    assert data.index(b"moov") < data.index(b"mdat")
    # The greeting band makes the canvas taller than the source art:
    # the shipped file is the composited final, not the raw source.
    assert len(data) > 2_000_000
