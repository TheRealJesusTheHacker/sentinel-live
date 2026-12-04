"""Estate Expansion pins (EXPANSION-2026-11-03, news lane).

Item 5 — Sentinel News archive search + tag/scope browsing:
  * /sentinel-news/search renders a plain GET form (no JS needed);
  * full-text terms match title, summary, BODY text and source
    name, with AND semantics, case-insensitively;
  * tag and scope facets filter exactly; off-list facet values are
    ignored (never data); facet counts are the store's real counts;
  * drafts NEVER appear (the draft-exclusion rule), results link
    to the existing permalinks, and a "Correction"-tagged item can
    publish, render at its permalink, and be browsed.

Item 6 — KC Cyber Weather history:
  * the append-only archive records readings and a later line for
    the same date+engine supersedes on read (append-only file,
    final daily reading wins);
  * malformed archive lines are skipped, never fatal;
  * _kc_weather_history backfills ONLY from the rolling DEFCON
    histories that genuinely exist, merges both engines by date,
    and reports the true first-reading date;
  * the chart is server-rendered SVG (no scripts, no external
    assets) and empty input yields no chart;
  * /kc-cyber-weather shows the history section with the true
    start date when readings exist.

Item 7 — weekly newsletter digest compiler + sender
(tools/newsletter-digest/newsletter_digest.py):
  * stages a DRAFT in the newsletter store with send_armed true
    and the REAL confirmed-subscriber count (missing store = 0);
  * ranking is corroboration first, then recency;
  * the send half (built 2026-11-08, census F-02 — this section
    pinned "no send path at all" under the compiler-only design
    until then) is gated structurally: --send only, confirmed
    rows only, REFUSAL while the unsubscribe env is unset, and
    an idempotent per-issue send ledger; the transport is
    stubbed in tests, so no real mail ever leaves a test;
  * drafts never contain subscriber addresses.

Hermetic: TestClient + scratch dirs only.
"""
import hashlib
import importlib.util
import json
import shutil
import sys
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
def xapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-expansion-news")
    return _load_app(tmp, "sl_app_expansion_news",
                     'admin_key: "sekrit"\n'
                     'news_push_key_sha256: "%s"\n' % KEY_HASH)


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


@pytest.fixture()
def news_dir(xapp, tmp_path, monkeypatch):
    d = tmp_path / "news"
    d.mkdir()
    monkeypatch.setattr(xapp, "_NEWS_DIR", d)
    monkeypatch.setattr(xapp, "_news_cache",
                        {"key": None, "items": []})
    return d


def _write(d: Path, slug: str, **kw):
    item = {"slug": slug, "date": "2026-11-02", "tag": "Threat Watch",
            "title": "Title " + slug, "summary": "Summary " + slug,
            "body": "Body of " + slug, "state": "published",
            "scope": "World", "sourceName": "BleepingComputer",
            "sourceUrl": "https://example.com/x",
            "updatedAt": "2026-11-02T12:00:00+00:00"}
    item.update(kw)
    (d / (slug + ".json")).write_text(json.dumps(item),
                                      encoding="utf-8")
    return item


def _seed_archive_store(news_dir):
    _write(news_dir, "ransomware-hits-clinic",
           title="Ransomware hits a clinic network",
           summary="A clinic network reports ransomware.",
           body="The zqxw body-only token lives here.",
           scope="Kansas City")
    _write(news_dir, "patch-tuesday-roundup", tag="Patch Alert",
           title="Patch Tuesday roundup", scope="National",
           summary="Vendors ship fixes for CVE-2026-1111.",
           body="Apply the updates.")
    _write(news_dir, "clinic-statement-correction", tag="Correction",
           title="Correction: clinic statement clarified",
           summary="An earlier item misstated the clinic's name.",
           body="The clinic's name is North Clinic.")
    _write(news_dir, "draft-secret-item", state="draft",
           title="Draft zqxw secret",
           summary="Draft summary zqxw.", body="Draft body.")


# ------------------------------------------------------------- item 5

def test_search_page_renders_form_and_browse(xapp, news_dir):
    _seed_archive_store(news_dir)
    r = _client(xapp).get("/sentinel-news/search")
    assert r.status_code == 200
    assert 'name="q"' in r.text and 'name="tag"' in r.text
    assert 'name="scope"' in r.text
    assert "Threat Watch (1)" in r.text
    assert "Correction (1)" in r.text
    assert "Kansas City (1)" in r.text
    # No search yet -> no results section, no result cards.
    # (Result cards carry the item summary; the site's pulse strip
    # may link a KC alert in the chrome, which is not a result.)
    assert "items found" not in r.text
    assert "A clinic network reports ransomware." not in r.text


def test_search_matches_body_text_and_is_case_insensitive(
        xapp, news_dir):
    _seed_archive_store(news_dir)
    r = _client(xapp).get("/sentinel-news/search",
                          params={"q": "ZQXW"})
    assert r.status_code == 200
    assert "1 item found" in r.text
    assert 'href="/sentinel-news/ransomware-hits-clinic"' in r.text
    # The draft carrying the same token must NOT appear.
    assert "draft-secret-item" not in r.text
    assert "Draft zqxw secret" not in r.text


def test_search_and_semantics_and_summary_match(xapp, news_dir):
    _seed_archive_store(news_dir)
    c = _client(xapp)
    r = c.get("/sentinel-news/search",
              params={"q": "clinic ransomware"})
    assert "ransomware-hits-clinic" in r.text
    r = c.get("/sentinel-news/search",
              params={"q": "clinic nonexistentterm"})
    assert "0 items found" in r.text
    r = c.get("/sentinel-news/search", params={"q": "CVE-2026-1111"})
    assert "patch-tuesday-roundup" in r.text


def test_search_tag_and_scope_facets(xapp, news_dir):
    _seed_archive_store(news_dir)
    c = _client(xapp)
    r = c.get("/sentinel-news/search", params={"tag": "Correction"})
    assert "clinic-statement-correction" in r.text
    assert "A clinic network reports ransomware." not in r.text
    r = c.get("/sentinel-news/search", params={"scope": "National"})
    assert "patch-tuesday-roundup" in r.text
    assert "A clinic network reports ransomware." not in r.text
    r = c.get("/sentinel-news/search",
              params={"tag": "Patch Alert", "scope": "Kansas City"})
    assert "0 items found" in r.text


def test_search_offlist_facet_values_ignored(xapp, news_dir):
    _seed_archive_store(news_dir)
    r = _client(xapp).get(
        "/sentinel-news/search",
        params={"tag": "Bogus<script>", "scope": "Moon"})
    assert r.status_code == 200
    # Ignored facets = plain browse: all 3 published items listed.
    assert "3 items found" in r.text


def test_correction_item_permalink_renders(xapp, news_dir):
    _seed_archive_store(news_dir)
    r = _client(xapp).get("/sentinel-news/clinic-statement-correction")
    assert r.status_code == 200
    assert "Correction: clinic statement clarified" in r.text


def test_news_index_links_to_search(xapp, news_dir):
    _seed_archive_store(news_dir)
    r = _client(xapp).get("/sentinel-news")
    assert 'href="/sentinel-news/search"' in r.text


# ------------------------------------------------------------- item 6

def test_weather_archive_append_and_supersede(xapp, tmp_path):
    p = tmp_path / "kc_weather_history.jsonl"
    xapp._kc_weather_archive_record("cyber", "2026-11-01", 4, p)
    xapp._kc_weather_archive_record("cyber", "2026-11-01", 3, p)
    xapp._kc_weather_archive_record("geo", "2026-11-01", 5, p)
    xapp._kc_weather_archive_record("bogus", "2026-11-01", 3, p)
    xapp._kc_weather_archive_record("cyber", "not-a-date", 3, p)
    entries = xapp._kc_weather_archive_read(p)
    assert entries[("cyber", "2026-11-01")]["defcon"] == 3
    assert entries[("geo", "2026-11-01")]["defcon"] == 5
    assert len(entries) == 2
    # Append-only: the file holds both cyber lines, unedited.
    lines = [l for l in p.read_text(encoding="utf-8").splitlines()
             if l.strip()]
    assert len(lines) == 3


def test_weather_archive_skips_malformed_lines(xapp, tmp_path):
    p = tmp_path / "kc_weather_history.jsonl"
    p.write_text('{"engine": "cyber", "date": "2026-11-01", '
                 '"defcon": 4}\nnot json\n{"engine": "cyber", '
                 '"date": "2026-11-02", "defcon": 9}\n',
                 encoding="utf-8")
    entries = xapp._kc_weather_archive_read(p)
    assert list(entries) == [("cyber", "2026-11-01")]


def test_weather_history_backfills_only_real_readings(
        xapp, tmp_path, monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(xapp, "DATA_DIR", data)
    (data / "cyber_defcon.json").write_text(json.dumps({
        "current": None,
        "history": [{"date": "2026-10-27", "defcon": 4, "score": 3},
                    {"date": "2026-10-28", "defcon": 3,
                     "score": 4}]}), encoding="utf-8")
    (data / "geo_defcon.json").write_text(json.dumps({
        "current": None, "pending": None, "changes": [],
        "history": [{"date": "2026-10-27", "defcon": 5},
                    {"date": "2026-10-28", "defcon": 5}]}),
        encoding="utf-8")
    hist = xapp._kc_weather_history()
    assert hist["since"] == "2026-10-27"
    assert hist["since_long"] == "October 27, 2026"
    assert [r["date"] for r in hist["rows"]] == ["2026-10-27",
                                                 "2026-10-28"]
    assert hist["rows"][0]["cyber"] == 4
    assert hist["rows"][0]["geo"] == 5
    assert hist["rows"][1]["cyber"] == 3
    # Nothing older was invented: exactly the 4 genuine readings
    # landed in the archive file.
    arch = xapp._kc_weather_archive_read()
    assert len(arch) == 4


def test_weather_chart_svg_server_rendered(xapp):
    rows = [{"date": "2026-10-27", "cyber": 4, "geo": 5},
            {"date": "2026-10-28", "cyber": 3, "geo": 5},
            {"date": "2026-10-29", "cyber": 3, "geo": 4}]
    svg = xapp._kc_weather_chart_svg(rows)
    assert svg.startswith("<svg")
    assert "<polyline" in svg
    assert "#00e676" in svg  # cyber series, estate green
    assert "<script" not in svg and "http" not in svg
    assert xapp._kc_weather_chart_svg([]) == ""


def test_kc_weather_page_shows_history(xapp, news_dir, tmp_path,
                                       monkeypatch):
    data = tmp_path / "data"
    data.mkdir()
    monkeypatch.setattr(xapp, "DATA_DIR", data)
    (data / "cyber_defcon.json").write_text(json.dumps({
        "current": None,
        "history": [{"date": "2026-10-27", "defcon": 4, "score": 3},
                    {"date": "2026-11-03", "defcon": 4,
                     "score": 3}]}), encoding="utf-8")
    (data / "geo_defcon.json").write_text(json.dumps({
        "current": None, "pending": None, "changes": [],
        "history": [{"date": "2026-10-27", "defcon": 4},
                    {"date": "2026-11-03", "defcon": 4}]}),
        encoding="utf-8")
    r = _client(xapp).get("/kc-cyber-weather")
    assert r.status_code == 200
    assert "Readings history" in r.text
    assert "October 27, 2026" in r.text
    assert "<svg" in r.text


# ------------------------------------------------------------- item 7

def _load_digest_tool():
    path = SRC / "tools" / "newsletter-digest" / "newsletter_digest.py"
    spec = importlib.util.spec_from_file_location(
        "newsletter_digest_tool", path)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture()
def digest_env(tmp_path, monkeypatch):
    tool = _load_digest_tool()
    news = tmp_path / "news"
    news.mkdir()
    nl = tmp_path / "newsletter"
    monkeypatch.setattr(tool, "NEWS_DIR", news)
    monkeypatch.setattr(tool, "NEWSLETTER_DIR", nl)
    monkeypatch.setattr(tool, "NEWSLETTER_STORE",
                        nl / "subscribers.json")
    monkeypatch.setattr(tool, "DRAFTS_DIR", nl / "drafts")
    return tool, news, nl


def _dwrite(d: Path, slug: str, day: str, **kw):
    item = {"slug": slug, "date": day, "tag": "Threat Watch",
            "title": "Title " + slug, "summary": "Summary " + slug,
            "body": "Body " + slug, "state": "published",
            "scope": "World", "sourceName": "BleepingComputer",
            "sourceUrl": "https://example.com/x",
            "updatedAt": day + "T12:00:00+00:00"}
    item.update(kw)
    (d / (slug + ".json")).write_text(json.dumps(item),
                                      encoding="utf-8")
    return item


def _stub_transport(tool, monkeypatch):
    """Replace the tool's transport with a recorder: tests prove
    addressing/gating/ledger behaviour with ZERO real sends."""
    sent = []

    def fake_send(addr, msg):
        sent.append((addr, msg))
        return True

    monkeypatch.setattr(tool, "send_message", fake_send)
    return sent


def test_digest_send_zero_audience_is_quiet_noop(
        digest_env, monkeypatch):
    tool, news, nl = digest_env
    monkeypatch.setattr(tool, "SEND_LEDGER", nl / "send-ledger.json")
    monkeypatch.setattr(
        tool, "NEWSLETTER_UNSUB_URL",
        "https://sentinelsafeguard.net/newsletter/unsubscribe")
    sent = _stub_transport(tool, monkeypatch)
    draft, _target = tool.stage_draft(tool.build_issue())
    outcome, n_sent, n_skipped, n_failed = tool.send_issue(draft)
    # No store at all -> zero confirmed -> quiet no-op, and the
    # no-op is proven BEFORE any ledger write happens.
    assert outcome == "noop"
    assert (n_sent, n_skipped, n_failed) == (0, 0, 0)
    assert sent == []
    assert not (nl / "send-ledger.json").exists()


def test_digest_send_refuses_without_unsubscribe_endpoint(
        digest_env, monkeypatch):
    tool, news, nl = digest_env
    nl.mkdir()
    (nl / "subscribers.json").write_text(json.dumps([
        {"email": "confirmed@example.com", "state": "confirmed"},
    ]), encoding="utf-8")
    monkeypatch.setattr(tool, "SEND_LEDGER", nl / "send-ledger.json")
    monkeypatch.setattr(tool, "NEWSLETTER_UNSUB_URL", "")
    sent = _stub_transport(tool, monkeypatch)
    draft, _target = tool.stage_draft(tool.build_issue())
    outcome, n_sent, n_skipped, n_failed = tool.send_issue(draft)
    assert outcome == "refused"
    assert n_sent == 0 and sent == []


def test_digest_send_confirmed_only_and_ledger_idempotent(
        digest_env, monkeypatch):
    tool, news, nl = digest_env
    nl.mkdir()
    (nl / "subscribers.json").write_text(json.dumps([
        {"email": "confirmed@example.com", "state": "confirmed"},
        {"email": "pending@example.com", "state": "pending"},
    ]), encoding="utf-8")
    monkeypatch.setattr(tool, "SEND_LEDGER", nl / "send-ledger.json")
    monkeypatch.setattr(
        tool, "NEWSLETTER_UNSUB_URL",
        "https://sentinelsafeguard.net/newsletter/unsubscribe")
    sent = _stub_transport(tool, monkeypatch)
    draft, _target = tool.stage_draft(tool.build_issue())
    outcome, n_sent, n_skipped, n_failed = tool.send_issue(draft)
    assert outcome == "sent"
    assert (n_sent, n_skipped, n_failed) == (1, 0, 0)
    # ONLY the confirmed row is ever addressed — pending is not.
    assert [a for a, _m in sent] == ["confirmed@example.com"]
    msg = sent[0][1]
    assert msg["To"] == "confirmed@example.com"
    assert msg["List-Unsubscribe"] == \
        "<https://sentinelsafeguard.net/newsletter/unsubscribe>"
    # A re-run over the same issue mails nobody twice.
    outcome, n_sent, n_skipped, n_failed = tool.send_issue(draft)
    assert outcome == "sent"
    assert (n_sent, n_skipped, n_failed) == (0, 1, 0)
    assert len(sent) == 1


def test_digest_stages_draft_with_zero_audience(digest_env):
    tool, news, nl = digest_env
    today = tool.chicago_today().isoformat()
    _dwrite(news, "fresh-item", today,
            title="Fresh ransomware story",
            summary="Happened this week, CVE-2026-2222.")
    issue = tool.build_issue()
    draft, target = tool.stage_draft(issue)
    assert target.exists()
    assert draft["state"] == "draft"
    # send_armed flipped False -> True on 2026-11-08 (census
    # F-02): the send half now exists in this tool and is wired
    # in the Sunday unit. Sending stays gated (--send, confirmed
    # rows only, unsubscribe-env refusal, send ledger) — the
    # gate tests above pin each of those.
    assert draft["send_armed"] is True
    # No subscribers store exists -> the honest zero.
    assert draft["audience"]["store_state"] == "missing"
    assert draft["audience"]["confirmed_subscribers"] == 0
    assert draft["audience"]["recipient_count"] == 0
    assert [i["slug"] for i in draft["items"]] == ["fresh-item"]
    assert "Fresh ransomware story" in draft["text"]
    assert "Fresh ransomware story" in draft["html"]


def test_digest_counts_confirmed_only_and_keeps_addresses_out(
        digest_env):
    tool, news, nl = digest_env
    nl.mkdir()
    (nl / "subscribers.json").write_text(json.dumps([
        {"email": "confirmed@example.com", "state": "confirmed"},
        {"email": "pending@example.com", "state": "pending"},
    ]), encoding="utf-8")
    today = tool.chicago_today().isoformat()
    _dwrite(news, "fresh-item", today)
    draft, _target = tool.stage_draft(tool.build_issue())
    assert draft["audience"]["confirmed_subscribers"] == 1
    assert draft["audience"]["recipient_count"] == 1
    assert draft["audience"]["store_rows"] == 2
    blob = json.dumps(draft)
    assert "confirmed@example.com" not in blob
    assert "pending@example.com" not in blob


def test_digest_ranks_corroboration_before_recency(digest_env):
    tool, news, nl = digest_env
    today = tool.chicago_today()
    older = (today.toordinal() - 2)
    from datetime import date, timedelta
    old_day = date.fromordinal(older).isoformat()
    # Two outlets, same CVE, older dates — corroboration 1 each.
    _dwrite(news, "shared-cve-a", old_day,
            title="Vendor flaw CVE-2026-3333 exploited",
            summary="Outlet A on CVE-2026-3333.",
            sourceName="BleepingComputer")
    _dwrite(news, "shared-cve-b", old_day,
            title="CVE-2026-3333 under active attack",
            summary="Outlet B on CVE-2026-3333.",
            sourceName="The Hacker News")
    # Newest, but single-source with no shared CVE.
    _dwrite(news, "newest-single", today.isoformat(),
            title="A lone story", summary="No CVE here.")
    issue = tool.build_issue()
    slugs = [i["slug"] for i in issue["top"]]
    assert slugs[-1] == "newest-single"
    assert set(slugs[:2]) == {"shared-cve-a", "shared-cve-b"}
    by_slug = {i["slug"]: i for i in issue["top"]}
    assert by_slug["shared-cve-a"]["corroboration"] == 1
    assert by_slug["newest-single"]["corroboration"] == 0


def test_digest_excludes_drafts_and_old_items(digest_env):
    tool, news, nl = digest_env
    today = tool.chicago_today()
    from datetime import date
    old_day = date.fromordinal(today.toordinal() - 30).isoformat()
    _dwrite(news, "old-item", old_day)
    _dwrite(news, "draft-item", today.isoformat(), state="draft")
    issue = tool.build_issue()
    assert issue["window_count"] == 0
    assert issue["top"] == []
