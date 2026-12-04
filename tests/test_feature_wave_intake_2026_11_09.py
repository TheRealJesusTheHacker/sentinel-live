"""FEATURE-WAVE-2026-11-09 (Site+Intake lane): items 11, 13, 19.

Item 11 — KC Cyber Alerts: a double-opt-in list DISTINCT from
the general newsletter (sibling JSON store following the
newsletter contract, plus a `lang` field the general store
does not carry), EN+ES signup surfaces, and a weekly digest
sender (subprocess-proven: exit-2 refusal while the KC
unsubscribe env is unset, zero-subscriber no-op, confirmed
fixture -> exactly one ledgered capture send, unconfirmed ->
none, zero KC items -> zero sends).

Item 13 — Academy Owner Reset opt-in intake: consent required
(a submission without consent=true stores nothing), ticket in
the intake shape with category "Academy owner reset", no tier
field anywhere.

Item 19 + tier audit — Refer-a-Business: the corrected Friends
copy (owner-only assignment, never a referral promise), the
shareable ?ref= link prefill, and the printable referral card
(EN+ES pages + PDFs carrying the real logo bytes).

Hermetic: mail is captured at the _kc_send_email seam; the
sender runs in scratch dirs only. No real sends anywhere.
"""
import hashlib
import importlib.util
import json
import os
import re
import shutil
import sqlite3
import subprocess
import sys
from datetime import datetime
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
def wapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-feature-wave-intake")
    mod = _load_app(tmp, "sl_app_feature_wave_intake",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


@pytest.fixture()
def mail(wapp, monkeypatch):
    sent = []

    def fake_send(to, subject, body, headers=()):
        sent.append({"to": to, "subject": subject, "body": body})
        return True

    monkeypatch.setattr(wapp, "_kc_send_email", fake_send)
    return sent


def _client(mod, ip):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=(ip, 50000))


def _token_from(message):
    m = re.search(r"token=([A-Za-z0-9_-]+)", message["body"])
    assert m, message["body"]
    return m.group(1)


def _tickets(mod, category=None):
    conn = sqlite3.connect(mod.DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        rows = [dict(r) for r in conn.execute(
            "SELECT * FROM tickets ORDER BY id").fetchall()]
    finally:
        conn.close()
    if category is not None:
        rows = [r for r in rows if r["category"] == category]
    return rows


# ---------------------------------------------------------- item 11

def test_kc_pages_carry_signup_en_es(wapp):
    en = _client(wapp, "192.0.2.11").get("/kc-cyber-week")
    assert en.status_code == 200
    assert "KC Cyber Alerts" in en.text
    assert 'id="kc-cyber-form"' in en.text
    assert 'data-lang="en"' in en.text
    assert "kc-cyber-signup.js" in en.text
    assert "only in weeks when there is something to send" in en.text
    es = _client(wapp, "192.0.2.11").get("/es/semana-ciberseguridad")
    assert es.status_code == 200
    assert "KC Cyber Alerts" in es.text
    assert 'id="kc-cyber-form"' in es.text
    assert 'data-lang="es"' in es.text
    news = _client(wapp, "192.0.2.11").get("/sentinel-news")
    assert news.status_code == 200
    assert 'id="newsletter-form"' in news.text
    assert 'id="kc-cyber-form"' in news.text
    assert "is its own list" in news.text


def test_kc_signup_is_distinct_double_optin(wapp, mail):
    ip = "192.0.2.12"
    r = _client(wapp, ip).post(
        "/api/kc-cyber-alerts/signup",
        json={"email": "kc-reader@example.com", "lang": "es"})
    assert r.status_code == 200 and r.json() == {"ok": True}
    rows = wapp._kca_load()
    rec = [x for x in rows
           if x["email"] == "kc-reader@example.com"]
    assert len(rec) == 1
    assert rec[0]["state"] == "pending"
    assert rec[0]["lang"] == "es"
    assert rec[0]["token_hash"]
    # The general newsletter store carries NO such row: distinct.
    general = wapp._newsletter_load()
    assert not [x for x in general
                if x["email"] == "kc-reader@example.com"]
    # The general signup likewise does not touch the KC store.
    r = _client(wapp, ip).post(
        "/api/newsletter/signup",
        json={"email": "general-reader@example.com"})
    assert r.status_code == 200
    assert not [x for x in wapp._kca_load()
                if x["email"] == "general-reader@example.com"]
    assert [x for x in wapp._newsletter_load()
            if x["email"] == "general-reader@example.com"]
    # Confirm via the emailed link (ES landing for an ES signup).
    msg = [m for m in mail if m["to"] == "kc-reader@example.com"]
    assert msg and "KC Cyber Alerts" in msg[-1]["subject"]
    token = _token_from(msg[-1])
    page = _client(wapp, ip).get(
        "/kc-cyber-alerts/confirm", params={"token": token})
    assert page.status_code == 200
    assert "Ya estás suscrito" in page.text
    rec = [x for x in wapp._kca_load()
           if x["email"] == "kc-reader@example.com"][0]
    assert rec["state"] == "confirmed" and rec["token_hash"] == ""


def test_kc_unsubscribe_uses_its_own_store(wapp, mail):
    ip = "192.0.2.13"
    _client(wapp, ip).post(
        "/api/kc-cyber-alerts/signup",
        json={"email": "kc-leaver@example.com", "lang": "en"})
    msg = [m for m in mail if m["to"] == "kc-leaver@example.com"]
    token = _token_from(msg[-1])
    _client(wapp, ip).get("/kc-cyber-alerts/confirm",
                          params={"token": token})
    mail.clear()
    r = _client(wapp, ip).post(
        "/kc-cyber-alerts/unsubscribe",
        json={"email": "kc-leaver@example.com"})
    assert r.status_code == 200
    msg = [m for m in mail if m["to"] == "kc-leaver@example.com"]
    assert msg
    utoken = _token_from(msg[-1])
    page = _client(wapp, ip).get(
        "/kc-cyber-alerts/unsubscribe", params={"token": utoken})
    assert page.status_code == 200
    rec = [x for x in wapp._kca_load()
           if x["email"] == "kc-leaver@example.com"][0]
    assert rec["state"] == "unsubscribed"
    form = _client(wapp, ip).get("/kc-cyber-alerts/unsubscribe")
    assert form.status_code == 200
    assert 'action="/kc-cyber-alerts/unsubscribe"' in form.text
    assert "kc-cyber-unsubscribe.js" in form.text


def _sender_run(scratch: Path, extra_env=None, args=("--send",)):
    env = dict(os.environ)
    env["SENTINEL_LIVE_DIR"] = str(scratch)
    env.pop("SENTINEL_KC_CYBER_ALERTS_UNSUB_URL", None)
    if extra_env:
        env.update(extra_env)
    return subprocess.run(
        [sys.executable,
         str(SRC / "tools" / "kc-cyber-alerts-digest"
             / "kc_cyber_alerts_digest.py"), *args],
        capture_output=True, text=True, env=env, timeout=60)


def _write_news(scratch: Path, slug, scope, title="KC item",
                tag="Threat Watch"):
    news = scratch / "data" / "news"
    news.mkdir(parents=True, exist_ok=True)
    today = datetime.now(CHICAGO).date().isoformat()
    (news / (slug + ".json")).write_text(json.dumps({
        "slug": slug, "date": today, "tag": tag, "title": title,
        "summary": "Summary for " + slug + ".", "body": "Body.",
        "state": "published", "scope": scope, "sourceName": "",
        "sourceUrl": "", "updatedAt": today + "T00:00:00Z"}),
        encoding="utf-8")


def _write_store(scratch: Path, rows):
    d = scratch / "data" / "newsletter"
    d.mkdir(parents=True, exist_ok=True)
    (d / "kc-cyber-subscribers.json").write_text(
        json.dumps(rows), encoding="utf-8")


_CONFIRMED = {"email": "fixture@example.com", "state": "confirmed",
              "token_hash": "", "created_at": "2026-11-09T00:00:00Z",
              "confirmed_at": "2026-11-09T00:00:00Z", "lang": "en"}
_PENDING = dict(_CONFIRMED, email="pending@example.com",
                state="pending")


def test_sender_zero_state_noop(tmp_path):
    scratch = tmp_path / "zero"
    _write_news(scratch, "kc-zero", "Kansas City")
    r = _sender_run(scratch)
    assert r.returncode == 0, r.stdout + r.stderr
    assert "confirmed_subscribers=0" in r.stdout
    ledger = scratch / "data" / "newsletter" / "kc-cyber-send-ledger.json"
    assert not ledger.exists()


def test_sender_refuses_exit2_without_unsub_env(tmp_path):
    scratch = tmp_path / "refuse"
    _write_news(scratch, "kc-refuse", "Kansas City")
    _write_store(scratch, [_CONFIRMED])
    cap = scratch / "capture"
    r = _sender_run(scratch, args=("--send", "--capture-dir",
                                   str(cap)))
    assert r.returncode == 2, r.stdout + r.stderr
    assert "REFUSED" in r.stdout
    assert not list(cap.glob("*.eml")) if cap.exists() else True
    ledger = scratch / "data" / "newsletter" / "kc-cyber-send-ledger.json"
    assert not ledger.exists()


def test_sender_fixture_capture_exactly_one_ledgered(tmp_path):
    scratch = tmp_path / "fixture"
    _write_news(scratch, "kc-fixture", "Kansas City")
    _write_news(scratch, "scam-week-fixture", "National",
                title="Scam of the Week: Fixture scam")
    _write_store(scratch, [_CONFIRMED, _PENDING])
    cap = scratch / "capture"
    env = {"SENTINEL_KC_CYBER_ALERTS_UNSUB_URL":
           "https://sentinelsafeguard.net/kc-cyber-alerts/unsubscribe"}
    r = _sender_run(scratch, env, ("--send", "--capture-dir",
                                   str(cap)))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "window_kc_items=2" in r.stdout
    emls = list(cap.glob("*.eml"))
    assert len(emls) == 1  # confirmed only; pending never addressed
    body = emls[0].read_text(encoding="utf-8", errors="replace")
    assert "KC Cyber Alerts" in body
    assert "kc-fixture" in body and "scam-week-fixture" in body
    ledger = json.loads(
        (scratch / "data" / "newsletter"
         / "kc-cyber-send-ledger.json").read_text(encoding="utf-8"))
    sent_keys = [v["sent"] for v in ledger.values()]
    assert len(sent_keys) == 1 and len(sent_keys[0]) == 1
    expect = hashlib.sha256(b"fixture@example.com").hexdigest()
    assert sent_keys[0] == [expect]
    # Re-run: idempotent — skipped, still exactly one ledger entry.
    r2 = _sender_run(scratch, env, ("--send", "--capture-dir",
                                    str(cap)))
    assert r2.returncode == 0
    assert "skipped=1" in r2.stdout
    ledger2 = json.loads(
        (scratch / "data" / "newsletter"
         / "kc-cyber-send-ledger.json").read_text(encoding="utf-8"))
    assert [v["sent"] for v in ledger2.values()] == sent_keys


def test_sender_zero_kc_items_zero_sends(tmp_path):
    scratch = tmp_path / "empty"
    _write_news(scratch, "national-only", "National")
    _write_store(scratch, [_CONFIRMED])
    cap = scratch / "capture"
    env = {"SENTINEL_KC_CYBER_ALERTS_UNSUB_URL":
           "https://sentinelsafeguard.net/kc-cyber-alerts/unsubscribe"}
    r = _sender_run(scratch, env, ("--send", "--capture-dir",
                                   str(cap)))
    assert r.returncode == 0, r.stdout + r.stderr
    assert "window_kc_items=0" in r.stdout
    assert not cap.exists() or not list(cap.glob("*.eml"))


# ---------------------------------------------------------- item 13

def test_academy_optin_contract_constants(wapp):
    assert wapp.SCORECARD_CATEGORY == "Security scorecard"
    assert wapp.ACADEMY_RESET_CATEGORY == "Academy owner reset"
    assert wapp.ACADEMY_RESET_CONSENT_EN == \
        "Have Sentinel run this check on my business"
    assert wapp.ACADEMY_RESET_CONSENT_ES == \
        "Que Sentinel haga esta revisión en mi negocio"


def test_academy_optin_requires_consent(wapp):
    ip = "192.0.2.21"
    before = len(_tickets(wapp, wapp.ACADEMY_RESET_CATEGORY))
    r = _client(wapp, ip).post(
        "/api/academy-owner-reset-optin",
        json={"name": "Pat", "email": "pat@example.com",
              "business": "Pat's Bakery"})
    assert r.status_code == 400
    r = _client(wapp, ip).post(
        "/api/academy-owner-reset-optin",
        json={"name": "Pat", "email": "pat@example.com",
              "consent": False})
    assert r.status_code == 400
    assert len(_tickets(wapp, wapp.ACADEMY_RESET_CATEGORY)) == before


def test_academy_optin_files_tierless_lead_ticket(wapp):
    ip = "192.0.2.22"
    r = _client(wapp, ip).post(
        "/api/academy-owner-reset-optin",
        json={"name": "Pat Owner", "business": "Pat's Bakery",
              "email": "pat@example.com", "phone": "816-555-0100",
              "consent": True, "lang": "en",
              "details": "Finished the Reset; backups worry me."})
    assert r.status_code == 200 and r.json()["ok"] is True
    rows = _tickets(wapp, wapp.ACADEMY_RESET_CATEGORY)
    assert rows
    row = rows[-1]
    assert row["email"] == "pat@example.com"
    assert "Pat's Bakery" in row["message"]
    assert "Have Sentinel run this check on my business" \
        in row["message"]
    low = row["message"].lower()
    assert "friends" not in low and "family" not in low
    assert "tier" not in low


def test_academy_optin_honeypot_and_bad_email(wapp):
    ip = "192.0.2.23"
    before = len(_tickets(wapp, wapp.ACADEMY_RESET_CATEGORY))
    r = _client(wapp, ip).post(
        "/api/academy-owner-reset-optin",
        json={"name": "Bot", "email": "bot@example.com",
              "consent": True, "website": "http://spam.example"})
    assert r.status_code == 200
    r = _client(wapp, ip).post(
        "/api/academy-owner-reset-optin",
        json={"name": "Pat", "email": "not-an-email",
              "consent": True})
    assert r.status_code == 400
    assert len(_tickets(wapp, wapp.ACADEMY_RESET_CATEGORY)) == before


# ------------------------------------------------- item 19 + tiers

def test_refer_copy_is_owner_only_en_es(wapp):
    en = _client(wapp, "192.0.2.31").get("/refer")
    assert en.status_code == 200
    assert "Confirmed referrals receive Friends" not in en.text
    assert "A referral by itself brings no" in en.text
    assert "personally marked Friends" in en.text
    assert "He alone assigns Friends and" in en.text
    es = _client(wapp, "192.0.2.31").get("/es/recomendar")
    assert es.status_code == 200
    assert "confirmadas reciben precios" not in es.text
    assert "no trae ningún" in es.text
    assert "Solo él asigna el estatus Friends" in es.text


def test_refer_card_pages_en_es(wapp):
    en = _client(wapp, "192.0.2.32").get("/refer/card")
    assert en.status_code == 200
    for needle in ("SENTINEL SAFEGUARD LLC", "Kansas City, Missouri",
                   "(816) 533-8418", "sentinel@sentinelsafeguard.net",
                   "sentinelsafeguard.net/refer", "By appointment only",
                   "/assets/sentinel-safeguard-logo.jpg",
                   "referral-card.pdf"):
        assert needle in en.text, needle
    es = _client(wapp, "192.0.2.32").get("/es/recomendar/tarjeta")
    assert es.status_code == 200
    for needle in ("SENTINEL SAFEGUARD LLC", "(816) 533-8418",
                   "sentinel@sentinelsafeguard.net",
                   "Solo con cita previa", "referral-card-es.pdf"):
        assert needle in es.text, needle


def test_refer_share_link_prefill_and_intake(wapp):
    js = (SRC / "static" / "js" / "refer.js").read_text(
        encoding="utf-8")
    assert "URLSearchParams" in js and "rf-name" in js
    assert "ref" in js
    ip = "192.0.2.33"
    r = _client(wapp, ip).post(
        "/api/refer",
        json={"referrer_name": "Card Sender",
              "referrer_contact": "",
              "business": "Referred Biz LLC",
              "details": "Needs help with email security."})
    assert r.status_code == 200
    rows = _tickets(wapp, "Referral")
    assert rows
    assert "Source: Referral — person" in rows[-1]["message"]
    assert "Source detail: Card Sender" in rows[-1]["message"]


def test_referral_card_pdfs_carry_real_logo():
    logo = (SRC / "site" / "assets"
            / "sentinel-safeguard-logo.jpg").read_bytes()
    for name in ("referral-card.pdf", "referral-card-es.pdf"):
        pdf = (SRC / "static" / "downloads" / name).read_bytes()
        assert pdf.startswith(b"%PDF-1.4")
        assert logo in pdf  # real logo bytes, never a redraw
        assert b"sentinelsafeguard.net/refer" in pdf
        assert b"816" in pdf and b"533-8418" in pdf
    r = subprocess.run(
        [sys.executable,
         str(SRC / "tools" / "referral-card"
             / "build_referral_card.py"), "--check"],
        capture_output=True, text=True, timeout=60)
    assert r.returncode == 0, r.stdout + r.stderr


def test_csp_identical_on_touched_surfaces(wapp):
    c = _client(wapp, "192.0.2.41")
    base = c.get("/about").headers.get("content-security-policy")
    assert base
    for path in ("/kc-cyber-week", "/es/semana-ciberseguridad",
                 "/sentinel-news", "/refer", "/es/recomendar",
                 "/refer/card", "/es/recomendar/tarjeta",
                 "/kc-cyber-alerts/unsubscribe"):
        r = c.get(path)
        assert r.status_code == 200, path
        assert r.headers.get("content-security-policy") == base, path
