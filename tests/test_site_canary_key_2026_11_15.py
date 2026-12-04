"""SITE-CANARY-2026-11-15: the site contact-form canary's
server-to-server key.

Arming Turnstile (ARMING-2026-11-15) correctly refused the
canary's synthetic tokenless POST /api/contact — its 08:47 CT
run failed with the bot-check 400 while the form pipeline
itself was healthy. The canary's end-to-end proof (submission
-> storage -> verify -> self-clean) must survive arming, so
the canary now carries a server-to-server key
(X-Site-Canary-Key); the site stores ONLY its SHA-256 digest
in `site_form_canary_key_sha256` — the news-push key
discipline (REMEDIATION 5a), applied exactly as the Academy
funnel key (test_arming_2026_11_15.py). These tests pin:

  (a) armed + digest configured + correct key, no token
      -> the submission files END-TO-END (contacts row AND
         the 'Contact form' bridge ticket), and siteverify is
         NEVER called (the key satisfied the bot-check leg);
  (b) armed + WRONG key, no token -> 400 bot-check, nothing
      stored (a wrong key falls through to Turnstile, never
      to acceptance);
  (c) armed + NO key header, no token -> 400 bot-check,
      nothing stored (the public path is unchanged);
  (d) armed + correct key + INVALID payload -> the ordinary
      validation 400, nothing stored (the key waives ONLY
      the bot-check leg, never validation);
  (e) armed + no key + a token siteverify accepts -> files
      via the ordinary Turnstile path;
  (f) digest UNconfigured + key header, no token -> 400:
      the key path is OFF, the header is ignored.

Loads app.py from a scratch copy and stubs the one network
seam (app._turnstile_siteverify), the test_turnstile.py
pattern, so the suite stays hermetic.
"""
import hashlib
import importlib.util
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

CANARY_KEY = "site-canary-test-key-not-real"
CANARY_DIGEST = hashlib.sha256(CANARY_KEY.encode("utf-8")).hexdigest()

CONTACT = {"name": "Sentinel Canary",
           "email": "canary-form@sentinelsafeguard.net",
           "subject": "canary-key-battery",
           "message": "Sentinel site form canary key battery probe.",
           "service": "Not sure yet"}

ARMED_CFG = ("turnstile:\n  enabled: true\n"
             "  secret_key: \"test-secret-not-real\"\n"
             f"site_form_canary_key_sha256: \"{CANARY_DIGEST}\"\n")
ARMED_NO_DIGEST_CFG = ("turnstile:\n  enabled: true\n"
                       "  secret_key: \"test-secret-not-real\"\n")


def _load_app(tmp: Path, name: str, config_text: str):
    """Import app.py (and its feeds.py) from a scratch dir with the
    given config.yaml contents, under a unique module name."""
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    shutil.copytree(SRC / "templates", tmp / "templates")
    shutil.copytree(SRC / "static", tmp / "static")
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


def _stub_siteverify(mod, result):
    calls = []

    async def stub(secret, token, remoteip):
        calls.append((secret, token, remoteip))
        return result

    mod._turnstile_siteverify = stub
    return calls


def _contact_counts(mod):
    """(contacts rows, 'Contact form' bridge ticket rows)."""
    conn = sqlite3.connect(mod.DB_PATH)
    try:
        c = conn.execute("SELECT COUNT(*) FROM contacts").fetchone()[0]
        t = conn.execute(
            "SELECT COUNT(*) FROM tickets WHERE category = ?",
            ("Contact form",)).fetchone()[0]
        return c, t
    finally:
        conn.close()


@pytest.fixture(scope="module")
def armed_app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-canarykey-on")
    mod = _load_app(tmp, "sl_app_canarykey_on", ARMED_CFG)
    mod._sv_calls = _stub_siteverify(mod, {"success": True})
    return mod


def test_keyed_submission_end_to_end(armed_app):
    """(a) Correct key, no token: filed end-to-end — contacts
    row AND bridge ticket — siteverify never called."""
    client = TestClient(armed_app.app, raise_server_exceptions=False,
                        client=("10.0.8.1", 50000))
    with client:
        before = _contact_counts(armed_app)
        r = client.post("/api/contact", json=CONTACT,
                        headers={"X-Site-Canary-Key": CANARY_KEY})
        assert r.status_code == 200, r.text
        assert r.json()["ok"] is True
        after = _contact_counts(armed_app)
        assert after == (before[0] + 1, before[1] + 1)
    assert armed_app._sv_calls == []


def test_wrong_key_falls_through_to_turnstile(armed_app):
    """(b) Wrong key, no token: 400 bot-check, nothing stored."""
    client = TestClient(armed_app.app, raise_server_exceptions=False,
                        client=("10.0.8.2", 50000))
    with client:
        before = _contact_counts(armed_app)
        r = client.post("/api/contact", json=CONTACT,
                        headers={"X-Site-Canary-Key": "wrong-key"})
        assert r.status_code == 400, r.text
        assert "bot check" in r.json()["detail"].lower()
        assert _contact_counts(armed_app) == before
    assert armed_app._sv_calls == []


def test_absent_key_still_gated(armed_app):
    """(c) No key header, no token: 400 bot-check, nothing
    stored — the public path is exactly as before the key."""
    client = TestClient(armed_app.app, raise_server_exceptions=False,
                        client=("10.0.8.3", 50000))
    with client:
        before = _contact_counts(armed_app)
        r = client.post("/api/contact", json=CONTACT)
        assert r.status_code == 400, r.text
        assert "bot check" in r.json()["detail"].lower()
        assert _contact_counts(armed_app) == before
    assert armed_app._sv_calls == []


def test_keyed_still_validates(armed_app):
    """(d) Correct key + invalid payload: the ordinary
    validation 400 (NOT the bot-check message), nothing
    stored — the key waives only the bot-check leg."""
    client = TestClient(armed_app.app, raise_server_exceptions=False,
                        client=("10.0.8.4", 50000))
    bad = dict(CONTACT)
    del bad["message"]
    with client:
        before = _contact_counts(armed_app)
        r = client.post("/api/contact", json=bad,
                        headers={"X-Site-Canary-Key": CANARY_KEY})
        assert r.status_code == 400, r.text
        assert "bot check" not in r.json()["detail"].lower()
        assert _contact_counts(armed_app) == before
    assert armed_app._sv_calls == []


def test_token_path_unchanged(armed_app):
    """(e) No key + a token siteverify accepts: files via the
    ordinary Turnstile path, siteverify called exactly once."""
    armed_app._sv_calls.clear()
    client = TestClient(armed_app.app, raise_server_exceptions=False,
                        client=("10.0.8.5", 50000))
    with client:
        before = _contact_counts(armed_app)
        body = dict(CONTACT, **{"cf-turnstile-response": "tok-xyz"})
        r = client.post("/api/contact", json=body)
        assert r.status_code == 200, r.text
        after = _contact_counts(armed_app)
        assert after == (before[0] + 1, before[1] + 1)
    assert len(armed_app._sv_calls) == 1
    assert armed_app._sv_calls[0][1] == "tok-xyz"


@pytest.fixture(scope="module")
def armed_no_digest_app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-canarykey-nodigest")
    mod = _load_app(tmp, "sl_app_canarykey_nodigest",
                    ARMED_NO_DIGEST_CFG)
    mod._sv_calls = _stub_siteverify(mod, {"success": True})
    return mod


def test_header_ignored_when_digest_unconfigured(armed_no_digest_app):
    """(f) No digest in config: the key path is OFF — a
    presented key changes nothing and the tokenless call is
    refused, nothing stored."""
    client = TestClient(armed_no_digest_app.app,
                        raise_server_exceptions=False,
                        client=("10.0.8.6", 50000))
    with client:
        r = client.post("/api/contact", json=CONTACT,
                        headers={"X-Site-Canary-Key": CANARY_KEY})
        assert r.status_code == 400, r.text
        assert "bot check" in r.json()["detail"].lower()
        assert _contact_counts(armed_no_digest_app) == (0, 0)
    assert armed_no_digest_app._sv_calls == []
