"""ROUND4-2026-10-31 pins (Lane S1, owner order 2026-10-31).

Item 1 — /hacked, "Think you've been hacked?": a calm five-step
emergency checklist in containment-first order (isolate; change
passwords from a clean device + MFA; call the bank if money is
involved; preserve evidence; get help), plain language, a short
business branch, print-friendly in the starter kits' pattern,
ending at the two real doors: /report-issue and /book (the site's
booking route). No fear-mongering and no outcome promises — the
banned-promise list below is pinned against the rendered page.

Item 3 — /founding-clients: the Founding Clients program stated
plainly. A limited founding group of Kansas City businesses
receives the initial assessment free; "founding" means first —
the page states outright that Sentinel has not taken on paid
client work yet, and claims no past or current clients, no
testimonials, no logos. The group size lives in ONE config value
(founding_cap). While it is unset (None, the shipped state) the
page publishes no numeral-as-cap at all; with a fixture cap set,
the number that renders is exactly that configured value and no
other number stands in the cap sentence. Enrollment rides the
existing booking machinery: the only call to action is a link to
/book — the page carries no form and posts nowhere.

Item 4 — /prices, Published Starting Prices: an aggregate of
ONLY the figures already published elsewhere on the site. The
census behind this pin (run over every template and static page
in the repo, 2026-10-31) found ZERO published dollar figures and
ZERO "starting at / from $" figures; every service page states
the site's position (no flat price published; the quote is
confirmed after assessment, in writing — see /faq). The census
result is pinned here: the page's rows are exactly the eleven
canonical services, and EVERY row reads "By assessment". No
number may appear on the page at all while the census is zero.

Item 19 — every new page renders the standard shared footer,
which carries the owner's three social links. The pins assert
the three destination HREFS (they do not change); no pin in
this file asserts social link TEXT, because the presentation
(icon buttons vs text) is a central footer decision.

Nav: the canonical set grows 26 -> 29 (Think You've Been
Hacked?, Founding Clients, and Starting Prices join immediately
after Security Clinic); the pins live in
tests/test_nav_consistency.py, and the header band pin in
tests/test_design_pass.py widened with it, as that series is
designed to do.
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

NEW_PAGES = ["/hacked", "/founding-clients", "/prices"]

SOCIAL_HREFS = (
    "https://www.facebook.com/profile.php?id=61554735587784",
    "https://www.instagram.com/jesusthehacker/",
    # GITHUB-EXIT-2026-11-15 (owner order 2026-11-15): the
    # GitHub footer icon is gone (account suspended; the estate
    # is leaving GitHub) — the shared footer row is the
    # Facebook + Instagram pair now.
)

SERVICES = [
    ("Penetration Testing", "/services/penetration-testing"),
    ("Cybersecurity Consulting", "/services/cybersecurity-consulting"),
    ("IT Services", "/services/it-services"),
    ("Computer & Network Installation",
     "/services/computer-network-installation"),
    ("Security Camera Installation",
     "/services/security-camera-installation"),
    ("Access Control Installation",
     "/services/access-control-installation"),
    ("Data Analysis", "/services/data-analysis"),
    ("Digital Forensics", "/services/digital-forensics"),
    ("Incident Response", "/services/incident-response"),
    ("Cybersecurity Education", "/services/cybersecurity-education"),
    ("Account Recovery", "/services/account-recovery"),
    # SEO-GAPS-2026-11-25: two new canonical services, each with
    # a page of its own.
    ("Cyber Risk Assessment", "/services/cyber-risk-assessment"),
    ("Security Hardening", "/services/security-hardening"),
    # ESTATE-PROGRAM-2026-11-02 (Item 1): five home-service rows
    # added with the owner's price-book publication order; they
    # have no service page of their own and link to the hub.
    ("OS Reinstall (Delete & Reinstall)", "/services"),
    ("Virus & Malware Removal", "/services"),
    ("Computer Tune-Up & Cleanup", "/services"),
    ("New Computer Setup & Data Transfer", "/services"),
    ("Home Network & Wi-Fi Setup", "/services"),
]

BANNED_PROMISES = ("guaranteed", "we can recover all", "100%")


def _load_app(tmp: Path, name: str, config_text=None):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
    (tmp / "config.yaml").write_text(
        config_text or "server:\n  port: 8443\n", encoding="utf-8")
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
    tmp = tmp_path_factory.mktemp("sl-round4-s1")
    return _load_app(tmp, "sl_app_round4_s1")


@pytest.fixture(scope="module")
def capped_mod(tmp_path_factory):
    # The fixture cap is a test-only value (7): it exists to prove
    # the rendered number comes from config, and from nowhere else.
    tmp = tmp_path_factory.mktemp("sl-round4-s1-capped")
    return _load_app(tmp, "sl_app_round4_s1_capped",
                     "server:\n  port: 8443\nfounding_cap: 7\n")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(text.split())


def _visible(html_text):
    """Visible text only (tags stripped, entities unescaped) —
    digit checks must not trip on <h1>/<h2> tag names."""
    import html as _html
    return _flat(_html.unescape(re.sub(r"<[^>]+>", " ", html_text)))


def _main(html):
    """The page's own content (shared chrome stripped)."""
    return html.split('<main id="main">', 1)[1].split("</main>", 1)[0]


# ------------------------------------------------------- all pages
@pytest.mark.parametrize("path", NEW_PAGES)
def test_new_pages_render_200(app_mod, path):
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path


@pytest.mark.parametrize("path", NEW_PAGES)
def test_new_pages_carry_the_social_hrefs(app_mod, path):
    # Item 19: the standard shared footer carries the owner's
    # social destinations; these pages render that footer.
    # Hrefs only — presentation is a central decision.
    # GITHUB-EXIT-2026-11-15: renamed from ..._three_... — the
    # row is the Facebook + Instagram pair now (see SOCIAL_HREFS).
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    footer = resp.text.split("<footer>", 1)[1]
    for href in SOCIAL_HREFS:
        assert f'href="{href}"' in footer, (path, href)


@pytest.mark.parametrize("path", NEW_PAGES)
def test_new_pages_no_inline_script_or_style(app_mod, path):
    # Strict CSP 'self': page-specific CSS rides an external
    # file under static/; no page carries inline style blocks,
    # style attributes, or inline script bodies of its own (the
    # shared chrome's external scripts are not page content).
    main = _main(_client(app_mod).get(path).text)
    assert "<style" not in main, path
    assert ' style="' not in main, path
    assert "<script" not in main, path
    assert "/static/round4.css" in _client(app_mod).get(path).text, path


@pytest.mark.parametrize("path", NEW_PAGES)
def test_new_pages_in_sitemap_and_visitor_sets(app_mod, path):
    if path == "/founding-clients":
        # ESTATE-SIMPLIFY-2026-11-02: /founding-clients retired into
        # /prices#founding-clients (its content is now a section of
        # /prices, founding_cap passed by the prices handler) — out
        # of the sitemap (and the served body), the hub listed in
        # both sets instead, and the retired URL 301s to the hub
        # anchor. The retired path remains in
        # _VISITOR_PUBLIC_PATHS, but its 301 is never logged.
        assert path not in app_mod._SITEMAP_PATHS, path
        assert path in app_mod._VISITOR_PUBLIC_PATHS, path
        assert "/prices" in app_mod._SITEMAP_PATHS
        assert "/prices" in app_mod._VISITOR_PUBLIC_PATHS
        body = _client(app_mod).get("/sitemap.xml").text
        assert "https://sentinelsafeguard.net/founding-clients" \
            not in body
        assert "https://sentinelsafeguard.net/prices" in body
        resp = _client(app_mod).get(path, follow_redirects=False)
        assert resp.status_code == 301, path
        assert resp.headers["location"] == "/prices#founding-clients"
        return
    assert path in app_mod._SITEMAP_PATHS, path
    assert path in app_mod._VISITOR_PUBLIC_PATHS, path
    body = _client(app_mod).get("/sitemap.xml").text
    assert f"https://sentinelsafeguard.net{path}" in body, path


# ------------------------------------------------------ item 1: hacked
def test_hacked_five_steps_in_containment_order(app_mod):
    resp = _client(app_mod).get("/hacked")
    assert resp.status_code == 200
    flat = _flat(_main(resp.text))
    steps = [
        "Disconnect and isolate.",
        "Change passwords from a clean device, and turn on MFA.",
        "If money is involved, call your bank and card companies.",
        "Preserve evidence — do not wipe anything.",
        "Get help.",
    ]
    positions = [flat.index(s) for s in steps]
    assert positions == sorted(positions), positions


def test_hacked_ctas_and_business_branch(app_mod):
    resp = _client(app_mod).get("/hacked")
    main = _main(resp.text)
    # both real doors: the report page and the booking page
    assert 'href="/report-issue"' in main
    assert 'href="/book"' in main
    # the short business branch
    assert "If this is a business" in _flat(main)
    # print-friendly, in the starter kits' pattern
    assert "hacked-print-url" in main
    css = (SRC / "static" / "round4.css").read_text(encoding="utf-8")
    assert "@media print" in css
    assert ".hacked-cta { display: none !important; }" in css


def test_hacked_no_banned_promise_language(app_mod):
    body = _client(app_mod).get("/hacked").text.lower()
    for phrase in BANNED_PROMISES:
        assert phrase not in body, phrase
    # and the site's wider honesty list does not sneak in either
    for phrase in ("trusted by", "our clients", "clients include",
                   "testimonial", "liberty"):
        assert phrase not in body, phrase


# ------------------------------------------- item 3: founding clients
def test_founding_unset_cap_publishes_no_number(app_mod):
    assert app_mod._founding_cap() is None
    resp = _client(app_mod).get("/founding-clients")
    assert resp.status_code == 200
    main = _main(resp.text)
    flat = _visible(main)
    # the program, plainly: limited founding group, free initial
    # assessment, Kansas City businesses
    assert "limited founding group of Kansas City businesses" in flat
    assert "initial assessment free" in flat
    assert "deliberately small" in flat
    # no numeral anywhere in the page's visible content while
    # the cap is unset — a number can only ever arrive via
    # founding_cap
    assert not re.search(r"\d", _visible(main)), _visible(main)
    # founding means first: no past or current clients implied
    assert "has not taken on paid client work yet" in flat
    for phrase in ("our clients", "clients include", "testimonial",
                   "trusted by", "satisfied", "liberty"):
        assert phrase not in flat.lower(), phrase


def test_founding_fixture_cap_renders_from_config_only(capped_mod):
    assert capped_mod._founding_cap() == 7
    resp = _client(capped_mod).get("/founding-clients")
    assert resp.status_code == 200
    main = _main(resp.text)
    flat = _visible(main)
    # the configured number, in the cap sentence
    assert "limited to 7 businesses" in flat
    # and the digits in the page's visible content are exactly
    # that one number — nothing else numeric is rendered in
    assert set(re.findall(r"\d+", _visible(main))) == {"7"}
    # truthfulness copy survives any cap
    assert "has not taken on paid client work yet" in flat
    assert "Founding means first" in flat


def test_founding_enrollment_rides_booking_only(app_mod):
    main = _main(_client(app_mod).get("/founding-clients").text)
    # link/CTA only — no new form, no new store
    assert "<form" not in main
    assert 'href="/book"' in main


# ----------------------------------------------------- item 4: prices
def test_prices_rows_are_the_canonical_services_all_by_assessment(app_mod):
    resp = _client(app_mod).get("/prices")
    assert resp.status_code == 200
    main = _main(resp.text)
    # one row per canonical service, each linked to its own page
    assert main.count('class="price-row"') == len(SERVICES)
    visible = _visible(main)
    for name, path in SERVICES:
        assert f'href="{path}"' in main, path
        assert name in visible, name
    # CENSUS PIN (2026-10-31): zero published figures exist
    # anywhere on the site — so every row says "By assessment",
    # and no dollar figure or starting-at figure appears at all.
    assert main.count("By assessment") >= len(SERVICES)
    assert "$" not in main
    assert "starting at" not in main.lower()
    rows = re.findall(r'class="prices-figure">([^<]+)<', main)
    assert rows == ["By assessment"] * len(SERVICES)


def test_prices_rows_match_app_data(app_mod):
    # the rendered rows come from PRICES_SERVICES, whose figures
    # are all None while the census is zero
    assert [(n, p) for n, p, _ in app_mod.PRICES_SERVICES] == SERVICES
    assert all(fig is None for _, _, fig in app_mod.PRICES_SERVICES)


def test_prices_census_of_the_repo_is_still_zero():
    # The census itself, re-run against the committed sources:
    # every template and static page, for a dollar figure or a
    # starting-at figure attached to a service. If a figure is
    # ever published on a service page, this pin fails and the
    # /prices data must be updated to mirror it — never the
    # reverse.
    pat = re.compile(r"\$\s?\d|starting at|starting from|from \$",
                     re.I)
    scanned = sorted(SRC.glob("templates/*.html")) + \
        sorted(SRC.glob("site/**/*.html"))
    assert scanned, "census scanned nothing"
    hits = [str(p) for p in scanned
            if pat.search(p.read_text(encoding="utf-8",
                                      errors="ignore"))]
    assert hits == [], hits
