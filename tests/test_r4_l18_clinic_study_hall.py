"""Round 4 item 18 — Clinic Study Hall, site side (2026-10-31).

PREPARATION ONLY, like the clinic itself (Round 1, item 17).

The /clinic page gains ONE paragraph, in the "What it is"
section, describing the Study Hall segment that appends to the
clinic run of show: after the main session, attendees can stay
and work through free Sentinel Academy Best Practice lessons on
their own phones, with help on hand.

The paragraph sits beside the page's existing posture, and the
pins below hold it there:

- the first date is still exactly "to be announced" — no date
  is invented anywhere on the page (the Round 1 pin, re-asserted
  here on the page as changed);
- the paragraph itself makes NO schedule claim: no date, no
  "every month at", no schedule/calendar language at all — Study
  Hall runs only when the clinic runs, and promises nothing
  separate;
- no promo-code mention anywhere on the page (internal estate
  matter only, never public-facing clinic material).

Item 19(c), asserted here as instructed for Lane L18: /clinic
renders the shared footer (templates/base.html), and the three
social hrefs are present in the RENDERED page — Facebook,
Instagram, and GitHub, exactly as the shared footer carries
them. (Footer ownership is Lane F19's; this test only asserts
their presence on this page.)
"""
import html as _html_module
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

# GITHUB-EXIT-2026-11-15 (owner order 2026-11-15): the footer
# social row is Facebook + Instagram only now — the GitHub icon
# came off (account suspended; the estate is leaving GitHub).
# PRODUCTION-SYNC-2026-11-21: the YouTube channel icon has been
# live in the production footer since the 2026-11-18 dashboard
# deploy; the repo lagged and was re-based onto production
# bytes for the complaints landing — the row is a trio again
# (GitHub stays off).
# TWITCH-LINKS-2026-11-29 (owner order 2026-11-29): Twitch is
# the fourth icon now. Channel handle confirmed by live check
# 2026-11-29 (therealjesusthehacker is his live channel; the
# retired former channel no longer exists).
SOCIAL_HREFS = (
    "https://www.facebook.com/profile.php?id=61554735587784",
    "https://www.instagram.com/jesusthehacker/",
    "https://www.youtube.com/@JesusTheHacker",
    "https://www.twitch.tv/therealjesusthehacker",
)
# the same pair, in the substring form the item names
SOCIAL_SUBSTRINGS = (
    "facebook.com/profile.php?id=61554735587784",
    "instagram.com/jesusthehacker",
)

BANNED = ("trusted by", "testimonial", "our clients",
          "clients include", "satisfied clients",
          "businesses served", "starting at", "$", "guarantee",
          "our experts", "our team of", "cyberdogs", "offleash",
          "private security guard", "private investigation")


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
    tmp = tmp_path_factory.mktemp("sl-r4-l18-study-hall")
    return _load_app(tmp, "sl_app_r4_l18")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(_html_module.unescape(text).split())
def _main(html: str) -> str:
    """The page's <main> content, lowercased.

    NAV-COVERAGE-2026-11-29: the prohibited-claims scans govern
    page COPY. Since the navigation fix, the shared chrome names
    every product (Products menu + the sitemap footer) on every
    page, so a whole-document scan would ban the chrome itself,
    not the copy. The BANNED scans below read <main> only; the
    chrome's contents stay pinned exactly by
    test_nav_consistency."""
    return html.split('<main id="main">', 1)[1].split(
        "</main>", 1)[0].lower()


def _study_hall_paragraph(body):
    """The rendered Study Hall paragraph's HTML, and only it."""
    start = body.index("After the main session")
    return body[body.rindex("<p", 0, start):body.index("</p>", start)]


def test_clinic_study_hall_paragraph(app_mod):
    resp = _client(app_mod).get("/clinic")
    assert resp.status_code == 200
    body, flat = resp.text, _flat(resp.text)
    # the segment, in the paragraph's own words
    assert ("After the main session, attendees who want to can "
            "stay for a study hall") in flat
    assert "free Sentinel Academy Best Practice lessons" in flat
    assert "on their own phones, with help on hand" in flat
    # exactly one paragraph: the segment is named once, in the
    # "What it is" section, before "What to Bring"
    assert flat.lower().count("study hall") == 1
    assert body.index("study hall") < body.index('id="bring"')
    # the page's standing discipline is unbroken by the addition
    low = _main(body)
    for banned in BANNED:
        assert banned not in low, banned


def test_clinic_study_hall_keeps_no_date_pin(app_mod):
    resp = _client(app_mod).get("/clinic")
    assert resp.status_code == 200
    body, flat = resp.text, _flat(resp.text)
    # the Round 1 pin, on the page as changed
    assert "First clinic date: to be announced." in flat
    assert "to be announced" in flat
    assert not re.search(r"\b(January|February|March|April|May|June|"
                         r"July|August|September|October|November|"
                         r"December) \d", flat)
    # the paragraph itself promises no schedule of its own
    para = _study_hall_paragraph(body)
    para_flat, para_low = _flat(para), _flat(para).lower()
    assert not re.search(r"\b(January|February|March|April|May|June|"
                         r"July|August|September|October|November|"
                         r"December) \d", para_flat)
    for phrase in ("every month", "monthly at", "monthly on",
                   "schedule", "calendar", "each month",
                   "every week", "weekly"):
        assert phrase not in para_low, phrase
    # and no promo code is public-facing clinic material
    assert "promo" not in flat.lower()


def test_clinic_renders_shared_footer_social_hrefs(app_mod):
    # Item 19(c): the social hrefs, in the rendered page —
    # and in its footer specifically, since /clinic renders the
    # shared footer from base.html.
    resp = _client(app_mod).get("/clinic")
    assert resp.status_code == 200
    body = resp.text
    for href in SOCIAL_HREFS:
        assert 'href="%s"' % href in body, href
    for needle in SOCIAL_SUBSTRINGS:
        assert needle in body, needle
    m = re.search(r"<footer.*?</footer>", body, re.S)
    assert m, "rendered /clinic carries the shared footer"
    foot = m.group(0)
    for href in SOCIAL_HREFS:
        assert 'href="%s"' % href in foot, href
    # GITHUB-EXIT-2026-11-15: two social links (see SOCIAL_HREFS).
    # PRODUCTION-SYNC-2026-11-21: three with the YouTube icon
    # production has carried since 2026-11-18 (see above).
    # TWITCH-LINKS-2026-11-29: four with the Twitch icon.
    # DISCORD-FOOTER-RESTYLE-2026-12-03: six — the two Discord
    # entries became bare social-link glyph buttons (they were
    # social-link-labeled pills, outside this count, before).
    assert foot.count('class="social-link"') == 6
