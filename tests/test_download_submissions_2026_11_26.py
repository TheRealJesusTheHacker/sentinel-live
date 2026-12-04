"""DOWNLOAD-SUBMISSIONS-2026-11-26 (owner ruling 2026-11-20
09:28 CT): the Verified Dev download-submission flow.

Pins:
  * both pages render (EN + ES twin);
  * sign-in is Command's own app login, federated — a wrong
    passphrase is refused by (stub) Command and no session is
    created; the TOTP second step completes a sign-in;
  * an account with no badges is refused at the door;
  * a Dev-only submission lands as PENDING: bytes in the
    store (never the shelf), fingerprinted at intake, audit
    rows written, and the pending build is invisible — not on
    /products, not served at its shelf URL;
  * an Admin reviews the actual bytes (attachment, nosniff)
    and approves: the file is shelved byte-identical and a
    contract-shaped manifest (no size, no hash) lands in the
    outbox for the release pipeline; audit shows APPROVED +
    PUBLISHED;
  * an Admin+Dev account publishes directly (AUTO_PUBLISHED);
  * a rejection deletes the bytes, keeps the record + audit;
  * the allowlist is real: bad extension, kind/extension
    mismatch, wrong magic bytes, oversize, an apostrophe in
    the notes, and a downgrade version are all refused;
  * badge revocation bites immediately: mutations re-read the
    badges from Command, so a revoked Dev badge turns the
    next upload into a 403;
  * mutations without the session CSRF token are refused.

Hermetic: Command is a local stub implementing the two app
API routes the flow uses (POST /api/app/auth/login,
GET /api/app/me) with the real wire shapes; the shelf, store
and outbox are scratch dirs behind the module's env seams.
Loads app.py from a scratch copy the same way the other
suites do.
"""
import hashlib
import importlib.util
import json
import os
import shutil
import sqlite3
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

# ------------------------------------------------------------ stub Command
USERS = {
    "Dev Dana": {"passphrase": "dana-pw", "token": "tok-dana",
                 "me": {"id": 11, "displayName": "Dev Dana",
                        "role": "Employee", "active": True,
                        "devBadge": True, "adminBadge": False,
                        "ownerBadge": False, "verifiedBadge": True}},
    "Admin Ada": {"passphrase": "ada-pw", "token": "tok-ada",
                  "me": {"id": 12, "displayName": "Admin Ada",
                         "role": "Employee", "active": True,
                         "devBadge": False, "adminBadge": True,
                         "ownerBadge": False, "verifiedBadge": True}},
    "Both Bo": {"passphrase": "bo-pw", "token": "tok-bo",
                "me": {"id": 13, "displayName": "Both Bo",
                       "role": "Employee", "active": True,
                       "devBadge": True, "adminBadge": True,
                       "ownerBadge": False, "verifiedBadge": True}},
    "Plain Pat": {"passphrase": "pat-pw", "token": "tok-pat",
                  "me": {"id": 14, "displayName": "Plain Pat",
                         "role": "Client", "active": True,
                         "devBadge": False, "adminBadge": False,
                         "ownerBadge": False, "verifiedBadge": False}},
    "Totp Tim": {"passphrase": "tim-pw", "token": "tok-tim",
                 "totp": True,
                 "me": {"id": 15, "displayName": "Totp Tim",
                        "role": "Employee", "active": True,
                        "devBadge": True, "adminBadge": False,
                        "ownerBadge": False, "verifiedBadge": True}},
}
TOKENS = {u["token"]: name for name, u in USERS.items()}


class _StubHandler(BaseHTTPRequestHandler):
    def log_message(self, *a):
        pass

    def _json(self, code, obj):
        raw = json.dumps(obj).encode()
        self.send_response(code)
        self.send_header("Content-Type", "application/json")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def do_POST(self):
        if self.path != "/api/app/auth/login":
            return self._json(404, {"ok": False})
        n = int(self.headers.get("Content-Length") or 0)
        body = json.loads(self.rfile.read(n) or b"{}")
        if body.get("challenge"):
            if body.get("challenge") == "ch-1" and \
                    body.get("code") == "123456":
                u = USERS["Totp Tim"]
                return self._json(200, {"token": u["token"],
                                        "user": u["me"]})
            return self._json(403, {"ok": False, "authorized": False,
                                    "message": "That code did not "
                                               "check out."})
        u = USERS.get(body.get("displayName") or "")
        if u is None or u["passphrase"] != body.get("passphrase"):
            return self._json(403, {"ok": False, "authorized": False,
                                    "message": "Not authorized."})
        if u.get("totp"):
            return self._json(200, {"totpRequired": True,
                                    "challenge": "ch-1",
                                    "challengeExpiresAt": 9999999999999})
        return self._json(200, {"token": u["token"], "user": u["me"]})

    def do_GET(self):
        if self.path != "/api/app/me":
            return self._json(404, {"ok": False})
        auth = self.headers.get("Authorization") or ""
        name = TOKENS.get(auth[7:]) if auth.startswith("Bearer ") \
            else None
        if name is None:
            return self._json(401, {"ok": False})
        return self._json(200, {"ok": True, "user": USERS[name]["me"]})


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
def env(tmp_path_factory):
    stub = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
    threading.Thread(target=stub.serve_forever, daemon=True).start()
    shelf = tmp_path_factory.mktemp("subshelf")
    keys = {"SENTINEL_LIVE_COMMAND_API_BASE":
            "http://127.0.0.1:%d" % stub.server_address[1],
            "SENTINEL_LIVE_SHELF_DIR": str(shelf),
            "SENTINEL_LIVE_SUBMISSION_MAX_BYTES": "2048"}
    saved = {k: os.environ.get(k) for k in keys}
    os.environ.update(keys)
    tmp = tmp_path_factory.mktemp("sl-subs")
    mod = _load_app(tmp, "sl_app_subs",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    import asyncio
    asyncio.run(mod.init_db())
    yield {"mod": mod, "tmp": tmp, "shelf": shelf, "stub": stub}
    for k, v in saved.items():
        if v is None:
            os.environ.pop(k, None)
        else:
            os.environ[k] = v
    stub.shutdown()


def _client(mod, ip):
    return TestClient(mod.app, raise_server_exceptions=False,
                      base_url="https://testserver",
                      client=(ip, 50000))


def _signin(client, name, pw):
    r = client.post("/api/submissions/signin",
                    json={"displayName": name, "passphrase": pw})
    assert r.status_code == 200, r.text
    page = client.get("/submit-download")
    assert page.status_code == 200
    import re
    m = re.search(r'data-csrf="([^"]+)"', page.text)
    assert m, "page carries no csrf token"
    return m.group(1)


def _hdr(csrf):
    return {"X-CSRF-Token": csrf}


def _rows(mod, sql, args=()):
    conn = sqlite3.connect(mod.DB_PATH)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(sql, args).fetchall()]
    finally:
        conn.close()


def _audit_actions(mod, sub_id):
    return [r["action"] for r in _rows(
        mod, "SELECT action FROM download_submission_audit"
             " WHERE submission_id=? ORDER BY id", (sub_id,))]


APK_BYTES = b"PK\x03\x04" + b"offleash-build-bytes" * 8
EXE_BYTES = b"MZ" + b"nitrocore-build-bytes" * 8


# ------------------------------------------------------------ tests
def test_pages_render(env):
    c = _client(env["mod"], "10.1.0.1")
    r = c.get("/submit-download")
    assert r.status_code == 200
    assert "Sentinel Verified Dev" in r.text
    assert 'id="sub-signin-form"' in r.text
    r = c.get("/es/enviar-descarga")
    assert r.status_code == 200
    assert "Desarrollador Verificado" in r.text
    assert 'id="sub-signin-form"' in r.text


def test_signin_refused_by_command(env):
    c = _client(env["mod"], "10.1.0.2")
    r = c.post("/api/submissions/signin",
               json={"displayName": "Dev Dana",
                     "passphrase": "wrong"})
    assert r.status_code == 403
    r = c.post("/api/submissions", headers=_hdr("x"), json={})
    assert r.status_code == 401


def test_no_badge_account_refused_at_the_door(env):
    c = _client(env["mod"], "10.1.0.3")
    r = c.post("/api/submissions/signin",
               json={"displayName": "Plain Pat",
                     "passphrase": "pat-pw"})
    assert r.status_code == 403
    assert "badge" in r.json()["detail"]


def test_csrf_required_for_mutations(env):
    c = _client(env["mod"], "10.1.0.4")
    _signin(c, "Dev Dana", "dana-pw")
    r = c.post("/api/submissions", json={
        "product": "offleash", "edition": "Android",
        "version": "0.10.2", "versionCode": 29,
        "notes": "Refresh.", "filename": "OffLeash-0.10.2.apk"})
    assert r.status_code == 403


def _dana_draft(env, ip="10.1.0.5"):
    c = _client(env["mod"], ip)
    csrf = _signin(c, "Dev Dana", "dana-pw")
    r = c.post("/api/submissions", headers=_hdr(csrf), json={
        "product": "offleash", "edition": "Android",
        "version": "0.10.2", "versionCode": 29,
        "notes": "Same build, re-submitted for the record.",
        "filename": "OffLeash-0.10.2.apk"})
    assert r.status_code == 200, r.text
    return c, csrf, r.json()["id"]


def test_dev_submission_pends_invisible_then_admin_publishes(env):
    mod = env["mod"]
    dana, csrf, sub_id = _dana_draft(env)
    r = dana.post("/api/submissions/%d/file" % sub_id,
                  headers={**_hdr(csrf),
                           "Content-Type": "application/octet-stream"},
                  content=APK_BYTES)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "pending"
    digest = hashlib.sha256(APK_BYTES).hexdigest()
    assert r.json()["sha256"] == digest
    rec = _rows(mod, "SELECT * FROM download_submissions WHERE id=?",
                (sub_id,))[0]
    assert rec["status"] == "pending"
    assert rec["size"] == len(APK_BYTES)
    assert rec["sha256"] == digest
    assert _audit_actions(mod, sub_id) == ["CREATED", "SUBMITTED"]
    # Invisible while pending: not on the shelf, not on the page,
    # not served at the shelf URL, no manifest yet.
    assert not (env["shelf"] / "OffLeash-0.10.2.apk").exists()
    outbox = mod.DATA_DIR / "download_submission_outbox"
    assert not outbox.exists() or not list(outbox.glob("*.json"))
    page = dana.get("/products")
    assert "re-submitted for the record" not in page.text
    r = dana.get("/static/downloads/OffLeash-0.10.2.apk")
    assert r.status_code == 404
    # The submitter cannot approve or review.
    r = dana.post("/api/submissions/%d/approve" % sub_id,
                  headers=_hdr(csrf), json={})
    assert r.status_code == 403
    r = dana.get("/api/submissions/%d/review-file" % sub_id)
    assert r.status_code == 403

    ada = _client(mod, "10.1.0.6")
    acsrf = _signin(ada, "Admin Ada", "ada-pw")
    page = ada.get("/submit-download")
    assert "OffLeash-0.10.2.apk" in page.text  # the queue shows it
    r = ada.get("/api/submissions/%d/review-file" % sub_id)
    assert r.status_code == 200
    assert r.content == APK_BYTES
    assert "attachment" in r.headers["content-disposition"]
    assert r.headers["x-content-type-options"] == "nosniff"
    r = ada.post("/api/submissions/%d/approve" % sub_id,
                 headers=_hdr(acsrf), json={})
    assert r.status_code == 200, r.text
    rec = _rows(mod, "SELECT * FROM download_submissions WHERE id=?",
                (sub_id,))[0]
    assert rec["status"] == "published"
    assert rec["decided_by_name"] == "Admin Ada"
    shelved = env["shelf"] / "OffLeash-0.10.2.apk"
    assert shelved.read_bytes() == APK_BYTES
    manifests = list(outbox.glob("*.json"))
    assert len(manifests) == 1
    man = json.loads(manifests[0].read_text())
    assert man["manifest_version"] == 1
    assert man["slug"] == "offleash"
    assert man["edition"] == "Android"
    assert man["file"] == "OffLeash-0.10.2.apk"
    assert man["version"] == "0.10.2"
    assert man["version_code"] == 29
    assert man["notes"] == "Same build, re-submitted for the record."
    assert "size" not in man and "sha256" not in man
    assert manifests[0].name == rec["manifest_name"]
    assert _audit_actions(mod, sub_id) == [
        "CREATED", "SUBMITTED", "PUBLISHED", "APPROVED"]


def test_admin_dev_publishes_directly(env):
    mod = env["mod"]
    bo = _client(mod, "10.1.0.7")
    csrf = _signin(bo, "Both Bo", "bo-pw")
    r = bo.post("/api/submissions", headers=_hdr(csrf), json={
        "product": "command", "edition": "Android",
        "version": "1.7.38", "versionCode": 156,
        "notes": "Same build, re-submitted for the record.",
        "filename": "Command-App-1.7.38.apk"})
    assert r.status_code == 200, r.text
    sub_id = r.json()["id"]
    r = bo.post("/api/submissions/%d/file" % sub_id,
                headers={**_hdr(csrf),
                         "Content-Type": "application/octet-stream"},
                content=APK_BYTES)
    assert r.status_code == 200, r.text
    assert r.json()["status"] == "published"
    rec = _rows(mod, "SELECT * FROM download_submissions WHERE id=?",
                (sub_id,))[0]
    assert rec["status"] == "published" and rec["direct"] == 1
    assert (env["shelf"] / "Command-App-1.7.38.apk").exists()
    assert "AUTO_PUBLISHED" in _audit_actions(mod, sub_id)


def test_rejection_deletes_bytes_keeps_trail(env):
    mod = env["mod"]
    dana = _client(mod, "10.1.0.8")
    csrf = _signin(dana, "Dev Dana", "dana-pw")
    r = dana.post("/api/submissions", headers=_hdr(csrf), json={
        "product": "nitrocore", "edition": "Windows installer",
        "version": "1.1.8",
        "notes": "A build that will not make the cut.",
        "filename": "NitroCoreSetup-1.1.8.exe"})
    assert r.status_code == 200, r.text
    sub_id = r.json()["id"]
    r = dana.post("/api/submissions/%d/file" % sub_id,
                  headers={**_hdr(csrf),
                           "Content-Type": "application/octet-stream"},
                  content=EXE_BYTES)
    assert r.status_code == 200 and r.json()["status"] == "pending"
    # Invisible while pending.
    page = dana.get("/products")
    assert "NitroCoreSetup-1.1.8.exe" not in page.text
    stored = mod.DATA_DIR / "download_submissions" / "files" / \
        str(sub_id) / "NitroCoreSetup-1.1.8.exe"
    assert stored.exists()
    ada = _client(mod, "10.1.0.9")
    acsrf = _signin(ada, "Admin Ada", "ada-pw")
    r = ada.post("/api/submissions/%d/reject" % sub_id,
                 headers=_hdr(acsrf),
                 json={"reason": "Not the real installer."})
    assert r.status_code == 200, r.text
    rec = _rows(mod, "SELECT * FROM download_submissions WHERE id=?",
                (sub_id,))[0]
    assert rec["status"] == "rejected"
    assert rec["reject_reason"] == "Not the real installer."
    assert not stored.exists()
    assert "REJECTED" in _audit_actions(mod, sub_id)
    assert not (env["shelf"] / "NitroCoreSetup-1.1.8.exe").exists()


def test_allowlist_and_intake_refusals(env):
    mod = env["mod"]
    dana = _client(mod, "10.1.0.10")
    csrf = _signin(dana, "Dev Dana", "dana-pw")

    def create(**kw):
        body = {"product": "offleash", "edition": "Android",
                "version": "0.10.3", "versionCode": 30,
                "notes": "A fine build.",
                "filename": "OffLeash-0.10.3.apk"}
        body.update(kw)
        return dana.post("/api/submissions", headers=_hdr(csrf),
                         json=body)

    assert create(filename="evil.py").status_code == 400
    assert create(filename="OffLeash-0.10.3.zip").status_code == 400
    assert create(notes="It is Dana's build.").status_code == 400
    assert create(version="0.9.0").status_code == 400
    assert create(versionCode=None).status_code == 400
    assert create(product="nope").status_code == 400
    r = create()
    assert r.status_code == 200, r.text
    sub_id = r.json()["id"]

    def upload(data):
        return dana.post(
            "/api/submissions/%d/file" % sub_id,
            headers={**_hdr(csrf),
                     "Content-Type": "application/octet-stream"},
            content=data)

    # Wrong magic for an .apk (an MZ header) — refused, still draft.
    r = upload(EXE_BYTES)
    assert r.status_code == 400
    rec = _rows(mod, "SELECT * FROM download_submissions WHERE id=?",
                (sub_id,))[0]
    assert rec["status"] == "draft"
    # Over the (test) cap — refused, still draft.
    r = upload(b"PK\x03\x04" + b"x" * 4096)
    assert r.status_code == 413
    rec = _rows(mod, "SELECT * FROM download_submissions WHERE id=?",
                (sub_id,))[0]
    assert rec["status"] == "draft"
    # A clean upload then pends.
    r = upload(APK_BYTES)
    assert r.status_code == 200 and r.json()["status"] == "pending"


def test_badge_revocation_bites_on_mutation(env):
    mod = env["mod"]
    dana = _client(mod, "10.1.0.11")
    csrf = _signin(dana, "Dev Dana", "dana-pw")
    r = dana.post("/api/submissions", headers=_hdr(csrf), json={
        "product": "offleash", "edition": "Android",
        "version": "0.10.2", "versionCode": 29,
        "notes": "Revocation check build.",
        "filename": "OffLeash-0.10.2.apk"})
    assert r.status_code == 200, r.text
    sub_id = r.json()["id"]
    USERS["Dev Dana"]["me"]["devBadge"] = False
    try:
        r = dana.post(
            "/api/submissions/%d/file" % sub_id,
            headers={**_hdr(csrf),
                     "Content-Type": "application/octet-stream"},
            content=APK_BYTES)
        assert r.status_code == 403
    finally:
        USERS["Dev Dana"]["me"]["devBadge"] = True


def test_totp_second_step(env):
    c = _client(env["mod"], "10.1.0.12")
    r = c.post("/api/submissions/signin",
               json={"displayName": "Totp Tim",
                     "passphrase": "tim-pw"})
    assert r.status_code == 200
    assert r.json()["totpRequired"] is True
    challenge = r.json()["challenge"]
    r = c.post("/api/submissions/signin",
               json={"challenge": challenge, "code": "000000"})
    assert r.status_code == 403
    r = c.post("/api/submissions/signin",
               json={"challenge": challenge, "code": "123456"})
    assert r.status_code == 200, r.text
    page = c.get("/submit-download")
    assert "Totp Tim" in page.text
