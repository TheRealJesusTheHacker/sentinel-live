"""GROWTH-2026-11-07 (Lane SITE-A): scorecard + estimator +
/precios decision + site ES copy backlog.

Item 1 — KC Business Security Scorecard (EN + ES):
  * grade math is the pinned rule: percent of the maximum,
    bands 90/75/60/40 -> A/B/C/D/F;
  * the top three fixes derive from THE ANSWERS: weakest
    areas first (canonical order breaks ties), each area
    contributing the fix of its weakest answer;
  * the email gate calls BOTH doors — the newsletter double
    opt-in (a PENDING record + a confirmation email through
    the existing machinery; never a faked confirmed state)
    and the Pipeline lead (a ticket row in the intake shape
    with category "Security scorecard" and the structured
    lines). Mail is mocked at the _kc_send_email boundary:
    no real sends, and the ticket store is the test's own.

Item 2 — ballpark estimator + /precios end state (a):
  * estimator figures come from the SAME published-prices
    machinery as the list (a prices.json fixture), the math
    is rate x qty with the stated 50% planning cushion, and
    the static list renders fully with no JS;
  * /precios is a real Spanish page; the ES nav Prices entry
    points at it (the canonical pin moved with the change —
    see test_nav_consistency.py).

Item S4 — ES copy sets:
  (i) open-times copy on /es/reservar, from _booking_slots
      rendered in Spanish;
  (ii) the 5 DEFCON level names in ES;
  (iii) the 8 form-feedback strings (book + contact) in ES;
  (v) the /es/confianza body — the legitimacy facts faithful,
      the hard rails intact.
"""
import importlib.util
import json
import shutil
import sqlite3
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
def gapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-growth-a")
    mod = _load_app(tmp, "sl_app_growth_a",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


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


def _worst_answers(mod):
    out = {}
    for q in mod.SCORECARD_QUESTIONS:
        pts = [o[2] for o in q[4]]
        out[q[0]] = pts.index(min(pts))
    return out


# ------------------------------------------------------- grade math
def test_grade_all_best_is_100_a(gapp):
    r = gapp._scorecard_grade(_best_answers(gapp))
    assert r["score_pct"] == 100
    assert r["grade"] == "A"
    assert all(a["pct"] == 100 for a in r["areas"])


def test_grade_all_worst_is_0_f(gapp):
    r = gapp._scorecard_grade(_worst_answers(gapp))
    assert r["score_pct"] == 0
    assert r["grade"] == "F"


def test_grade_bands(gapp):
    # 16 of 20 points = 80% -> B; passwords zeroed, rest best.
    answers = _best_answers(gapp)
    for q in gapp.SCORECARD_QUESTIONS:
        if q[1] == "passwords":
            pts = [o[2] for o in q[4]]
            answers[q[0]] = pts.index(min(pts))
    r = gapp._scorecard_grade(answers)
    assert r["score_pct"] == 80
    assert r["grade"] == "B"


def test_top3_fixes_derive_from_weakest_areas(gapp):
    answers = _best_answers(gapp)
    for q in gapp.SCORECARD_QUESTIONS:
        if q[1] == "passwords":
            pts = [o[2] for o in q[4]]
            answers[q[0]] = pts.index(min(pts))
    r = gapp._scorecard_grade(answers)
    areas = [f["area"] for f in r["top_fixes"]]
    # Weakest area first; the two remaining slots go to the
    # next areas in canonical order (all tied at 100%).
    assert areas == ["passwords", "backups", "updates"]
    # The passwords fix is the FIRST question's (both answers
    # are weakest; question order breaks the tie).
    assert r["top_fixes"][0]["question_id"] == "pw_mfa"
    assert "MFA" in r["top_fixes"][0]["fix_en"]


def test_top3_fixes_change_with_answers(gapp):
    # A different weakness profile yields different fixes —
    # the derivation is from the answers, not a fixed list.
    answers = _best_answers(gapp)
    for q in gapp.SCORECARD_QUESTIONS:
        if q[1] in ("wifi", "backups"):
            pts = [o[2] for o in q[4]]
            answers[q[0]] = pts.index(min(pts))
    r = gapp._scorecard_grade(answers)
    assert [f["area"] for f in r["top_fixes"]][:2] == [
        "backups", "wifi"]


# --------------------------------------------------------- the pages
def test_scorecard_pages_render_en_and_es(gapp):
    with _client(gapp) as client:
        en = client.get("/security-scorecard")
        es = client.get("/es/evaluacion-de-seguridad")
    assert en.status_code == 200
    assert es.status_code == 200
    def _esc(s):
        return s.replace("&", "&amp;").replace("'", "&#39;")
    for q in gapp.SCORECARD_QUESTIONS:
        assert _esc(q[2]) in en.text, q[0]
        assert _esc(q[3]) in es.text, q[0]
    assert 'id="scorecard-form"' in en.text
    assert 'data-lang="en"' in en.text
    assert 'data-lang="es"' in es.text
    assert "/static/js/scorecard.js" in en.text
    assert "/static/js/scorecard.js" in es.text
    # The gate copy states the double opt-in honestly.
    assert "double opt-in" in en.text
    assert "doble confirmación" in es.text
    # No invented statistics anywhere on either page.
    for bad in ("% of businesses", "% de los negocios",
                "most businesses", "la mayoría de los negocios"):
        assert bad not in en.text
        assert bad not in es.text


# ----------------------------------------------------- the email gate
def test_scorecard_post_runs_both_doors(gapp, monkeypatch):
    sent = []

    def fake_send(to, subject, body, **kw):
        sent.append((to, subject, body))
        return True

    monkeypatch.setattr(gapp, "_kc_send_email", fake_send)
    data_dir = Path(gapp.DATA_DIR)
    monkeypatch.setattr(gapp, "DATA_DIR", data_dir)
    before = len(_tickets(gapp, gapp.SCORECARD_CATEGORY))
    payload = {"answers": _best_answers(gapp),
               "email": "owner@bakery.example",
               "name": "Jo Pine", "business": "Pine Bakery LLC",
               "lang": "en", "website": ""}
    with _client(gapp) as client:
        r = client.post("/api/scorecard", json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["ok"] is True
    assert body["grade"] == "A" and body["score_pct"] == 100
    assert len(body["areas"]) == 6
    assert len(body["top_fixes"]) == 3
    # Door (b): the Pipeline lead — one ticket row, intake
    # shape, the scorecard category, structured lines.
    rows = _tickets(gapp, gapp.SCORECARD_CATEGORY)
    assert len(rows) == before + 1
    row = rows[-1]
    assert row["email"] == "owner@bakery.example"
    assert "Score: 100% (grade A)" in row["message"]
    assert "Top three fixes from their answers:" in row["message"]
    assert "pw_mfa:" in row["message"]
    # Door (a): the newsletter double opt-in — a PENDING
    # record (never faked as confirmed) and one confirmation
    # email through the existing machinery.
    subs = json.loads((data_dir / "newsletter" /
                       "subscribers.json").read_text(
                           encoding="utf-8"))
    rec = [s for s in subs if s["email"] == "owner@bakery.example"]
    assert len(rec) == 1
    assert rec[0]["state"] == "pending"
    assert rec[0]["confirmed_at"] is None
    confirm_mail = [m for m in sent
                    if m[0] == "owner@bakery.example"
                    and "/newsletter/confirm?token=" in m[2]]
    assert len(confirm_mail) == 1


def test_scorecard_post_spanish_result(gapp, monkeypatch):
    monkeypatch.setattr(gapp, "_kc_send_email",
                        lambda *a, **kw: True)
    payload = {"answers": _worst_answers(gapp),
               "email": "duena@tienda.example", "lang": "es",
               "website": ""}
    with _client(gapp) as client:
        r = client.post("/api/scorecard", json=payload)
    assert r.status_code == 200, r.text
    body = r.json()
    assert body["grade"] == "F" and body["score_pct"] == 0
    assert body["areas"][0]["name"] == \
        "Contraseñas e inicios de sesión"
    assert all(f["fix"] for f in body["top_fixes"])


def test_scorecard_post_rejects_incomplete(gapp, monkeypatch):
    monkeypatch.setattr(gapp, "_kc_send_email",
                        lambda *a, **kw: True)
    before = len(_tickets(gapp, gapp.SCORECARD_CATEGORY))
    answers = _best_answers(gapp)
    del answers["wf_router"]
    with _client(gapp) as client:
        r = client.post("/api/scorecard", json={
            "answers": answers, "email": "x@y.example",
            "website": ""})
    assert r.status_code == 400
    assert len(_tickets(gapp, gapp.SCORECARD_CATEGORY)) == before


def test_scorecard_honeypot_stores_nothing(gapp):
    before = len(_tickets(gapp, gapp.SCORECARD_CATEGORY))
    with _client(gapp) as client:
        r = client.post("/api/scorecard", json={
            "answers": _best_answers(gapp),
            "email": "bot@spam.example", "website": "http://x"})
    assert r.status_code == 200
    assert len(_tickets(gapp, gapp.SCORECARD_CATEGORY)) == before


# ------------------------------------------------------------ estimator
def _write_prices(mod, monkeypatch, tmp_path, payload):
    data = tmp_path / "growth-data"
    data.mkdir(exist_ok=True)
    (data / "prices.json").write_text(
        json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(mod, "DATA_DIR", data)
    return data


FIXTURE = {"schema": 1, "items": [
    {"name": "Security Camera Installation", "rateCents": 20000,
     "unit": "camera", "active": True},
    {"name": "IT Services", "rateCents": 15000,
     "unit": "hour", "active": True},
    {"name": "Data Analysis", "rateCents": 50000,
     "unit": "flat", "active": True},
    {"name": "Not A Prices Row", "rateCents": 100,
     "unit": "", "active": True},
    {"name": "Incident Response", "rateCents": 90000,
     "unit": "", "active": False}]}


def test_estimator_math_matches_rule(gapp):
    assert gapp._estimator_estimate(20000, 4) == (80000, 120000)
    assert gapp._estimator_estimate(15000, 1) == (15000, 22500)
    assert gapp.ESTIMATOR_CUSHION_PCT == 50


def test_estimator_view_uses_published_source(gapp, monkeypatch,
                                              tmp_path):
    _write_prices(gapp, monkeypatch, tmp_path, FIXTURE)
    rows = gapp._estimator_view()
    names = [r["name"] for r in rows]
    # Only published, active, prices-page rows — in page order.
    assert names == ["IT Services",
                     "Security Camera Installation",
                     "Data Analysis"]
    cam = [r for r in rows
           if r["name"] == "Security Camera Installation"][0]
    assert cam["rateCents"] == 20000 and cam["unit"] == "camera"
    assert cam["figure"] == "Starting at $200 / camera"


def test_prices_and_precios_render_estimator_and_list(
        gapp, monkeypatch, tmp_path):
    _write_prices(gapp, monkeypatch, tmp_path, FIXTURE)
    with _client(gapp) as client:
        en = client.get("/prices")
        es = client.get("/precios")
    for page in (en, es):
        assert page.status_code == 200
        # The estimator is fed by the rendered data attributes
        # (no figures in the JS file itself).
        assert 'id="est-service"' in page.text
        assert 'data-rate="20000"' in page.text
        assert 'data-unit="camera"' in page.text
        assert "/static/js/estimator.js" in page.text
    js = (SRC / "static" / "js" / "estimator.js").read_text(
        encoding="utf-8")
    assert "20000" not in js and "15000" not in js
    # The static list itself (the no-JS surface) carries the
    # published figure on both pages.
    assert "Starting at $200 / camera" in en.text
    assert "Starting at $200 / camera" in es.text
    assert "Tras evaluación" in es.text  # unpublished rows, ES


def test_precios_end_state_no_figures(gapp, monkeypatch, tmp_path):
    monkeypatch.setattr(gapp, "DATA_DIR", tmp_path / "empty-a")
    with _client(gapp) as client:
        es = client.get("/precios")
    assert es.status_code == 200
    assert "Tras evaluación" in es.text
    # With nothing published, the estimator says so honestly
    # instead of inventing figures.
    assert 'id="est-service"' not in es.text
    assert "no hay nada honesto" in es.text
    # /precios is the ES twin of /prices in the switcher map.
    assert gapp._ES_COUNTERPARTS["/prices"] == "/precios"
    assert gapp._lang_paths("/precios") == ("/prices", "/precios")


# ------------------------------------------------------------ S4 copies
def test_s4_defcon_names_es(gapp):
    assert gapp._CYBER_DEFCON_NAMES_ES == {
        5: "RUTINA", 4: "VIGILANCIA", 3: "ELEVADO",
        2: "ALTO", 1: "GRAVE"}
    assert set(gapp._CYBER_DEFCON_NAMES_ES) == \
        set(gapp._CYBER_DEFCON_NAMES)
    cur = gapp._defcon_es({"defcon": 3, "name": "ELEVATED",
                           "score": 5}, gapp._CYBER_DEFCON_NAMES_ES)
    assert cur["name"] == "ELEVADO" and cur["defcon"] == 3
    base_es = (SRC / "templates" / "base_es.html").read_text(
        encoding="utf-8")
    assert "cyber_defcon_es" in base_es
    assert "geo_defcon_es" in base_es


def test_s4_open_times_es(gapp, monkeypatch):
    now = datetime(2026, 11, 9, 9, 0, tzinfo=CHICAGO)  # a Monday
    gen_ms = int(now.timestamp() * 1000)
    monkeypatch.setattr(
        gapp, "_load_booking_availability",
        lambda now_ms=None: {"busy": [], "stale": False,
                             "generated_ms": gen_ms})
    slots = gapp._booking_slots(now=now, lang="es")
    assert slots["available"] is True
    assert slots["days"][0]["weekday"] == "Lunes"
    assert slots["days"][0]["date_long"] == "9 de noviembre de 2026"
    en = gapp._booking_slots(now=now)
    assert en["days"][0]["weekday"] == "Monday"
    with _client(gapp) as client:
        r = client.get("/es/reservar")
    assert r.status_code == 200
    assert 'id="open-times"' in r.text
    assert "Horarios libres esta semana" in r.text


def test_s4_form_feedback_strings_es_present():
    book = (SRC / "static" / "js" / "book.js").read_text(
        encoding="utf-8")
    contact = (SRC / "static" / "js" / "contact.js").read_text(
        encoding="utf-8")
    # English originals unchanged.
    for s in ("Got it — your appointment request is in",
              "That did not go through."):
        assert s in book
    for s in ("Got it — your message is in",
              "That did not go through."):
        assert s in contact
    # The 8-string set's Spanish twins (4 per form).
    for s in ("Enviando…", "Listo: tu solicitud de cita está dentro",
              "Esto es una solicitud, no una cita confirmada",
              "Eso no se envió."):
        assert s in book, s
    for s in ("Enviando…", "Listo: tu mensaje está dentro",
              "Algo salió mal al enviar eso.",
              "Eso no se envió."):
        assert s in contact, s


def test_s4_es_trust_body(gapp):
    with _client(gapp) as client:
        r = client.get("/es/confianza")
    assert r.status_code == 200
    # The legitimacy facts, faithful to the EN /trust original.
    assert "LC014522598" in r.text
    assert "28 de enero de 2024" in r.text
    assert "31 de diciembre de 2026" in r.text
    assert "SENTINEL SAFEGUARD LLC" in r.text
    assert "sentinel@sentinelsafeguard.net" in r.text
    # Hard rails: the page states what is deliberately NOT
    # published, and makes no insurance or client claims.
    assert "Lo que deliberadamente no está en" in r.text
    assert "números de identificación fiscal" in r.text
    # No insurance claim of any kind (the EN original has none).
    assert "insurance" not in r.text
    assert "póliza" not in r.text
    assert "Carta" in r.text
    assert gapp._ES_COUNTERPARTS["/trust"] == "/es/confianza"


def test_scorecard_routes_in_sitemap(gapp):
    for path in ("/security-scorecard",
                 "/es/evaluacion-de-seguridad",
                 "/precios", "/es/confianza"):
        assert path in gapp._SITEMAP_PATHS, path
