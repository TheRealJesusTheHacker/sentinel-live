"""ARMING-2026-11-15: the Academy owner-reset funnel key.

When Turnstile is armed site-wide, the Academy's server-side
forwards to POST /api/academy-owner-reset-optin cannot present a
cf-turnstile-response token — the Academy runs no Turnstile
widget, ever (third-party-free by design; Feature Wave Item 13
recorded this dependency). The funnel therefore carries a
server-to-server key (X-Academy-Optin-Key); the site stores ONLY
its SHA-256 digest in `academy_optin_key_sha256` — the news-push
key discipline (REMEDIATION 5a). These tests pin:

  (a) armed + digest configured + correct key header, no token
      -> the opt-in files its ticket and siteverify is NEVER
         called (the key satisfied the bot-check leg);
  (b) armed + digest configured + WRONG key header, no token
      -> 400 bot-check, nothing stored (a wrong key falls
         through to Turnstile, never to acceptance);
  (c) armed + no key header + a token siteverify accepts
      -> files via the ordinary Turnstile path;
  (d) digest UNconfigured + key header + no token
      -> 400: the key path is OFF, the header is ignored;
  (e) Turnstile disabled (today's behaviour) + digest configured
      -> files with no token and no key, exactly as before.

Loads app.py from a scratch copy and stubs the one network seam
(app._turnstile_siteverify), the test_turnstile.py pattern, so
the suite stays hermetic.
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

OPTIN_KEY = "arming-test-optin-key-not-real"
OPTIN_DIGEST = hashlib.sha256(OPTIN_KEY.encode("utf-8")).hexdigest()

OPTIN = {"consent": True, "name": "Pat", "business": "Pat's Shop",
         "email": "pat@example.co", "phone": "", "details": "",
         "lang": "en", "website": ""}

ARMED_CFG = ("turnstile:\n  enabled: true\n"
             "  secret_key: \"test-secret-not-real\"\n"
             f"academy_optin_key_sha256: \"{OPTIN_DIGEST}\"\n")
ARMED_NO_DIGEST_CFG = ("turnstile:\n  enabled: true\n"
                       "  secret_key: \"test-secret-not-real\"\n")
DISABLED_CFG = f"academy_optin_key_sha256: \"{OPTIN_DIGEST}\"\n"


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


def _optin_tickets(mod) -> int:
    conn = sqlite3.connect(mod.DB_PATH)
    try:
        return conn.execute(
            "SELECT COUNT(*) FROM tickets WHERE category = ?",
            ("Academy owner reset",)).fetchone()[0]
    finally:
        conn.close()


@pytest.fixture(scope="module")
def armed_app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-arming-on")
    mod = _load_app(tmp, "sl_app_arming_on", ARMED_CFG)
    mod._sv_calls = _stub_siteverify(mod, {"success": True})
    return mod


def test_key_satisfies_bot_check_leg(armed_app):
    """(a) Correct key, no token: filed, siteverify never called."""
    client = TestClient(armed_app.app, raise_server_exceptions=False,
                        client=("10.0.7.1", 50000))
    with client:
        before = _optin_tickets(armed_app)
        r = client.post("/api/academy-owner-reset-optin", json=OPTIN,
                        headers={"X-Academy-Optin-Key": OPTIN_KEY})
        assert r.status_code == 200, r.text
        assert r.json()["ok"] is True
        assert _optin_tickets(armed_app) == before + 1
    assert armed_app._sv_calls == []


def test_wrong_key_falls_through_to_turnstile(armed_app):
    """(b) Wrong key, no token: 400 bot-check, nothing stored."""
    client = TestClient(armed_app.app, raise_server_exceptions=False,
                        client=("10.0.7.2", 50000))
    with client:
        before = _optin_tickets(armed_app)
        r = client.post("/api/academy-owner-reset-optin", json=OPTIN,
                        headers={"X-Academy-Optin-Key": "wrong-key"})
        assert r.status_code == 400, r.text
        assert "bot check" in r.json()["detail"].lower()
        assert _optin_tickets(armed_app) == before
    assert armed_app._sv_calls == []


def test_no_key_uses_turnstile_path(armed_app):
    """(c) No key header: the ordinary Turnstile leg still applies."""
    client = TestClient(armed_app.app, raise_server_exceptions=False,
                        client=("10.0.7.3", 50000))
    with client:
        before = _optin_tickets(armed_app)
        body = dict(OPTIN, **{"cf-turnstile-response": "tok-abc"})
        r = client.post("/api/academy-owner-reset-optin", json=body)
        assert r.status_code == 200, r.text
        assert _optin_tickets(armed_app) == before + 1
    assert len(armed_app._sv_calls) == 1
    assert armed_app._sv_calls[0][1] == "tok-abc"


@pytest.fixture(scope="module")
def armed_no_digest_app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-arming-nodigest")
    mod = _load_app(tmp, "sl_app_arming_nodigest", ARMED_NO_DIGEST_CFG)
    mod._sv_calls = _stub_siteverify(mod, {"success": True})
    return mod


def test_header_ignored_when_digest_unconfigured(armed_no_digest_app):
    """(d) No digest in config: the key path is OFF — a presented
    key changes nothing and the tokenless call is refused."""
    client = TestClient(armed_no_digest_app.app,
                        raise_server_exceptions=False,
                        client=("10.0.7.4", 50000))
    with client:
        r = client.post("/api/academy-owner-reset-optin", json=OPTIN,
                        headers={"X-Academy-Optin-Key": OPTIN_KEY})
        assert r.status_code == 400, r.text
        assert _optin_tickets(armed_no_digest_app) == 0
    assert armed_no_digest_app._sv_calls == []


@pytest.fixture(scope="module")
def disabled_app(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-arming-off")
    mod = _load_app(tmp, "sl_app_arming_off", DISABLED_CFG)
    mod._sv_calls = _stub_siteverify(mod, {"success": True})
    return mod


def test_disabled_behaviour_unchanged(disabled_app):
    """(e) Turnstile off: files with neither token nor key, exactly
    as the endpoint behaved before the key existed."""
    client = TestClient(disabled_app.app, raise_server_exceptions=False,
                        client=("10.0.7.5", 50000))
    with client:
        r = client.post("/api/academy-owner-reset-optin", json=OPTIN)
        assert r.status_code == 200, r.text
        assert _optin_tickets(disabled_app) == 1
    assert disabled_app._sv_calls == []
