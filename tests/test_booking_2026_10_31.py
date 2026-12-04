"""BOOKING-2026-10-31: Book an Appointment pins (Sentinel Live).

The booking flow is a REQUEST, never a confirmed slot:

  * GET /book renders in the shared chrome with the booking form
    (service from the real CONTACT_SERVICES list, preferred date,
    preferred time window labeled America/Chicago, name, phone
    and/or email, brief details), the Turnstile widget, and the
    plain statement that Sentinel confirms every appointment by
    phone or email and that all work is by appointment only;
  * POST /api/book validates every field server-side and fails
    closed — a bad or missing value is a 400 and stores nothing;
    Turnstile is verified before storage, exactly like the other
    public forms (a token-less POST is rejected when the check
    is on, and a siteverify outage is a 503, never a pass);
  * a valid request lands in the tickets table in the ticket
    intake's own shape — category exactly "Booking request", a
    subject carrying service/date/window, and a structured
    message — so the existing /internal/tickets bridge carries
    it into Sentinel Command unchanged (Command's own battery
    pins the Lead it files there);
  * the page carries no prices, no response-time promises, and
    no invented history, and never names the owner's home city.

Loads app.py from a scratch copy the same way the other suites do.
"""
import importlib.util
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta
from pathlib import Path
from zoneinfo import ZoneInfo

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
CHICAGO = ZoneInfo("America/Chicago")


def _future(days=7):
    return (datetime.now(CHICAGO).date() + timedelta(days=days)).isoformat()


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
    tmp = tmp_path_factory.mktemp("sl-booking")
    mod = _load_app(tmp, "sl_app_booking",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


def _client(mod, ip="127.0.0.1"):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=(ip, 50000))


def _flat(text: str) -> str:
    return " ".join(text.split())
def _main(html: str) -> str:
    """The page's <main> content, lowercased.

    NAV-COVERAGE-2026-11-29: the prohibited-claims scans govern
    page COPY. Since the navigation fix, the shared chrome names
    every product (Products menu + the sitemap footer) on every
    page, so a whole-document scan would ban the chrome itself,
    not the copy. The BANNED scans below read <main> only; the
    chrome's contents stay pinned exactly by
    test_nav_consistency."""
    return html.split('<main id="main">', 1)[1].split(
        "</main>", 1)[0].lower()


def _tickets(mod):
    conn = sqlite3.connect(mod.DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM tickets ORDER BY id").fetchall()]
    finally:
        conn.close()


def _payload(**kw):
    body = {"name": "Rae Porter", "email": "rae@example.invalid",
            "phone": "816-555-0100", "service": "Security installs",
            "pref_date": _future(), "pref_window": "Morning",
            "details": "Two doors and a camera that stopped recording."}
    body.update(kw)
    return body


# ---------------------------------------------------------------- page
def test_book_page_renders_request_language(bapp):
    resp = _client(bapp).get("/book")
    assert resp.status_code == 200
    body = _flat(resp.text)
    for fact in (
        "Book an appointment",
        "request a time",
        "by appointment only",
        "no walk-ins",
        "does not confirm a slot",
        "Sentinel confirms every appointment by phone or email",
        "Central Time (America/Chicago)",
        "Kansas City, Missouri",
        "816-533-8418",
        "sentinel@sentinelsafeguard.net",
        "This form is not the emergency channel",
        'href="/report-issue"',
        'href="/how-it-works"',
        'href="/contact"',
    ):
        assert fact in body, fact
    assert "/book" in bapp._VISITOR_PUBLIC_PATHS
    # /book is the header's call-to-action button, not a nav-menu
    # entry, so it carries the nav-cta placement instead of an
    # active marker
    # SWEEP1-2026-11-03: on /book itself the CTA now carries the
    # restored active-page state; the pin follows the markup at the
    # same exact-string strength.
    assert ('<a class="nav-cta active" href="/book" aria-current="page">'
            'Book an Appointment</a>' in resp.text)
    # ESTATE-SIMPLIFY-2026-11-02: /book also absorbed the
    # standalone Availability page as an in-page section (the
    # retired URL 301s to it; the standalone page's 5-minute
    # meta-refresh was deliberately NOT carried over)
    assert 'id="availability"' in resp.text
    assert "about every five minutes" in body
    assert 'http-equiv="refresh"' not in resp.text
    redir = _client(bapp).get("/availability", follow_redirects=False)
    assert redir.status_code == 301
    assert redir.headers["location"] == "/book#availability"


def test_book_form_contract(bapp):
    body = _client(bapp).get("/book").text
    # F-02 (2026-11-08): the Turnstile widget line + api.js render
    # only while turnstile_enabled; this fixture's config leaves
    # Turnstile disabled, so both are absent by design (enabled
    # shape pinned in tests/test_f02_turnstile_gating_2026_11_08.py).
    assert 'data-sitekey="0x4AAAAAAFuAUo_GmKdNKvjF"' not in body
    assert "https://challenges.cloudflare.com/turnstile/v0/api.js" not in body
    for snippet in (
        '<form class="contact-form" id="book-form">',
        '<input id="bk-name" name="name" type="text" autocomplete="name" required maxlength="120">',
        '<input id="bk-phone" name="phone" type="tel" autocomplete="tel" maxlength="40">',
        '<input id="bk-email" name="email" type="email" autocomplete="email" maxlength="160">',
        '<input id="bk-pref-date" name="pref_date" type="date" required>',
        '<textarea id="bk-details" name="details" rows="4" maxlength="2000"',
        'id="bk-submit"',
        'id="bk-status" role="status" aria-live="polite"',
        "This form needs JavaScript — email sentinel@sentinelsafeguard.net or call 816-533-8418 instead.",
    ):
        assert snippet in body, snippet
    # the service list is THE services list (the same vocabulary
    # /api/contact validates), and the windows are the site's three
    for opt in bapp.CONTACT_SERVICES:
        assert f"<option>{opt.replace('&', '&amp;')}</option>" in body, opt
    for opt in bapp.CONTACT_TIME_WINDOWS:
        assert f"<option>{opt}</option>" in body, opt
    js = _client(bapp).get("/static/js/book.js").text
    for snippet in (
        "fetch('/api/book'",
        "'cf-turnstile-response':tsToken()",
        "not a confirmed appointment: Sentinel confirms every appointment by phone or email",
        "You can also email sentinel@sentinelsafeguard.net or call 816-533-8418.",
    ):
        assert snippet in js, snippet


def test_book_page_carries_no_prohibited_claims(bapp):
    body = _main(_client(bapp).get("/book").text)
    for banned in (
        "liberty", "cyberdogs", "offleash", "trusted by",
        "testimonial", "our experts", "our team of", "our clients",
        "clients include", "satisfied clients", "businesses served",
        "starting at", "$", "guarantee", "response time",
        "respond within", "we reply", "we'll reply", "reply within",
        "get back to you within", "within 24",
        "within one business day", "same-day response",
        "fast response", "quick response", "sla",
        "private security guard", "private investigation",
        "confirmed appointment is", "your appointment is confirmed",
        "you are booked",
    ):
        assert banned not in body, banned


def test_booking_linked_from_contact_and_homepage(bapp):
    assert 'href="/book"' in _client(bapp).get("/contact").text
    home = _client(bapp).get("/").text
    assert home.count('href="/book"') >= 3  # nav + hero CTA + contact CTA
    assert "Book an appointment" in home


# ---------------------------------------------------------------- intake
def test_book_api_stores_ticket_in_bridge_shape(bapp):
    client = _client(bapp, "10.31.0.1")
    before = len(_tickets(bapp))
    resp = client.post("/api/book", json=_payload())
    assert resp.status_code == 200 and resp.json()["ok"] is True
    tid = resp.json()["ticket_id"]
    rows = [r for r in _tickets(bapp) if r["id"] == tid]
    assert len(rows) == 1 and len(_tickets(bapp)) == before + 1
    row = rows[0]
    assert row["category"] == bapp.BOOKING_CATEGORY == "Booking request"
    assert row["priority"] == "Normal"  # the public can never file Critical
    assert row["name"] == "Rae Porter"
    assert row["email"] == "rae@example.invalid"
    assert row["phone"] == "816-555-0100"
    for line in (f"Service: Security installs",
                 f"Preferred date: {_future()}",
                 "Preferred time window: Morning (America/Chicago)",
                 "not a confirmed appointment",
                 "Two doors and a camera that stopped recording."):
        assert line in row["subject"] + "\n" + row["message"], line
    assert row["subject"].startswith("Booking request — ")


def test_book_api_phone_only_and_email_only(bapp):
    client = _client(bapp, "10.31.0.2")
    r1 = client.post("/api/book", json=_payload(email=""))
    assert r1.status_code == 200
    r2 = client.post("/api/book", json=_payload(phone=""))
    assert r2.status_code == 200
    rows = {r["id"]: r for r in _tickets(bapp)}
    assert rows[r1.json()["ticket_id"]]["email"] == ""
    assert rows[r2.json()["ticket_id"]]["phone"] == ""


def test_book_api_validation_fails_closed(bapp):
    client = _client(bapp, "10.31.0.3")
    before = len(_tickets(bapp))
    yesterday = (datetime.now(CHICAGO).date()
                 - timedelta(days=1)).isoformat()
    bad = [
        _payload(name=""),
        _payload(email="", phone=""),
        _payload(email="not-an-email", phone=""),
        _payload(phone="call me maybe", email=""),
        _payload(phone="123", email=""),
        _payload(service="Wizardry"),
        _payload(service=""),
        _payload(pref_date=""),
        _payload(pref_date="next Tuesday"),
        _payload(pref_date="2026-13-40"),
        _payload(pref_date=yesterday),
        _payload(pref_window="Teatime"),
        _payload(pref_window=""),
        _payload(details="x" * 2001),
    ]
    # a fresh source IP per case: the endpoint's own rate limit
    # (10 posts / 10 min / IP, shared with /api/ticket's cap) is
    # correct behavior, and it must not mask a validation verdict
    for i, body in enumerate(bad):
        resp = _client(bapp, f"10.31.9.{i + 1}").post("/api/book", json=body)
        assert resp.status_code == 400, body
    assert len(_tickets(bapp)) == before  # nothing stored, ever


def test_book_api_rejects_non_json_content_type(bapp):
    client = _client(bapp, "10.31.0.4")
    resp = client.post("/api/book", content="name=Rae",
                       headers={"Content-Type": "text/plain"})
    assert resp.status_code == 415


# ------------------------------------------------------- bridge feed
def test_booking_ticket_rides_internal_feed(bapp, tmp_path, monkeypatch):
    tok = tmp_path / "internal_token.txt"
    tok.write_text("booking-test-token\n", encoding="utf-8")
    monkeypatch.setenv("SENTINEL_LIVE_INTERNAL_TOKEN_PATH", str(tok))
    client = _client(bapp, "10.31.0.5")
    resp = client.post("/api/book", json=_payload(
        service="Penetration testing", pref_window="Evening"))
    assert resp.status_code == 200
    tid = resp.json()["ticket_id"]
    with _client(bapp) as gate:
        feed = gate.get(f"/internal/tickets?after={tid - 1}",
                        headers={"X-Internal-Token": "booking-test-token"})
        assert gate.get("/internal/tickets").status_code == 404
    assert feed.status_code == 200
    rows = [r for r in feed.json()["tickets"] if r["id"] == tid]
    assert len(rows) == 1
    row = rows[0]
    assert row["category"] == "Booking request"
    assert "Service: Penetration testing" in row["message"]
    assert "Preferred time window: Evening (America/Chicago)" in row["message"]
    assert "ip" not in row and "admin_notes" not in row


# ------------------------------------------------------------- turnstile
@pytest.fixture(scope="module")
def ts_book_app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-booking-ts")
    mod = _load_app(tmp, "sl_app_booking_ts",
                    "turnstile:\n  enabled: true\n"
                    "  secret_key: \"test-secret-not-real\"\n")
    import asyncio
    asyncio.run(mod.init_db())
    return mod


def test_book_turnstile_missing_token_rejected(ts_book_app):
    client = _client(ts_book_app, "10.31.1.1")
    before = len(_tickets(ts_book_app))
    resp = client.post("/api/book", json=_payload())
    assert resp.status_code == 400
    assert "bot check" in resp.json()["detail"].lower()
    assert len(_tickets(ts_book_app)) == before


def test_book_turnstile_rejected_and_outage_fail_closed(ts_book_app,
                                                        monkeypatch):
    async def reject(secret, token, remoteip):
        return {"success": False, "error-codes": ["invalid-input-response"]}

    monkeypatch.setattr(ts_book_app, "_turnstile_siteverify", reject)
    client = _client(ts_book_app, "10.31.1.2")
    before = len(_tickets(ts_book_app))
    body = _payload(**{"cf-turnstile-response": "bad-token"})
    resp = client.post("/api/book", json=body)
    assert resp.status_code == 400
    assert len(_tickets(ts_book_app)) == before

    async def boom(secret, token, remoteip):
        raise RuntimeError("unreachable")

    monkeypatch.setattr(ts_book_app, "_turnstile_siteverify", boom)
    client = _client(ts_book_app, "10.31.1.3")
    resp = client.post("/api/book", json=body)
    assert resp.status_code == 503  # an outage never waves a booking through
    assert len(_tickets(ts_book_app)) == before


def test_book_turnstile_accepted_stores(ts_book_app, monkeypatch):
    async def accept(secret, token, remoteip):
        assert token == "good-token"
        return {"success": True, "hostname": "sentinelsafeguard.net"}

    monkeypatch.setattr(ts_book_app, "_turnstile_siteverify", accept)
    client = _client(ts_book_app, "10.31.1.4")
    resp = client.post("/api/book",
                       json=_payload(**{"cf-turnstile-response": "good-token"}))
    assert resp.status_code == 200 and resp.json()["ok"] is True
