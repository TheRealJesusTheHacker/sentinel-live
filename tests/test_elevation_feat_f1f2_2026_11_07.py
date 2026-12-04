"""ELEVATION-2026-11-07 (Lane FEAT-F1F2): estimator -> booking
prefill (F1) + scorecard re-check (F2), EN + ES.

F1 — deep-link state only (?svc=<slug>&qty=<n>): the booking
pages validate slugs against the price-book vocabulary
(unknown ids ignored silently), RECOMPUTE the ballpark from
the published prices server-side (a figure in the URL is
never trusted), and generate the note text themselves. A
malformed link degrades to the plain booking page. No server
storage, no cookies, no new tables.

F2 — the re-check memory is ON-DEVICE (localStorage), the
lane's recorded mechanism choice: zero new server state, no
token surface, no lookup by email; the page copy says plainly
the previous score is stored only in this browser. Pins: the
previous block + honest copy on both pages, the defensive
client read (range/grade/date validation), and the server
gate semantics for a returning lead — a re-check by an
already-CONFIRMED newsletter subscriber files a fresh lead
but sends NO new double opt-in confirmation email (the
existing _newsletter_subscribe machinery's own semantics).
Mail is mocked at _kc_send_email; no real sends.
"""
import importlib.util
import json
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
def eapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-elev-f1f2")
    mod = _load_app(tmp, "sl_app_elev_f1f2",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


FIXTURE = {"schema": 1, "items": [
    {"name": "Security Camera Installation", "rateCents": 20000,
     "unit": "camera", "active": True},
    {"name": "IT Services", "rateCents": 15000,
     "unit": "hour", "active": True}]}


def _write_prices(mod, monkeypatch, tmp_path):
    data = tmp_path / "elev-data"
    data.mkdir(exist_ok=True)
    (data / "prices.json").write_text(
        json.dumps(FIXTURE), encoding="utf-8")
    monkeypatch.setattr(mod, "DATA_DIR", data)
    return data


class _QP:
    """Minimal query-params stand-in for the pure helper."""
    def __init__(self, pairs):
        self._pairs = pairs

    def get_list(self, key):
        return [v for k, v in self._pairs if k == key]

    def get(self, key, default=None):
        for k, v in self._pairs:
            if k == key:
                return v
        return default


# ------------------------------------------------------------ F1 helper
def test_f1_slugs_roundtrip(eapp):
    for name, _p, _f in eapp.PRICES_SERVICES:
        slug = eapp._service_slug(name)
        assert eapp.ESTIMATOR_PREFILL_BY_SLUG[slug] == name
    assert eapp._service_slug(
        "Security Camera Installation") == \
        "security-camera-installation"


def test_f1_prefill_recomputes_from_published(eapp, monkeypatch,
                                              tmp_path):
    _write_prices(eapp, monkeypatch, tmp_path)
    pf = eapp._estimator_prefill(
        _QP([("svc", "security-camera-installation"),
             ("qty", "4")]), "en")
    assert pf["services"] == ["Security Camera Installation"]
    # 4 x $200 = $800 low, +50% cushion = $1,200 high.
    assert pf["note"] == (
        "Estimator ballpark: $800–$1,200 for Security Camera "
        "Installation — final quote after assessment.")
    assert pf["book_service"] == "Security installs"
    assert pf["intake_service"] == "Security Camera Installation"


def test_f1_prefill_spanish_note(eapp, monkeypatch, tmp_path):
    _write_prices(eapp, monkeypatch, tmp_path)
    pf = eapp._estimator_prefill(
        _QP([("svc", "security-camera-installation"),
             ("qty", "4")]), "es")
    assert pf["note"] == (
        "Estimación del estimador: entre $800 y $1,200 para "
        "Security Camera Installation — la cotización final "
        "viene tras la evaluación.")


def test_f1_prefill_multi_and_unknown_ignored(eapp, monkeypatch,
                                              tmp_path):
    _write_prices(eapp, monkeypatch, tmp_path)
    pf = eapp._estimator_prefill(
        _QP([("svc", "it-services,bogus-id,"
                     "security-camera-installation"),
             ("qty", "1")]), "en")
    assert pf["services"] == ["IT Services",
                              "Security Camera Installation"]
    # Two different booking categories -> no dropdown guess.
    assert pf["book_service"] == ""
    assert pf["note"].startswith("Estimator ballpark: $350–$525")
    # Unknown-only and garbage degrade to no prefill at all.
    assert eapp._estimator_prefill(
        _QP([("svc", "bogus")]), "en") is None
    assert eapp._estimator_prefill(_QP([]), "en") is None
    assert eapp._estimator_prefill(
        _QP([("svc", "%ZZ,,,"), ("qty", "abc")]), "en") is None


def test_f1_prefill_qty_defensive(eapp, monkeypatch, tmp_path):
    _write_prices(eapp, monkeypatch, tmp_path)
    for bad in ("abc", "", "-5", "0"):
        pf = eapp._estimator_prefill(
            _QP([("svc", "it-services"), ("qty", bad)]), "en")
        assert pf["qty"] == 1, bad
    pf = eapp._estimator_prefill(
        _QP([("svc", "it-services"), ("qty", "100000")]), "en")
    assert pf["qty"] == 999


def test_f1_prefill_unpublished_service_no_figures(
        eapp, monkeypatch, tmp_path):
    # A valid service with NO published figure: the note names
    # it but invents no range.
    monkeypatch.setattr(eapp, "DATA_DIR", tmp_path / "empty-f1")
    pf = eapp._estimator_prefill(
        _QP([("svc", "data-analysis")]), "en")
    assert pf["priced"] is False
    assert pf["note"] == (
        "Estimator selection: Data Analysis — final quote "
        "after assessment.")
    assert "$" not in pf["note"]


# ------------------------------------------------------------ F1 pages
def test_f1_book_prefill_renders(eapp, monkeypatch, tmp_path):
    _write_prices(eapp, monkeypatch, tmp_path)
    with _client(eapp) as client:
        r = client.get(
            "/book?svc=security-camera-installation&qty=4")
    assert r.status_code == 200
    assert 'id="est-prefill"' in r.text
    assert "From the price estimator" in r.text
    assert "Security Camera Installation" in r.text
    # The note rides in the details field, verbatim.
    assert ("Estimator ballpark: $800–$1,200 for Security "
            "Camera Installation — final quote after "
            "assessment.") in r.text
    # The booking dropdown is pre-selected to the category.
    assert ('<option selected>Security installs</option>'
            in r.text)


def test_f1_book_plain_and_malformed_render_plain(
        eapp, monkeypatch, tmp_path):
    _write_prices(eapp, monkeypatch, tmp_path)
    with _client(eapp) as client:
        plain = client.get("/book")
        unknown = client.get("/book?svc=not-a-service")
        garbage = client.get("/book?svc=%ZZ&qty=abc")
    for page in (plain, unknown, garbage):
        assert page.status_code == 200
        assert 'id="est-prefill"' not in page.text
        assert "Estimator ballpark:" not in page.text


def test_f1_es_book_prefill_parity(eapp, monkeypatch, tmp_path):
    _write_prices(eapp, monkeypatch, tmp_path)
    with _client(eapp) as client:
        r = client.get(
            "/es/reservar?svc=security-camera-installation"
            "&qty=4")
        plain = client.get("/es/reservar")
    assert r.status_code == 200
    assert 'id="est-prefill"' in r.text
    assert "Del estimador de precios" in r.text
    assert ("Estimación del estimador: entre $800 y $1,200 "
            "para Security Camera Installation") in r.text
    assert ('value="Security installs" selected'
            in r.text)
    assert 'id="est-prefill"' not in plain.text


def test_f1_intake_wizard_prefill(eapp, monkeypatch, tmp_path):
    _write_prices(eapp, monkeypatch, tmp_path)
    with _client(eapp) as client:
        r = client.get("/start-a-project?svc=it-services&qty=2")
    assert r.status_code == 200
    assert 'id="est-prefill"' in r.text
    assert "<option selected>IT Services</option>" in r.text
    assert ("Estimator ballpark: $300–$450 for IT Services"
            in r.text)


def test_f1_estimator_link_carry(eapp, monkeypatch, tmp_path):
    _write_prices(eapp, monkeypatch, tmp_path)
    with _client(eapp) as client:
        en = client.get("/prices")
        es = client.get("/precios")
    assert 'data-slug="security-camera-installation"' in en.text
    assert 'id="est-book-link"' in en.text
    assert 'id="est-book-link"' in es.text
    js = (SRC / "static" / "js" / "estimator.js").read_text(
        encoding="utf-8")
    # The link is built from slug + qty only — no figures, and
    # the ES flow targets the ES booking path.
    assert "?svc=" in js and "&qty=" in js
    assert "/es/reservar" in js and "'/book'" in js
    assert "20000" not in js and "15000" not in js


# ------------------------------------------------------------ F2 client
def test_f2_previous_block_and_honest_copy_both_pages(eapp):
    with _client(eapp) as client:
        en = client.get("/security-scorecard")
        es = client.get("/es/evaluacion-de-seguridad")
    assert en.status_code == 200 and es.status_code == 200
    for page in (en, es):
        assert 'id="sc-prev"' in page.text
        assert 'id="sc-prev-text"' in page.text
        assert 'id="sc-prev-delta"' in page.text
    assert "Your previous check" in en.text
    assert "Tu evaluación anterior" in es.text
    # The honesty line: stored ONLY in this browser, not on
    # Sentinel's servers — stated on both pages.
    assert "stored only in this browser" in en.text
    assert "se guarda solo en" in es.text
    assert "este navegador" in es.text


def test_f2_client_memory_is_defensive_and_bilingual():
    js = (SRC / "static" / "js" / "scorecard.js").read_text(
        encoding="utf-8")
    assert "ssg-scorecard-history-v1" in js
    assert "localStorage" in js
    # Defensive read: JSON parse guarded, range + grade +
    # date all validated before anything renders.
    assert "pct<0||pct>100" in js
    assert "'ABCDF'" in js
    assert "isNaN(d.getTime())" in js
    # The previous run is read BEFORE the new one overwrites.
    assert js.index("showPrev(readPrev()") < \
        js.index("saveRun(r.data.score_pct")
    # Delta framing in both languages — progress language, no
    # shaming, no benchmark claims.
    for s in ("points higher than last time",
              "points lower than last time",
              "puntos más que la vez anterior",
              "puntos menos que la vez anterior"):
        assert s in js, s
    for bad in ("behind other", "average business",
                "peor que otros", "negocio promedio"):
        assert bad not in js


# ------------------------------------------------------------ F2 server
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


def _best_answers(mod):
    out = {}
    for q in mod.SCORECARD_QUESTIONS:
        pts = [o[2] for o in q[4]]
        out[q[0]] = pts.index(max(pts))
    return out


def test_f2_recheck_confirmed_lead_no_second_optin(
        eapp, monkeypatch, tmp_path):
    sent = []

    def fake_send(to, subject, body, **kw):
        sent.append((to, subject, body))
        return True

    monkeypatch.setattr(eapp, "_kc_send_email", fake_send)
    data = _write_prices(eapp, monkeypatch, tmp_path)
    payload = {"answers": _best_answers(eapp),
               "email": "recheck@bakery.example",
               "name": "Jo Pine", "business": "Pine Bakery LLC",
               "lang": "en", "website": ""}
    with _client(eapp) as client:
        r1 = client.post("/api/scorecard", json=payload)
    assert r1.status_code == 200, r1.text
    # First run: the response carries no previous-score data —
    # the server keeps none (the memory is on-device).
    assert "previous" not in r1.json()
    confirms = [m for m in sent
                if "/newsletter/confirm?token=" in m[2]]
    assert len(confirms) == 1
    leads1 = len(_tickets(eapp, eapp.SCORECARD_CATEGORY))
    # The visitor clicks the confirmation link (simulated at
    # the store, the way the confirm route leaves it).
    subs_path = data / "newsletter" / "subscribers.json"
    subs = json.loads(subs_path.read_text(encoding="utf-8"))
    for rec in subs:
        if rec["email"] == "recheck@bakery.example":
            rec["state"] = "confirmed"
            rec["token_hash"] = ""
    subs_path.write_text(json.dumps(subs), encoding="utf-8")
    # The re-check: a fresh lead is filed, the grade is
    # recomputed server-side — and NO fresh double opt-in
    # email goes out for an already-confirmed address.
    sent.clear()
    with _client(eapp) as client:
        r2 = client.post("/api/scorecard", json=payload)
    assert r2.status_code == 200, r2.text
    assert r2.json()["grade"] == "A"
    assert len(_tickets(eapp, eapp.SCORECARD_CATEGORY)) == \
        leads1 + 1
    assert [m for m in sent
            if "/newsletter/confirm?token=" in m[2]] == []
    subs = json.loads(subs_path.read_text(encoding="utf-8"))
    rec = [s for s in subs
           if s["email"] == "recheck@bakery.example"]
    assert len(rec) == 1 and rec[0]["state"] == "confirmed"
