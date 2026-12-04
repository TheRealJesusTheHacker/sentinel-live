"""POLISH-LANE-A-2026-10-27 pins.

- The bottom navigation block is gone from every public surface: the
  footer carries only the slim legal nav (Privacy, Disclosure), the
  copyright/entity line, and the verified social icon row.
- Social URLs are exactly the profiles verified live on 2026-10-27:
  the Facebook Page (connector: "Sentinel Safeguard LLC.", profile_id
  61554735587784), Instagram @jesusthehacker (website field points at
  sentinelsafeguard.net), and GitHub TheRealJesusTheHacker. No
  Telegram (owner ordered it off 2026-10-25), no @freyasig (personal).
  GITHUB-EXIT-2026-11-15 (owner order 2026-11-15): the GitHub icon
  is OFF the footer — the account stands suspended and the estate
  is leaving GitHub; Facebook + Instagram remain, exactly as-is.
- Server-rendered timestamps use the ct_time house format
  (America/Chicago) — never raw ISO in visible text.
- Animations are external-CSS only with a reduced-motion collapse,
  and loading skeletons stand in for live-data containers.
"""
import re
from pathlib import Path

SRC = Path(__file__).resolve().parent.parent

SOCIAL = [
    "https://www.facebook.com/profile.php?id=61554735587784",
    "https://www.instagram.com/jesusthehacker/",
    # GITHUB-EXIT-2026-11-15: the GitHub profile URL left this
    # list with the footer icon (see module docstring).
    # PRODUCTION-SYNC-2026-11-21: the YouTube channel icon has
    # been live in the production footer since the 2026-11-18
    # dashboard deploy; the repo lagged behind production and
    # was re-based onto production bytes for the complaints
    # landing, so the channel is pinned here too.
    "https://www.youtube.com/@JesusTheHacker",
    # TWITCH-LINKS-2026-11-29 (owner order 2026-11-29): Twitch
    # joined the set as the fourth icon. Channel handle
    # confirmed by live check 2026-11-29 (therealjesusthehacker
    # is his live channel; his retired former channel is gone).
    "https://www.twitch.tv/therealjesusthehacker",
]
# NAV-COVERAGE-2026-11-29 (owner order): the footer is now the
# categorized sitemap, so the pages the 2026-10-27 slim-footer
# law kept OUT of the footer (about, services, insights, tools,
# faq, operations, ...) are footer destinations by design. The
# absence guard keeps its real teeth: RETIRED urls — pages that
# were absorbed into other pages and must never come back as
# links — stay banned from the footer.
OLD_FOOTER_HREFS = ["/assessment", "/availability", "/changelog",
                    "/uptime"]


def _footer(html):
    m = re.search(r"<footer.*?</footer>", html, re.S)
    if m:
        return m.group(0)
    # Static surfaces carry the footer block inside the contact section.
    i = html.index('class="foot-links"')
    return html[i - 200:html.index("</section>", i)]


def _surfaces():
    yield "templates/base.html", (SRC / "templates/base.html").read_text()
    for rel in ("site/index.html", "site/report-issue/index.html",
                "site/ticket/index.html"):
        yield rel, (SRC / rel).read_text()


def test_footer_is_slim_everywhere():
    for rel, html in _surfaces():
        foot = _footer(html)
        nav = re.search(r'<nav class="foot-links".*?</nav>', foot, re.S)
        assert nav, rel
        # ADDITIONS4-2026-10-31: How We Protect Your Data joined
        # the slim legal row as /privacy's companion page, so the
        # count moved 2 -> 3 with the addition, exactly as the
        # canonical footer pin records.
        # ADDITIONS-R2-2026-10-31: Trust Center, Refer a Business,
        # and the Changelog joined the same row (the header nav is
        # full at 26), moving the count 3 -> 6.
        # ESTATE-SIMPLIFY-2026-11-02: the row settled at exactly
        # 8 links — Contact and Book an Appointment joined, the
        # Changelog link left (the Changelog itself moved into
        # the Trust Center this row links) — and the whole
        # footer is exactly 11 links with the social trio.
        # GITHUB-EXIT-2026-11-15: the social trio became a pair
        # (GitHub icon removed), so the whole footer is exactly
        # 10 links — the nav row itself is unchanged at 8.
        # COMPLAINTS-2026-11-21: the Complaints page joined
        # the row after Contact — the row is 9 links now, the
        # whole footer 11 with the social pair.
        # PRODUCTION-SYNC-2026-11-21: production's footer has
        # carried the YouTube social icon since the 2026-11-18
        # dashboard deploy (the repo lagged; chrome re-based
        # onto production bytes for the complaints landing) —
        # the social set is a trio again and the whole footer
        # is exactly 12 links.
        # SUPPORT-PAGE-2026-11-28: the dedicated Support page
        # joined the row after Trust Center — the row is 10
        # links now, the whole footer 13.
        # TWITCH-LINKS-2026-11-29 (owner order 2026-11-29):
        # Twitch joined the social set as the fourth icon — the
        # row stays 10, the whole footer is exactly 14 now.
        # NAV-COVERAGE-2026-11-29 (owner order): the slim row
        # is retired by the owner's navigation fix — the footer
        # is now the categorized sitemap, 75 links in five
        # columns, exact-pinned below; the whole footer is
        # 75 + the 4 socials = 79 links.
        # LAUNCH-CHECKLIST-2026-12-01: the Terms of Use page
        # joined the Legal & Help column after Privacy — the
        # nav is 76 links now, the whole footer 80.
        # SHADOWBROKER-ADOPT-2026-12-01 (item 3): Data Sources
        # joined after Terms — nav 77, whole footer 81.
        assert nav.group(0).count("<a ") == 77, rel
        assert re.findall(r'href="([^"]+)"', nav.group(0)) == [
            "/services", "/service-areas", "/kits/landlords",
            "/kits/churches", "/kits/medical-offices",
            "/services/cybersecurity-kansas-city",
            "/services/it-support-kansas-city",
            "/services/network-security-installs-kansas-city",
            "/services/penetration-testing",
            "/services/cyber-risk-assessment",
            "/services/security-hardening",
            "/services/cybersecurity-consulting", "/services/it-services",
            "/services/cybersecurity-education",
            "/services/security-camera-installation",
            "/services/access-control-installation",
            "/services/computer-network-installation",
            "/services/incident-response", "/services/digital-forensics",
            "/services/account-recovery", "/services/data-analysis",
            "/services/landlords-property-managers", "/services/churches",
            "/services/small-medical-offices",
            "/services/computer-repair-kansas-city", "/products",
            "/products/ogre-browser", "/products/command-app",
            "/products/sentinel-mail", "/products/sentinel-academy",
            "/products/offleash-music", "/products/nitrocore",
            "/products/aegis", "/products/hermes", "/get-the-widget",
            "https://academy.sentinelsafeguard.net", "/about",
            "/about/skyler-henderson", "/who-we-protect", "/how-it-works",
            "/reviews", "/partners", "/trust", "/verified", "/support",
            "/onion", "/insights", "/sentinel-news",
            "/sentinel-news/archive", "/library", "/what-we-found",
            "/while-you-sleep", "/ask-a-hacker", "/academy-for-business",
            "/faq", "/prices", "/tools", "/operations", "/threat-map",
            "/kc-scam-alerts", "/scam-archive", "/kc-cyber-week",
            "/kc-threat-pulse", "/clinic", "/hacked", "/privacy",
            "/terms",
            # SHADOWBROKER-ADOPT-2026-12-01 (item 3).
            "/data-sources",
            "/disclosure", "/protect-your-data", "/system-status",
            "/complaints", "/contact", "/start-a-project", "/refer",
            "/report-issue", "/book",], rel
        # 80 -> 81 with Data Sources (see the nav note above).
        # DISCORD-FOOTER-2026-12-02 (owner order 2026-12-02):
        # the two LABELED Discord links (profile + server) joined
        # the social row — the nav is unchanged at 77, the whole
        # footer is 83 now.
        assert foot.count("<a ") == 83, rel
        assert 'href="/privacy"' in nav.group(0), rel
        assert 'href="/protect-your-data"' in nav.group(0), rel
        assert 'href="/trust"' in nav.group(0), rel
        assert 'href="/refer"' in nav.group(0), rel
        assert 'href="/contact"' in nav.group(0), rel
        assert 'href="/book"' in nav.group(0), rel
        assert 'href="/disclosure"' in nav.group(0), rel
        for href in OLD_FOOTER_HREFS:
            assert f'href="{href}"' not in foot, (rel, href)
        assert "Sentinel Safeguard LLC" in foot, rel


def test_social_links_exact_and_safe():
    for rel, html in _surfaces():
        foot = _footer(html)
        for url in SOCIAL:
            assert f'href="{url}"' in foot, (rel, url)
        # GITHUB-EXIT-2026-11-15: the row is a pair now, and the
        # GitHub icon is asserted ABSENT, not merely unpinned.
        # PRODUCTION-SYNC-2026-11-21: the row is a trio again —
        # production has carried the YouTube icon since the
        # 2026-11-18 dashboard deploy and the chrome was
        # re-based onto production bytes; GitHub stays absent
        # and is still asserted absent below.
        # TWITCH-LINKS-2026-11-29 (owner order 2026-11-29): the
        # row is a quartet now — Twitch joined as the fourth
        # icon (accessible label simply "Twitch"); GitHub stays
        # absent.
        # DISCORD-FOOTER-RESTYLE-2026-12-03 (owner order
        # 2026-12-02 11:49 CT): the two Discord entries carry the
        # bare class too — glyph-only buttons like the quartet,
        # with captions below (see the Discord block below) —
        # so the bare-class count is 6.
        assert foot.count('class="social-link"') == 6, rel
        assert 'aria-label="Sentinel Safeguard LLC on Facebook"' in foot
        assert 'aria-label="JesusTheHacker on Instagram"' in foot
        assert 'aria-label="JesusTheHacker on YouTube"' in foot
        assert 'aria-label="Twitch"' in foot
        # DISCORD-FOOTER-2026-12-02 (owner order 2026-12-02):
        # two Discord links follow the icon quartet — the
        # owner's personal profile and the Sentinel server
        # invite. The profile URL is the permanent
        # discord.com/users/ form (owner's own paste 2026-12-02);
        # the invite never expires (verified against the Discord
        # API 2026-12-02).
        # DISCORD-FOOTER-RESTYLE-2026-12-03: the LABELED pills
        # the 2026-12-02 landing shipped are gone — no labeled
        # variant class, no in-button label spans. Each Discord
        # button sits in a .social-item wrapper with a caption
        # UNDER the button naming the account (proper names:
        # JesusTheHacker / Sentinel Safeguard LLC).
        assert foot.count('social-link-labeled') == 0, rel
        assert "social-label" not in foot, rel
        assert foot.count('class="social-item"') == 2, rel
        assert foot.count('class="social-caption"') == 2, rel
        assert 'href="https://discord.com/users/909976813923631164"' in foot, rel
        assert 'href="https://discord.gg/zxSzHc9Z6y"' in foot, rel
        assert ('aria-label="Skyler (JesusTheHacker) on Discord '
                '— personal profile"') in foot, rel
        assert 'aria-label="Sentinel Safeguard LLC Discord server"' in foot, rel
        assert '<span class="social-caption">JesusTheHacker</span>' in foot, rel
        assert '<span class="social-caption">Sentinel Safeguard LLC</span>' in foot, rel
        assert 'aria-label="TheRealJesusTheHacker on GitHub"' not in foot
        assert "github.com" not in foot, rel
        assert foot.count('rel="noopener"') >= 2, rel
        assert "t.me" not in foot and "telegram" not in foot.lower()
        assert "freyasig" not in foot


def test_social_links_es_footer_discord_labels():
    # DISCORD-FOOTER-2026-12-02: the Spanish base template
    # carries the same two Discord links.
    # DISCORD-FOOTER-RESTYLE-2026-12-03 (owner order 2026-12-02
    # 11:49 CT): no more ES pill labels — the captions are the
    # account proper names, identical in EN and ES.
    html = (SRC / "templates/base_es.html").read_text()
    foot = _footer(html)
    assert foot.count('class="social-link"') == 6
    assert foot.count('social-link-labeled') == 0
    assert "social-label" not in foot
    assert foot.count('class="social-item"') == 2
    assert foot.count('class="social-caption"') == 2
    assert 'href="https://discord.com/users/909976813923631164"' in foot
    assert 'href="https://discord.gg/zxSzHc9Z6y"' in foot
    assert ('aria-label="Skyler (JesusTheHacker) on Discord '
            '— personal profile"') in foot
    assert 'aria-label="Sentinel Safeguard LLC Discord server"' in foot
    assert '<span class="social-caption">JesusTheHacker</span>' in foot
    assert '<span class="social-caption">Sentinel Safeguard LLC</span>' in foot


def test_social_glyphs_are_inline_and_palette_safe():
    # R4-F19 RECONCILIATION (owner design spec 2026-10-31 18:28 CDT):
    # this pin previously required an EXTERNAL sprite
    # (static/icons/social.svg via <use>). The owner spec mandates
    # INLINE SVG glyphs only, so the pin now asserts the inline form
    # on every footer surface (incl. base_es), plus the size
    # reconciliation: a 44px hit area (.social-link) around a small
    # visual circle (.social-link::before). The sprite file remains
    # in the tree unreferenced; removing it is a separate cleanup.
    surfaces = list(_surfaces())
    surfaces.append(("templates/base_es.html",
                     (SRC / "templates/base_es.html").read_text()))
    for rel, html in surfaces:
        foot = _footer(html) if rel != "templates/base_es.html" else html
        assert "<use" not in foot and "social.svg" not in foot, rel
        # GITHUB-EXIT-2026-11-15: two inline glyphs remain
        # (Facebook + Instagram) after the GitHub icon's removal.
        assert foot.count("<svg") >= 2, rel
        assert foot.count('viewBox="0 0 24 24"') >= 2, rel
        assert "style=" not in foot, rel
    for css_name in ("style.css", "site-home.css", "site-forms.css"):
        css = (SRC / "static" / css_name).read_text()
        assert ".social-link" in css and ".social-icon" in css
        m = re.search(r"\.social-link\s*\{([^}]*)\}", css)
        assert m and "width:44px" in m.group(1).replace(" ", ""), css_name
        assert m and "height:44px" in m.group(1).replace(" ", ""), css_name
        assert ".social-link::before" in css, css_name


def test_no_inline_style_or_script_in_footer_surfaces():
    for rel, html in _surfaces():
        foot = _footer(html)
        assert "style=" not in foot, rel
        assert "<script" not in foot, rel


def test_ct_time_filter_registered_and_used():
    app = (SRC / "app.py").read_text()
    assert 'templates.env.filters["ct_time"]' in app
    for name in ("base.html", "index.html", "cyber_defcon.html",
                 "geopolitical_defcon.html"):
        t = (SRC / "templates" / name).read_text()
        assert "computed_at|ct_time" in t, name
        assert ">{{ cyber_defcon.computed_at }}</time>" not in t
        assert ">{{ geo_defcon.computed_at }}</time>" not in t


def test_ct_time_format():
    import importlib.util, sys, shutil, tempfile
    tmp = Path(tempfile.mkdtemp())
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
    (tmp / "config.yaml").write_text("server:\n  port: 8443\n")
    spec = importlib.util.spec_from_file_location("feeds_ct", tmp / "feeds.py")
    fm = importlib.util.module_from_spec(spec); sys.modules["feeds_ct"] = fm
    spec.loader.exec_module(fm); sys.modules["feeds"] = fm
    spec = importlib.util.spec_from_file_location("sl_ct", tmp / "app.py")
    mod = importlib.util.module_from_spec(spec); sys.modules["sl_ct"] = mod
    spec.loader.exec_module(mod)
    # 2026-10-27T23:04:00Z is 6:04 PM in Chicago (CDT, UTC-5).
    assert mod._ct_time("2026-10-27T23:04:00+00:00") == \
        "October 27, 2026, 6:04 PM CT"
    assert mod._ct_time("") == ""
    assert mod._ct_time("not-a-date") == "not-a-date"


def test_animation_pass_is_external_and_reduced_motion_safe():
    css = (SRC / "static/style.css").read_text()
    for needle in ("@keyframes chipIn", "@keyframes heroIn",
                   "@keyframes sklSweep", ".skl", "markerIn"):
        assert needle in css, needle
    assert "prefers-reduced-motion: reduce" in css
    for name in ("threat_map.html", "internet_weather.html",
                 "geopolitical.html"):
        t = (SRC / "templates" / name).read_text()
        assert 'class="skl"' in t, name
    for js in ("threat-map.js", "internet-weather.js", "geopolitical.js"):
        t = (SRC / "static/js" / js).read_text()
        assert "fmtCT" in t and "America/Chicago" in t, js
