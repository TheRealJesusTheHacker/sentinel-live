"""Sentinel News by-month archive pins (NEWS-ARCHIVE-2026-11-27).

Covers the month archive index + month pages (EN + ES) and the
Spanish search twin, all fed by the same published store the
/news pins use:

  * the index shelves every month holding published items,
    newest first, with true counts — drafts never shelve;
  * a month page lists that month's items newest first and
    paginates at the archive page size;
  * the closed-set tag/scope facets narrow a month with honest
    within-month counts; an off-list facet value is ignored,
    never treated as data;
  * a malformed month is the surface's plain 404;
  * the Spanish pages carry Spanish chrome over the same
    English items, labeled as English on the page;
  * /es/noticias/buscar runs the same search: a real term finds
    its item with the honest count, a nonsense term finds none.

Loads app.py from a scratch copy the same way the other suites
do. Hermetic: TestClient only.
"""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent


def _load_app(tmp: Path, name: str):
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
    (tmp / "config.yaml").write_text('admin_key: "sekrit"\n',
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
def mapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-news-month-archive")
    return _load_app(tmp, "sl_app_news_month_archive")


@pytest.fixture()
def news_dir(mapp, tmp_path):
    d = tmp_path / "news"
    d.mkdir()
    mapp._NEWS_DIR = d
    mapp._news_cache = {"key": None, "items": []}
    return d


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


def _write(d: Path, slug: str, **kw):
    item = {"slug": slug, "date": "2026-11-10", "tag": "Threat Watch",
            "title": "Title " + slug, "summary": "Summary " + slug,
            "body": "Body of " + slug, "state": "published",
            "scope": "World", "sourceName": "", "sourceUrl": "",
            "updatedAt": "2026-11-10T12:00:00+00:00"}
    item.update(kw)
    (d / (slug + ".json")).write_text(json.dumps(item),
                                      encoding="utf-8")
    return item


def _seed(news_dir):
    _write(news_dir, "nov-threat", date="2026-11-10",
           title="November threat item", tag="Threat Watch",
           scope="World")
    _write(news_dir, "nov-patch-kc", date="2026-11-12",
           title="November patch item", tag="Patch Alert",
           scope="Kansas City")
    _write(news_dir, "oct-announce", date="2026-10-05",
           title="October announcement item", tag="Announcement",
           scope="National")
    _write(news_dir, "nov-draft", date="2026-11-15",
           title="November draft item", state="draft")


# ------------------------------------------------------------ EN index
def test_month_index_shelves_months_newest_first(mapp, news_dir):
    _seed(news_dir)
    with _client(mapp) as client:
        r = client.get("/sentinel-news/archive")
    assert r.status_code == 200
    assert "November 2026" in r.text
    assert "October 2026" in r.text
    assert r.text.index("November 2026") < r.text.index(
        "October 2026")
    assert "/sentinel-news/archive/2026-11" in r.text
    assert "November draft item" not in r.text


def test_month_index_empty_state(mapp, news_dir):
    with _client(mapp) as client:
        r = client.get("/sentinel-news/archive")
    assert r.status_code == 200
    assert "The first stories are on their way." in r.text


# ------------------------------------------------------------ EN month
def test_month_page_lists_only_that_month(mapp, news_dir):
    _seed(news_dir)
    with _client(mapp) as client:
        r = client.get("/sentinel-news/archive/2026-11")
    assert r.status_code == 200
    assert "November patch item" in r.text
    assert "November threat item" in r.text
    assert r.text.index("November patch item") < r.text.index(
        "November threat item")  # newest first
    assert "October announcement item" not in r.text
    assert "November draft item" not in r.text
    assert "2 published items" in r.text


def test_month_page_tag_and_scope_facets(mapp, news_dir):
    _seed(news_dir)
    with _client(mapp) as client:
        r = client.get("/sentinel-news/archive/2026-11"
                       "?tag=Patch%20Alert")
        assert r.status_code == 200
        assert "November patch item" in r.text
        assert "November threat item" not in r.text
        r = client.get("/sentinel-news/archive/2026-11"
                       "?scope=Kansas%20City")
        assert r.status_code == 200
        assert "November patch item" in r.text
        assert "November threat item" not in r.text
        r = client.get("/sentinel-news/archive/2026-11"
                       "?tag=Patch%20Alert&scope=World")
        assert r.status_code == 200
        assert "Nothing published matches." in r.text
        r = client.get("/sentinel-news/archive/2026-11"
                       "?tag=Bogus")
        assert r.status_code == 200  # off-list facet is ignored
        assert "November threat item" in r.text


def test_month_page_paginates(mapp, news_dir):
    for n in range(25):
        _write(news_dir, "bulk-%02d" % n, date="2026-11-%02d" % (n + 1),
               title="Bulk item %02d" % n)
    with _client(mapp) as client:
        r1 = client.get("/sentinel-news/archive/2026-11")
        r2 = client.get("/sentinel-news/archive/2026-11?page=2")
    assert r1.status_code == 200 and r2.status_code == 200
    assert "Page 1 of 2" in r1.text
    assert "Page 2 of 2" in r2.text
    # Card headings, not bare titles: the base chrome's pulse
    # band names the latest item on every page.
    card24 = '<h2><a href="/sentinel-news/bulk-24">Bulk item 24</a></h2>'
    card00 = '<h2><a href="/sentinel-news/bulk-00">Bulk item 00</a></h2>'
    assert card24 in r1.text
    assert card24 not in r2.text
    assert card00 in r2.text


def test_malformed_month_is_404(mapp, news_dir):
    _seed(news_dir)
    with _client(mapp) as client:
        for ym in ("2026-13", "2026-1", "november", "2026-11-01"):
            r = client.get("/sentinel-news/archive/" + ym)
            assert r.status_code == 404, ym


def test_real_but_empty_month_renders_empty_state(mapp, news_dir):
    _seed(news_dir)
    with _client(mapp) as client:
        r = client.get("/sentinel-news/archive/2026-09")
    assert r.status_code == 200
    assert "Nothing published matches." in r.text


# ------------------------------------------------------------ ES pages
def test_es_month_index_and_month_page(mapp, news_dir):
    _seed(news_dir)
    with _client(mapp) as client:
        r = client.get("/es/noticias/archivo")
        assert r.status_code == 200
        assert "noviembre de 2026" in r.text
        assert "octubre de 2026" in r.text
        assert "/es/noticias/archivo/2026-11" in r.text
        r = client.get("/es/noticias/archivo/2026-11")
        assert r.status_code == 200
        assert "November patch item" in r.text  # items stay English
        assert "en inglés" in r.text  # and the page says so
        assert "October announcement item" not in r.text
        r = client.get("/es/noticias/archivo/2026-13")
        assert r.status_code == 404


def test_es_search_buscar(mapp, news_dir):
    _seed(news_dir)
    with _client(mapp) as client:
        r = client.get("/es/noticias/buscar?q=patch")
        assert r.status_code == 200
        assert "November patch item" in r.text
        assert "1 artículo encontrado" in r.text
        r = client.get("/es/noticias/buscar?q=zzzznonsense")
        assert r.status_code == 200
        assert "Sin resultados." in r.text
        r = client.get("/es/noticias/buscar")
        assert r.status_code == 200
        assert "artículo encontrado" not in r.text  # no search yet


# ------------------------------------------------------------ wiring
def test_language_switcher_pairs_archive_pages(mapp, news_dir):
    _seed(news_dir)
    with _client(mapp) as client:
        r = client.get("/sentinel-news/archive")
        assert 'href="/es/noticias/archivo"' in r.text
        r = client.get("/sentinel-news/archive/2026-11")
        assert 'href="/es/noticias/archivo/2026-11"' in r.text
        r = client.get("/es/noticias/archivo/2026-11")
        assert 'href="/sentinel-news/archive/2026-11"' in r.text
        r = client.get("/sentinel-news/search")
        assert 'href="/es/noticias/buscar"' in r.text


def test_sitemap_lists_archive_indexes(mapp, news_dir):
    _seed(news_dir)
    with _client(mapp) as client:
        r = client.get("/sitemap.xml")
    assert r.status_code == 200
    assert "/sentinel-news/archive</loc>" in r.text
    assert "/es/noticias/archivo</loc>" in r.text
