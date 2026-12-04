"""REVIEWS-2026-10-31 (Estate Additions Round 4, Item 15) — the
public /reviews page.

The page reads ONE exported public facts file (Command-side
exporter, on Publish/Hide) and renders ONLY published reviews.
Honesty baseline: the owner has never had a paid client, there
are no real reviews, and the store ships EMPTY — so these pins
cover:

  * missing export file -> honest empty state, no aggregate;
  * empty export ({"schema": 1, "reviews": []}) -> same;
  * malformed export / malformed entry -> fail-closed empty
    state (validated whole, never a partial list);
  * a published fixture (TEST DATA ONLY, written by this test
    into a scratch file the app is pointed at) renders its
    stars, text, business name as provided, and month/year,
    and the aggregate computes from that real set only;
  * the shared footer renders with the pinned social
    hrefs (Item 19c) on /reviews in both states.

No review-shaped data exists anywhere in the app or templates:
the only review text in this repo's production paths is the
empty-state sentence.
"""
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

EMPTY_STATE = "Reviews will appear here as clients leave them."
SOCIAL_HREFS = (
    "https://www.facebook.com/profile.php?id=61554735587784",
    "https://www.instagram.com/jesusthehacker/",
    # GITHUB-EXIT-2026-11-15 (owner order 2026-11-15): the
    # GitHub footer icon is gone (account suspended; the estate
    # is leaving GitHub) — the shared footer row is the
    # Facebook + Instagram pair now.
)

# Test-only fixture — a review that exists solely inside this
# test's scratch export file, never in any production path.
FIXTURE_REVIEWS = [
    {"business_name": "Fixture Widgets As Provided LLC",
     "rating": 5,
     "text": "Fixture review text — prompt, careful, and clear.",
     "month_year": "October 2026",
     "published_at": 1761955200000},
    {"business_name": "Second Fixture Shop",
     "rating": 3,
     "text": "Fixture second review text.",
     "month_year": "September 2026",
     "published_at": 1759276800000},
]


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
    tmp = tmp_path_factory.mktemp("sl-reviews-r4")
    return _load_app(tmp, "sl_app_reviews_r4")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


@pytest.fixture()
def reviews_file(tmp_path, monkeypatch):
    path = tmp_path / "reviews.json"
    monkeypatch.setenv("SENTINEL_LIVE_REVIEWS_FILE", str(path))
    return path


def _check_footer(html):
    for href in SOCIAL_HREFS:
        assert href in html, href


def test_missing_export_renders_empty_state(app_mod, reviews_file):
    assert not reviews_file.exists()
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    assert EMPTY_STATE in resp.text
    assert "Average rating" not in resp.text
    assert "review-card" not in resp.text
    _check_footer(resp.text)


def test_empty_export_renders_empty_state(app_mod, reviews_file):
    reviews_file.write_text(json.dumps({"schema": 1, "reviews": []}),
                            encoding="utf-8")
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    assert EMPTY_STATE in resp.text
    assert "Average rating" not in resp.text
    _check_footer(resp.text)


def test_malformed_export_fails_closed(app_mod, reviews_file):
    reviews_file.write_text("{not json", encoding="utf-8")
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    assert EMPTY_STATE in resp.text


def test_malformed_entry_fails_closed_whole(app_mod, reviews_file):
    bad = [dict(FIXTURE_REVIEWS[0]), dict(FIXTURE_REVIEWS[1], rating=9)]
    reviews_file.write_text(json.dumps({"schema": 1, "reviews": bad}),
                            encoding="utf-8")
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    assert EMPTY_STATE in resp.text
    # The valid first entry must NOT half-render.
    assert "Fixture Widgets As Provided LLC" not in resp.text


def test_wrong_schema_fails_closed(app_mod, reviews_file):
    reviews_file.write_text(
        json.dumps({"schema": 2, "reviews": FIXTURE_REVIEWS}),
        encoding="utf-8")
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    assert EMPTY_STATE in resp.text


def test_published_fixture_renders(app_mod, reviews_file):
    reviews_file.write_text(
        json.dumps({"schema": 1, "reviews": FIXTURE_REVIEWS}),
        encoding="utf-8")
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    html = resp.text
    assert EMPTY_STATE not in html
    # Stars, text, business name as provided, month/year.
    assert "★★★★★" in html
    assert "★★★☆☆" in html
    assert "Fixture review text — prompt, careful, and clear." in html
    assert "Fixture Widgets As Provided LLC" in html
    assert "October 2026" in html
    assert "Second Fixture Shop" in html
    assert "September 2026" in html
    # Newest first.
    assert html.index("Fixture Widgets") < html.index("Second Fixture")
    # Aggregate from the real set only: (5 + 3) / 2 = 4.0, 2 reviews.
    assert "4.0 out of 5" in html
    assert "2 published" in html
    _check_footer(html)


def test_no_review_data_in_production_paths():
    # The honesty pin: no seeded/sample review ships in the app,
    # the templates, or a data file in the repo tree.
    app_src = (SRC / "app.py").read_text(encoding="utf-8")
    tpl = (SRC / "templates" / "reviews.html").read_text(encoding="utf-8")
    for text in (app_src, tpl):
        assert "Fixture Widgets" not in text
        assert "Fixture review text" not in text
    assert not (SRC / "data" / "reviews.json").exists()
