"""B4-2026-11-02 (Command Batch 4 item 4, site side): every
homepage contact form inquiry becomes a Command lead.

The bridge pattern is the /api/book one (BOOKING-2026-10-31)
extended to /api/contact:

  * BEFORE this change, POST /api/contact wrote ONE row — the
    contacts table (the admin submissions view and the R4-13 Ask
    a Hacker desk tool read it) — and answered {"ok": True}.
    No mail is sent by the handler and nothing reached Command.
  * NOW the submission ALSO lands in the tickets table in the
    ticket intake's own shape, category exactly "Contact form",
    so the existing /internal/tickets bridge carries it into
    Sentinel Command, whose sync files it into the lead pipeline
    (cf_leads, source 'contact-form', email dedupe — pinned on
    the Command side by tests/test_b4_d.py). The lead is
    ADDITIVE: both rows exist, the response is unchanged.

Pins here:
  * a valid submission writes BOTH rows, atomically visible after
    one POST: the contacts row byte-for-byte in the old shape
    (service/pref_date/pref_window/category included) AND the
    tickets row carrying the structured bridge lines;
  * the bridge row rides the gated /internal/tickets feed
    (after-cursor, oldest first) with the category intact;
  * Turnstile still gates BEFORE storage: with the check on and
    no token, the POST is a 400 and NEITHER store gains a row;
  * a validation failure (missing message / bad email / bad
    service value) stores nothing in either table;
  * an Ask a Hacker submission keeps its contacts.category
    marker and its bridge row names the category, so the desk
    tool's store is untouched and the lead carries the context;
  * a repeat submission stores a second pair of rows on this
    side — dedupe is the pipeline's job (Command pins it), the
    site never silently drops an inquiry.

Loads app.py from a scratch copy the same way the other suites do.
"""
import importlib.util
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent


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
def bapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-b4-contact")
    mod = _load_app(tmp, "sl_app_b4_contact",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


@pytest.fixture(scope="module")
def tsapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-b4-contact-ts")
    mod = _load_app(tmp, "sl_app_b4_contact_ts",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n'
                    'turnstile:\n  enabled: true\n'
                    '  secret_key: "test-secret"\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


def _rows(mod, table):
    conn = sqlite3.connect(mod.DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(
            f"SELECT * FROM {table} ORDER BY id").fetchall()]
    finally:
        conn.close()


def _payload(**kw):
    body = {"name": "Jo Pine", "email": "jo@example.invalid",
            "subject": "Question about cameras",
            "message": "Our office camera stopped recording.",
            "service": "Security installs",
            "pref_date": "2026-11-09", "pref_window": "Morning"}
    body.update(kw)
    return body


def test_contact_writes_contacts_row_and_bridge_ticket(bapp):
    before_c = len(_rows(bapp, "contacts"))
    before_t = len(_rows(bapp, "tickets"))
    with _client(bapp) as client:
        r = client.post("/api/contact", json=_payload())
    assert r.status_code == 200 and r.json() == {"ok": True}
    contacts = _rows(bapp, "contacts")
    tickets = _rows(bapp, "tickets")
    assert len(contacts) == before_c + 1
    assert len(tickets) == before_t + 1
    # The original store, in its original shape (additive proof).
    c = contacts[-1]
    assert c["name"] == "Jo Pine"
    assert c["email"] == "jo@example.invalid"
    assert c["subject"] == "Question about cameras"
    assert c["message"] == "Our office camera stopped recording."
    assert c["service"] == "Security installs"
    assert c["pref_date"] == "2026-11-09"
    assert c["pref_window"] == "Morning"
    assert c["category"] == ""
    # The bridge row: ticket intake shape, the exact category
    # Command keys on, structured lines the lead's notes carry.
    t = tickets[-1]
    assert t["category"] == bapp.CONTACT_FORM_CATEGORY == "Contact form"
    assert t["name"] == "Jo Pine"
    assert t["email"] == "jo@example.invalid"
    assert t["priority"] == "Normal"
    assert t["subject"] == "Question about cameras"
    for line in ("Contact form inquiry from the Sentinel "
                 "Safeguard website.",
                 "Subject: Question about cameras",
                 "Service: Security installs",
                 "Preferred date: 2026-11-09",
                 "Preferred time window: Morning",
                 "Category: —",
                 "Message:",
                 "Our office camera stopped recording."):
        assert line in t["message"], line


def test_contact_without_subject_gets_plain_bridge_subject(bapp):
    with _client(bapp) as client:
        r = client.post("/api/contact", json=_payload(subject=""))
    assert r.status_code == 200
    t = _rows(bapp, "tickets")[-1]
    assert t["subject"] == "Contact form — Security installs"
    assert "Subject: —" in t["message"]


def test_bridge_row_rides_internal_feed(bapp, tmp_path, monkeypatch):
    tok = tmp_path / "internal_token.txt"
    tok.write_text("b4-token\n", encoding="utf-8")
    monkeypatch.setenv("SENTINEL_LIVE_INTERNAL_TOKEN_PATH", str(tok))
    with _client(bapp) as client:
        r = client.get("/internal/tickets?after=0",
                       headers={"X-Internal-Token": "b4-token"})
    assert r.status_code == 200
    feed = [t for t in r.json()["tickets"]
            if t["category"] == "Contact form"]
    assert feed, "the contact bridge row must ride the bridge feed"
    row = feed[-1]
    assert row["name"] == "Jo Pine"
    assert row["email"] == "jo@example.invalid"
    assert "Contact form inquiry" in row["message"]


def test_repeat_submission_stores_again_dedupe_is_commands(bapp):
    before = len(_rows(bapp, "tickets"))
    with _client(bapp) as client:
        r = client.post("/api/contact", json=_payload())
    assert r.status_code == 200
    tickets = [t for t in _rows(bapp, "tickets")
               if t["category"] == "Contact form"
               and t["email"] == "jo@example.invalid"]
    assert len(_rows(bapp, "tickets")) == before + 1
    assert len(tickets) >= 2  # the site never drops an inquiry


def test_ask_a_hacker_keeps_marker_and_bridge_context(bapp):
    with _client(bapp) as client:
        r = client.post("/api/contact", json=_payload(
            category="Ask a Hacker", subject="",
            service="", pref_date="", pref_window="",
            message="How do hackers get into home wifi?"))
    assert r.status_code == 200
    c = _rows(bapp, "contacts")[-1]
    assert c["category"] == "Ask a Hacker"
    t = _rows(bapp, "tickets")[-1]
    assert t["category"] == "Contact form"
    assert "Category: Ask a Hacker" in t["message"]
    assert t["subject"] == "Contact form inquiry"


def test_validation_failure_stores_nothing(bapp):
    before_c = len(_rows(bapp, "contacts"))
    before_t = len(_rows(bapp, "tickets"))
    with _client(bapp) as client:
        assert client.post(
            "/api/contact", json=_payload(message="")).status_code == 400
        assert client.post(
            "/api/contact",
            json=_payload(email="not-an-email")).status_code == 400
        assert client.post(
            "/api/contact",
            json=_payload(service="Nonsense")).status_code == 400
    assert len(_rows(bapp, "contacts")) == before_c
    assert len(_rows(bapp, "tickets")) == before_t


def test_turnstile_gates_before_any_storage(tsapp):
    assert _rows(tsapp, "contacts") == []
    assert _rows(tsapp, "tickets") == []
    with _client(tsapp) as client:
        r = client.post("/api/contact", json=_payload())
    assert r.status_code == 400
    assert _rows(tsapp, "contacts") == []
    assert _rows(tsapp, "tickets") == []
