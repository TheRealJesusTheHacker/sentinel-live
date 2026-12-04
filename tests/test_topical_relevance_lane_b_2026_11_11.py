"""TOPICAL-RELEVANCE-2026-11-11 Lane B pins: topical titles/meta,
the Announcement news archive hub, completed JSON-LD (16 real
services, five-city areaServed, owned sameAs, honesty rails), and
the new internal links. Pattern follows test_seo_followups."""
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
SERVICES16 = ["Penetration Testing", "Cybersecurity Consulting",
              "IT Services", "Computer & Network Installation",
              "Security Camera Installation",
              "Access Control Installation", "Data Analysis",
              "Digital Forensics", "Incident Response",
              "Cybersecurity Education", "Account Recovery",
              "OS Reinstall (Delete & Reinstall)",
              "Virus & Malware Removal", "Computer Tune-Up & Cleanup",
              "New Computer Setup & Data Transfer",
              "Home Network & Wi-Fi Setup"]
# GITHUB-EXIT-2026-11-15 (sameAs tail): the GitHub profile entry was
# removed from the JSON-LD sameAs lists site-wide (GitHub exit — the
# suspended account is no longer linked anywhere, structured data
# included). Facebook/Instagram/YouTube unchanged, order preserved.
# TWITCH-LINKS-2026-11-29 (owner order 2026-11-29): Twitch joined
# the social set as the fourth channel, appended here and in every
# replicated sameAs array. Channel handle CONFIRMED by live check
# 2026-11-29: his retired former channel name no longer exists
# (Twitch reports it unavailable) and plain jesusthehacker is an
# empty unrelated account — therealjesusthehacker is his live
# channel (Sentinel banner, site + Throne links on it).
# BUSINESS-SAMEAS-WIDEN-2026-12-03: the Discord server invite
# (https://discord.gg/zxSzHc9Z6y) joined the business node's
# sameAs — it entered via the base templates in
# PERSON-PAGE-BATCH-2026-12-03 and is widened here to every
# replicated business node, leading the array exactly as it
# leads the base node's. Organization node only; the Person
# node's sameAs never carries the server invite.
SAMEAS = ["https://discord.gg/zxSzHc9Z6y",
          "https://www.facebook.com/profile.php?id=61554735587784",
          "https://www.instagram.com/jesusthehacker/",
          "https://www.youtube.com/@JesusTheHacker",
          "https://www.twitch.tv/therealjesusthehacker"]
BANNED = ("aggregateRating", "openingHours", "priceRange")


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
    tmp = tmp_path_factory.mktemp("sl-lane-b")
    return _load_app(tmp, "sl_app_lane_b")


def _client(app_mod):
    return TestClient(app_mod.app, raise_server_exceptions=False)


def _ld(body):
    m = re.search(r'application/ld\+json">(.*?)</script>', body, re.S)
    assert m, "no JSON-LD"
    return json.loads(m.group(1))


def _title(body):
    m = re.search(r"<title>(.*?)</title>", body, re.S)
    return m.group(1)


def _desc(body):
    m = re.search(r'<meta name="description" content="(.*?)"', body, re.S)
    return m.group(1)


def test_topical_titles_and_descriptions(app_mod):
    c = _client(app_mod)
    cases = {
        # SEO-GAPS-2026-11-25: pin reconciled to the production
        # hub title (SEO-2026-11-25 front-loaded the city name).
        # SEO-META-FIX-2026-11-25: hub title trimmed to the audit
        # limit; it now carries the exact "cybersecurity services"
        # keyword phrase instead.
        "/services": ("Kansas City Cybersecurity Services",
                      "Kansas City metro"),
        "/services/penetration-testing": ("Penetration Testing in Kansas City",
                                          "Kansas City"),
        "/services/cybersecurity-consulting": ("Cybersecurity Consulting, Kansas City",
                                               "Kansas City"),
        "/prices": ("Service Prices in Kansas City", "Kansas City"),
        "/library": ("Cybersecurity Library", "Kansas City"),
        "/sentinel-news": ("Cybersecurity News for Kansas City", "Kansas City"),
        "/es/servicios": ("ciberseguridad", "Kansas City"),
        "/precios": ("Kansas City", "Kansas City"),
        "/es/biblioteca": ("ciberseguridad", "Kansas City"),
    }
    for path, (tfrag, dfrag) in cases.items():
        r = c.get(path)
        assert r.status_code == 200, path
        assert tfrag in _title(r.text), (path, _title(r.text))
        assert dfrag in _desc(r.text), (path, _desc(r.text))
        assert len(_desc(r.text)) <= 200, (path, len(_desc(r.text)))


def test_announcement_archive_hub(app_mod):
    c = _client(app_mod)
    r = c.get("/sentinel-news/tag/announcement")
    assert r.status_code == 200
    assert "Announcement" in _title(r.text)
    assert _desc(r.text)
    assert 'href="/sentinel-news"' in r.text  # link back to news index
    idx = c.get("/sentinel-news")
    assert 'href="/sentinel-news/tag/announcement"' in idx.text
    assert 'href="/sentinel-news/scope/kansas-city"' in idx.text
    sm = c.get("/sitemap.xml")
    assert "/sentinel-news/tag/announcement</loc>" in sm.text
    feed = c.get("/sentinel-news/tag/announcement/feed.xml")
    assert feed.status_code == 200


def test_service_jsonld_completed(app_mod):
    c = _client(app_mod)
    for path in ("/services/penetration-testing",
                 "/services/cybersecurity-consulting",
                 "/service-areas/kansas-city"):
        r = c.get(path)
        assert r.status_code == 200, path
        data = _ld(r.text)
        ps = [g for g in data["@graph"]
              if g["@type"] == "ProfessionalService"][0]
        assert ps["knowsAbout"] == SERVICES16, path
        assert ps["sameAs"] == SAMEAS, path
        assert ps["email"] == "sentinel@sentinelsafeguard.net", path
        assert ps["telephone"] == "+1-816-533-8418", path
        assert "streetAddress" not in ps["address"], path
        for b in BANNED:
            assert b not in r.text, (path, b)


def test_homepage_jsonld_completed(app_mod):
    body = (SRC / "site/index.html").read_text(encoding="utf-8")
    data = _ld(body)
    ps = [g for g in data["@graph"]
          if g["@type"] == "ProfessionalService"][0]
    assert ps["knowsAbout"] == SERVICES16
    assert ps["sameAs"] == SAMEAS
    # SEO-GAPS-2026-11-25: pin reconciled to the Nov 25 SEO head.
    # The SEO lane added six service-area pages that day
    # (Independence, Blue Springs, Gladstone, Kansas City KS,
    # Olathe, Lenexa — production routes/templates adopted into
    # the repo as 17a602e) and expanded the homepage areaServed
    # to match: the 11 served cities, each with its own
    # /service-areas page, plus the metro as AdministrativeArea.
    # The expansion shipped on the box Nov 25 and was mirrored
    # back into the repo 2026-11-27 (9609b58); the old five-city
    # pin predates it (Lane B, 2026-11-11) and was the stale side.
    assert {a["name"] for a in ps["areaServed"]} == {
        "Kansas City, MO", "Liberty, MO", "Lee's Summit, MO",
        "Overland Park, KS", "Smithville, MO", "Independence, MO",
        "Blue Springs, MO", "Gladstone, MO", "Kansas City, KS",
        "Olathe, KS", "Lenexa, KS", "Kansas City metropolitan area"}
    assert {a["name"]: a["@type"] for a in ps["areaServed"]}[
        "Kansas City metropolitan area"] == "AdministrativeArea"
    offers = ps["hasOfferCatalog"]["itemListElement"]
    assert [o["itemOffered"]["name"] for o in offers] == SERVICES16
    for b in BANNED:
        assert b not in body


def test_internal_links_strengthened(app_mod):
    c = _client(app_mod)
    home = c.get("/")
    assert 'href="/services/penetration-testing"' in home.text
    lib = c.get("/library")
    assert 'href="/services/penetration-testing"' in lib.text
    assert 'href="/service-areas"' in lib.text
    news = c.get("/sentinel-news")
    assert 'href="/sentinel-news/scope/kansas-city"' in news.text
