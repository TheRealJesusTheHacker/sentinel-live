"""COMPLAINTS-2026-11-21 (owner order): the public Complaints page
and its form — /complaints (+ the /es/quejas twin) and
POST /api/complaint.

The handler mirrors the site's current form discipline (the
/api/intake + /api/contact pattern): rate-limited in its own
bucket, the shared Turnstile gate called exactly as the other
handlers call it (a no-op while turnstile.enabled is false, as
it is in production today), the `website` honeypot (a filled
trap answers like a success and stores nothing), and every
field validated server-side against its vocabulary. A valid
submission stores ONE row in the new complaints table and
answers {"ok": True, "complaint_id": N, "reference": "CMP-N"}.
No email is sent — the contact form sends none either; the row
is the record, reviewed through the admin submissions surface
(type=complaints), which this file also pins.

Pins here:
  * both pages render 200 with the form and the footer door;
  * a valid submission stores the row in full and returns the
    reference;
  * each missing/invalid required field is a plain 400 and
    stores nothing;
  * the honeypot drops silently; the armed-Turnstile app
    rejects a tokenless POST before storage;
  * the admin submissions + export surfaces serve the
    complaints dataset behind the admin gate.

Amendment COMPLAINTS-BRIDGE+NOTIFY-2026-11-21 (owner rulings
2026-11-21 02:56/02:57 CT — "send complaints into Command as
tickets" and "Or both"): a valid submission ALSO writes the
bridge row into the tickets table with category exactly
"Complaint" (which Command's ITEM6 bridge imports as a plain
client-less ticket — no lead category matches it), and emails
the owner at sentinel@sentinelsafeguard.net through the shared
_kc_send_email transport. The send rides after the commit and
can never fail the submission. Additional pins:
  * the bridge row carries the complaint labeling and text
    (topic, details, desired resolution, CMP-<id> reference);
  * the owner email is captured with the CMP reference and the
    core fields, addressed to the owner mailbox;
  * a send that raises, and a send that is refused, both still
    store the complaint + bridge row and answer success;
  * the honeypot and an invalid submission write no bridge row
    and send no email.
Hermetic: the send seam (_kc_send_email) is monkeypatched and
captured wherever a valid submission is posted — no real mail
leaves a test (the test_kc_subscriptions pattern).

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
def capp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-complaints")
    mod = _load_app(tmp, "sl_app_complaints",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


@pytest.fixture(scope="module")
def tsapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-complaints-ts")
    mod = _load_app(tmp, "sl_app_complaints_ts",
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


@pytest.fixture()
def mail(capp, monkeypatch):
    """Capture the owner-notification send (the hermetic seam:
    _kc_send_email monkeypatched, the test_kc_subscriptions
    pattern). Yields the list of captured calls."""
    sent = []

    def fake_send(to, subject, body, extra_headers=()):
        sent.append({"to": to, "subject": subject, "body": body})
        return True

    monkeypatch.setattr(capp, "_kc_send_email", fake_send)
    return sent


def _payload(**kw):
    body = {"name": "Jo Pine", "email": "jo@example.invalid",
            "phone": "816-555-0100", "topic": "Service quality",
            "service_date": "2026-11-09",
            "details": "The camera install finished a day late and "
                       "one camera was left unplugged.",
            "resolution": "A revisit to finish the job properly.",
            "consent": True}
    body.update(kw)
    return body


# ------------------------------------------------------------- pages
def test_complaints_page_renders_with_form(capp):
    with _client(capp) as client:
        r = client.get("/complaints")
    assert r.status_code == 200
    for marker in ('id="complaint-form"', 'id="cmp-form"',
                   'id="cmp-name"',
                   'id="cmp-email"', 'id="cmp-topic"',
                   'id="cmp-details"', 'id="cmp-consent"',
                   "Service quality", "Technician conduct",
                   "Sentinel Safeguard LLC", "(816) 533-8418",
                   "sentinel@sentinelsafeguard.net"):
        assert marker in r.text, marker


def test_complaints_spanish_twin_renders(capp):
    with _client(capp) as client:
        r = client.get("/es/quejas")
    assert r.status_code == 200
    assert 'id="cmp-form"' in r.text
    # the twin's <select> carries the SAME English values the API
    # validates against (the es_contact.html convention)
    assert 'value="Service quality"' in r.text
    assert 'href="/complaints"' in r.text  # language switcher twin


def test_footer_carries_complaints_link(capp):
    with _client(capp) as client:
        r = client.get("/complaints")
    assert '<a href="/complaints">Complaints</a>' in r.text
    with _client(capp) as client:
        r = client.get("/es/quejas")
    assert '<a href="/es/quejas">Quejas</a>' in r.text


# -------------------------------------------------------- submission
def test_valid_submission_stores_row_and_returns_reference(capp, mail):
    before = len(_rows(capp, "complaints"))
    with _client(capp) as client:
        r = client.post("/api/complaint", json=_payload())
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True
    rows = _rows(capp, "complaints")
    assert len(rows) == before + 1
    row = rows[-1]
    assert data["complaint_id"] == row["id"]
    assert data["reference"] == f"CMP-{row['id']}"
    assert row["name"] == "Jo Pine"
    assert row["email"] == "jo@example.invalid"
    assert row["phone"] == "816-555-0100"
    assert row["topic"] == "Service quality"
    assert row["service_date"] == "2026-11-09"
    assert row["details"].startswith("The camera install")
    assert row["resolution"] == "A revisit to finish the job properly."
    assert row["status"] == "new"


def test_optional_fields_may_be_absent(capp, mail):
    with _client(capp) as client:
        r = client.post("/api/complaint", json=_payload(
            phone="", service_date="", resolution=""))
    assert r.status_code == 200 and r.json()["ok"] is True
    row = _rows(capp, "complaints")[-1]
    assert row["phone"] == "" and row["service_date"] == ""
    assert row["resolution"] == ""


@pytest.mark.parametrize("patch", [
    {"name": ""}, {"email": ""}, {"email": "not-an-email"},
    {"details": ""}, {"topic": ""}, {"topic": "Rudeness"},
    {"consent": False}, {"consent": ""},
    {"service_date": "last Tuesday"},
    {"phone": "call me maybe"},
    {"details": "x" * 5001},
])
def test_invalid_submissions_store_nothing(capp, patch):
    before = len(_rows(capp, "complaints"))
    with _client(capp) as client:
        r = client.post("/api/complaint", json=_payload(**patch))
    assert r.status_code == 400, patch
    assert len(_rows(capp, "complaints")) == before


def test_honeypot_drops_silently(capp):
    before = len(_rows(capp, "complaints"))
    with _client(capp) as client:
        r = client.post("/api/complaint",
                        json=_payload(website="http://spam.example"))
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert len(_rows(capp, "complaints")) == before


def test_turnstile_armed_rejects_tokenless_before_storage(tsapp):
    before = len(_rows(tsapp, "complaints"))
    with _client(tsapp) as client:
        r = client.post("/api/complaint", json=_payload())
    assert r.status_code == 400
    assert len(_rows(tsapp, "complaints")) == before


# ------------------------------------------------------------- admin
def test_admin_submissions_serve_complaints(capp):
    with _client(capp) as client:
        r = client.get("/api/admin/submissions?type=complaints",
                       headers={"X-Admin-Key": "sekrit"})
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True and data["type"] == "complaints"
    assert data["total"] >= 1
    assert any(row["topic"] == "Service quality"
               for row in data["rows"])


def test_admin_export_serves_complaints_csv(capp):
    with _client(capp) as client:
        r = client.get("/api/admin/export?type=complaints",
                       headers={"X-Admin-Key": "sekrit"})
    assert r.status_code == 200
    assert "sentinel-complaints.csv" in \
        r.headers.get("content-disposition", "")


# --------------------------------------- bridge + owner email
# COMPLAINTS-BRIDGE+NOTIFY-2026-11-21 (owner rulings
# 2026-11-21 02:56/02:57 CT).
def test_valid_submission_bridges_to_tickets_and_emails_owner(
        capp, mail):
    tickets_before = len(_rows(capp, "tickets"))
    with _client(capp) as client:
        r = client.post("/api/complaint", json=_payload())
    assert r.status_code == 200
    data = r.json()
    reference = data["reference"]
    assert reference == f"CMP-{data['complaint_id']}"
    # the bridge row: the ticket intake's own shape, labeled a
    # complaint — never a lead category.
    tickets = _rows(capp, "tickets")
    assert len(tickets) == tickets_before + 1
    row = tickets[-1]
    assert row["category"] == "Complaint"
    assert row["category"] == capp.COMPLAINT_CATEGORY
    assert row["priority"] == "Normal"
    assert row["name"] == "Jo Pine"
    assert row["email"] == "jo@example.invalid"
    assert row["phone"] == "816-555-0100"
    assert "Service quality" in row["subject"]
    assert reference in row["subject"]
    for line in (f"Reference: {reference}", "Topic: Service quality",
                 "Date of service: 2026-11-09",
                 "The camera install finished a day late",
                 "A revisit to finish the job properly."):
        assert line in row["message"], line
    # the owner email: one send, to the owner mailbox, carrying
    # the reference and the core fields.
    assert len(mail) == 1
    msg = mail[0]
    assert msg["to"] == "sentinel@sentinelsafeguard.net"
    assert msg["to"] == capp.COMPLAINT_NOTIFY_TO
    assert reference in msg["subject"]
    assert "Service quality" in msg["subject"]
    for line in (f"Reference: {reference}", "Jo Pine",
                 "jo@example.invalid", "816-555-0100",
                 "Service quality", "2026-11-09",
                 "The camera install finished a day late",
                 "A revisit to finish the job properly."):
        assert line in msg["body"], line


def test_email_send_raising_still_stores_everything(
        capp, monkeypatch):
    def boom(to, subject, body, extra_headers=()):
        raise RuntimeError("simulated send failure")

    monkeypatch.setattr(capp, "_kc_send_email", boom)
    complaints_before = len(_rows(capp, "complaints"))
    tickets_before = len(_rows(capp, "tickets"))
    with _client(capp) as client:
        r = client.post("/api/complaint", json=_payload())
    assert r.status_code == 200
    data = r.json()
    assert data["ok"] is True and data["reference"]
    assert len(_rows(capp, "complaints")) == complaints_before + 1
    tickets = _rows(capp, "tickets")
    assert len(tickets) == tickets_before + 1
    assert tickets[-1]["category"] == "Complaint"


def test_email_send_refused_still_stores_everything(
        capp, monkeypatch):
    monkeypatch.setattr(
        capp, "_kc_send_email",
        lambda to, subject, body, extra_headers=(): False)
    complaints_before = len(_rows(capp, "complaints"))
    tickets_before = len(_rows(capp, "tickets"))
    with _client(capp) as client:
        r = client.post("/api/complaint", json=_payload())
    assert r.status_code == 200 and r.json()["ok"] is True
    assert len(_rows(capp, "complaints")) == complaints_before + 1
    assert len(_rows(capp, "tickets")) == tickets_before + 1


def test_honeypot_writes_no_bridge_and_sends_no_email(capp, mail):
    complaints_before = len(_rows(capp, "complaints"))
    tickets_before = len(_rows(capp, "tickets"))
    with _client(capp) as client:
        r = client.post("/api/complaint",
                        json=_payload(website="http://spam.example"))
    assert r.status_code == 200 and r.json() == {"ok": True}
    assert len(_rows(capp, "complaints")) == complaints_before
    assert len(_rows(capp, "tickets")) == tickets_before
    assert mail == []


def test_invalid_submission_writes_no_bridge_and_sends_no_email(
        capp, mail):
    tickets_before = len(_rows(capp, "tickets"))
    with _client(capp) as client:
        r = client.post("/api/complaint",
                        json=_payload(topic="Rudeness"))
    assert r.status_code == 400
    assert len(_rows(capp, "tickets")) == tickets_before
    assert mail == []
