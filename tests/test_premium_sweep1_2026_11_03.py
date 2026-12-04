"""ESTATE-PREMIUM-2026-11-03 (Sweep 1) pins — the site premium finish.

The simplification format is frozen; this sweep refined only the
finish. These pins hold: the shared design-language tokens in
style.css :root, the premium layer in every touched stylesheet,
the 20261103-2 version bump everywhere a changed stylesheet is
referenced, the polish-restored active-nav highlight surviving
byte-for-byte in behavior, and a reduced-motion guard in every
touched stylesheet. No existing pin was deleted or weakened for
this sweep; the palette guard gained the design tokens by its
own deliberate-addition rule (see test_theme_palette.py).
"""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent


def _css(name):
    return (SRC / "static" / name).read_text(encoding="utf-8")


def test_design_language_tokens_in_style_root():
    css = _css("style.css")
    for token in (
        "--surface: #0a0d0a", "--surface-2: #0e130e",
        "--green: #00e676", "--green-deep: #00c853",
        "--ink: #f2f7f2", "--muted: #9db8a4",
        "--line: rgba(0,230,118,.16)", "--line-strong: rgba(0,230,118,.32)",
        "--dim: #9db8a4", "--bg: #060806;",
    ):
        assert token in css, token


def test_premium_layer_present_in_every_touched_stylesheet():
    for name in ("style.css", "nav-simplify.css", "site-home.css",
                 "site-forms.css", "round2.css", "round4.css"):
        css = _css(name)
        assert "ESTATE-PREMIUM-2026-11-03" in css, name
        # every touched stylesheet carries the reduced-motion guard
        assert "prefers-reduced-motion: reduce" in css, name


def test_no_off_palette_colors_in_premium_layers():
    for name in ("style.css", "nav-simplify.css", "site-home.css",
                 "site-forms.css", "round2.css", "round4.css"):
        layer = _css(name).split("ESTATE-PREMIUM-2026-11-03", 1)[1]
        assert "purple" not in layer.lower(), name
        assert "gold" not in layer.lower(), name
        for banned in ("#a855f7", "#ffd700", "#c9a227"):
            assert banned not in layer.lower(), (name, banned)


def test_stylesheet_versions_bumped_to_20261103_2():
    # SWEEP9 retarget: style.css / site-home.css / site-forms.css
    # changed again in the Sweep-9 site window and moved to
    # 20261103-3; the untouched sheets stay at 20261103-2.
    # NAV-HUNT-2026-11-07 retarget: nav-simplify.css, site-home.css
    # and site-forms.css changed again (dropdown-panel clipping
    # fix + static chrome completion) and moved to 20261107-1.
    # PRODUCTION-SYNC-2026-11-21: nav-simplify.css moved to
    # 20261118-1 in the 2026-11-18 dashboard deploy — production
    # carried the new stamp while the repo lagged; the chrome
    # was re-based onto production bytes for the complaints
    # landing, so the pin follows production.
    # DISCORD-FOOTER-2026-12-02 retarget: style.css, site-home.css
    # and site-forms.css changed (labeled Discord pill rules) and
    # moved to 20261202-1.
    # DISCORD-FOOTER-RESTYLE-2026-12-03 retarget: the same three
    # sheets changed (captioned Discord icon buttons) and moved
    # to 20261203-1.
    base = (SRC / "templates/base.html").read_text(encoding="utf-8")
    base_es = (SRC / "templates/base_es.html").read_text(encoding="utf-8")
    for text in (base, base_es):
        assert "/static/style.css?v=20261203-1" in text
        assert "/static/round2.css?v=20261103-2" in text
        # NAV-COVERAGE-2026-11-29: nav-simplify.css changed
        # (panel scroll cap + footer sitemap columns) and moved
        # to 20261129-1.
        assert "/static/nav-simplify.css?v=20261129-1" in text
    for tpl in ("prices.html", "hacked.html", "founding_clients.html",
                "academy_business.html"):
        text = (SRC / "templates" / tpl).read_text(encoding="utf-8")
        assert "/static/round4.css?v=20261103-2" in text, tpl
    home = (SRC / "site/index.html").read_text(encoding="utf-8")
    assert "/static/site-home.css?v=20261203-1" in home
    for page in ("site/ticket/index.html", "site/report-issue/index.html"):
        text = (SRC / page).read_text(encoding="utf-8")
        assert "/static/site-forms.css?v=20261203-1" in text, page


def test_active_nav_highlight_rules_survive_verbatim():
    css = _css("nav-simplify.css")
    # The polish-restored top-level group highlight and the Book
    # CTA highlight must keep working byte-for-byte in behavior.
    assert ('.mainnav .nav-group[data-active="true"] summary, '
            '.site-nav .nav-group[data-active="true"] summary '
            '{ color: var(--grn, #00e676); background: rgba(0,230,118,.10); '
            'box-shadow: inset 0 -2px 0 var(--grn, #00e676); }') in css
    assert ('.mainnav a.nav-cta.active, .site-nav a.nav-cta.active '
            '{ box-shadow: inset 0 0 0 2px rgba(0,0,0,.45), '
            '0 0 0 2px var(--grn, #00e676); }') in css
    assert ('.mainnav .nav-menu a.active, .site-nav .nav-menu a.active '
            '{ color: var(--grn, #00e676); background: rgba(0,230,118,.13); '
            'box-shadow: inset 0 0 0 1px rgba(0,230,118,.28); }') in css


def test_dropdown_panel_finish_is_the_design_language():
    css = _css("nav-simplify.css")
    layer = css.split("ESTATE-PREMIUM-2026-11-03", 1)[1]
    assert "backdrop-filter: blur(10px)" in layer
    assert "0 24px 60px rgba(0,0,0,.55)" in layer
    assert re.search(r"\.nav-menu a[^{]*\{[^}]*border-radius: 8px", layer)
