"""Estate Elevation pins (ELEVATION-F5F6-2026-11-07).

F5 — Sentinel News tag/scope archives + per-set RSS:
  * each archive lists ONLY its set and ONLY published items,
    newest first; drafts appear nowhere (pages, feeds, index
    chips, sitemap);
  * pagination at 20/page with clamping; an unknown archive is
    the plain 404;
  * each feed is valid RSS 2.0 carrying only its set, with the
    main feed's item fields;
  * the Corrections archive/feed ship with an honest empty
    state while the set is empty (the live store's current
    state: zero published Correction items).

F6 — KC Cyber Week (EN + ES):
  * the window is the rolling 7 days ending today (Chicago);
    the page renders only KC-scope published items dated in
    the window, and the weather section matches the recorded
    history rows for the same window — recorded levels,
    unaltered;
  * the count shown is the true count of the listed items;
  * ES twin parity: same items, same rows, Spanish chrome.

Hermetic: TestClient + scratch dirs only.
"""
import hashlib
import importlib.util
import json
import shutil
import sys
import xml.etree.ElementTree as ET
from datetime import timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
KEY = "test-news-push-key"
KEY_HASH = hashlib.sha256(KEY.encode("utf-8")).hexdigest()


def _load_app(tmp: Path, name: str, config_text: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights"):
        shutil.copytree(SRC / item, tmp / item)
    site = tmp / "site"
    (site / "report-issue").mkdir(parents=True)
    (site / "ticket").mkdir(parents=True)
    (site / "index.html").write_text("<html>home</html>",
                                     encoding="utf-8")
    (site / "report-issue" / "index.html").write_text(
        "<html>report</html>", encoding="utf-8")
    (site / "ticket" / "index.html").write_text(
        "<html>ticket</html>", encoding="utf-8")
    (tmp / "config.yaml").write_text(config_text, encoding="utf-8")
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
def fapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-elevation-f5f6")
    return _load_app(tmp, "sl_app_elevation_f5f6",
                     'admin_key: "sekrit"\n'
                     'news_push_key_sha256: "%s"\n' % KEY_HASH)


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


@pytest.fixture()
def news_dir(fapp, tmp_path, monkeypatch):
    d = tmp_path / "news"
    d.mkdir()
    monkeypatch.setattr(fapp, "_NEWS_DIR", d)
    monkeypatch.setattr(fapp, "_news_cache",
                        {"key": None, "items": []})
    return d


def _write(d: Path, slug: str, day: str, **kw):
    item = {"slug": slug, "date": day, "tag": "Threat Watch",
            "title": "Title " + slug, "summary": "Summary " + slug,
            "body": "Body of " + slug, "state": "published",
            "scope": "World", "sourceName": "",
            "sourceUrl": "",
            "updatedAt": day + "T12:00:00+00:00"}
    item.update(kw)
    (d / (slug + ".json")).write_text(json.dumps(item),
                                      encoding="utf-8")
    return item


def _seed(fapp, news_dir):
    today = fapp._chicago_today()
    t0 = today.isoformat()
    t_old = (today - timedelta(days=30)).isoformat()
    _write(news_dir, "tw-kc-fresh", t0, scope="Kansas City",
           title="Fresh KC threat watch")
    _write(news_dir, "pa-national-fresh", t0, tag="Patch Alert",
           scope="National", title="Fresh national patch alert")
    _write(news_dir, "corr-fresh", t0, tag="Correction",
           title="Fresh correction item")
    _write(news_dir, "tw-world-old", t_old,
           title="Old world threat watch")
    _write(news_dir, "draft-tw-kc", t0, scope="Kansas City",
           state="draft", title="Draft KC secret")
    _write(news_dir, "draft-corr", t0, tag="Correction",
           state="draft", title="Draft correction secret")
    return today


def _feed_titles(xml_text):
    root = ET.fromstring(xml_text)
    assert root.tag == "rss" and root.get("version") == "2.0"
    return root, [t.text for t in root.iter("title")]


# ------------------------------------------------------------- F5 pages

def test_tag_archive_lists_only_its_set_published(fapp, news_dir):
    _seed(fapp, news_dir)
    c = _client(fapp)
    r = c.get("/sentinel-news/tag/threat-watch")
    assert r.status_code == 200
    assert "Fresh KC threat watch" in r.text
    assert "Old world threat watch" in r.text
    # newest first
    assert r.text.index("Fresh KC threat watch") < \
        r.text.index("Old world threat watch")
    assert "Summary pa-national-fresh" not in r.text
    assert "Summary corr-fresh" not in r.text
    assert "Draft KC secret" not in r.text


def test_patch_archive_and_kc_scope_archive(fapp, news_dir):
    _seed(fapp, news_dir)
    c = _client(fapp)
    r = c.get("/sentinel-news/tag/patch-alert")
    assert r.status_code == 200
    assert "Fresh national patch alert" in r.text
    assert "Summary tw-kc-fresh" not in r.text
    r = c.get("/sentinel-news/scope/kansas-city")
    assert r.status_code == 200
    assert "Fresh KC threat watch" in r.text
    assert "Summary pa-national-fresh" not in r.text
    assert "Draft KC secret" not in r.text


def test_corrections_archive_lists_corrections(fapp, news_dir):
    _seed(fapp, news_dir)
    r = _client(fapp).get("/sentinel-news/tag/correction")
    assert r.status_code == 200
    assert "Fresh correction item" in r.text
    assert "Draft correction secret" not in r.text
    assert "Summary tw-kc-fresh" not in r.text


def test_corrections_empty_state_is_honest(fapp, news_dir):
    today = fapp._chicago_today().isoformat()
    _write(news_dir, "only-threat", today,
           title="Only a threat watch")
    c = _client(fapp)
    r = c.get("/sentinel-news/tag/correction")
    assert r.status_code == 200
    assert "Nothing published in this set yet." in r.text
    assert "Summary only-threat" not in r.text
    # The empty feed still validates, with zero items.
    r = c.get("/sentinel-news/tag/correction/feed.xml")
    assert r.status_code == 200
    root, titles = _feed_titles(r.text)
    assert list(root.iter("item")) == []


def test_unknown_archive_is_plain_404(fapp, news_dir):
    _seed(fapp, news_dir)
    c = _client(fapp)
    assert c.get("/sentinel-news/tag/bogus").status_code == 404
    assert c.get("/sentinel-news/tag/bogus/feed.xml").status_code == 404
    assert c.get("/sentinel-news/scope/moon").status_code == 404
    assert c.get("/sentinel-news/scope/kansas-cityy").status_code == 404


def test_archive_pagination(fapp, news_dir):
    today = fapp._chicago_today()
    for i in range(25):
        day = (today - timedelta(days=i)).isoformat()
        _write(news_dir, "tw-page-%02d" % i, day,
               title="Paged threat %02d" % i)
    c = _client(fapp)
    r1 = c.get("/sentinel-news/tag/threat-watch")
    assert r1.status_code == 200
    assert "Paged threat 00" in r1.text
    assert "Paged threat 19" in r1.text
    assert "Summary tw-page-20" not in r1.text
    assert "Page 1 of 2" in r1.text
    r2 = c.get("/sentinel-news/tag/threat-watch",
                params={"page": "2"})
    assert "Paged threat 20" in r2.text
    assert "Paged threat 24" in r2.text
    assert "Summary tw-page-00" not in r2.text
    assert "Page 2 of 2" in r2.text
    # Out-of-range clamps to the last page, never a 404.
    r9 = c.get("/sentinel-news/tag/threat-watch",
               params={"page": "99"})
    assert r9.status_code == 200 and "Page 2 of 2" in r9.text
    rx = c.get("/sentinel-news/tag/threat-watch",
               params={"page": "abc"})
    assert rx.status_code == 200 and "Page 1 of 2" in rx.text


# ------------------------------------------------------------- F5 feeds

@pytest.mark.parametrize("path,present,absent", [
    ("/sentinel-news/tag/threat-watch/feed.xml",
     ["Fresh KC threat watch", "Old world threat watch"],
     ["Fresh national patch alert", "Fresh correction item",
      "Draft KC secret"]),
    ("/sentinel-news/tag/patch-alert/feed.xml",
     ["Fresh national patch alert"],
     ["Fresh KC threat watch", "Draft KC secret"]),
    ("/sentinel-news/tag/correction/feed.xml",
     ["Fresh correction item"],
     ["Draft correction secret", "Fresh KC threat watch"]),
    ("/sentinel-news/scope/kansas-city/feed.xml",
     ["Fresh KC threat watch"],
     ["Fresh national patch alert", "Draft KC secret"]),
])
def test_archive_feeds_carry_only_their_set(fapp, news_dir, path,
                                            present, absent):
    _seed(fapp, news_dir)
    r = _client(fapp).get(path)
    assert r.status_code == 200
    assert "application/rss+xml" in r.headers["content-type"]
    root, titles = _feed_titles(r.text)
    for t in present:
        assert t in titles
    for t in absent:
        assert t not in titles
    # The main feed's item fields ride every item.
    item = next(root.iter("item"))
    tags = {el.tag for el in item}
    assert {"title", "link", "guid", "pubDate", "category",
            "description"} <= tags


def test_index_chip_row_links_archives_and_feeds(fapp, news_dir):
    _seed(fapp, news_dir)
    r = _client(fapp).get("/sentinel-news")
    assert r.status_code == 200
    for href in ("/sentinel-news/tag/threat-watch",
                 "/sentinel-news/tag/patch-alert",
                 "/sentinel-news/tag/correction",
                 "/sentinel-news/scope/kansas-city",
                 "/sentinel-news/tag/threat-watch/feed.xml",
                 "/sentinel-news/scope/kansas-city/feed.xml",
                 "/kc-cyber-week"):
        assert 'href="%s"' % href in r.text
    # Chip counts are the store's true published counts.
    assert "Threat Watch</a> (2)" in r.text
    assert "Kansas City</a> (1)" in r.text


def test_sitemap_lists_archives_and_week_not_feeds(fapp, news_dir):
    _seed(fapp, news_dir)
    r = _client(fapp).get("/sitemap.xml")
    assert r.status_code == 200
    for path in ("/sentinel-news/tag/threat-watch",
                 "/sentinel-news/tag/patch-alert",
                 "/sentinel-news/tag/correction",
                 "/sentinel-news/scope/kansas-city",
                 "/kc-cyber-week", "/es/semana-ciberseguridad"):
        assert path + "</loc>" in r.text
    assert "feed.xml" not in r.text


# ------------------------------------------------------------- F6 week

@pytest.fixture()
def week_env(fapp, news_dir, tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(fapp, "DATA_DIR", data)
    today = fapp._chicago_today()
    t0 = today.isoformat()
    t_edge = (today - timedelta(days=6)).isoformat()
    t_out = (today - timedelta(days=7)).isoformat()
    _write(news_dir, "kc-in-week", t0, scope="Kansas City",
           title="KC item inside the week")
    _write(news_dir, "kc-at-edge", t_edge, scope="Kansas City",
           tag="Patch Alert", title="KC item at the window edge")
    _write(news_dir, "kc-outside", t_out, scope="Kansas City",
           title="KC item just outside the week")
    _write(news_dir, "world-in-week", t0, scope="World",
           title="World item inside the week")
    _write(news_dir, "kc-draft-week", t0, scope="Kansas City",
           state="draft", title="KC draft inside the week")
    arch = data / "kc_weather_history.jsonl"
    lines = [
        {"engine": "cyber", "date": t0, "defcon": 4},
        {"engine": "geo", "date": t0, "defcon": 5},
        {"engine": "cyber", "date": t_out, "defcon": 2},
        {"engine": "geo", "date": t_out, "defcon": 2},
    ]
    arch.write_text("".join(json.dumps(x) + "\n" for x in lines),
                    encoding="utf-8")
    return today


def test_kc_week_window_is_rolling_seven_days(fapp):
    today = fapp._chicago_today()
    start, end = fapp._kc_week_window(today)
    assert end == today
    assert (end - start).days == 6


def test_kc_week_page_items_and_weather(fapp, week_env):
    r = _client(fapp).get("/kc-cyber-week")
    assert r.status_code == 200
    assert "last seven days" in r.text
    assert "KC item inside the week" in r.text
    assert "KC item at the window edge" in r.text
    assert "Summary kc-outside" not in r.text
    assert "Summary world-in-week" not in r.text
    assert "KC draft inside the week" not in r.text
    # The count is the true count of the listed items.
    assert "2 published Kansas City items" in r.text
    # Weather: today's recorded levels render; the out-of-window
    # day's levels do not.
    assert "GUARDED" in r.text and "ROUTINE" in r.text
    out_long = (week_env - timedelta(days=7)).strftime("%B")
    rows_section = r.text.split("readings this week")[1]
    assert "HIGH" not in rows_section  # defcon 2's name, out of window


def test_kc_week_es_parity(fapp, week_env):
    c = _client(fapp)
    en = c.get("/kc-cyber-week")
    es = c.get("/es/semana-ciberseguridad")
    assert es.status_code == 200
    assert 'lang="es"' in es.text
    assert "Semana" in es.text and "últimos siete días" in es.text
    for title in ("KC item inside the week",
                  "KC item at the window edge"):
        assert title in es.text and title in en.text
    assert "Summary kc-outside" not in es.text
    assert "KC draft inside the week" not in es.text
    assert "2 artículos publicados de Kansas City" in es.text
    assert "GUARDED" in es.text  # recorded level names, unaltered


def test_kc_week_switcher_pairing(fapp):
    assert fapp._lang_paths("/kc-cyber-week") == (
        "/kc-cyber-week", "/es/semana-ciberseguridad")
    assert fapp._lang_paths("/es/semana-ciberseguridad") == (
        "/kc-cyber-week", "/es/semana-ciberseguridad")


def test_kc_week_empty_states(fapp, news_dir, tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(fapp, "DATA_DIR", data)
    c = _client(fapp)
    r = c.get("/kc-cyber-week")
    assert r.status_code == 200
    assert "0 published Kansas City items" in r.text
    assert "No Kansas City items were published" in r.text
    assert "No readings were recorded" in r.text
    r = c.get("/es/semana-ciberseguridad")
    assert r.status_code == 200
    assert "No se publicó ningún artículo de Kansas City" in r.text
