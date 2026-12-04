"""R2-11 pins (AUTOMATION-CENSUS-2026-11-20 §3.7): the News Desk
12-month archival.

  * items older than 12 months move from the live store into
    archive.json.gz (compressed, in the same directory) — nothing
    is deleted;
  * an archived PUBLISHED item still renders at its permalink and
    still answers /sentinel-news/search (the archive is merged by
    _load_news, not a cold store);
  * an archived DRAFT still never renders;
  * a slug in both stores reads from the live file;
  * the archival tool writes the archive and re-proves it before
    unlinking anything; a malformed file is left in place;
  * cutoff math is calendar months, clamped for short months.

Hermetic: TestClient + tmp dirs only.
"""
import gzip
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
sys.path.insert(0, str(SRC / "tools"))
import news_archive  # noqa: E402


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
def napp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-news-archive-r211")
    return _load_app(tmp, "sl_app_news_archive_r211")


@pytest.fixture()
def news_dir(napp, tmp_path):
    d = tmp_path / "news"
    d.mkdir()
    napp._NEWS_DIR = d
    napp._news_cache = {"key": None, "items": []}
    return d


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


def _item(slug, date="2025-01-15", **kw):
    item = {"slug": slug, "date": date, "tag": "Threat Watch",
            "title": "Title " + slug, "summary": "Summary " + slug,
            "body": "Body of " + slug, "state": "published",
            "scope": "World", "sourceName": "", "sourceUrl": "",
            "updatedAt": date + "T12:00:00+00:00"}
    item.update(kw)
    return item


def _write(d: Path, item):
    (d / (item["slug"] + ".json")).write_text(
        json.dumps(item), encoding="utf-8")


# ------------------------------------------------------------ cutoff math

def test_cutoff_calendar_months():
    from datetime import date
    assert news_archive.cutoff_for(date(2026, 11, 20), 12) == \
        date(2025, 11, 20)
    assert news_archive.cutoff_for(date(2026, 3, 31), 1) == \
        date(2026, 2, 28)
    assert news_archive.cutoff_for(date(2026, 1, 15), 12) == \
        date(2025, 1, 15)


# ------------------------------------------------------------ the tool

def test_tool_moves_old_keeps_new_and_draft(tmp_path):
    _write(tmp_path, _item("old-one", "2025-01-15"))
    _write(tmp_path, _item("old-draft", "2025-02-01",
                           state="draft"))
    _write(tmp_path, _item("fresh-one", "2026-11-01"))
    rc = news_archive.main(["--news-dir", str(tmp_path),
                            "--today", "2026-11-20"])
    assert rc == 0
    assert sorted(p.name for p in tmp_path.glob("*.json")) == \
        ["fresh-one.json"]
    with gzip.open(tmp_path / "archive.json.gz", "rt",
                   encoding="utf-8") as fh:
        archived = json.load(fh)
    assert sorted(i["slug"] for i in archived) == \
        ["old-draft", "old-one"]


def test_tool_leaves_malformed_in_place(tmp_path):
    (tmp_path / "broken.json").write_text("{not json",
                                          encoding="utf-8")
    rc = news_archive.main(["--news-dir", str(tmp_path),
                            "--today", "2026-11-20"])
    assert rc == 0
    assert (tmp_path / "broken.json").exists()
    assert not (tmp_path / "archive.json.gz").exists()


def test_tool_dry_run_moves_nothing(tmp_path):
    _write(tmp_path, _item("old-one", "2025-01-15"))
    rc = news_archive.main(["--news-dir", str(tmp_path),
                            "--today", "2026-11-20", "--dry-run"])
    assert rc == 0
    assert (tmp_path / "old-one.json").exists()
    assert not (tmp_path / "archive.json.gz").exists()


# ------------------------------------------------------------ the reader

def test_archived_item_renders_and_searches(napp, news_dir):
    _write(news_dir, _item("archived-one", "2025-01-15",
                           title="Archived Zebra Report"))
    _write(news_dir, _item("fresh-one", "2026-11-01"))
    rc = news_archive.main(["--news-dir", str(news_dir),
                            "--today", "2026-11-20"])
    assert rc == 0
    assert not (news_dir / "archived-one.json").exists()
    napp._news_cache = {"key": None, "items": []}
    c = _client(napp)
    r = c.get("/sentinel-news/archived-one")
    assert r.status_code == 200
    assert "Archived Zebra Report" in r.text
    r = c.get("/sentinel-news/search?q=zebra")
    assert r.status_code == 200
    assert "archived-one" in r.text
    slugs = [i["slug"] for i in napp._load_news()]
    assert slugs == ["fresh-one", "archived-one"]


def test_archived_draft_never_renders(napp, news_dir):
    _write(news_dir, _item("old-draft", "2025-01-15", state="draft"))
    assert news_archive.main(["--news-dir", str(news_dir),
                              "--today", "2026-11-20"]) == 0
    napp._news_cache = {"key": None, "items": []}
    assert napp._load_news() == []
    assert _client(napp).get(
        "/sentinel-news/old-draft").status_code == 404


def test_live_file_wins_over_archive(napp, news_dir):
    _write(news_dir, _item("dup-one", "2025-01-15",
                           title="Archived Title"))
    assert news_archive.main(["--news-dir", str(news_dir),
                              "--today", "2026-11-20"]) == 0
    _write(news_dir, _item("dup-one", "2026-11-01",
                           title="Live Title"))
    napp._news_cache = {"key": None, "items": []}
    items = [i for i in napp._load_news() if i["slug"] == "dup-one"]
    assert len(items) == 1 and items[0]["title"] == "Live Title"
