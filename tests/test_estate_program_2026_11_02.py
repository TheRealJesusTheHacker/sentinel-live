"""ESTATE-PROGRAM-2026-11-02 pins (Lane Site).

Item 1  — the canonical price set is now 16: the five home
          services publish through tools/publish_prices.py like
          every other line, and a full 16-figure prices.json
          renders 16 figures on /prices.
          (SEO-GAPS-2026-11-25: the set is now 18 — Cyber Risk
          Assessment and Security Hardening joined the canonical
          services; the pins below moved with the set.)
Item 12 — the /reviews display path renders a fixture review
          (business, stars, text, aggregate) when the exported
          facts file carries one, and the honest empty state
          when it does not. Fixtures live only in this test's
          scratch — production data is never touched.
Item R8 — /es and /es/ render the Spanish landing: an index of
          the six Spanish twins, in Spanish, in the shared
          Spanish chrome with the social circle buttons.
Item 19 — /academy-for-business renders the Round 4 facts only:
          team seats + join codes + Best-Practice-only roster,
          employer verify incl. bulk up to 25, certificates
          stated as Sentinel-issued and NOT accredited, and no
          price figure anywhere.
Item 9a — the newsletter double opt-in: signup stores a pending
          record with a HASHED token in
          data/newsletter/subscribers.json (the shared contract
          shape), the confirmation mail carries the raw token in
          a /newsletter/confirm link, confirming flips the record
          to confirmed and clears the hash, and the signup answer
          is identical for new / pending / confirmed addresses.
Item 9c — the newsletter unsubscribe endpoint the generator's
          subscriber edition requires before any real send: the
          address door mails a one-click token link (SHA-256 hash
          at rest, the 9a discipline) only to confirmed
          subscribers and answers identically either way; the
          token door moves the record to state="unsubscribed"
          (the generator addresses confirmed rows only), repeat
          and guessed tokens land on the same calm page, and an
          unsubscribed address that signs up again re-enters
          double opt-in with the old token dead.
Item 13 — the flyer PDF builder: a valid one-page PDF whose QR
          payload is https://sentinelsafeguard.net/scam-check,
          with the flyer's own words extracted from its HTML.
"""
import hashlib
import importlib.util
import json
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
TOOL = SRC / "tools" / "publish_prices.py"

ALL_SERVICES = [
    "Penetration Testing", "Cybersecurity Consulting", "IT Services",
    "Computer & Network Installation", "Security Camera Installation",
    "Access Control Installation", "Data Analysis",
    "Digital Forensics", "Incident Response",
    "Cybersecurity Education", "Account Recovery",
    "Cyber Risk Assessment", "Security Hardening",
    "OS Reinstall (Delete & Reinstall)", "Virus & Malware Removal",
    "Computer Tune-Up & Cleanup",
    "New Computer Setup & Data Transfer", "Home Network & Wi-Fi Setup",
]


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
    (tmp / "config.yaml").write_text(
        "server:\n  port: 8443\n", encoding="utf-8")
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
    tmp = tmp_path_factory.mktemp("sl-estate-program")
    return _load_app(tmp, "sl_app_estate_program")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _main(html):
    return html.split('<main id="main">', 1)[1].split("</main>", 1)[0]


# ------------------------------------------------------------ Item 1
def test_prices_services_set_is_eighteen(app_mod):
    assert [n for n, _, _ in app_mod.PRICES_SERVICES] == ALL_SERVICES


def test_prices_full_book_renders_eighteen_figures(app_mod, monkeypatch,
                                                  tmp_path):
    data = tmp_path / "data"
    data.mkdir(parents=True, exist_ok=True)
    items = [{"name": n, "rateCents": 10000 + i * 100, "unit": "flat",
              "active": True}
             for i, n in enumerate(ALL_SERVICES)]
    (data / "prices.json").write_text(
        json.dumps({"schema": 1, "items": items}), encoding="utf-8")
    monkeypatch.setattr(app_mod, "DATA_DIR", data)
    resp = _client(app_mod).get("/prices")
    assert resp.status_code == 200
    rows = re.findall(r'class="prices-figure">([^<]+)<',
                      _main(resp.text))
    assert len(rows) == 18
    assert all(r.startswith("Starting at $") for r in rows), rows
    assert "By assessment" not in _main(resp.text)


def test_publish_tool_accepts_all_eighteen(tmp_path):
    export = {"schema": 1, "items": [
        {"name": n, "description": "", "rateCents": 5000,
         "unit": "flat", "active": True} for n in ALL_SERVICES]}
    exp = tmp_path / "export.json"
    exp.write_text(json.dumps(export), encoding="utf-8")
    dest = tmp_path / "out" / "prices.json"
    env = dict(__import__("os").environ, SL_PRICES_PATH=str(dest))
    proc = subprocess.run(
        [sys.executable, str(TOOL), str(exp)],
        capture_output=True, text=True, env=env)
    assert proc.returncode == 0, proc.stderr
    assert "unknown service name" not in proc.stderr
    assert "figures in export: 18" in proc.stdout
    published = json.loads(dest.read_text(encoding="utf-8"))
    assert len(published["items"]) == 18


# ----------------------------------------------------------- Item 12
_FIXTURE_REVIEW = {
    "schema": 1,
    "reviews": [{
        "business_name": "Fixture Bakery (test only)",
        "text": "Fixture review text — display-path proof only.",
        "rating": 5, "month_year": "October 2026",
        "published_at": 1761955200,
    }],
}


def test_reviews_fixture_renders(app_mod, monkeypatch, tmp_path):
    f = tmp_path / "reviews.json"
    f.write_text(json.dumps(_FIXTURE_REVIEW), encoding="utf-8")
    monkeypatch.setenv("SENTINEL_LIVE_REVIEWS_FILE", str(f))
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    main = _main(resp.text)
    assert "Fixture Bakery (test only)" in main
    assert "Fixture review text" in main
    assert "★★★★★" in main
    assert "5 out of 5" in main  # the aggregate line


def test_reviews_empty_state_without_fixture(app_mod, monkeypatch,
                                             tmp_path):
    monkeypatch.setenv("SENTINEL_LIVE_REVIEWS_FILE",
                       str(tmp_path / "absent.json"))
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    assert "Reviews will appear here as clients leave them." \
        in _main(resp.text)


# ------------------------------------------------------------ Item R8
def test_es_landing(app_mod):
    client = _client(app_mod)
    for path in ("/es", "/es/"):
        resp = client.get(path)
        assert resp.status_code == 200, path
        main = _main(resp.text)
        for twin in ("/es/servicios", "/es/reservar", "/es/contacto",
                     "/es/servicios/propietarios-y-administradores",
                     "/es/servicios/iglesias",
                     "/es/servicios/consultorios-medicos-pequenos"):
            assert f'href="{twin}"' in main, (path, twin)
        assert "solo con cita previa" in main.lower()
        # GITHUB-EXIT-2026-11-15: github.com left this list
        # with the footer icon (base_es.html included).
        for href in ("https://www.facebook.com/",
                     "https://www.instagram.com/"):
            assert href in resp.text, (path, href)
        assert "https://github.com/" not in resp.text, path


# ----------------------------------------------------------- Item 19
def test_academy_business_page(app_mod):
    resp = _client(app_mod).get("/academy-for-business")
    assert resp.status_code == 200
    main = _main(resp.text)
    flat = re.sub(r"<[^>]+>", " ", main)
    flat = " ".join(flat.split())
    assert "join code" in flat
    assert "Best Practice" in flat
    assert "up to 25" in flat
    assert "not an accredited" in flat
    assert "https://academy.sentinelsafeguard.net/verify/employer" \
        in main
    assert "$" not in main
    assert "Liberty" not in flat


# ------------------------------------------------------------ Item 9a
def test_newsletter_double_opt_in(app_mod, monkeypatch, tmp_path):
    data = tmp_path / "nl-data"
    monkeypatch.setattr(app_mod, "DATA_DIR", data)
    sent = []
    monkeypatch.setattr(
        app_mod, "_kc_send_email",
        lambda to, subject, body, extra_headers=():
        sent.append((to, subject, body)) or True)
    client = _client(app_mod)

    resp = client.post("/api/newsletter/signup",
                       json={"email": "Reader@Example.com"})
    assert resp.status_code == 200 and resp.json() == {"ok": True}
    store = data / "newsletter" / "subscribers.json"
    rows = json.loads(store.read_text(encoding="utf-8"))
    assert len(rows) == 1
    rec = rows[0]
    assert set(rec) == {"email", "state", "token_hash",
                        "created_at", "confirmed_at"}
    assert rec["email"] == "reader@example.com"
    assert rec["state"] == "pending" and rec["confirmed_at"] is None
    assert len(sent) == 1
    m = re.search(r"/newsletter/confirm\?token=([A-Za-z0-9_-]+)",
                  sent[0][2])
    assert m, sent[0][2]
    token = m.group(1)
    assert rec["token_hash"] == hashlib.sha256(
        token.encode()).hexdigest()
    assert token not in store.read_text(encoding="utf-8")

    # bad token: generic invalid page, record untouched
    resp = client.get("/newsletter/confirm?token=nope")
    assert resp.status_code == 200
    assert "not valid" in _main(resp.text)
    rows = json.loads(store.read_text(encoding="utf-8"))
    assert rows[0]["state"] == "pending"

    # real token: confirmed, hash cleared, token single-use
    resp = client.get(f"/newsletter/confirm?token={token}")
    assert resp.status_code == 200
    assert "You are subscribed" in _main(resp.text)
    rows = json.loads(store.read_text(encoding="utf-8"))
    assert rows[0]["state"] == "confirmed"
    assert rows[0]["confirmed_at"]
    assert rows[0]["token_hash"] == ""
    resp = client.get(f"/newsletter/confirm?token={token}")
    assert "not valid" in _main(resp.text)

    # anti-enumeration: confirmed address re-signup — same answer,
    # no second confirmation mail, still exactly one record
    resp = client.post("/api/newsletter/signup",
                       json={"email": "reader@example.com"})
    assert resp.status_code == 200 and resp.json() == {"ok": True}
    assert len(sent) == 1
    rows = json.loads(store.read_text(encoding="utf-8"))
    assert len(rows) == 1 and rows[0]["state"] == "confirmed"

    # malformed address is a plain 400
    resp = client.post("/api/newsletter/signup",
                       json={"email": "not-an-email"})
    assert resp.status_code == 400


def test_newsletter_signup_on_sentinel_news_page(app_mod):
    resp = _client(app_mod).get("/sentinel-news")
    assert resp.status_code == 200
    assert 'id="newsletter-form"' in resp.text
    assert "/static/js/newsletter-signup.js" in resp.text


# ------------------------------------------------------------ Item 9c
def test_newsletter_unsubscribe_flow(app_mod, monkeypatch, tmp_path):
    data = tmp_path / "nl-unsub-data"
    monkeypatch.setattr(app_mod, "DATA_DIR", data)
    sent = []
    monkeypatch.setattr(
        app_mod, "_kc_send_email",
        lambda to, subject, body, extra_headers=():
        sent.append((to, subject, body)) or True)
    client = _client(app_mod)
    store = data / "newsletter" / "subscribers.json"

    def rows():
        return json.loads(store.read_text(encoding="utf-8"))

    def mail_token(idx, path):
        m = re.search(path + r"\?token=([A-Za-z0-9_-]+)",
                      sent[idx][2])
        assert m, sent[idx][2]
        return m.group(1)

    # The rate limiter is one shared in-memory bucket per app
    # instance, and this flow walks more form calls than the
    # bucket holds; it starts each signup leg from a cleared
    # bucket. (Limiter behavior itself is pinned elsewhere.)
    app_mod._hits.clear()

    # one confirmed subscriber, one still pending
    resp = client.post("/api/newsletter/signup",
                       json={"email": "reader@example.com"})
    assert resp.json() == {"ok": True}
    confirm = mail_token(0, "/newsletter/confirm")
    resp = client.get(f"/newsletter/confirm?token={confirm}")
    assert "You are subscribed" in _main(resp.text)
    resp = client.post("/api/newsletter/signup",
                       json={"email": "pal@example.com"})
    assert resp.json() == {"ok": True}
    assert len(sent) == 2

    # the page carries the address form + script, and the news
    # page links to it
    resp = client.get("/newsletter/unsubscribe")
    assert resp.status_code == 200
    assert 'id="nl-unsub-form"' in resp.text
    assert "/static/js/newsletter-unsubscribe.js" in resp.text
    resp = client.get("/sentinel-news")
    assert 'href="/newsletter/unsubscribe"' in resp.text

    # address door: a confirmed address is mailed the token
    # link (hash at rest, plaintext only in the mail); the
    # answer is identical for unknown, pending, and malformed
    # addresses, and none of those sends mail
    resp = client.post("/newsletter/unsubscribe",
                       json={"email": "Reader@Example.com"})
    assert resp.status_code == 200 and resp.json() == {"ok": True}
    assert len(sent) == 3
    assert sent[2][0] == "reader@example.com"
    token = mail_token(2, "/newsletter/unsubscribe")
    rec = rows()[0]
    assert rec["state"] == "confirmed"
    assert rec["unsub_token_hash"] == hashlib.sha256(
        token.encode()).hexdigest()
    assert token not in store.read_text(encoding="utf-8")
    for probe in ("ghost@example.com", "pal@example.com",
                  "not-an-email"):
        resp = client.post("/newsletter/unsubscribe",
                           json={"email": probe})
        assert resp.status_code == 200
        assert resp.json() == {"ok": True}
    assert len(sent) == 3

    # token door: the click unsubscribes; a repeat click and a
    # guessed token land on the same calm page
    resp = client.get(f"/newsletter/unsubscribe?token={token}")
    assert resp.status_code == 200
    assert "You are unsubscribed" in _main(resp.text)
    rec = rows()[0]
    assert rec["state"] == "unsubscribed" and rec["unsubscribed_at"]
    resp = client.get(f"/newsletter/unsubscribe?token={token}")
    assert "You are unsubscribed" in _main(resp.text)
    assert rows()[0]["state"] == "unsubscribed"
    resp = client.get("/newsletter/unsubscribe?token=guessed")
    assert resp.status_code == 200
    assert "You are unsubscribed" in _main(resp.text)

    # signing up again re-enters double opt-in: the row resets
    # to pending, the unsubscribe token dies with the old
    # subscription, and it cannot touch the new one
    app_mod._hits.clear()
    resp = client.post("/api/newsletter/signup",
                       json={"email": "reader@example.com"})
    assert resp.json() == {"ok": True}
    assert len(sent) == 4
    rec = rows()[0]
    assert rec["state"] == "pending"
    assert "unsub_token_hash" not in rec
    confirm2 = mail_token(3, "/newsletter/confirm")
    resp = client.get(f"/newsletter/confirm?token={confirm2}")
    assert "You are subscribed" in _main(resp.text)
    resp = client.get(f"/newsletter/unsubscribe?token={token}")
    assert rows()[0]["state"] == "confirmed"

    # RFC 8058 shapes: a token form POST unsubscribes with a
    # machine answer; a bare one-click body is a calm no-op
    resp = client.post("/newsletter/unsubscribe",
                       json={"email": "reader@example.com"})
    assert len(sent) == 5
    token2 = mail_token(4, "/newsletter/unsubscribe")
    resp = client.post("/newsletter/unsubscribe",
                       data={"token": token2})
    assert resp.status_code == 200 and resp.json() == {"ok": True}
    assert rows()[0]["state"] == "unsubscribed"
    resp = client.post("/newsletter/unsubscribe",
                       data={"List-Unsubscribe": "One-Click"})
    assert resp.status_code == 200 and resp.json() == {"ok": True}

    # the classic form post answers with the check-your-email
    # page, identically for a subscribed and an unknown address
    app_mod._hits.clear()
    resp = client.post("/api/newsletter/signup",
                       json={"email": "reader@example.com"})
    assert resp.json() == {"ok": True}
    confirm3 = mail_token(5, "/newsletter/confirm")
    client.get(f"/newsletter/confirm?token={confirm3}")
    assert rows()[0]["state"] == "confirmed"
    resp = client.post("/newsletter/unsubscribe",
                       data={"email": "reader@example.com"})
    assert resp.status_code == 200
    assert "Check your email" in _main(resp.text)
    assert len(sent) == 7
    resp = client.post("/newsletter/unsubscribe",
                       data={"email": "ghost@example.com"})
    assert resp.status_code == 200
    assert "Check your email" in _main(resp.text)
    assert len(sent) == 7


# ----------------------------------------------------------- Item 13
def test_flyer_pdf_builder():
    spec = importlib.util.spec_from_file_location(
        "flyer_pdf", SRC / "tools" / "r3" / "flyer_pdf.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    assert mod.QR_PAYLOAD == "https://sentinelsafeguard.net/scam-check"
    lines = mod.flyer_lines(
        '<article class="flyer-poster" data-edition="empty">'
        "<p>Sentinel Safeguard LLC</p><h1>KC Scam Alerts</h1>"
        "<p>November 2026</p><h2>No scams reported</h2></article>")
    assert lines[0] == "Sentinel Safeguard LLC"
    assert "No scams reported" in lines
    pdf = mod.build_pdf(lines)
    assert pdf.startswith(b"%PDF-1.4")
    assert len(pdf) > 4000
    matrix = mod._qr_matrix_build(mod.QR_PAYLOAD)
    assert len(matrix) >= 21 and all(len(r) == len(matrix)
                                     for r in matrix)
