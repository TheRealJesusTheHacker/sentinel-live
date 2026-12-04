"""PERSON-PAGE-2026-11-28 pins (owner order 2026-11-28, SEO Updates chat).

Personal-name SEO for Skyler Paul Henderson: a canonical person page
at /about/skyler-henderson carrying the Person JSON-LD, the reciprocal
Organization founder link in the base schema, and author bylines on
the article templates pointing at the same Person @id. Copy is the
approved draft of record — factual-only discipline: no client
history, no testimonials, no published prices, planned services
marked planned, no photo (none owner-approved yet). LinkedIn URL
was owner-supplied 2026-11-28 (never guessed) and leads sameAs.

PERSON-PAGE-BATCH-2026-12-03 (owner approval 2026-12-02, "Add the
batch + my photo"): the photo hold is LIFTED — the owner supplied
and confirmed the photo himself, so the Person node now carries
an image (the hosted asset) and the page shows it in the page
head. The batch also adds the FAQ block + FAQPage schema, Patreon
in Profiles + sameAs, the Discord server invite in the base
Organization node's sameAs, and the Audio Brief link in the
creator section. The no-contact-data hold (email/telephone on
Person) still stands.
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
PERSON_ID = "https://sentinelsafeguard.net/about/skyler-henderson#person"
PAGE = "/about/skyler-henderson"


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
    tmp = tmp_path_factory.mktemp("sl-person-page")
    return _load_app(tmp, "sl_app_person_page")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _visible(html):
    text = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


def _jsonld(html):
    blocks = re.findall(
        r'<script type="application/ld\+json">(.*?)</script>',
        html, flags=re.S)
    return [json.loads(b) for b in blocks]


@pytest.fixture(scope="module")
def page_html(app_mod):
    r = _client(app_mod).get(PAGE)
    assert r.status_code == 200
    return r.text


def test_person_page_title_and_h1(page_html):
    title = re.search(r"<title>(.*?)</title>", page_html, flags=re.S)
    assert title and "Skyler Paul Henderson" in title.group(1)
    assert "Kansas City" in title.group(1)
    h1 = re.search(r"<h1>(.*?)</h1>", page_html, flags=re.S)
    assert h1 and "Skyler Paul Henderson" in _visible(h1.group(1))


def test_person_page_meta_description(page_html):
    m = re.search(r'<meta name="description" content="([^"]+)"', page_html)
    assert m and "Skyler Paul Henderson is President" in m.group(1)
    assert "By appointment only" in m.group(1)


def test_person_schema_present_and_valid(page_html):
    persons = []
    for doc in _jsonld(page_html):
        for node in doc.get("@graph", [doc]):
            if node.get("@type") == "Person":
                persons.append(node)
    assert len(persons) == 1
    p = persons[0]
    assert p["@id"] == PERSON_ID
    assert p["name"] == "Skyler Paul Henderson"
    assert p["jobTitle"] == "President & Lead Director of Operations"
    assert p["worksFor"] == {"@id": "https://sentinelsafeguard.net/#business"}
    same = p["sameAs"]
    # LinkedIn hold lifted 2026-11-28: owner supplied the URL during
    # his authorized LinkedIn pass; it leads sameAs. Slug is
    # skyler-paul-henderson-a6ba31291 (renamed; old slug is dead).
    assert same[0] == "https://www.linkedin.com/in/skyler-paul-henderson-a6ba31291"
    assert "https://www.instagram.com/jesusthehacker" in same
    assert "https://www.facebook.com/jesusthehacker" in same
    assert "https://github.com/TheRealJesusTheHacker" in same
    assert "https://www.youtube.com/@JesusTheHacker" in same
    # TWITCH-LINKS-2026-11-29 (owner order 2026-11-29): Twitch
    # joined the Profiles list and sameAs, between YouTube and
    # Throne. Channel handle CONFIRMED by live check 2026-11-29:
    # his retired former channel name no longer exists on Twitch and
    # plain jesusthehacker is an empty unrelated account —
    # therealjesusthehacker is his live channel.
    assert "https://www.twitch.tv/therealjesusthehacker" in same
    assert "https://throne.com/theonecalledjesus" in same
    # PERSON-PAGE-BATCH-2026-12-03: Patreon joined Profiles and
    # sameAs, between Throne and Discord (owner-approved batch
    # 2026-12-02; the page URL is the one on record in /support).
    assert "https://www.patreon.com/c/JesusTheHacker" in same
    # THREE-ENTITY RULE (owner correction 2026-11-28): the handle
    # forms are alternate names of the same person entity.
    assert "JesusTheHacker" in p["alternateName"]
    assert "TheRealJesusTheHacker" in p["alternateName"]
    # Holds: no contact data on Person. The no-image hold was
    # lifted by the owner himself for the batch (2026-12-02): he
    # supplied and confirmed the photo, so Person image is now
    # pinned to the hosted asset — and to nothing else.
    assert p["image"] == ("https://sentinelsafeguard.net"
                          "/assets/skyler-henderson.jpg")
    assert "email" not in p and "telephone" not in p
    assert set(p["knowsAbout"]) >= {"Penetration testing",
                                     "Security hardening",
                                     "Cyber risk assessment"}


def test_business_schema_carries_founder_link(page_html):
    found = False
    for doc in _jsonld(page_html):
        for node in doc.get("@graph", [doc]):
            if node.get("@id") == "https://sentinelsafeguard.net/#business":
                if node.get("founder") == {"@id": PERSON_ID}:
                    found = True
    assert found, "base ProfessionalService node must link founder -> Person"


def test_business_schema_sameas_carries_discord_server(page_html):
    # PERSON-PAGE-BATCH-2026-12-03: the Discord server invite lives
    # on the ORGANIZATION (base #business node) only — the server
    # is the company's community. The Person sameAs carries the
    # Discord PROFILE link and must never carry the invite.
    found = False
    for doc in _jsonld(page_html):
        for node in doc.get("@graph", [doc]):
            if node.get("@id") == "https://sentinelsafeguard.net/#business":
                if "https://discord.gg/zxSzHc9Z6y" in node.get("sameAs", []):
                    found = True
    assert found, "base business node sameAs must carry the server invite"
    for doc in _jsonld(page_html):
        for node in doc.get("@graph", [doc]):
            if node.get("@type") == "Person":
                assert "https://discord.gg/zxSzHc9Z6y" not in node["sameAs"]


def test_person_batch_photo_og_and_faq(page_html):
    # PERSON-PAGE-BATCH-2026-12-03 (owner approval 2026-12-02).
    img = "https://sentinelsafeguard.net/assets/skyler-henderson.jpg"
    # The portrait renders in the page head from the hosted asset.
    assert '<img src="/assets/skyler-henderson.jpg"' in page_html
    # og:image (and its twitter twin) point at the photo, not the
    # sitewide logo default.
    assert f'<meta property="og:image" content="{img}">' in page_html
    assert f'<meta name="twitter:image" content="{img}">' in page_html
    # FAQ: the six approved questions are visible AND mirrored by
    # a FAQPage node whose answers match in substance.
    vis = _visible(page_html)
    questions = [
        "Who is Skyler Paul Henderson?",
        "What does Sentinel Safeguard LLC do?",
        "Where is Sentinel Safeguard LLC located?",
        "What software has Skyler Henderson built?",
        "Who is JesusTheHacker?",
        "How can I book Sentinel Safeguard?",
    ]
    for q in questions:
        assert q in vis, q
    faqs = []
    for doc in _jsonld(page_html):
        for node in doc.get("@graph", [doc]):
            if node.get("@type") == "FAQPage":
                faqs.append(node)
    assert len(faqs) == 1
    entities = faqs[0]["mainEntity"]
    assert [e["name"] for e in entities] == questions
    for e in entities:
        assert e["@type"] == "Question"
        assert e["acceptedAnswer"]["@type"] == "Answer"
        assert len(e["acceptedAnswer"]["text"]) > 40
    # Patreon is visible in Profiles with the sibling label style.
    assert ('<a href="https://www.patreon.com/c/JesusTheHacker" '
            'target="_blank" rel="noopener">JesusTheHacker</a>'
            ) in page_html
    assert "Patreon: " in vis
    # The creator section links the Audio Brief at the route the
    # site itself exposes (the brief renders on /sentinel-news).
    assert '<a href="/sentinel-news">Sentinel Audio Brief</a>' in page_html


def test_person_page_copy_discipline(page_html):
    vis = _visible(page_html)
    assert "Also known online as JesusTheHacker" in vis
    assert "I do the work myself" in vis
    assert "planned for the future" in vis  # guard/PI marked planned
    for banned in ("Security+", "Liberty", "$"):
        assert banned not in vis, banned
    # LinkedIn visible in Profiles, first entry, owner-supplied slug.
    assert "https://www.linkedin.com/in/skyler-paul-henderson-a6ba31291" in page_html
    assert "skyler-henderson-a6ba31291" not in page_html.replace(
        "skyler-paul-henderson-a6ba31291", "")
    # TWITCH-LINKS-2026-11-29: the Twitch Profiles row links
    # the confirmed live channel (see the schema test for the
    # handle evidence) and its visible label is the channel
    # name as-is, TheRealJesusTheHacker — the same pattern as
    # the GitHub row. The retired former channel name appears
    # nowhere, in text or in the URL.
    assert ('<a href="https://www.twitch.tv/therealjesusthehacker" '
            'target="_blank" rel="noopener">TheRealJesusTheHacker</a>'
            ) in page_html
    assert "Twitch: " in vis and "luciferian" not in vis.lower()


def test_person_page_links_resolve(app_mod, page_html):
    hrefs = set(re.findall(r'href="(/[^"#]*)"', page_html))
    client = _client(app_mod)
    for href in sorted(hrefs):
        if href.startswith(("/static/", "/assets/")):
            continue
        r = client.get(href, follow_redirects=False)
        assert r.status_code in (200, 301, 302, 307, 308), (href, r.status_code)


def test_machinery_wiring(app_mod):
    assert PAGE in app_mod._SITEMAP_PATHS
    assert PAGE in app_mod._VISITOR_PUBLIC_PATHS
    assert "skyler-henderson" in app_mod.LLMS_TXT


def test_sitemap_contains_person_page(app_mod):
    r = _client(app_mod).get("/sitemap.xml")
    assert r.status_code == 200
    assert "https://sentinelsafeguard.net/about/skyler-henderson" in r.text


def test_article_templates_carry_person_byline():
    for tpl in ("insight_post.html", "sentinel_news_item.html",
                "story_post.html", "library_post.html"):
        text = (SRC / "templates" / tpl).read_text(encoding="utf-8")
        assert f'"author": {{"@id": "{PERSON_ID}"}}' in text, tpl
        assert 'Author: <a href="/about/skyler-henderson">' in text, tpl
    for tpl in ("story_post_es.html", "library_post_es.html"):
        text = (SRC / "templates" / tpl).read_text(encoding="utf-8")
        assert f'"author": {{"@id": "{PERSON_ID}"}}' in text, tpl
        assert 'Autor: <a href="/about/skyler-henderson">' in text, tpl
