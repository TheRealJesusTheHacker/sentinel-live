"""Round 3 Lane B pins (ROUND3-2026-10-31): items 4, 6, 8, 10.

  * Item 4 — Morning Brief: the stdlib generator builds the dated
    JSON card from the news store + DEFCON queue only; the app
    renders it on the operations homepage and /kc-cyber-weather,
    and omits it when missing/stale.
  * Item 6 — Seasonal scam modes: the dated rules table pinned at
    every window boundary, precedence pinned, default pinned, and
    the /kc-scam-alerts band renders with its reason.
  * Item 8 — DEFCON change notices: detector baseline sync fires
    nothing, a real change writes banner + queue, no change writes
    nothing, corrupt state is loud and writes no banner; the app
    banner renders only whitelisted, in-window notices; the weekly
    digest includes queued changes and drains exactly them.
  * Item 10 — Clinic countdown + RSVP digest: unset (shipped)
    renders exactly the ADDITIONS3 page in the date region; a
    fixture date set in the TEST environment renders the date +
    countdown; the RSVP digest job is dormant while unset/far and
    counts the contacts store while active.
"""
import importlib.util
import json
import shutil
import sqlite3
import subprocess
import sys
from datetime import date, datetime, timedelta, timezone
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
    if (SRC / "clinic_config.json").is_file():
        shutil.copy(SRC / "clinic_config.json", tmp / "clinic_config.json")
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


def _load_tool(rel, name):
    spec = importlib.util.spec_from_file_location(name, SRC / rel)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-r3b")
    return _load_app(tmp, "sl_app_r3b")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(text.split())


def _now():
    return datetime.now(timezone.utc)


def _write_news(d: Path, slug: str, ts=None, **kw):
    ts = ts or _now()
    item = {"slug": slug, "date": ts.date().isoformat(),
            "tag": "Threat Watch", "title": "Title " + slug,
            "summary": "Summary " + slug, "body": "Body",
            "state": "published", "scope": "World", "sourceName": "",
            "sourceUrl": "",
            "updatedAt": ts.isoformat(timespec="seconds")}
    item.update(kw)
    (d / (slug + ".json")).write_text(json.dumps(item), encoding="utf-8")
    return item


# ------------------------------------------------------------ item 4 gen
@pytest.fixture(scope="module")
def brief_mod():
    return _load_tool("tools/r3/morning_brief.py", "r3_morning_brief")


def test_brief_fixture_store_sections(brief_mod, tmp_path):
    news = tmp_path / "news"; news.mkdir()
    now = _now()
    _write_news(news, "broke-1", now - timedelta(hours=2),
                title="Exploit hits widely used library")
    _write_news(news, "patch-1", now - timedelta(hours=3),
                tag="Patch Alert", title="Browser ships urgent fix")
    _write_news(news, "kc-1", now - timedelta(hours=1),
                scope="Kansas City", title="KC gift card drain")
    _write_news(news, "old-1", now - timedelta(hours=30),
                title="Yesterday old news")
    _write_news(news, "draft-1", now - timedelta(hours=1),
                state="draft", title="Draft secret")
    queue = tmp_path / "defcon_changes_queue.jsonl"
    queue.write_text(json.dumps({
        "id": "cyber-1", "engine": "cyber", "from_defcon": 4,
        "from_name": "GUARDED", "to_defcon": 3, "to_name": "ELEVATED",
        "changed_at": (now - timedelta(hours=2)).isoformat(),
        "changed_at_ct": "earlier"}) + "\n", encoding="utf-8")
    brief = brief_mod.build_brief(now=now, news_dir=news, queue_path=queue)
    assert brief["quiet"] is False
    assert [i["slug"] for i in brief["broke"]] == ["kc-1", "broke-1"]
    assert [i["slug"] for i in brief["patched"]] == ["patch-1"]
    assert [i["slug"] for i in brief["kc"]] == ["kc-1"]
    assert len(brief["defcon_changes"]) == 1
    assert brief["defcon_changes"][0]["to_name"] == "ELEVATED"
    blob = json.dumps(brief)
    assert "Yesterday old news" not in blob
    assert "Draft secret" not in blob


def test_brief_empty_store_is_quiet(brief_mod, tmp_path):
    news = tmp_path / "news"; news.mkdir()
    brief = brief_mod.build_brief(now=_now(), news_dir=news,
                                  queue_path=tmp_path / "nope.jsonl")
    assert brief["quiet"] is True
    assert brief["broke"] == brief["patched"] == brief["kc"] == []
    assert brief["date"]  # still dated


# ------------------------------------------------------------ item 4 app
def _put_brief(app_mod, payload):
    p = app_mod.DATA_DIR / "morning_brief.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps(payload), encoding="utf-8")
    return p


def _fresh_brief_payload(**over):
    now = _now()
    today = now.astimezone(app_mod_tz()).date()
    payload = {"date": today.isoformat(),
               "generated_at": now.isoformat(timespec="seconds"),
               "quiet": False,
               "broke": [{"slug": "x", "date": today.isoformat(),
                          "title": "Big break overnight",
                          "summary": "It broke.",
                          "url": "/sentinel-news/x"}],
               "patched": [], "kc": [], "defcon_changes": []}
    payload.update(over)
    return payload


def app_mod_tz():
    from zoneinfo import ZoneInfo
    return ZoneInfo("America/Chicago")


def test_brief_card_renders_on_operations_and_weather(app_mod):
    _put_brief(app_mod, _fresh_brief_payload())
    for path in ("/operations", "/kc-cyber-weather"):
        page = _client(app_mod).get(path)
        assert page.status_code == 200, path
        assert "Morning brief" in page.text, path
        assert "Big break overnight" in page.text, path
        assert "What broke" in page.text, path


def test_brief_quiet_card_renders(app_mod):
    _put_brief(app_mod, _fresh_brief_payload(
        quiet=True, broke=[]))
    page = _client(app_mod).get("/kc-cyber-weather")
    assert "A quiet night" in _flat(page.text)


def test_brief_stale_date_omitted(app_mod):
    now = _now()
    yesterday = (now - timedelta(days=1)).astimezone(
        app_mod_tz()).date()
    _put_brief(app_mod, _fresh_brief_payload(
        date=yesterday.isoformat(),
        generated_at=(now - timedelta(hours=20)).isoformat()))
    page = _client(app_mod).get("/kc-cyber-weather")
    assert "Morning brief" not in page.text
    assert "Big break overnight" not in page.text


def test_brief_over_26h_omitted(app_mod):
    now = _now()
    _put_brief(app_mod, _fresh_brief_payload(
        generated_at=(now - timedelta(hours=30)).isoformat()))
    page = _client(app_mod).get("/kc-cyber-weather")
    assert "Morning brief" not in page.text


def test_brief_missing_omitted(app_mod):
    p = app_mod.DATA_DIR / "morning_brief.json"
    if p.exists():
        p.unlink()
    page = _client(app_mod).get("/kc-cyber-weather")
    assert page.status_code == 200
    assert "Morning brief" not in page.text


# ------------------------------------------------------------ item 6
@pytest.mark.parametrize("day,expected", [
    (date(2026, 1, 14), "always-on"), (date(2026, 1, 15), "tax"),
    (date(2026, 4, 15), "tax"), (date(2026, 4, 16), "always-on"),
    (date(2026, 4, 30), "always-on"), (date(2026, 5, 1), "moving"),
    (date(2026, 7, 31), "moving"), (date(2026, 8, 1), "back-to-school"),
    (date(2026, 8, 31), "back-to-school"), (date(2026, 9, 1), "always-on"),
    (date(2026, 10, 14), "always-on"), (date(2026, 10, 15), "medicare"),
    (date(2026, 11, 19), "medicare"), (date(2026, 11, 20), "holiday"),
    (date(2026, 12, 7), "holiday"), (date(2026, 12, 26), "holiday"),
    (date(2026, 12, 27), "always-on"),
])
def test_seasonal_windows_and_precedence(app_mod, day, expected):
    mode = app_mod._seasonal_scam_mode(today=day, alerts=[])
    assert mode["key"] == expected, (day, mode)
    assert mode["reason"]  # labeled with its reason in every state
    assert mode["is_default"] == (expected == "always-on")


def test_seasonal_reason_texts(app_mod):
    tax = app_mod._seasonal_scam_mode(today=date(2026, 2, 1), alerts=[])
    assert "IRS never calls or texts" in tax["reason"]
    hol = app_mod._seasonal_scam_mode(today=date(2026, 12, 1), alerts=[])
    assert hol["key"] == "holiday"  # precedence over medicare overlap


def test_seasonal_links_only_existing(app_mod, tmp_path, monkeypatch):
    d = tmp_path / "news"; d.mkdir()
    monkeypatch.setattr(app_mod, "_NEWS_DIR", d)
    monkeypatch.setattr(app_mod, "_news_cache", {"key": None, "items": []})
    _write_news(d, "kc-tax", scope="Kansas City",
                title="IRS refund text going around",
                summary="A fake IRS text is circulating.")
    alerts = app_mod._kc_scam_alerts()
    mode = app_mod._seasonal_scam_mode(today=date(2026, 2, 1),
                                       alerts=alerts)
    urls = [l["url"] for l in mode["links"]]
    assert "/sentinel-news/kc-tax" in urls
    assert "/scam-check" in urls
    assert "https://academy.sentinelsafeguard.net" in urls


def test_seasonal_band_on_page(app_mod):
    page = _client(app_mod).get("/kc-scam-alerts")
    assert page.status_code == 200
    assert "Seasonal scam watch" in page.text
    flat = _flat(page.text)
    reasons = [m["reason"] for m in app_mod._SEASONAL_SCAM_MODES]
    reasons.append(app_mod._SEASONAL_DEFAULT["reason"])
    assert any(_flat(r) in flat for r in reasons)


# ------------------------------------------------------------ item 8 det
@pytest.fixture(scope="module")
def watch_mod():
    return _load_tool("tools/r3/defcon_watch.py", "r3_defcon_watch")


def _defcon_file(d: Path, name: str, defcon: int, cname: str):
    names = {5: "ROUTINE", 4: "GUARDED", 3: "ELEVATED", 2: "HIGH",
             1: "SEVERE"}
    (d / name).write_text(json.dumps({
        "current": {"defcon": defcon, "name": cname or names[defcon],
                    "computed_at": "2026-10-31T16:00:00+00:00"},
        "history": []}), encoding="utf-8")


def test_watch_baseline_sync_fires_nothing(watch_mod, tmp_path):
    _defcon_file(tmp_path, "cyber_defcon.json", 4, None)
    _defcon_file(tmp_path, "geo_defcon.json", 5, None)
    code, events = watch_mod.detect(now=_now(), data_dir=tmp_path)
    assert code == 0 and events == []
    assert not (tmp_path / "defcon_notice.json").exists()
    assert not (tmp_path / "defcon_changes_queue.jsonl").exists()
    assert (tmp_path / "r3" / "defcon_watch_state.json").exists()


def test_watch_change_writes_banner_and_queue(watch_mod, tmp_path):
    _defcon_file(tmp_path, "cyber_defcon.json", 4, None)
    _defcon_file(tmp_path, "geo_defcon.json", 5, None)
    watch_mod.detect(now=_now(), data_dir=tmp_path)  # baseline
    _defcon_file(tmp_path, "cyber_defcon.json", 3, None)
    code, events = watch_mod.detect(now=_now(), data_dir=tmp_path)
    assert code == 0 and len(events) == 1
    notice = json.loads((tmp_path / "defcon_notice.json").read_text())
    n = notice["notices"][0]
    assert (n["engine"], n["from_defcon"], n["to_defcon"]) == ("cyber", 4, 3)
    assert n["from_name"] == "GUARDED" and n["to_name"] == "ELEVATED"
    queue = (tmp_path / "defcon_changes_queue.jsonl").read_text()
    assert len(queue.strip().splitlines()) == 1
    # next pass: no change -> nothing new
    code, events = watch_mod.detect(now=_now(), data_dir=tmp_path)
    assert code == 0 and events == []
    queue2 = (tmp_path / "defcon_changes_queue.jsonl").read_text()
    assert queue2 == queue


def test_watch_dry_run_on_current_state_no_notice(watch_mod, tmp_path):
    _defcon_file(tmp_path, "cyber_defcon.json", 4, None)
    _defcon_file(tmp_path, "geo_defcon.json", 4, None)
    code, events = watch_mod.detect(now=_now(), data_dir=tmp_path,
                                    dry_run=True)
    assert code == 0 and events == []
    assert not (tmp_path / "r3").exists()  # not even a baseline


def test_watch_corrupt_state_is_loud(watch_mod, tmp_path):
    (tmp_path / "cyber_defcon.json").write_text("{not json",
                                                encoding="utf-8")
    _defcon_file(tmp_path, "geo_defcon.json", 5, None)
    (tmp_path / "data").mkdir(exist_ok=True)
    env = dict(SENTINEL_LIVE_DIR=str(tmp_path),
               SENTINEL_LIVE_DATA_DIR=str(tmp_path))
    import os
    env = {**os.environ, **env}
    proc = subprocess.run(
        [sys.executable, str(SRC / "tools/r3/defcon_watch.py")],
        env=env, capture_output=True, text=True, timeout=60)
    assert proc.returncode == 1
    assert "FAILED" in proc.stderr
    assert (tmp_path / "r3" / "defcon_watch.failed").exists()
    assert not (tmp_path / "defcon_notice.json").exists()


def test_watch_name_mismatch_is_corrupt(watch_mod, tmp_path):
    _defcon_file(tmp_path, "cyber_defcon.json", 4, "WRONGNAME")
    _defcon_file(tmp_path, "geo_defcon.json", 5, None)
    with pytest.raises(Exception):
        watch_mod.detect(now=_now(), data_dir=tmp_path)


# ------------------------------------------------------------ item 8 app
def _put_notice(app_mod, notices):
    p = app_mod.DATA_DIR / "defcon_notice.json"
    p.parent.mkdir(parents=True, exist_ok=True)
    p.write_text(json.dumps({"notices": notices}), encoding="utf-8")
    return p


def _notice(**over):
    now = _now()
    n = {"engine": "cyber", "engine_label": "Cyber DEFCON",
         "from_defcon": 4, "from_name": "GUARDED", "to_defcon": 3,
         "to_name": "ELEVATED",
         "changed_at": now.isoformat(timespec="seconds"),
         "expires_at": (now + timedelta(hours=72)).isoformat()}
    n.update(over)
    return n


def test_banner_renders_and_expires(app_mod):
    _put_notice(app_mod, [_notice()])
    page = _client(app_mod).get("/kc-cyber-weather")
    assert "DEFCON change notice" in page.text
    assert "DEFCON 4" in page.text and "ELEVATED" in page.text
    now = _now()
    _put_notice(app_mod, [_notice(
        changed_at=(now - timedelta(hours=80)).isoformat(),
        expires_at=(now - timedelta(hours=8)).isoformat())])
    page = _client(app_mod).get("/kc-cyber-weather")
    assert "DEFCON change notice" not in page.text


def test_banner_rejects_poisoned_file(app_mod):
    _put_notice(app_mod, [_notice(to_name="<script>alert(1)</script>",
                                  from_name="GUARDED")])
    page = _client(app_mod).get("/kc-cyber-weather")
    assert "DEFCON change notice" not in page.text
    assert "<script>alert(1)</script>" not in page.text
    p = app_mod.DATA_DIR / "defcon_notice.json"
    p.unlink()


# ------------------------------------------------------------ item 8 digest
def test_digest_includes_and_drains_queue(tmp_path, monkeypatch):
    digest = _load_tool("tools/digest/sentinel_digest.py", "r3_digest")
    queue = tmp_path / "defcon_changes_queue.jsonl"
    rows = [
        {"id": "a1", "engine": "cyber", "from_defcon": 4,
         "from_name": "GUARDED", "to_defcon": 3, "to_name": "ELEVATED",
         "changed_at_ct": "October 31, 2026, 6:42 AM CT"},
        {"id": "b2", "engine": "geo", "from_defcon": 5,
         "from_name": "ROUTINE", "to_defcon": 4, "to_name": "GUARDED",
         "changed_at_ct": "October 31, 2026, 7:42 AM CT"},
        {"id": "bad", "engine": "cyber", "from_defcon": 4,
         "from_name": "NOPE", "to_defcon": 3, "to_name": "ELEVATED"},
    ]
    queue.write_text("".join(json.dumps(r) + "\n" for r in rows),
                     encoding="utf-8")
    monkeypatch.setattr(digest, "DEFCON_QUEUE_PATH", queue)
    monkeypatch.setattr(digest, "NEWS_DIR", tmp_path / "news")
    issue = digest.build_issue()
    assert [c["id"] for c in issue["defcon_changes"]] == ["a1", "b2"]
    text = digest.render_text(issue, 1, "https://x.invalid/u")
    assert "DEFCON CHANGES SINCE THE LAST ISSUE" in text
    assert "Cyber DEFCON: DEFCON 4 GUARDED -> DEFCON 3 ELEVATED" in text
    digest.drain_defcon_changes({"a1", "b2"})
    left = queue.read_text()
    assert "a1" not in left and "b2" not in left and "bad" in left


# ------------------------------------------------------------ item 10
def test_clinic_unset_is_the_r1_page(app_mod):
    # The shipped repo clinic_config.json has clinic_date: null.
    assert app_mod._clinic_info() is None
    page = _client(app_mod).get("/clinic")
    assert page.status_code == 200
    flat = _flat(page.text)
    assert "First clinic date: to be announced." in flat
    assert "clinic-countdown" not in page.text
    assert "clinic_countdown" not in page.text


def test_clinic_set_renders_date_and_countdown(app_mod, tmp_path,
                                               monkeypatch):
    future = date.today() + timedelta(days=21)
    cfg = tmp_path / "clinic_config.json"
    cfg.write_text(json.dumps({
        "clinic_date": future.isoformat(),
        "clinic_start": None}), encoding="utf-8")
    monkeypatch.setenv("SENTINEL_CLINIC_CONFIG", str(cfg))
    info = app_mod._clinic_info()
    assert info is not None and info["upcoming"] is True
    page = _client(app_mod).get("/clinic")
    assert page.status_code == 200
    flat = _flat(page.text)
    assert info["date_long"] in flat
    assert "First clinic date: to be announced." not in flat
    assert 'id="clinic-countdown"' in page.text
    assert 'data-target="' in page.text
    assert "/static/js/clinic-countdown.js" in page.text
    # countdown JS is external only, reduced-motion aware
    js = (SRC / "static/js/clinic-countdown.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in js


@pytest.fixture(scope="module")
def clinic_mod():
    return _load_tool("tools/r3/clinic_rsvp_digest.py", "r3_clinic_digest")


def _clinic_cfg(tmp_path, clinic_date):
    cfg = tmp_path / "clinic_config.json"
    cfg.write_text(json.dumps({"clinic_date": clinic_date,
                               "clinic_start": None}), encoding="utf-8")
    return cfg


def _contacts_db(tmp_path, rows):
    db = tmp_path / "sentinel-live.db"
    conn = sqlite3.connect(str(db))
    conn.execute("CREATE TABLE contacts(created_at TEXT, name TEXT, "
                 "email TEXT, subject TEXT, message TEXT, ip TEXT, "
                 "service TEXT, pref_date TEXT, pref_window TEXT)")
    for created, subject in rows:
        conn.execute("INSERT INTO contacts(created_at, subject) "
                     "VALUES(?, ?)", (created, subject))
    conn.commit(); conn.close()
    return db


def test_rsvp_digest_dormant_states(clinic_mod, tmp_path):
    now = _now()
    # unset
    cfg = _clinic_cfg(tmp_path, None)
    assert clinic_mod.run(now=now, config_path=cfg,
                          db_path=tmp_path / "none.db") == 0
    # far future (> 6 weeks)
    far = (now + timedelta(days=90)).date().isoformat()
    cfg = _clinic_cfg(tmp_path, far)
    assert clinic_mod.run(now=now, config_path=cfg,
                          db_path=tmp_path / "none.db") == 0
    # past
    past = (now - timedelta(days=3)).date().isoformat()
    cfg = _clinic_cfg(tmp_path, past)
    assert clinic_mod.run(now=now, config_path=cfg,
                          db_path=tmp_path / "none.db") == 0


def test_rsvp_digest_active_counts(clinic_mod, tmp_path, capsys):
    now = _now()
    soon = (now + timedelta(days=14)).date().isoformat()
    cfg = _clinic_cfg(tmp_path, soon)
    subj = clinic_mod.CLINIC_SUBJECT
    old = (now - timedelta(days=10)).isoformat(timespec="seconds")
    new = (now - timedelta(days=1)).isoformat(timespec="seconds")
    db = _contacts_db(tmp_path, [(old, subj), (new, subj), (new, subj),
                                 (new, "Something else")])
    code = clinic_mod.run(now=now, dry_run=True, config_path=cfg,
                          db_path=db)
    assert code == 0
    out = capsys.readouterr().out
    assert "Clinic-interest submissions (all time): 3" in out
    assert "Change in the last 7 days: +2" in out
    # counts only: no addresses/names exist in fixtures, and the
    # recipient constant is the estate mailbox alone
    assert clinic_mod.RECIPIENT == "sentinel@sentinelsafeguard.net"
