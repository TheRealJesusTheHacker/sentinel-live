"""R3-11 / R3-12 (ESTATE ADDITIONS ROUND 3, 2026-10-31) — the
site-data automation pins.

Item 11 (products auto-refresh):
  * The /products render takes its two headline figures AND
    its as-of date from data/products_snapshot.json when a
    valid snapshot exists — and from the baked PRODUCTS_*
    literals otherwise. The pair is atomic: a corrupt or
    half-written snapshot yields the WHOLE baked pair, never
    snapshot figures under the baked date or vice versa.
  * The refresh job counts exactly like the page's founding
    record (PRODUCTS-PAGE-2026-10-30): public repos enumerated
    (and cross-checked against the user field), published
    (non-draft) releases summed per repo, the winget-pkgs fork
    excluded from the sum. A count mismatch fails the run.
  * The job's write is atomic (temp + replace, no litter) and
    its failure path leaves the old snapshot byte-untouched
    and drops a failure marker.

Item 12 (sitemap regen):
  * The regen job derives the page inventory from the app's own
    _SITEMAP_PATHS (AST — no frozen list), includes published
    news items and Insights posts with their real dates, and
    NEVER emits a gated surface (/admin, /news, /status,
    /health, /api/*, /internal/*).
  * Regeneration is hash-triggered: unchanged inputs are a
    no-op (bytes + mtime untouched); a fixture publish adds
    exactly that URL; unpublishing removes it.
  * The /sitemap.xml route serves the materialized cache only
    when it is fresh, well-formed, and clean — corrupt, stale,
    or tainted caches fall back to the live render.
  * The RSS feeds are per-request renders by design (proven
    dynamic here: a feed answers from the same loader the page
    uses) — item 12 builds no machinery for them.
"""
import importlib.util
import json
import os
import re
import shutil
import sys
import time
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent


def _load_tool(name, relpath):
    spec = importlib.util.spec_from_file_location(name, SRC / relpath)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def pref():
    return _load_tool("r3_products_refresh", "tools/products_refresh.py")


@pytest.fixture(scope="module")
def sreg():
    return _load_tool("r3_sitemap_regen", "tools/sitemap_regen.py")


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
    tmp = tmp_path_factory.mktemp("sl-r3")
    return _load_app(tmp, "sl_app_r3")


@pytest.fixture(autouse=True)
def _clean_env(monkeypatch):
    monkeypatch.delenv("SENTINEL_LIVE_PRODUCTS_SNAPSHOT", raising=False)
    monkeypatch.delenv("SENTINEL_LIVE_SITEMAP_CACHE", raising=False)


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


# ------------------------------------------------------------ item 11: job

def _fake_fetch_factory(user_repos_field=3):
    repos = [{"name": "alpha"}, {"name": "winget-pkgs"},
             {"name": "TheRealJesusTheHacker"}]
    releases = {
        "alpha": [{"draft": False}, {"draft": True}, {"draft": False}],
        "winget-pkgs": [{"draft": False}] * 5,
        "TheRealJesusTheHacker": [],
    }

    def fetch(path):
        if path == "/users/TheRealJesusTheHacker":
            return {"public_repos": user_repos_field}
        if path.startswith("/users/TheRealJesusTheHacker/repos"):
            return repos
        for name, rels in releases.items():
            if path.startswith("/repos/TheRealJesusTheHacker/%s/releases"
                               % name):
                return rels
        raise AssertionError("unexpected fetch: " + path)
    return fetch


def test_refresh_counts_match_page_definitions(pref):
    snap = pref.build_snapshot(_fake_fetch_factory())
    assert snap["public_repos"] == 3          # fork + profile included
    assert snap["total_releases"] == 2        # drafts out, fork out
    prov = snap["provenance"]
    assert prov["per_repo_releases"]["alpha"] == 2
    assert prov["per_repo_releases"]["winget-pkgs"] is None
    assert prov["release_sum_excluded"] == ["winget-pkgs"]
    assert snap["as_of"] and snap["as_of_iso"]


def test_refresh_count_mismatch_fails(pref):
    with pytest.raises(ValueError):
        pref.build_snapshot(_fake_fetch_factory(user_repos_field=99))


def test_refresh_write_is_atomic_and_failure_preserves(pref, tmp_path):
    out = tmp_path / "products_snapshot.json"
    snap = {"schema": 1, "public_repos": 18, "total_releases": 108}
    pref.write_snapshot(out, snap)
    before = out.read_bytes()
    assert json.loads(before) == snap
    assert not list(tmp_path.glob("*.tmp")), "no temp litter"
    # failure marker lands beside the snapshot; snapshot untouched
    marker = pref.write_failure_marker(out, RuntimeError("boom"))
    assert out.read_bytes() == before
    payload = json.loads(marker.read_text(encoding="utf-8"))
    assert payload["error_class"] == "RuntimeError"
    assert payload["job"] == "products_refresh"
    pref.clear_failure_marker(out)
    assert not marker.exists()
    assert out.read_bytes() == before


def test_refresh_config_token_only_github_keys(pref, tmp_path):
    cfg = tmp_path / "config.yaml"
    cfg.write_text('briefing_token: "not-a-github-token"\n'
                   'admin_key_sha256: "deadbeef"\n', encoding="utf-8")
    assert pref._config_token(cfg) == ""
    cfg.write_text('github_token: "tok-value-123"\n', encoding="utf-8")
    assert pref._config_token(cfg) == "tok-value-123"
    assert pref._config_token(tmp_path / "missing.yaml") == ""


def test_refresh_forced_failure_cli(pref, tmp_path):
    # A dead API base must exit non-zero, keep the old snapshot,
    # and drop the marker — the forced-failure proof, in-process.
    out = tmp_path / "products_snapshot.json"
    out.write_text('{"schema": 1, "keep": true}', encoding="utf-8")
    before = out.read_bytes()
    rc = pref.main(["--api-base", "http://127.0.0.1:9",
                    "--out", str(out),
                    "--config", str(tmp_path / "nope.yaml")])
    assert rc == 1
    assert out.read_bytes() == before
    marker = tmp_path / "products_refresh_failure.json"
    assert marker.is_file()


# ------------------------------------------------------- item 11: the page

def _snap_path(app_mod):
    return app_mod.DATA_DIR / "products_snapshot.json"


def _write_snapshot(app_mod, payload):
    p = _snap_path(app_mod)
    p.parent.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        p.write_text(payload, encoding="utf-8")
    else:
        p.write_text(json.dumps(payload), encoding="utf-8")
    return p


def test_products_baked_pair_without_snapshot(app_mod):
    _snap_path(app_mod).unlink(missing_ok=True)
    stats, as_of = app_mod._products_view()
    assert stats == app_mod.PRODUCTS_STATS
    assert as_of == app_mod.PRODUCTS_AS_OF


def test_products_snapshot_pair_applies_atomically(app_mod):
    _write_snapshot(app_mod, {
        "schema": 1, "public_repos": 42, "total_releases": 4242,
        "as_of": "October 31, 2026", "as_of_iso": "2026-10-31"})
    stats, as_of = app_mod._products_view()
    assert stats["public_repos"] == 42
    assert stats["total_releases"] == 4242
    assert as_of == "October 31, 2026"
    # figures the job cannot prove stay the baked record
    assert stats["private_systems"] == \
        app_mod.PRODUCTS_STATS["private_systems"]
    assert stats["winget_packages"] == \
        app_mod.PRODUCTS_STATS["winget_packages"]
    # PRODUCTS-CONSOLIDATION-2026-11-16: the loader half of this
    # pin stands (the pair still applies atomically), but the
    # page half is superseded — /products no longer renders the
    # GitHub figures at all (they froze with the suspension), so
    # the refreshed pair must NOT surface on the catalog page.
    resp = _client(app_mod).get("/products")
    assert resp.status_code == 200
    page = re.sub(r"\s+", " ", resp.text)
    assert "October 31, 2026" not in page
    assert "4242" not in page
    _snap_path(app_mod).unlink(missing_ok=True)


@pytest.mark.parametrize("bad", [
    "{not json",
    {"schema": 1, "public_repos": 42},  # half a pair: no date, no total
    {"schema": 1, "public_repos": 42, "total_releases": 4242,
     "as_of": "October 31, 2026"},       # missing as_of_iso
    {"schema": 1, "public_repos": "42", "total_releases": 4242,
     "as_of": "October 31, 2026", "as_of_iso": "2026-10-31"},
    {"schema": 2, "public_repos": 42, "total_releases": 4242,
     "as_of": "October 31, 2026", "as_of_iso": "2026-10-31"},
    {"schema": 1, "public_repos": 0, "total_releases": 4242,
     "as_of": "October 31, 2026", "as_of_iso": "2026-10-31"},
])
def test_products_bad_snapshot_falls_back_to_baked_pair(app_mod, bad):
    _write_snapshot(app_mod, bad)
    stats, as_of = app_mod._products_view()
    assert stats == app_mod.PRODUCTS_STATS, "no half-updated pair"
    assert as_of == app_mod.PRODUCTS_AS_OF, "date never moves alone"
    # PRODUCTS-CONSOLIDATION-2026-11-16: as in the atomic-pair
    # pin above, the page half is superseded — the baked pair is
    # no longer rendered on /products either.
    resp = _client(app_mod).get("/products")
    assert resp.status_code == 200
    assert app_mod.PRODUCTS_AS_OF not in re.sub(r"\s+", " ", resp.text)
    _snap_path(app_mod).unlink(missing_ok=True)


# ------------------------------------------------------------ item 12: job

def _news_item(slug, state, date="2026-10-30", updated="2026-10-30T01:00:00"):
    return {"slug": slug, "date": date, "tag": "Threat Watch",
            "title": "Fixture " + slug, "summary": "Fixture summary.",
            "body": "Fixture body.", "state": state,
            "updatedAt": updated}


@pytest.fixture()
def sitemap_fixture(tmp_path):
    news = tmp_path / "news"
    news.mkdir()
    (news / "item-a.json").write_text(json.dumps(
        _news_item("item-a", "published")), encoding="utf-8")
    (news / "item-b.json").write_text(json.dumps(
        _news_item("item-b", "draft", date="2026-10-31")), encoding="utf-8")
    (news / "item-c.json").write_text(json.dumps(
        _news_item("item-c", "published", date="2026-10-31",
                   updated="2026-10-31T02:00:00")), encoding="utf-8")
    ins = tmp_path / "insights"
    ins.mkdir()
    (ins / "post.md").write_text(
        "---\nslug: fixture-post\ndate: 2026-10-29\ntitle: T\ndek: D\n"
        "---\nBody.\n", encoding="utf-8")
    return {"news": news, "insights": ins,
            "out": tmp_path / "sitemap.xml",
            "state": tmp_path / "state.json"}


def _run_regen(sreg, fx, **kw):
    return sreg.run(SRC / "app.py", fx["news"], fx["insights"],
                    fx["out"], fx["state"], **kw)


def test_regen_inventory_from_app_source(sreg):
    # R3-12 REBUILD (2026-11-01): the inventory entry point is
    # page_inventory — the app's _SITEMAP_PATHS literal via AST,
    # exactly (the pre-rebuild derive_page_inventory name is gone).
    pages = sreg.page_inventory(SRC / "app.py")
    assert pages == list(sreg.page_inventory(SRC / "app.py"))
    assert "/products" in pages and "/" in pages
    for gated in ("/admin", "/news", "/status", "/health"):
        assert gated not in pages
    assert not any(p.startswith(("/api/", "/internal/")) for p in pages)
    # ESTATE-SIMPLIFY-2026-11-02: _SITEMAP_PATHS is 63 paths — the
    # 15 retired URLs are out and the six hub paths are in, so the
    # derived inventory matches both halves of that move.
    for retired in ("/internet-weather", "/cyber-defcon",
                    "/geopolitical-defcon", "/geopolitical",
                    "/flights", "/scam-check", "/domain-check",
                    "/breach-check", "/assessment",
                    "/training/phishing", "/audit-scores", "/uptime",
                    "/changelog", "/founding-clients", "/availability"):
        assert retired not in pages, retired
    for hub in ("/operations", "/tools", "/protect-your-data",
                "/trust", "/prices", "/book"):
        assert hub in pages, hub


def test_regen_fixture_publish_unpublish_cycle(sreg, sitemap_fixture):
    fx = sitemap_fixture
    code, _msg = _run_regen(sreg, fx)
    assert code == 0
    xml1 = fx["out"].read_text(encoding="utf-8")
    assert "https://sentinelsafeguard.net/sentinel-news/item-a" in xml1
    assert "https://sentinelsafeguard.net/sentinel-news/item-c" in xml1
    assert "item-b" not in xml1, "drafts are never listed"
    assert "https://sentinelsafeguard.net/insights/fixture-post" in xml1
    assert "<lastmod>2026-10-31</lastmod>" in xml1
    for gated in ("/admin", "/news<", "/status", "/health",
                  "/api/", "/internal/"):
        assert "sentinelsafeguard.net" + gated not in xml1
    # no-op run: bytes and mtime untouched
    mtime1 = fx["out"].stat().st_mtime_ns
    code, msg = _run_regen(sreg, fx)
    assert code == 0 and "no change" in msg
    assert fx["out"].read_bytes() == xml1.encode()
    assert fx["out"].stat().st_mtime_ns == mtime1
    # fixture publish: exactly that URL appears, exactly once
    (fx["news"] / "item-b.json").write_text(json.dumps(
        _news_item("item-b", "published", date="2026-10-31")),
        encoding="utf-8")
    code, _msg = _run_regen(sreg, fx)
    assert code == 0
    xml2 = fx["out"].read_text(encoding="utf-8")
    assert xml2 != xml1
    assert xml2.count("sentinel-news/item-b") == 1
    # fixture unpublish: the URL is gone again
    (fx["news"] / "item-a.json").write_text(json.dumps(
        _news_item("item-a", "draft")), encoding="utf-8")
    code, _msg = _run_regen(sreg, fx)
    assert code == 0
    xml3 = fx["out"].read_text(encoding="utf-8")
    assert "sentinel-news/item-a" not in xml3
    assert "sentinel-news/item-b" in xml3


def test_regen_failure_keeps_previous_sitemap(sreg, sitemap_fixture,
                                              tmp_path):
    fx = sitemap_fixture
    code, _msg = _run_regen(sreg, fx)
    assert code == 0
    before = fx["out"].read_bytes()
    state_before = fx["state"].read_bytes()
    rc = sreg.main(["--app-py", str(tmp_path / "missing-app.py"),
                    "--news-dir", str(fx["news"]),
                    "--insights-dir", str(fx["insights"]),
                    "--out", str(fx["out"]),
                    "--state", str(fx["state"])])
    assert rc == 1
    assert fx["out"].read_bytes() == before
    assert fx["state"].read_bytes() == state_before


def test_regen_round2_pages_join_when_routes_exist(sreg, tmp_path):
    fake_app = tmp_path / "app.py"
    fake_app.write_text(
        '_SITEMAP_PATHS = ["/", "/products"]\n'
        '@app.get("/changelog")\nasync def changelog(): pass\n',
        encoding="utf-8")
    # R3-12 REBUILD (2026-11-01) superseded the round-2 candidate
    # rule this test was named for: the inventory is now the
    # _SITEMAP_PATHS literal ONLY — a registered route no longer
    # joins on its own (the pre-rebuild expectation was
    # ["/", "/products", "/changelog"]). ESTATE-SIMPLIFY-2026-11-02
    # makes that the required behavior for /changelog in
    # particular: its app.py route survives only as a 301 stub into
    # /trust#changelog, and retired paths stay out of the sitemap.
    pages = sreg.page_inventory(fake_app)
    assert pages == ["/", "/products"]
    assert "/changelog" not in pages  # route stub alone does not join
    assert "/trust" not in pages  # no literal entry -> not invented


# ------------------------------------------------- item 12: the app route

_CACHE_XML = ('<?xml version="1.0" encoding="UTF-8"?>\n'
              '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/0.9">'
              '<url><loc>https://sentinelsafeguard.net/</loc></url>'
              '<url><loc>https://sentinelsafeguard.net/products</loc></url>'
              '<url><loc>https://sentinelsafeguard.net/sentinel-news/'
              'cache-fixture-item</loc><lastmod>2026-10-31</lastmod></url>'
              '</urlset>')


def _cache_path(app_mod):
    return app_mod.DATA_DIR / "sitemap.xml"


def test_sitemap_route_serves_fresh_clean_cache(app_mod):
    p = _cache_path(app_mod)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(_CACHE_XML, encoding="utf-8")
    resp = _client(app_mod).get("/sitemap.xml")
    assert resp.status_code == 200
    assert "cache-fixture-item" in resp.text
    p.unlink()


def test_sitemap_route_falls_back_on_corrupt_cache(app_mod):
    p = _cache_path(app_mod)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text("<urlset><oops", encoding="utf-8")
    resp = _client(app_mod).get("/sitemap.xml")
    assert resp.status_code == 200
    assert "cache-fixture-item" not in resp.text
    assert "https://sentinelsafeguard.net/products" in resp.text
    p.unlink()


def test_sitemap_route_falls_back_on_stale_cache(app_mod):
    p = _cache_path(app_mod)
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(_CACHE_XML, encoding="utf-8")
    old = time.time() - 3 * 3600
    os.utime(p, (old, old))
    resp = _client(app_mod).get("/sitemap.xml")
    assert "cache-fixture-item" not in resp.text
    assert "https://sentinelsafeguard.net/products" in resp.text
    p.unlink()


def test_sitemap_route_falls_back_on_tainted_cache(app_mod):
    p = _cache_path(app_mod)
    p.parent.mkdir(parents=True, exist_ok=True)
    tainted = _CACHE_XML.replace(
        "</urlset>",
        '<url><loc>https://sentinelsafeguard.net/admin</loc></url>'
        "</urlset>")
    p.write_text(tainted, encoding="utf-8")
    resp = _client(app_mod).get("/sitemap.xml")
    assert "cache-fixture-item" not in resp.text
    assert "sentinelsafeguard.net/admin" not in resp.text
    p.unlink()


def test_sitemap_live_render_excludes_gated(app_mod):
    _cache_path(app_mod).unlink(missing_ok=True)
    resp = _client(app_mod).get("/sitemap.xml")
    assert resp.status_code == 200
    for gated in ("sentinelsafeguard.net/admin",
                  "sentinelsafeguard.net/status",
                  "sentinelsafeguard.net/health",
                  "sentinelsafeguard.net/news<",
                  "sentinelsafeguard.net/api/",
                  "sentinelsafeguard.net/internal/"):
        assert gated not in resp.text


def test_feeds_are_dynamic_renders(app_mod):
    # The RSS surfaces answer per-request from the app's loaders
    # (the same _load_news() the pages use) — that is why item 12
    # builds no feed machinery. Pin the property: the Sentinel
    # News feed renders 200 RSS from the live loader even with an
    # empty store, shaped as a channel.
    resp = _client(app_mod).get("/sentinel-news/feed.xml")
    assert resp.status_code == 200
    assert "<rss" in resp.text and "Sentinel News" in resp.text
    resp = _client(app_mod).get("/insights/feed.xml")
    assert resp.status_code == 200
    assert "<rss" in resp.text
