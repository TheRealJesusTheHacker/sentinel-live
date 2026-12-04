"""EXPANSION-2026-11-03 (site-business lane): items 1, 2, 4.

Item 1 — Client Intake Wizard (/start-a-project + POST /api/intake):
  * the page offers the REAL price-book services (PRICES_SERVICES
    names), the business-size and urgency vocabularies, the
    contact fields, the shared Turnstile widget, and a honeypot;
  * a valid POST stores ONE ticket-intake row with category
    exactly "Intake wizard" and the structured lines Command's
    bridge copies into the pipeline lead's notes, and the row
    rides the gated /internal/tickets feed with category intact
    (the bridge is what files the cf_leads record, source
    'intake-wizard' — pinned on the Command side);
  * validation failures store nothing; a filled honeypot answers
    ok and stores nothing; Turnstile (when enabled) gates BEFORE
    storage exactly as it does for /api/contact and /api/book.

Item 2 — Live booking availability on /book:
  * _booking_slots reads ONLY the free/busy snapshot (busy
    start/end pairs, nothing else) the VM helper writes; a busy
    interval overlapping a window marks it Booked, a free window
    is Open, a fully-past day drops off;
  * a missing or malformed snapshot renders the honest
    "not available" state — no invented slots;
  * a stale snapshot still renders, flagged stale in plain words.

Item 4 — Scam of the Week archive (/scam-of-the-week):
  * lists ONLY published news items whose title carries the
    series prefix; drafts never leak; non-series items absent;
  * with none published, the honest empty state renders.
"""
import html
import importlib.util
import json
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
CHICAGO = ZoneInfo("America/Chicago")


def _load_app(tmp: Path, name: str, config_text: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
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
    tmp = tmp_path_factory.mktemp("sl-expansion-sb")
    mod = _load_app(tmp, "sl_app_expansion_sb",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


@pytest.fixture(scope="module")
def tsapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-expansion-sb-ts")
    mod = _load_app(tmp, "sl_app_expansion_sb_ts",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n'
                    'turnstile:\n  enabled: true\n'
                    '  secret_key: "test-secret"\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


def _tickets(mod):
    conn = sqlite3.connect(mod.DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM tickets ORDER BY id").fetchall()]
    finally:
        conn.close()


def _payload(**kw):
    body = {"name": "Jo Pine", "email": "jo@example.invalid",
            "phone": "816-555-0100", "business": "Pine Bakery LLC",
            "service": "Penetration Testing",
            "business_size": "2–10 people",
            "urgency": "This month",
            "details": "Two registers and a back-office PC."}
    body.update(kw)
    return body


# ------------------------------------------------------------- item 1
def test_intake_page_offers_price_book_services(xapp):
    with _client(xapp) as client:
        r = client.get("/start-a-project")
    assert r.status_code == 200
    for name, _path, _fig in xapp.PRICES_SERVICES:
        # SWEEP8-PIN-FIX-2026-11-03: the page renders these names
        # through Jinja auto-escaping, so the form that actually
        # reaches the browser is the HTML-escaped rendering
        # ("Computer & Network Installation" arrives as
        # "Computer &amp; Network Installation"). Assert THAT
        # form for every price-book name — same coverage, the
        # rendering the visitor's browser really carries.
        assert html.escape(name) in r.text, name
    assert "Not sure yet" in r.text
    for size in xapp.INTAKE_BUSINESS_SIZES:
        assert size in r.text, size
    for urg in xapp.INTAKE_URGENCIES:
        assert urg in r.text, urg
    assert 'id="intake-form"' in r.text
    assert 'id="in-website"' in r.text  # honeypot
    # F-02 (2026-11-08): the intake form's Turnstile widget
    # renders only while turnstile_enabled; this fixture (xapp)
    # leaves Turnstile disabled — the enabled fixture (tsapp)
    # exercises the widget path in the booking battery.
    assert "cf-turnstile" not in r.text
    assert "/static/js/intake.js" in r.text


def test_intake_services_are_the_price_book(xapp):
    assert xapp.INTAKE_SERVICES[:-1] == tuple(
        name for name, _p, _f in xapp.PRICES_SERVICES)
    assert xapp.INTAKE_SERVICES[-1] == "Not sure yet"
    assert xapp.INTAKE_CATEGORY == "Intake wizard"


def test_intake_valid_post_stores_bridge_ticket(xapp):
    before = len(_tickets(xapp))
    with _client(xapp) as client:
        r = client.post("/api/intake", json=_payload())
    assert r.status_code == 200 and r.json()["ok"] is True
    rows = _tickets(xapp)
    assert len(rows) == before + 1
    t = rows[-1]
    assert t["category"] == "Intake wizard"
    assert t["name"] == "Jo Pine"
    assert t["email"] == "jo@example.invalid"
    assert t["phone"] == "816-555-0100"
    assert t["priority"] == "Normal"
    for line in ("Service: Penetration Testing",
                 "Business: Pine Bakery LLC",
                 "Business size: 2–10 people",
                 "Urgency: This month",
                 "What they need:",
                 "Two registers and a back-office PC."):
        assert line in t["message"], line


def test_intake_row_rides_internal_feed(xapp, tmp_path, monkeypatch):
    tok = tmp_path / "internal_token.txt"
    tok.write_text("sb-token\n", encoding="utf-8")
    monkeypatch.setenv("SENTINEL_LIVE_INTERNAL_TOKEN_PATH", str(tok))
    with _client(xapp) as client:
        r = client.get("/internal/tickets?after=0",
                       headers={"X-Internal-Token": "sb-token"})
    assert r.status_code == 200
    feed = [t for t in r.json()["tickets"]
            if t["category"] == "Intake wizard"]
    assert feed and feed[-1]["email"] == "jo@example.invalid"


def test_intake_validation_stores_nothing(xapp):
    before = len(_tickets(xapp))
    with _client(xapp) as client:
        for bad in (_payload(service="Nonsense"),
                    _payload(business_size="Huge"),
                    _payload(urgency="Whenever"),
                    _payload(email="not-an-email"),
                    _payload(name=""),
                    _payload(phone="abc")):
            assert client.post(
                "/api/intake", json=bad).status_code == 400, bad
    assert len(_tickets(xapp)) == before


def test_intake_honeypot_answers_ok_and_stores_nothing(xapp):
    before = len(_tickets(xapp))
    with _client(xapp) as client:
        r = client.post("/api/intake",
                        json=_payload(website="http://spam.example"))
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert len(_tickets(xapp)) == before


def test_intake_turnstile_gates_before_storage(tsapp):
    assert _tickets(tsapp) == []
    with _client(tsapp) as client:
        r = client.post("/api/intake", json=_payload())
    assert r.status_code == 400
    assert _tickets(tsapp) == []


# ------------------------------------------------------------- item 2
def _snap(mod, tmp_path, generated_at, busy):
    p = tmp_path / "booking-availability.json"
    p.write_text(json.dumps(
        {"schema": 1, "generated_at": generated_at, "busy": busy}),
        encoding="utf-8")
    return p


def test_booking_slots_open_and_booked(xapp, tmp_path, monkeypatch):
    # Wednesday 2026-11-04 09:00 Chicago. Busy Thu 08:00–10:00
    # Chicago (= 14:00–16:00 UTC, CST) books Thursday Morning.
    now = datetime(2026, 11, 4, 9, 0, tzinfo=CHICAGO)
    gen = now.astimezone(timezone.utc).isoformat()
    busy = [{"start": "2026-11-05T14:00:00+00:00",
             "end": "2026-11-05T16:00:00+00:00"}]
    p = _snap(xapp, tmp_path, gen, busy)
    monkeypatch.setenv("SENTINEL_LIVE_BOOKING_AVAIL_FILE", str(p))
    out = xapp._booking_slots(now=now)
    assert out["available"] is True and out["stale"] is False
    assert len(out["days"]) == 7
    thu = out["days"][1]
    assert thu["weekday"] == "Thursday"
    by_name = {w["name"]: w for w in thu["windows"]}
    assert by_name["Morning"]["open"] is False
    assert by_name["Afternoon"]["open"] is True
    assert by_name["Evening"]["open"] is True
    # No calendar internals anywhere in the display data.
    assert "calendar" not in json.dumps(out).lower()
    assert "2026-11-05T14:00" not in json.dumps(out)


def test_booking_page_renders_slots(xapp, tmp_path, monkeypatch):
    now = datetime.now(CHICAGO)
    gen = now.astimezone(timezone.utc).isoformat()
    p = _snap(xapp, tmp_path, gen, [])
    monkeypatch.setenv("SENTINEL_LIVE_BOOKING_AVAIL_FILE", str(p))
    with _client(xapp) as client:
        r = client.get("/book")
    assert r.status_code == 200
    assert 'id="open-times"' in r.text
    assert "Open times this week" in r.text
    assert "last updated" in r.text
    assert '<span class="badge ok">Open</span>' in r.text


def test_booking_missing_snapshot_is_honest(xapp, tmp_path, monkeypatch):
    monkeypatch.setenv("SENTINEL_LIVE_BOOKING_AVAIL_FILE",
                       str(tmp_path / "absent.json"))
    assert xapp._booking_slots()["available"] is False
    with _client(xapp) as client:
        r = client.get("/book")
    assert r.status_code == 200
    assert "live calendar check is not available" in r.text
    assert '<span class="badge ok">Open</span>' not in r.text


def test_booking_malformed_snapshot_poisons_whole_file(
        xapp, tmp_path, monkeypatch):
    now = datetime.now(CHICAGO)
    gen = now.astimezone(timezone.utc).isoformat()
    p = _snap(xapp, tmp_path, gen,
              [{"start": "not-a-date", "end": "2026-11-05T16:00:00+00:00"}])
    monkeypatch.setenv("SENTINEL_LIVE_BOOKING_AVAIL_FILE", str(p))
    assert xapp._booking_slots()["available"] is False


def test_booking_stale_snapshot_flagged_not_hidden(
        xapp, tmp_path, monkeypatch):
    # SWEEP8-PIN-FIX-2026-11-03: the fixture is dated relative to
    # the run date. The page half below does a plain GET /book,
    # which reads the snapshot against the REAL wall clock; a
    # hardcoded fixture date is future-dated before that date
    # (and the loader correctly rejects future snapshots), so the
    # pin could only ever pass on/after its fixture date. A
    # snapshot generated 5 hours before the real now is genuinely
    # stale (> the 90-minute threshold) and never future-dated,
    # at any run date — same behavior pinned, same strength.
    now = datetime.now(CHICAGO)
    gen = (now - timedelta(hours=5)).astimezone(timezone.utc).isoformat()
    p = _snap(xapp, tmp_path, gen, [])
    monkeypatch.setenv("SENTINEL_LIVE_BOOKING_AVAIL_FILE", str(p))
    out = xapp._booking_slots(now=now)
    assert out["available"] is True and out["stale"] is True
    with _client(xapp) as client:
        r = client.get("/book")
    assert "older than" in r.text and "last known" in r.text


# ------------------------------------------------------------- item 4
def _write_news(mod, d, slug, **kw):
    item = {"slug": slug, "date": "2026-11-02", "tag": "Threat Watch",
            "title": "Title " + slug, "summary": "Summary " + slug,
            "body": "Body of " + slug, "state": "published",
            "scope": "Kansas City", "sourceName": "",
            "sourceUrl": "", "updatedAt": "2026-11-02T12:00:00+00:00"}
    item.update(kw)
    (d / (slug + ".json")).write_text(json.dumps(item),
                                      encoding="utf-8")
    return item


@pytest.fixture()
def news_dir(xapp, tmp_path):
    d = tmp_path / "news-sb"
    d.mkdir()
    xapp._NEWS_DIR = d
    xapp._news_cache = {"key": None, "items": []}
    return d


def test_scam_archive_lists_only_published_series(xapp, news_dir):
    _write_news(xapp, news_dir, "sotw-one",
                title="Scam of the Week: Gift-card drain calls")
    _write_news(xapp, news_dir, "sotw-draft",
                title="Scam of the Week: Unpublished draft column",
                state="draft")
    _write_news(xapp, news_dir, "plain-alert",
                title="Kansas City police warn about tow scams")
    with _client(xapp) as client:
        r = client.get("/scam-of-the-week")
    assert r.status_code == 200
    assert "Scam of the Week: Gift-card drain calls" in r.text
    assert "Unpublished draft column" not in r.text
    assert "tow scams" not in r.text
    assert "/sentinel-news/sotw-one" in r.text


def test_scam_archive_empty_state_is_honest(xapp, news_dir):
    _write_news(xapp, news_dir, "plain-alert",
                title="Kansas City police warn about tow scams")
    with _client(xapp) as client:
        r = client.get("/scam-of-the-week")
    assert r.status_code == 200
    assert "No column published yet" in r.text
    assert "ins-list" not in r.text
