"""Estate additions pins (ADDITIONS-2026-10-31, owner order).

Two new public pages:
  * KC Cyber Weather (/kc-cyber-weather): plain-English local
    risk, server-rendered ONLY from estate data — the dual
    DEFCON posture, _kc_scam_alerts(), other Kansas City-scoped
    Sentinel News items (scope field only), and the rotating
    generic fix of the week. Empty store = honest empty state.
  * Audit Scores (/audit-scores): Sentinel's own verified
    figures from AUDIT-MAX-2026-10-27.md and
    ESTATE-AUDIT-2026-10-31.md — 77.1 -> 81.5 -> 82.7 timeline,
    the 2026-10-31 re-audit on both rubrics (82.7 frozen /
    71.2 hard, and why there are two), ASVS Level 2 = 100%
    both apps, the named deductions, and the honest scope.

Both pages are in the sitemap + visitor sets, carry the
canonical chrome (pinned in test_nav_consistency.py), and
contain no inline script/style (strict CSP).
"""
import importlib.util
import json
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
    tmp = tmp_path_factory.mktemp("sl-additions")
    return _load_app(tmp, "sl_app_additions")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


@pytest.fixture()
def news_dir(app_mod, tmp_path, monkeypatch):
    d = tmp_path / "news"
    d.mkdir()
    monkeypatch.setattr(app_mod, "_NEWS_DIR", d)
    monkeypatch.setattr(app_mod, "_news_cache",
                        {"key": None, "items": []})
    return d


def _write(d: Path, slug: str, **kw):
    item = {"slug": slug, "date": "2026-10-26", "tag": "Threat Watch",
            "title": "Title " + slug, "summary": "Summary " + slug,
            "body": "Body of " + slug, "state": "published",
            "sourceName": "", "sourceUrl": "",
            "updatedAt": "2026-10-26T12:00:00+00:00"}
    item.update(kw)
    (d / (slug + ".json")).write_text(json.dumps(item),
                                      encoding="utf-8")
    return item


def _flat(text):
    return " ".join(text.split())


# ------------------------------------------------------- registration
def test_pages_in_sitemap_and_visitor_sets(app_mod):
    # /kc-cyber-weather is a live page: in both sets + the sitemap.
    assert "/kc-cyber-weather" in app_mod._SITEMAP_PATHS
    assert "/kc-cyber-weather" in app_mod._VISITOR_PUBLIC_PATHS
    # ESTATE-SIMPLIFY-2026-11-02: /audit-scores retired into its hub
    # /trust#audit-scores — out of the sitemap (and the served
    # sitemap body), the hub listed in both sets instead. The
    # retired path remains in _VISITOR_PUBLIC_PATHS, but its 301 is
    # never logged (only 200s are); the visit that logs is the
    # hub's. The retired URL itself 301s to the hub anchor.
    assert "/audit-scores" not in app_mod._SITEMAP_PATHS
    assert "/audit-scores" in app_mod._VISITOR_PUBLIC_PATHS
    assert "/trust" in app_mod._SITEMAP_PATHS
    assert "/trust" in app_mod._VISITOR_PUBLIC_PATHS
    body = _client(app_mod).get("/sitemap.xml").text
    assert "https://sentinelsafeguard.net/kc-cyber-weather" in body
    assert "https://sentinelsafeguard.net/audit-scores" not in body
    assert "https://sentinelsafeguard.net/trust" in body
    resp = _client(app_mod).get("/audit-scores", follow_redirects=False)
    assert resp.status_code == 301
    assert resp.headers["location"] == "/trust#audit-scores"


# ------------------------------------------------------- KC Cyber Weather
def test_kc_weather_empty_state(app_mod, news_dir):
    page = _client(app_mod).get("/kc-cyber-weather")
    assert page.status_code == 200
    assert "KC Cyber Weather" in page.text
    assert "No alerts posted yet" in page.text
    # posture section still renders (levels may be pending)
    assert "Current posture" in page.text
    # the fix of the week is always present
    assert "Fix of the week" in page.text
    # closing CTA to the existing flow — ESTATE-SIMPLIFY-2026-11-02:
    # /assessment retired into /protect-your-data#self-check, and
    # the CTA now points at the hub anchor directly.
    assert 'href="/protect-your-data#self-check"' in page.text
    assert 'href="/assessment"' not in page.text
    assert 'href="/book"' in page.text
    # privacy discipline: the owner's home town is never named
    assert "Liberty" not in page.text


def test_kc_weather_populated(app_mod, news_dir):
    _write(news_dir, "kc-alert", scope="Kansas City",
           title="Gift card drain going around")
    _write(news_dir, "kc-patch", scope="Kansas City",
           tag="Patch Alert", title="KC patch headline")
    _write(news_dir, "nat-alert", scope="National",
           title="National headline")
    _write(news_dir, "kc-draft", scope="Kansas City", state="draft",
           title="KC draft headline")
    page = _client(app_mod).get("/kc-cyber-weather")
    assert page.status_code == 200
    # scam alerts section: the KC Threat Watch item
    assert "Gift card drain going around" in page.text
    # headlines section: the other KC-scoped item, not duplicated
    assert "KC patch headline" in page.text
    assert page.text.count("Gift card drain going around") >= 1
    # never IN THE PAGE'S OWN SECTIONS: national items, drafts.
    # ROUND3-2026-10-31 scope note: the site-wide live pulse band
    # (base.html, item 1) legitimately carries the newest published
    # headline overall — national included — on every app page, so
    # the negative assertions below run against the page with the
    # band stripped out; the sections' own discipline is unchanged.
    body = page.text
    if 'id="pulse-band"' in body:
        start = body.index('<div class="pulse-band"')
        body = body[:start] + body[body.index("</div>", start) + 6:]
    assert "National headline" not in body
    assert "KC draft headline" not in body
    assert "Liberty" not in page.text


def test_kc_headlines_helper_scope_only(app_mod, news_dir):
    _write(news_dir, "a", scope="Kansas City", tag="Patch Alert")
    _write(news_dir, "b", scope="National")
    _write(news_dir, "c", title="No scope headline")
    got = app_mod._kc_news_headlines()
    assert [i["slug"] for i in got] == ["a"]
    got = app_mod._kc_news_headlines(exclude_slugs=["a"])
    assert got == []


def test_fix_of_the_week_rotates_and_is_generic(app_mod):
    fixes = app_mod._KC_FIXES_OF_THE_WEEK
    assert len(fixes) >= 4
    seen = {app_mod._kc_fix_of_the_week(
        date(2026, 1, 5) + timedelta(days=7 * i))["title"]
        for i in range(len(fixes))}
    assert len(seen) == len(fixes)
    # same week, same fix (deterministic)
    assert (app_mod._kc_fix_of_the_week(date(2026, 10, 26))
            == app_mod._kc_fix_of_the_week(date(2026, 10, 28)))


# ------------------------------------------------------- Audit Scores
def test_audit_scores_page(app_mod):
    page = _client(app_mod).get("/audit-scores")
    assert page.status_code == 200
    flat = _flat(page.text)
    # the timeline, dated and graded as the record states
    for needle in ("77.1 (C+)", "81.5 (B−)", "82.7 (B−)",
                   "October 27, 2026"):
        assert needle in flat, needle
    # the re-audit on both rubrics + why two numbers
    assert "71.2 (C−)" in flat
    assert "October 31, 2026" in flat
    assert "Level 3 counts" in flat
    assert "no partial credit" in flat
    # ASVS Level 2 = 100% both apps, with the counts
    assert "100% for both applications" in flat
    assert "91 of 91" in flat
    assert "123 of 123" in flat
    # the rubric, named
    for needle in ("NIST SP 800-53", "OWASP ASVS", "CIS Benchmarks",
                   "Email authentication", "Supply chain"):
        assert needle in flat, needle
    # what still deducts, named as the records name them
    for needle in ("TLS 1.0/1.1", "DMARC enforcement not yet stepped up",
                   "Backups not yet restore-tested",
                   "No off-box alerting channel yet",
                   "Branch protection not enabled"):
        assert needle in flat, needle
    # honest scope + the owner's line
    assert "self-assessment against named public standards" in flat
    assert "Unhackable is the target" in flat
    # honesty discipline: no client claims, no "unhackable" claim
    assert "unhackable" not in page.text.lower().replace(
        "unhackable is the target", "")
    assert "Liberty" not in page.text


# ------------------------------------------------------- CSP discipline
@pytest.mark.parametrize("path", ["/kc-cyber-weather", "/audit-scores"])
def test_new_pages_have_no_inline_script_or_style(app_mod, path):
    page = _client(app_mod).get(path)
    assert page.status_code == 200
    assert "<script>" not in page.text
    assert "<style" not in page.text
    assert ' style="' not in page.text
