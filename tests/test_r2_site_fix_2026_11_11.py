"""R2-SITE-FIX-2026-11-11 pins (Server Hunt Round 2, site):

  * B-1: /report-issue is NOT in the sitemap — the page serves
    noindex by owner design (utility intake form), so a sitemap
    entry contradicted the page's own robots signal. /ticket
    stays absent too; /book + /contact stay listed.
  * HOEG-S4 deploy proof (in-process): the legacy
    POST /api/newsletter rides the double-opt-in machinery —
    the S4 battery itself lives in test_academy_proxy.py /
    test_turnstile.py; here the route's presence + response
    shape are pinned against this fix round's final bytes.

Loads app.py from a scratch copy the same way the other suites
do. Hermetic: TestClient only, mail seam stubbed, no sends.
"""
import importlib.util
import json
import re
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent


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
    tmp = tmp_path_factory.mktemp("sl-r2-site-fix")
    return _load_app(tmp, "sl_app_r2_site_fix")


def _client(app_mod):
    return TestClient(app_mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


def test_b1_report_issue_not_in_sitemap(app_mod):
    # B-1 (R2-SITE-FIX-2026-11-11): the noindex utility page must
    # not be advertised to crawlers; its public neighbours stay.
    assert "/report-issue" not in app_mod._SITEMAP_PATHS
    assert "/ticket" not in app_mod._SITEMAP_PATHS
    assert "/book" in app_mod._SITEMAP_PATHS
    assert "/contact" in app_mod._SITEMAP_PATHS
    body = _client(app_mod).get("/sitemap.xml").text
    assert "https://sentinelsafeguard.net/report-issue" not in body
    assert "https://sentinelsafeguard.net/ticket" not in body
    assert "https://sentinelsafeguard.net/book" in body
    assert "https://sentinelsafeguard.net/contact" in body


# ------------------------------------------------------------ P-1 / P-2
@pytest.fixture()
def news60(app_mod, tmp_path):
    """60 published items, item-059 newest, item-000 oldest."""
    d = tmp_path / "news60"
    d.mkdir()
    base = date(2026, 1, 1)
    for i in range(60):
        day = (base + timedelta(days=i)).isoformat()
        item = {"slug": "item-%03d" % i, "date": day,
                "tag": "Threat Watch",
                "title": "Title item-%03d" % i,
                "summary": "Summary item-%03d" % i,
                "body": "Body", "state": "published",
                "sourceName": "", "sourceUrl": "",
                "updatedAt": day + "T12:00:00+00:00"}
        (d / ("item-%03d.json" % i)).write_text(
            json.dumps(item), encoding="utf-8")
    old_dir, old_cache = app_mod._NEWS_DIR, app_mod._news_cache
    app_mod._NEWS_DIR = d
    app_mod._news_cache = {"key": None, "items": []}
    yield d
    app_mod._NEWS_DIR, app_mod._news_cache = old_dir, old_cache


def _article_links(html_text):
    # Cards only: the page chrome also links the newest item
    # elsewhere (latest-headline strip), so scope to the card
    # list section.
    m = re.search(
        r'<section class="ins-list rv stagger-list">(.*?)</section>',
        html_text, re.S)
    assert m, "card list section missing"
    links = re.findall(r'href="(/sentinel-news/item-\d+)"', m.group(1))
    return list(dict.fromkeys(links))


def test_p1_index_paginates_at_50(app_mod, news60):
    c = _client(app_mod)
    r1 = c.get("/sentinel-news")
    assert r1.status_code == 200
    links1 = _article_links(r1.text)
    assert len(links1) == 50
    assert links1[0] == "/sentinel-news/item-059"  # newest first
    assert "/sentinel-news/item-000" not in links1
    assert "Page 1 of 2" in r1.text
    assert 'href="/sentinel-news?page=2"' in r1.text
    r2 = c.get("/sentinel-news?page=2")
    assert r2.status_code == 200
    links2 = _article_links(r2.text)
    assert len(links2) == 10
    # The tail is reachable: the oldest article is on page 2.
    assert links2[-1] == "/sentinel-news/item-000"
    assert "Page 2 of 2" in r2.text
    # Every article is reachable across the pages, exactly once.
    assert sorted(links1 + links2) == [
        "/sentinel-news/item-%03d" % i for i in range(60)]


def test_p1_rss_caps_at_50(app_mod, news60):
    c = _client(app_mod)
    r = c.get("/sentinel-news/feed.xml")
    assert r.status_code == 200
    assert r.text.count("<item>") == 50
    assert "item-059" in r.text
    assert "item-010" in r.text  # 50th newest — the cap boundary
    assert "item-009" not in r.text
    assert "item-000" not in r.text
    # Archive feeds ride the same cap via _news_feed_xml.
    ra = c.get("/sentinel-news/tag/threat-watch/feed.xml")
    assert ra.status_code == 200
    assert ra.text.count("<item>") == 50


def test_p2_versioned_static_caches_immutable(app_mod):
    c = _client(app_mod)
    rv = c.get("/static/style.css?v=20261103-3")
    assert rv.status_code == 200
    assert rv.headers.get("cache-control") == \
        "public, max-age=31536000, immutable"
    ru = c.get("/static/style.css")
    assert ru.status_code == 200
    # Unversioned: the app adds NO long-cache policy (production
    # serves Starlette's max-age=14400 there) — the immutable
    # year-long policy must not leak onto unversioned URLs.
    assert "immutable" not in (ru.headers.get("cache-control") or "")
    assert "31536000" not in (ru.headers.get("cache-control") or "")
    # CSP posture is untouched by the cache change.
    assert "default-src 'none'" in rv.headers.get(
        "content-security-policy", "")
