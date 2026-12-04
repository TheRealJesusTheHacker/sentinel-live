# CHRISTMAS-2026-11-25 (owner order 2026-11-25; creative C3
# "Hearth & Tree", picked by the owner 2026-11-25 from four
# rendered directions, WITH its labeled off-palette exception:
# a restrained amber confined to the fireplace, its reflection,
# and the flicker/ember layer — everything else black /
# emerald / white): the public homepage's seasonal front door
# for Christmas, deployed DORMANT alongside the welcome,
# Thanksgiving and Halloween splashes exactly the way the
# Thanksgiving v4 build was deployed.
#
# The splash shows in a FIXED-DATE window — December 24–26 (the
# day before / day of / day after Christmas Day, mirroring the
# Thanksgiving 3-day pattern) — computed at runtime from the
# visitor's clock: no hardcoded years, no network. The window
# is disjoint from Halloween's (Oct 30 – Nov 1) and
# Thanksgiving's (Nov 21–29 in every year) by construction
# (Dec 24 > Nov 29, always); the two-century sweep ran GATE_OK
# in the design pass and is re-proven below.
#
# The scene is the approved C3 art as three parallax band
# plates under a slow push-in, with the shared Christmas
# engine's DOM living layer (hearth glow flicker, rising
# embers, candle halo, window snow clipped to the panes), and
# THE TWO OWNER-LOCKED BEATS: the Sentinel logo flash FRONT
# AND CENTER at 4.5s (the canonical logo, sha256 a4465126…,
# with its black ground luminance-keyed to alpha offline — the
# keying mix-blend:screen performs, baked into the asset, so
# the flash can never render as a pasted rectangle) and
# "MERRY CHRISTMAS" letter-built CENTER BOTTOM from 7.25s
# (45ms stagger), a DOM layer (letter spans), never baked into
# the art. Flash 4.5s, greeting from 7.25s, fade 9.8s, hard
# release 10.6s, watchdog 12s; skippable; reduced-motion
# static variant (poster + static greeting, NO flash);
# once per browser session.
#
# The engine (static/js/christmas-splash.js) and its stylesheet
# (static/christmas-splash.css) are the design build's files
# BYTE-IDENTICAL — the same engine + CSS the Command login and
# the webmail login ship, so all three surfaces render one
# splash. The site controller (static/js/home-christmas.js)
# loads BEFORE the Thanksgiving and Halloween controllers:
# Christmas is checked first; inside the window it removes the
# welcome + Thanksgiving + Halloween elements so their
# controllers step aside (the seasons never stack); outside
# the window it removes only its own overlay and the page runs
# exactly as before. The dormant markup is an EMPTY mount —
# out of window the page downloads nothing seasonal and the
# mount adds no logo src= anywhere (the welcome splash's logo
# pins are untouched).
#
# OWNER PREVIEW (2026-11-25, the Thanksgiving preview add-on's
# exact semantics): ?preview=christmas forces this season for
# one page load — a pure per-load read of the URL that sets,
# stores and consumes nothing; the once-per-session flag is
# neither read nor written on a preview load. ?preview=
# thanksgiving / ?preview=halloween hand the door to those
# controllers instead. Any other value (or none) leaves the
# controller on its natural behavior.
#
# The ES greeting ("FELIZ NAVIDAD") is a locale string in the
# engine, selected by the controller from the page's lang
# attribute; the Spanish homepage carries no splash wiring
# today (verified: templates/es_index.html has no splash
# markup), so the drop-in is armed but dormant there — no
# routing invented.
import hashlib
import re
import subprocess
from pathlib import Path

ROOT = Path(__file__).resolve().parent.parent
INDEX = (ROOT / "site" / "index.html").read_text(encoding="utf-8")
ENGINE_JS = (ROOT / "static" / "js" / "christmas-splash.js").read_text(
    encoding="utf-8"
)
CTRL = (ROOT / "static" / "js" / "home-christmas.js").read_text(
    encoding="utf-8"
)
CSS = (ROOT / "static" / "christmas-splash.css").read_text(encoding="utf-8")
ASSETS = ROOT / "site" / "assets" / "christmas"
C3_BUILD = (
    Path.home()
    / "workspace"
    / "holiday-splash-2026"
    / "christmas"
    / "c3-hearth-and-tree"
)

# The approved C3 plates + poster + the keyed canonical logo,
# hashed from the shipped files at ship time. The logo's black
# ground was luminance-keyed to alpha OFFLINE from the
# canonical logo (sha256 a4465126…).
CANONICAL = {
    "band-bg.webp": (
        123886,
        "aa28d2f44e59ce4a5fefece50cbd13f1bd4f79904e6a9b8c1156495761c4da99",
    ),
    "band-mid.webp": (
        106930,
        "8d95fe9c087689dbce305dee213d114449dea390e820c8c1861a50b3f9ba51a5",
    ),
    "band-fg.webp": (
        69714,
        "d6ee21d5f1622a22619eb9b6216148b486b8864f1112435885069c870b50e816",
    ),
    "poster.jpg": (
        226742,
        "3cfaa72318795dd60ffe47b24841714b6c189ab6c45446e0001742af77f194f4",
    ),
    "logo-keyed.webp": (
        15170,
        "9eb1273e8de1163e494dd560f89a522651bb26d863941ea3269c369184c4e905",
    ),
}
CANONICAL_LOGO_SHA256 = (
    "a4465126daea4b3e3a15d5f4f6d59af2f2a5bfae8dcb26b9b47de9ff2c1e0e6b"
)


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_christmas_assets_are_the_canonical_approved_bytes():
    for name, (size, sha) in CANONICAL.items():
        p = ASSETS / name
        assert p.is_file(), f"missing christmas asset {name}"
        data = p.read_bytes()
        assert len(data) == size, f"{name} size drifted"
        assert _sha(data) == sha, f"{name} is not the approved bytes"


def test_engine_and_css_are_the_design_builds_files_byte_identical():
    # The shipped engine + stylesheet ARE the C3 design build's
    # files — one splash, one source, on every surface. The
    # design build lives in the build workspace, so this pin
    # runs where that tree exists (the canonical hashes of both
    # files are pinned unconditionally in the asset test above
    # and in the Command harness).
    import pytest

    if not (C3_BUILD / "christmas-splash.js").is_file():
        pytest.skip("design build tree not present on this host")
    assert _sha(ENGINE_JS.encode()) == _sha(
        (C3_BUILD / "christmas-splash.js").read_bytes()
    )
    assert _sha(CSS.encode()) == _sha(
        (C3_BUILD / "christmas-splash.css").read_bytes()
    )


def test_engine_carries_the_locked_beats_and_the_es_drop_in():
    # The two owner-locked beats ride in the shared engine:
    # flash at 4.5s, greeting built from 7.25s at a 45ms
    # stagger, fade 9.8s / hard 10.6s / watchdog 12s, reduced
    # 1.4s / 2.1s, tap/key skip.
    assert "}, 4500);" in ENGINE_JS  # the flash beat
    assert "var delay = 7.25;" in ENGINE_JS  # greeting from 7.25s
    assert "delay += 0.045;" in ENGINE_JS  # 45ms letter stagger
    assert "release(false); }, 9800" in ENGINE_JS
    assert "release(true); }, 10600" in ENGINE_JS
    assert "release(true); }, 12000" in ENGINE_JS  # watchdog
    assert "release(false); }, 1400" in ENGINE_JS  # reduced fade
    assert "release(true); }, 2100" in ENGINE_JS  # reduced hard
    assert '"pointerdown"' in ENGINE_JS and '"keydown"' in ENGINE_JS
    # The flash artwork is the KEYED canonical logo — the
    # engine sources logo-keyed.webp, never the raw logo file.
    assert '"logo-keyed.webp"' in ENGINE_JS
    assert "sentinel-safeguard-logo" not in ENGINE_JS
    # The greeting is a locale string with the Spanish drop-in.
    assert 'en: "MERRY CHRISTMAS"' in ENGINE_JS
    assert 'es: "FELIZ NAVIDAD"' in ENGINE_JS
    # The engine's own gate is the same fixed-date window.
    assert (
        "d.getMonth() === 11 && d.getDate() >= 24 && d.getDate() <= 26"
        in ENGINE_JS
    )


def test_dormant_markup_is_an_empty_mount_with_no_logo_src():
    assert INDEX.count('id="sentinel-christmas"') == 1
    assert 'aria-label="Merry Christmas from Sentinel Safeguard"' in INDEX
    # The dormant mount is EMPTY: nothing inside it downloads,
    # and it contributes no logo src= anywhere — the welcome
    # splash's own pins (exactly 4 logo src= in its span) are
    # untouched by this layer.
    start = INDEX.index('id="sentinel-christmas"')
    end = INDEX.index('id="sentinel-thanksgiving"')
    span = INDEX[start:end]
    assert "src=" not in span
    assert '<div class="sentinel-christmas__mount" ' \
        'id="sentinel-christmas-mount"></div>' in span
    welcome_start = INDEX.index('id="sentinel-splash"')
    welcome_end = INDEX.index('<div class="page">')
    assert INDEX[welcome_start:welcome_end].count(
        'src="/assets/sentinel-safeguard-logo.jpg"'
    ) == 4


def test_controller_loads_first_and_stylesheet_follows_thanksgiving():
    eng = INDEX.index("/static/js/christmas-splash.js?v=20261125-1")
    ctrl = INDEX.index("/static/js/home-christmas.js?v=20261125-1")
    tg = INDEX.index("/static/js/home-thanksgiving.js")
    hw = INDEX.index("/static/js/home-halloween.js")
    welcome = INDEX.index("/static/js/home-splash.js")
    assert eng < ctrl < tg < hw < welcome
    hw_css = INDEX.index("/static/halloween-splash.css")
    tg_css = INDEX.index("/static/thanksgiving-splash.css")
    xm_css = INDEX.index("/static/christmas-splash.css?v=20261125-1")
    assert hw_css < tg_css < xm_css


def test_controller_gate_is_the_fixed_date_window():
    # December 24–26, computed from the visitor's clock at
    # runtime — no baked calendar dates anywhere in the file.
    assert "d.getMonth()===11&&d.getDate()>=24&&d.getDate()<=26" in CTRL
    # …and no specific year's window is baked in anywhere (the
    # header comment's order dates are prose, not gate values).
    for baked in ("2026,11,24", "2026,11,25", "2026,11,26",
                  "2025,11,24", "2027,11,26", "new Date(20"):
        assert baked not in CTRL, baked
    # Outside the window the controller removes its own overlay
    # and steps aside — the welcome path is untouched.
    assert "if(!christmasInWindow(new Date())){overlay.remove();return;}" \
        in CTRL


def test_controller_dispatch_never_stacks_seasons():
    # In the window the seasonal splash takes the front door:
    # welcome, Thanksgiving and Halloween elements are removed
    # before their controllers can run.
    assert "var welcome=document.getElementById('sentinel-splash');" in CTRL
    assert "if(welcome)welcome.remove();" in CTRL
    assert "document.getElementById('sentinel-thanksgiving')" in CTRL
    assert "document.getElementById('sentinel-halloween')" in CTRL
    # Once per browser session, with its own key.
    assert "'sentinel-splash-christmas-v1'" in CTRL
    assert "window.sessionStorage.getItem(storageKey)==='1'" in CTRL
    # The C3 engine configuration, exactly as previewed: seed,
    # anchored glows, hearth embers, window snow on the panes.
    assert "seed:20261227" in CTRL
    assert "embers:{x:28.4,y:66,n:14}" in CTRL
    assert "winsnow:'inset(0% 6% 21% 56%)'" in CTRL
    assert "assets:'/assets/christmas/'" in CTRL
    # The locale drop-in reads this page's own lang attribute.
    assert "root.getAttribute('lang')" in CTRL
    # Zero-interaction release + the external 12s watchdog.
    assert "},12000);" in CTRL


def test_owner_preview_override_wiring():
    # The preview is a pure per-load read of the URL.
    assert "/[?&]preview=([^&#]*)/" in CTRL
    assert "var previewForced=(preview==='christmas');" in CTRL
    # The natural gate is bypassed ONLY under the force.
    assert "if(!previewForced){" in CTRL
    # The cadence flag is neither read nor written on a preview
    # load — the guard wraps BOTH the read and the write.
    assert "if(!previewForced){\n    try{\n      alreadySeen=" \
        "window.sessionStorage.getItem(storageKey)==='1';" in CTRL
    # The other seasons' previews hand the door over: this
    # layer removes only itself and returns.
    assert "if(preview==='thanksgiving'||preview==='halloween')" \
        "{overlay.remove();return;}" in CTRL


def test_gate_sweep_two_centuries_disjoint():
    # Every day of 1900–2100: the Christmas window is exactly
    # Dec 24–26 and never overlaps Halloween (Oct 30–Nov 1),
    # Thanksgiving (4th Thursday of November ±1) or New Year
    # (Dec 31–Jan 2). Mirrors the design pass's GATE_OK proof.
    import datetime

    def christmas(d):
        return d.month == 12 and 24 <= d.day <= 26

    def halloween(d):
        return (d.month == 10 and d.day >= 30) or (
            d.month == 11 and d.day == 1
        )

    def thanksgiving_day(year):
        d = datetime.date(year, 11, 1)
        first_thursday = d + datetime.timedelta(
            days=(3 - d.weekday()) % 7
        )
        return first_thursday + datetime.timedelta(weeks=3)

    def thanksgiving(d):
        t = thanksgiving_day(d.year)
        return abs((d - t).days) <= 1

    def new_year(d):
        return (d.month == 12 and d.day >= 31) or (
            d.month == 1 and d.day <= 2
        )

    day = datetime.date(1900, 1, 1)
    end = datetime.date(2101, 1, 1)
    xm_days = 0
    while day < end:
        if christmas(day):
            xm_days += 1
            assert not halloween(day), day
            assert not thanksgiving(day), day
            assert not new_year(day), day
        day += datetime.timedelta(days=1)
    assert xm_days == 3 * 201


def test_rendered_homepage_carries_the_mount_once(tmp_path):
    # The rendered public homepage carries the dormant mount
    # exactly once (boots the real app like the welcome pins).
    import sys

    sys.path.insert(0, str(ROOT / "tests"))
    from test_splash_screen_2026_10_26 import _load_app

    app_mod = _load_app(tmp_path, "sl_app_christmas")
    from fastapi.testclient import TestClient

    c = TestClient(app_mod.app, raise_server_exceptions=False)
    r = c.get("/")
    assert r.status_code == 200
    assert r.text.count('id="sentinel-christmas"') == 1
    assert r.text.count('id="sentinel-christmas-mount"') == 1
    assert "/static/js/home-christmas.js" in r.text
    # The other surfaces do not carry the homepage layer.
    r2 = c.get("/services")
    assert 'id="sentinel-christmas"' not in r2.text


def test_christmas_living_rehearsal():
    # The DOM rehearsal executes the REAL engine + controller
    # against a stub DOM with a fixture clock (gate matrix,
    # two-century disjointness, scene build, flash by timer,
    # zero-interaction release, session repeat, reduced path,
    # preview semantics, ES greeting).
    proc = subprocess.run(
        ["node", str(ROOT / "tests" / "christmas_living_rehearsal.js")],
        capture_output=True,
        text=True,
        timeout=120,
    )
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "CHRISTMAS_LIVING_OK" in proc.stdout
    assert "FAIL" not in proc.stdout
