"""KC Scam Alerts email subscriptions (2026-10-31, lane 3).

Double opt-in: subscribe stores a PENDING row and emails a
confirmation link; only the link's click confirms; alerts go
only to confirmed subscribers, once per slug; unsubscribe
deletes the row. Hermetic: the send seam (_kc_send_email) is
monkeypatched and captured — no real mail leaves a test.
"""
import hashlib
import importlib.util
import json
import re
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
KEY = "test-news-push-key"
KEY_HASH = hashlib.sha256(KEY.encode("utf-8")).hexdigest()
ADDR = "reader@example.com"


def _load_app(tmp: Path, name: str, config_text: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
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
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-kc-subs")
    return _load_app(tmp, "sl_app_kc_subs",
                     'admin_key: "sekrit"\n'
                     'news_push_key_sha256: "%s"\n' % KEY_HASH)


@pytest.fixture()
def mail(app_mod, monkeypatch):
    sent = []

    def fake_send(to, subject, body, headers=()):
        sent.append({"to": to, "subject": subject, "body": body,
                     "headers": headers})
        return True

    monkeypatch.setattr(app_mod, "_kc_send_email", fake_send)
    return sent


@pytest.fixture()
def clean_db(app_mod):
    with TestClient(app_mod.app):
        pass  # startup creates the schema
    conn = sqlite3.connect(app_mod.DB_PATH)
    conn.execute("DELETE FROM kc_subscribers")
    conn.execute("DELETE FROM kc_alert_sends")
    conn.commit()
    conn.close()
    yield


def _client(mod, ip="192.0.2.10"):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=(ip, 50000))


def _rows(mod):
    conn = sqlite3.connect(mod.DB_PATH)
    rows = conn.execute(
        "SELECT email, status, confirm_token_hash FROM "
        "kc_subscribers").fetchall()
    conn.close()
    return rows


def _token_from(message):
    m = re.search(r"token=([A-Za-z0-9_-]+)", message["body"])
    assert m, message["body"]
    return m.group(1)


def _subscribe(mod, ip="192.0.2.10", addr=ADDR):
    return _client(mod, ip).post(
        "/api/kc-alerts/subscribe", json={"email": addr})


def _confirm_and_get_unsub(mod, mail, ip="192.0.2.10"):
    _subscribe(mod, ip)
    token = _token_from(mail[-1])
    r = _client(mod, ip).get("/kc-alerts/confirm",
                             params={"token": token})
    assert r.status_code == 200
    return token


def _push(mod, payload):
    client = TestClient(mod.app, raise_server_exceptions=False,
                        client=("127.0.0.1", 50000))
    return client.post("/internal/news", json=payload,
                       headers={"X-News-Key": KEY})


_ITEM = {"slug": "kc-test-alert", "date": "2026-10-31",
         "tag": "Threat Watch", "title": "Test KC headline",
         "summary": "Test KC summary.", "body": "Body **text**.",
         "state": "published", "scope": "Kansas City",
         "sourceName": "", "sourceUrl": ""}


def test_page_carries_subscribe_form(app_mod, clean_db):
    page = _client(app_mod).get("/kc-scam-alerts")
    assert page.status_code == 200
    assert 'id="kc-sub-form"' in page.text
    assert 'id="kc-sub-email"' in page.text
    # F-02 (2026-11-08): the Turnstile widget renders only while
    # turnstile_enabled; disabled in this fixture's config.
    assert "cf-turnstile" not in page.text
    assert "kc-subscribe.js" in page.text
    assert "double opt-in" in page.text
    assert "never sold or shared" in page.text
    assert "Liberty" not in page.text


def test_subscribe_rejects_bad_email(app_mod, clean_db, mail):
    r = _subscribe(app_mod, addr="not-an-email")
    assert r.status_code == 400
    assert _rows(app_mod) == []
    assert mail == []


def test_double_opt_in_flow(app_mod, clean_db, mail):
    r = _subscribe(app_mod)
    assert r.status_code == 200 and r.json() == {"ok": True}
    rows = _rows(app_mod)
    assert len(rows) == 1 and rows[0][1] == "pending"
    # the stored confirm verifier is a hash, never the token
    assert len(mail) == 1
    assert mail[0]["subject"].startswith("Confirm your KC Scam")
    token = _token_from(mail[0])
    assert rows[0][2] == hashlib.sha256(
        token.encode("utf-8")).hexdigest()
    assert token not in str(rows[0])
    # a pending address receives NO alert on publish
    assert _push(app_mod, _ITEM).status_code == 200
    assert len(mail) == 1
    # wrong token confirms nothing
    r = _client(app_mod).get("/kc-alerts/confirm",
                             params={"token": "bogus-token"})
    assert r.status_code == 400
    assert _rows(app_mod)[0][1] == "pending"
    # the real link confirms, exactly once
    r = _client(app_mod).get("/kc-alerts/confirm",
                             params={"token": token})
    assert r.status_code == 200
    assert "You are subscribed" in r.text
    rows = _rows(app_mod)
    assert rows[0][1] == "confirmed" and rows[0][2] == ""
    r = _client(app_mod).get("/kc-alerts/confirm",
                             params={"token": token})
    assert r.status_code == 400


def test_alert_send_once_and_unsubscribe(app_mod, clean_db, mail,
                                         tmp_path, monkeypatch):
    news = tmp_path / "news"
    news.mkdir(exist_ok=True)
    monkeypatch.setattr(app_mod, "_NEWS_DIR", news)
    monkeypatch.setattr(app_mod, "_news_cache",
                        {"key": None, "items": []})
    _confirm_and_get_unsub(app_mod, mail, ip="192.0.2.21")
    mail.clear()
    # publish -> exactly one alert email to the confirmed address
    assert _push(app_mod, _ITEM).status_code == 200
    assert len(mail) == 1
    alert = mail[0]
    assert alert["to"] == ADDR
    assert alert["subject"] == "KC Scam Alert: Test KC headline"
    assert "Test KC summary." in alert["body"]
    assert "Body text." in alert["body"]  # markdown markers gone
    assert "/sentinel-news/kc-test-alert" in alert["body"]
    assert any(h.startswith("List-Unsubscribe: <")
               for h in alert["headers"])
    unsub = _token_from(alert)
    # a state-only re-push does not re-send
    assert _push(app_mod, {"slug": "kc-test-alert",
                           "state": "published"}).status_code == 200
    assert len(mail) == 1
    # other scopes/tags do not send
    _push(app_mod, dict(_ITEM, slug="nat-alert", scope="National"))
    _push(app_mod, dict(_ITEM, slug="kc-patch", tag="Patch Alert"))
    assert len(mail) == 1
    # one-click unsubscribe deletes the row outright
    r = _client(app_mod, "192.0.2.21").get(
        "/kc-alerts/unsubscribe", params={"token": unsub})
    assert r.status_code == 200
    assert "You are unsubscribed" in r.text
    assert _rows(app_mod) == []
    # and a later alert sends nothing
    _push(app_mod, dict(_ITEM, slug="kc-test-alert-2",
                        state="draft"))
    _push(app_mod, dict(_ITEM, slug="kc-test-alert-2",
                        state="published"))
    assert len(mail) == 1


def test_unsubscribe_bogus_token_is_neutral(app_mod, clean_db, mail):
    _confirm_and_get_unsub(app_mod, mail, ip="192.0.2.31")
    r = _client(app_mod, "192.0.2.31").get(
        "/kc-alerts/unsubscribe", params={"token": "nope"})
    assert r.status_code == 200
    assert len(_rows(app_mod)) == 1  # the real subscriber survives


def test_resubscribe_confirmed_sends_nothing(app_mod, clean_db,
                                             mail):
    _confirm_and_get_unsub(app_mod, mail, ip="192.0.2.41")
    mail.clear()
    r = _subscribe(app_mod, ip="192.0.2.41")
    assert r.status_code == 200
    assert mail == []
    assert _rows(app_mod)[0][1] == "confirmed"


def test_turnstile_fail_closed_when_enabled(app_mod, clean_db,
                                            mail, monkeypatch):
    monkeypatch.setitem(app_mod.config["turnstile"],
                        "enabled", True)
    monkeypatch.setitem(app_mod.config["turnstile"],
                        "secret_key", "test-secret")
    r = _subscribe(app_mod, ip="192.0.2.51")
    assert r.status_code == 400
    assert _rows(app_mod) == []
    assert mail == []


def test_privacy_describes_the_list(app_mod, clean_db):
    body = " ".join(
        _client(app_mod).get("/privacy").text.split())
    for phrase in (
            "When you subscribe to KC Scam Alerts.",
            "email address — that address is the only thing",
            "double opt-in",
            "never sold or shared",
            "deleted the moment you unsubscribe",
            "Last updated: October 31, 2026."):
        assert phrase in body, phrase
    assert "newsletter" not in body.lower()
