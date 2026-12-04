"""Thanksgiving splash pins (2026-11-01, owner order; V4 creative
approved 2026-11-01, "Perfect").

Inside the Thanksgiving window — Wednesday through Friday of
Thanksgiving week, where Thanksgiving is the FOURTH THURSDAY OF
NOVEMBER, computed at runtime from the visitor's clock, never
hardcoded — the public homepage's front door is the seasonal
Thanksgiving splash instead of the welcome splash. The V4 creative
(the owner-approved feast-hero living scene) carries NO video at
all: the rejected T-N1 AI video is gone, and the scene is the
approved art as three parallax band plates (bg/mid/fg WebP) under
a slow push-in, with layered DOM living animation (fire, candles,
smoke, steam, leaves in three depth classes, fireflies, moon,
mist). Two owner-locked beats ride on top: the Sentinel logo
FLASH lands FRONT AND CENTER at ~4.5s (full lockup, glitch sear,
bloom, shockwave rings, shimmer hold, scene dimmed behind), and
the "HAPPY THANKSGIVING" greeting builds letter by letter into
the scene's CENTER BOTTOM band from ~7.25s. Timing follows the
approved composite: fade 9.8s, hard release 10.6s, watchdog 12s.
Outside the window the seasonal overlay removes itself and the
welcome splash runs exactly as before. The window is disjoint
from Halloween's (Oct 30 - Nov 1) by construction — the earliest
Thanksgiving Wednesday is November 21 — and that is pinned below
for two centuries of years.
"""
import hashlib
import shutil
import subprocess
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

from test_splash_screen_2026_10_26 import _load_app

SRC = Path(__file__).resolve().parent.parent
HOME = SRC / "site" / "index.html"
BAND_BG = "/assets/thanksgiving-band-bg.webp"
BAND_MID = "/assets/thanksgiving-band-mid.webp"
BAND_FG = "/assets/thanksgiving-band-fg.webp"
POSTER = "/assets/thanksgiving-feast-poster.jpg"
LOGO = "/assets/sentinel-safeguard-logo.jpg"
REJECTED = "thanksgiving-first-harvest-watch"
CANON_BAND_SHA256 = {
    "thanksgiving-band-bg.webp": "270c6440100860276f501c698c1085baac90b2e82b709b9f8ca89e5d00775166",
    "thanksgiving-band-mid.webp": "87abc2d879eebc96fcf8ce8c3212d67afe092265bf276eaa697b6b595d4cd04d",
    "thanksgiving-band-fg.webp": "9c71e8ef4ec1c97a3f353fe89492641ac3929a4cdff94ff250508788c8c6a4bc",
}
CANON_BAND_SIZES = {
    "thanksgiving-band-bg.webp": 55806,
    "thanksgiving-band-mid.webp": 89712,
    "thanksgiving-band-fg.webp": 66844,
}
CANON_POSTER_SHA256 = "2277110ca1497d1d0a8201a14aec3c68053d662a104ceebc752cd4a668f98373"
CANON_POSTER_SIZE = 195893
CANON_LOGO_SHA256 = "a44651264857fa0eda8ccfdea16c05f6125743a284430dd8bbbd331bf5d96533"


def _home() -> str:
    return HOME.read_text(encoding="utf-8")


def _tg_js() -> str:
    return (SRC / "static" / "js" / "home-thanksgiving.js").read_text(
        encoding="utf-8")


def _tg_css() -> str:
    return (SRC / "static" / "thanksgiving-splash.css").read_text(
        encoding="utf-8")


def _tg_block(html: str) -> str:
    start = html.index('id="sentinel-thanksgiving"')
    end = html.index('id="sentinel-halloween"', start)
    return html[start:end]


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-thanksgiving")
    return _load_app(tmp, "sl_app_thanksgiving")


def test_homepage_has_one_thanksgiving_splash_with_bands_and_poster():
    html = _home()
    assert html.count('id="sentinel-thanksgiving"') == 1
    block = _tg_block(html)
    for band in (BAND_BG, BAND_MID, BAND_FG):
        assert f'data-band="{band}"' in block
        assert (SRC / "site" / "assets" / band.rsplit("/", 1)[1]).is_file()
    assert f'data-poster="{POSTER}"' in block
    assert (SRC / "site" / "assets" / "thanksgiving-feast-poster.jpg").is_file()


def test_the_rejected_video_creative_is_gone_everywhere():
    # The T-N1 AI video the owner rejected must not be reachable:
    # no file in the served assets, no reference in markup, JS, CSS.
    assert not (SRC / "site" / "assets" / f"{REJECTED}.mp4").exists()
    assert not (SRC / "site" / "assets" / f"{REJECTED}-poster.jpg").exists()
    for text in (_home(), _tg_js(), _tg_css()):
        assert REJECTED not in text
        assert "first-harvest-watch" not in text
    block = _tg_block(_home())
    assert "<video" not in block


def test_canonical_asset_bytes():
    for name, sha in CANON_BAND_SHA256.items():
        data = (SRC / "site" / "assets" / name).read_bytes()
        assert hashlib.sha256(data).hexdigest() == sha, name
        assert len(data) == CANON_BAND_SIZES[name], name
        assert data[0:4] == b"RIFF" and data[8:12] == b"WEBP", name
    poster = (SRC / "site" / "assets" / "thanksgiving-feast-poster.jpg").read_bytes()
    assert hashlib.sha256(poster).hexdigest() == CANON_POSTER_SHA256
    assert len(poster) == CANON_POSTER_SIZE
    logo = (SRC / "site" / "assets" / "sentinel-safeguard-logo.jpg").read_bytes()
    assert hashlib.sha256(logo).hexdigest() == CANON_LOGO_SHA256


def test_markup_carries_the_v4_scene_layers_and_the_two_beats():
    block = _tg_block(_home())
    for cls in ("tg-base", "tg-scene", "tg-bands", "tg-expo",
                "tg-fx tg-fx--bg", "tg-fx tg-fx--mid", "tg-moonh",
                "tg-fireglow", "tg-candles", "tg-embers tg-embers--ambient",
                "tg-embers tg-embers--burst", "tg-mist tg-mist--a",
                "tg-mist tg-mist--b", "tg-mist tg-mist--c",
                "tg-leaves tg-leaves--far", "tg-leaves tg-leaves--mid",
                "tg-leaves tg-leaves--near", "tg-dim", "tg-flash",
                "tg-flash__bloom", "tg-ring tg-ring--a", "tg-ring tg-ring--b",
                "tg-scrim", "tg-greet"):
        assert f'class="{cls}"' in block, cls
    # Four anchored puff sources (fire smoke, chimney smoke,
    # turkey steam, bread steam).
    for anchor in ("smoke-fire", "smoke-chimney", "steam-turkey", "steam-bread"):
        assert f'data-anchor="{anchor}"' in block, anchor
    # The greeting slot ships empty — the controller builds the
    # letters; the text itself is never baked into the page.
    assert '<p class="tg-greet" aria-hidden="true"></p>' in block
    # The flash carries the canonical logo, base + two glitch
    # slices. The source rides in data-logo (assigned by the
    # controller only in-window) so the dormant markup downloads
    # nothing seasonal out-of-window — and the welcome splash's own
    # logo pins, which count src= occurrences, stay as they were.
    assert block.count(f'data-logo="{LOGO}"') == 3
    assert f'src="{LOGO}"' not in block
    for cls in ("tg-flash__img--base", "tg-flash__img--a", "tg-flash__img--b"):
        assert cls in block, cls
    # Structure: bands first, the flash over the scene, the
    # greeting INSIDE the scene as its last layer (bottom-center
    # band), the skip line outside the scene.
    bands_at = block.index('class="tg-bands"')
    flash_at = block.index('class="tg-flash"')
    greet_at = block.index('class="tg-greet"')
    skip_at = block.index("sentinel-thanksgiving__skip")
    assert bands_at < flash_at < greet_at < skip_at


def test_thanksgiving_splash_is_homepage_only():
    for rel in ("site/report-issue/index.html", "site/ticket/index.html",
                "templates/base.html", "templates/index.html"):
        assert 'id="sentinel-thanksgiving"' not in (
            SRC / rel).read_text(encoding="utf-8"), rel


def test_controller_order_thanksgiving_then_halloween_then_welcome():
    html = _home()
    assert html.index("/static/js/home-thanksgiving.js") < html.index(
        "/static/js/home-halloween.js") < html.index(
        "/static/js/home-splash.js")
    assert html.index("/static/thanksgiving-splash.css") > 0
    import re
    assert re.search(r'id="sentinel-thanksgiving"[^>]*\bhidden\b', html)


@pytest.mark.parametrize("path", ["/", "/index.html"])
def test_rendered_homepage_carries_the_thanksgiving_splash_once(app_mod, path):
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get(path)
    assert resp.status_code == 200
    assert resp.text.count('id="sentinel-thanksgiving"') == 1
    assert BAND_MID in _tg_block(resp.text)


@pytest.mark.parametrize("path", ["/report-issue", "/ticket", "/operations",
                                  "/contact", "/sentinel-news"])
def test_other_public_surfaces_do_not_carry_the_thanksgiving_splash(app_mod, path):
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get(path)
    assert resp.status_code == 200, path
    assert 'id="sentinel-thanksgiving"' not in resp.text, path


def _thanksgiving_day(year: int) -> date:
    """Mirror of the controller's computation: fourth Thursday."""
    nov1 = date(year, 11, 1)
    # Python weekday(): Monday=0 .. Thursday=3 (JS getDay() uses 4).
    first_thursday = nov1 + timedelta(days=(3 - nov1.weekday()) % 7)
    return first_thursday + timedelta(days=21)


@pytest.mark.parametrize("year,first,last", [
    (2025, date(2025, 11, 26), date(2025, 11, 28)),
    (2026, date(2026, 11, 25), date(2026, 11, 27)),
    (2027, date(2027, 11, 24), date(2027, 11, 26)),
    (2028, date(2028, 11, 22), date(2028, 11, 24)),
])
def test_computed_window_matches_the_brief(year, first, last):
    t = _thanksgiving_day(year)
    assert t.weekday() == 3  # Thursday
    assert t - timedelta(days=1) == first
    assert t + timedelta(days=1) == last


def test_window_never_collides_with_halloween_1900_to_2100():
    for year in range(1900, 2101):
        t = _thanksgiving_day(year)
        window = {t - timedelta(days=1), t, t + timedelta(days=1)}
        halloween = {date(year, 10, 30), date(year, 10, 31), date(year, 11, 1)}
        assert not (window & halloween), year
        assert min(window) >= date(year, 11, 21), year


def test_gate_is_computed_visitor_local_no_hardcoded_dates():
    js = _tg_js()
    # The computation itself is in the shipped controller…
    assert "function thanksgivingDay(year)" in js
    assert "new Date(year,10,1).getDay()" in js
    assert "return firstThursday+21" in js
    assert "if(d.getMonth()!==10)return false" in js
    assert "return day>=t-1&&day<=t+1" in js
    assert "thanksgivingInWindow(new Date())" in js
    # …and no specific year's window is baked in anywhere.
    for baked in ("2026,10,25", "2026,10,26", "2026,10,27",
                  "Nov 25", "Nov 26", "Nov 27", "11/26"):
        assert baked not in js, baked
    for forbidden in ("fetch(", "XMLHttpRequest", "Date.UTC", "getUTC"):
        assert forbidden not in js, forbidden


def test_outside_the_window_the_welcome_splash_is_untouched():
    js = _tg_js()
    assert "if(!thanksgivingInWindow(new Date())){overlay.remove();return;}" in js
    welcome_js = (SRC / "static" / "js" / "home-splash.js").read_text(
        encoding="utf-8")
    assert "sentinel-splash-welcome-v1" in welcome_js


def test_controller_wiring_bands_living_flash_and_timers():
    js = _tg_js()
    for token in (
        "sentinel-splash-thanksgiving-v1",
        "window.sessionStorage.getItem(storageKey)",
        "window.sessionStorage.setItem(storageKey,'1')",
        "overlay.addEventListener('pointerdown',dismiss",
        "window.addEventListener('keydown',dismiss,true)",
        # The scene: band plates assigned at show time from
        # data-band; the living layers are built by buildLiving.
        "getAttribute('data-band')",
        "buildLiving()",
        "var CANDLES=[",
        "'smoke-fire'", "'smoke-chimney'", "'steam-turkey'", "'steam-bread'",
        # The logo flash beat: timer-armed at 4.5s, class-driven,
        # logo sources assigned at show time from data-logo, the
        # scene dim riding the same timer.
        "flash.classList.add('is-flash')",
        "scene.classList.add('tg-flash-on')",
        "},4500);",
        "getAttribute('data-logo')",
        "flash.querySelectorAll('img')",
        # Reduced motion: the poster still, sourced from data-poster.
        "getAttribute('data-poster')",
        "overlay.classList.add('is-reduced')",
        # Release family per the approved composite: fade 9.8s,
        # hard 10.6s, watchdog 12s; reduced brief at 1.4s / 2.1s.
        "dismissTimer=window.setTimeout(dismiss,reduced?1400:9800)",
        "hardTimer=window.setTimeout(removeSplash,reduced?2100:10600)",
        "},12000);",
        "var text='HAPPY THANKSGIVING'",
    ):
        assert token in js, token
    # The rejected creative's wiring is gone from the controller:
    # no video element is created or queried, no mp4 is referenced.
    assert "querySelector('video')" not in js
    assert "createElement('video')" not in js
    assert ".mp4" not in js


def test_stylesheet_animates_the_v4_layers_and_stills_for_reduced_motion():
    css = _tg_css()
    for keyframes in ("@keyframes tgBreathe", "@keyframes tgPushBg",
                      "@keyframes tgPushMid", "@keyframes tgPushFg",
                      "@keyframes tgExpo", "@keyframes tgMoonPulse",
                      "@keyframes tgMistA", "@keyframes tgMistB",
                      "@keyframes tgFireIn", "@keyframes tgFlicker",
                      "@keyframes tgBurstEnv", "@keyframes tgEmberRise",
                      "@keyframes tgPuffRise", "@keyframes tgFlame",
                      "@keyframes tgHaloFlicker", "@keyframes tgFly",
                      "@keyframes tgLeafFall", "@keyframes tgDim",
                      "@keyframes tgLogoEnv", "@keyframes tgBloom",
                      "@keyframes tgRing", "@keyframes tgLogoPunch",
                      "@keyframes tgShimmer", "@keyframes tgFlashBase",
                      "@keyframes tgFlashSliceA", "@keyframes tgFlashSliceB",
                      "@keyframes tgScrimIn", "@keyframes tgGreetIn",
                      "@keyframes tgGreetGlow", "@keyframes tgSceneGlow"):
        assert keyframes in css, keyframes
    # Geometry, owner spec: the flash is centered over the scene
    # with the lockup at ~70% of frame height, screen-blended
    # (luminance key — never a pasted rectangle)…
    assert ".tg-flash{position:absolute;inset:0" in css
    assert "align-items:center;justify-content:center" in css
    assert ".tg-flash__box{position:relative;height:70%" in css
    assert "mix-blend-mode:screen" in css
    # …and the greeting is pinned to the scene's bottom-center.
    assert ".tg-greet{position:absolute;left:0;right:0;bottom:5.2%" in css
    assert "text-align:center" in css
    # Greeting letters: 17 delay lines (the gap span needs none),
    # the first at the composite's 7.25s build beat, staggered
    # 45ms — the last letter in at 7.97s, built by ~8.35s.
    assert css.count(".tg-greet__ch:nth-child(") == 17
    assert ".tg-greet.is-on .tg-greet__ch:nth-child(1){animation-delay:7.25s}" in css
    assert ".tg-greet.is-on .tg-greet__ch:nth-child(18){animation-delay:7.97s}" in css
    # The flash envelope ENDS invisible — a beat, not a sticker.
    assert "@keyframes tgLogoEnv{0%{opacity:0}5%{opacity:1}69%{opacity:1}100%{opacity:0}}" in css
    reduced = css[css.index("@media (prefers-reduced-motion: reduce)"):]
    assert ".tg-flash,.tg-expo{display:none!important}" in reduced
    assert ".tg-leaves" in reduced
    assert "animation:none!important" in reduced


def test_thanksgiving_css_stays_inside_the_site_palette():
    css = _tg_css()
    assert "#060806" in css
    assert ".sentinel-thanksgiving[hidden]{display:none!important}" in css
    for forbidden in ("purple", "violet", "magenta", "fuchsia", "rainbow",
                      "#ff0000", "#0000ff"):
        assert forbidden not in css.lower(), forbidden


def test_dom_rehearsal_passes():
    if not shutil.which("node"):
        pytest.skip("node is not installed on this host (the rehearsal "
                    "runs on the build VM, where it passes)")
    proc = subprocess.run(
        ["node", str(SRC / "tests" / "thanksgiving_living_rehearsal.js")],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0 and "THANKSGIVING_LIVING_OK" in proc.stdout, \
        proc.stdout[-2000:] + proc.stderr[-500:]


def test_owner_preview_override_wiring():
    """Owner add-on 2026-11-01: ?preview=thanksgiving forces the
    season for ONE page load so the owner can see the shipped
    splash on demand. The override is a pure per-load URL read:
    the cadence flag is neither read nor written under preview
    (the guarded block below), the natural gate line survives
    untouched for non-preview loads, and the Halloween overlay is
    removed under preview so the seasons never stack. The mirror
    override lives in the Halloween controller."""
    js = _tg_js()
    assert "function previewSeason()" in js
    assert "(window.location&&window.location.search)" in js
    assert "var previewForced=(preview==='thanksgiving');" in js
    assert "if(preview==='halloween'){overlay.remove();return;}" in js
    # The natural gate line is preserved verbatim, merely guarded.
    assert "if(!thanksgivingInWindow(new Date())){overlay.remove();return;}" in js
    assert "if(!previewForced){" in js
    # Cadence tokens still present (they run for natural loads).
    assert "window.sessionStorage.getItem(storageKey)" in js
    assert "window.sessionStorage.setItem(storageKey,'1')" in js
    # Preview-only: the other season's overlay steps aside.
    assert "document.getElementById('sentinel-halloween')" in js
    hw = (SRC / "static" / "js" / "home-halloween.js").read_text(
        encoding="utf-8")
    assert "var previewForced=(pv==='halloween');" in hw
    assert "if(pv==='thanksgiving'){overlay.remove();return;}" in hw
    assert "(month===9&&day>=30)||(month===10&&day===1)||previewForced" in hw
    assert "if(!inWindow){overlay.remove();return;}" in hw
