"""Premium welcome splash pins (2026-10-26).

The splash is the public homepage's front-door moment only: the real
Sentinel Safeguard logo and WELCOME, shown once per browser session,
with interaction skip, an animation-independent fallback, reduced
motion treatment, and no ability to block a visitor when JavaScript
is unavailable. These pins intentionally inspect the static homepage
source as shipped and the homepage as rendered; every other public
surface must stay splash-free.
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
HOME = SRC / "site" / "index.html"
LOGO = "/assets/sentinel-safeguard-logo.jpg"


def _home() -> str:
    return HOME.read_text(encoding="utf-8")


# CSP pass 2026-10-27: the splash stylesheet and controller moved out
# of the homepage into same-origin asset files (a strict CSP forbids
# inline style/script). The pins below read them where they live;
# the splash markup itself is still pinned in the homepage source.
def _home_css() -> str:
    return (SRC / "static" / "site-home.css").read_text(encoding="utf-8")


def _home_js() -> str:
    return (SRC / "static" / "js" / "home-splash.js").read_text(
        encoding="utf-8")


def _splash_block(html: str) -> str:
    start = html.index('id="sentinel-splash"')
    end = html.index('<div class="page">', start)
    return html[start:end]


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
    tmp = tmp_path_factory.mktemp("sl-splash")
    return _load_app(tmp, "sl_app_splash")


def test_homepage_has_one_splash_with_the_real_logo_and_welcome():
    html = _home()
    assert html.count('id="sentinel-splash"') == 1
    splash = _splash_block(html)
    assert splash.count(f'src="{LOGO}"') == 4  # base + three slices
    assert 'data-text="WELCOME"' in splash
    assert "".join(re.findall(r"<span[^>]*>([A-Z])</span>", splash)) == "WELCOME"
    assert (SRC / "site" / "assets" / "sentinel-safeguard-logo.jpg").is_file()


def test_splash_is_only_in_the_static_homepage_source():
    assert 'id="sentinel-splash"' in _home()
    for rel in ("site/report-issue/index.html", "site/ticket/index.html",
                "templates/base.html", "templates/index.html"):
        assert 'id="sentinel-splash"' not in (
            SRC / rel).read_text(encoding="utf-8"), rel


@pytest.mark.parametrize("path", ["/", "/index.html"])
def test_rendered_homepage_routes_carry_the_splash_once(app_mod, path):
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get(path)
    assert resp.status_code == 200
    assert resp.text.count('id="sentinel-splash"') == 1
    assert LOGO in _splash_block(resp.text)


@pytest.mark.parametrize("path", ["/report-issue", "/ticket", "/operations",
                                  "/contact", "/sentinel-news"])
def test_other_public_surfaces_do_not_carry_the_splash(app_mod, path):
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get(path)
    assert resp.status_code == 200, path
    assert 'id="sentinel-splash"' not in resp.text, path


def test_splash_precedes_the_page_and_is_hidden_without_javascript():
    html = _home()
    assert html.index('id="sentinel-splash"') < html.index('<div class="page">')
    assert re.search(r'id="sentinel-splash"[^>]*\bhidden\b', html)
    assert ".sentinel-splash[hidden]{display:none!important}" in _home_css()


def test_once_per_session_skip_and_fallback_logic_are_present():
    html = _home_js()
    for token in (
        "window.sessionStorage.getItem(storageKey)",
        "window.sessionStorage.setItem(storageKey,'1')",
        "splash.addEventListener('pointerdown',dismiss",
        "splash.addEventListener('click',dismiss)",
        "window.addEventListener('keydown',dismiss,true)",
        # Retimed 2026-10-26 (owner feedback): longer clean hold —
        # fade at ~3.9s, force-dismiss fallback ~4.7s, watchdog 5.5s.
        # Reduced motion stays brief (620 / 1250).
        "dismissTimer=window.setTimeout(dismiss,reduced?620:3900)",
        "hardTimer=window.setTimeout(removeSplash,reduced?1250:4700)",
        "},5500);",
    ):
        assert token in html, token


def test_scroll_lock_is_applied_and_removed_by_the_controller():
    assert "html.splash-lock,body.splash-lock{overflow:hidden!important" in _home_css()
    html = _home_js()
    assert "root.classList.add('splash-lock')" in html
    assert "root.classList.remove('splash-lock')" in html
    assert "document.documentElement.classList.remove('splash-lock')" in html


def test_reduced_motion_gets_a_clean_static_splash():
    css = _home_css()
    reduced = css[css.index("@media(prefers-reduced-motion:reduce){.sentinel-splash"):]
    assert ".sentinel-splash__slice" in reduced
    assert "display:none!important" in reduced
    assert "animation:none!important" in reduced
    assert "window.matchMedia('(prefers-reduced-motion: reduce)').matches" in _home_js()


def test_animation_sequence_is_layered_and_transform_opacity_only():
    css = _home_css()
    for name in ("splashScan", "splashLogoResolve", "splashSliceOne",
                 "splashSliceTwo", "splashSliceThree", "splashLetterIn",
                 "splashWordGhost", "splashTrace"):
        assert f"@keyframes {name}" in css, name
    splash_css = css[css.index("Premium welcome splash"):]
    # The glitch layers animate transform/opacity; no width/height/top/
    # left keyframe layout work sneaks into the premium sequence.
    keyframes = "".join(re.findall(r"@keyframes[^{]+\{(.*?)\}\s*(?=@keyframes|@media|\s*$)",
                                   splash_css, flags=re.S))
    assert "width:" not in keyframes
    assert "height:" not in keyframes


def test_splash_stays_inside_the_black_emerald_white_system():
    css = _home_css()
    splash_css = css[css.index("Premium welcome splash"):]
    assert "#060806" in splash_css
    assert "#00e676" in splash_css
    assert "#eafff3" in splash_css
    for forbidden in ("purple", "violet", "magenta", "fuchsia", "rainbow",
                      "rgb(255,0", "rgb(0,0,255", "#ff0000", "#0000ff"):
        assert forbidden not in splash_css.lower(), forbidden


def test_homepage_nav_still_places_sentinel_news_after_insights(app_mod):
    # ESTATE-SIMPLIFY-2026-11-02 superseded the flat nav this pin
    # was written against (where Insights preceded Sentinel News):
    # the homepage header is now 7 grouped menus + the Book CTA,
    # and inside the Learn menu Sentinel News comes FIRST. The
    # pin now asserts the grouped chrome as it actually is —
    # scoped to the nav, so body links cannot satisfy it.
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get("/")
    assert resp.status_code == 200
    nav = resp.text[resp.text.index('<nav class="site-nav"'):]
    nav = nav[:nav.index("</nav>")]
    # NAV-COVERAGE-2026-11-29: Products is its own group now
    # (8 summaries); Learn gains What We Found + While You
    # Sleep after the Library (see the href pin below).
    assert re.findall(r"<summary>(.*?)</summary>", nav) == [
        "Services", "Products", "Protect Yourself", "Live Intel",
        "Kansas City", "Learn", "About", "Contact"]
    assert '<a class="nav-cta" href="/book">Book an Appointment</a>' in nav
    learn = re.search(
        r"<summary>Learn</summary>(.*?)</details>", nav, re.S).group(1)
    assert re.findall(r'href="([^"]+)"', learn) == [
        "/sentinel-news",
        # NEWS-ARCHIVE-2026-11-27: the by-month archive's nav
        # entry, directly after Sentinel News.
        "/sentinel-news/archive", "/insights",
        # MORE-CONTENT-2026-11-09 (item A3): the Security
        # Library's nav entry, after Insights.
        "/library",
        # NAV-COVERAGE-2026-11-29: What We Found + While You
        # Sleep join Learn directly after the Library.
        "/what-we-found", "/while-you-sleep",
        "/ask-a-hacker",
        "/academy-for-business",
        "https://command.sentinelsafeguard.net/library"]
    assert learn.index('href="/sentinel-news"') < learn.index(
        'href="/insights"')
