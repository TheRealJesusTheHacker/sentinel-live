"""SWEEP2-C1 velocity caps (bug-sweeps-x10 sweep2 §C; WITHOUT-ME
audit 2026-11-15 §2.9 — spec APPROVED) on POST /api/intake:

  (1) cross-IP per-email cap: the same normalized email
      (lower(trim(email)) — the pipeline's own dedupe
      normalization) may file at most 3 intakes per Chicago day,
      counted from the durable tickets table across ALL source
      IPs; the 4th is dropped SILENTLY ({"ok": true}, nothing
      stored — the honeypot's no-oracle discipline);
  (2) a global daily ceiling (50 stored intakes per Chicago
      day) that fails SOFT to the contact copy instead of
      storing: a 429 whose detail tells the visitor to contact
      Sentinel directly (the wizard's error path appends the
      standing email/phone copy);
  (3) a dedicated per-IP rate bucket for the intake, separate
      from the shared form bucket: exhausting either bucket
      leaves the other untouched.

Counts are category-scoped ('Intake wizard' rows only) and
day-scoped (yesterday's rows never count toward today).
"""
import importlib.util
import shutil
import sqlite3
import sys
from datetime import datetime, timedelta, timezone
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
def vapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-intake-velocity")
    mod = _load_app(tmp, "sl_app_intake_velocity",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    import asyncio
    asyncio.run(mod.init_db())
    return mod


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


def _payload(**kw):
    body = {"name": "Jo Pine", "email": "jo@example.invalid",
            "phone": "816-555-0100", "business": "Pine Bakery LLC",
            "service": "Penetration Testing",
            "business_size": "2–10 people",
            "urgency": "This month",
            "details": "Two registers and a back-office PC."}
    body.update(kw)
    return body


def _post_intake(client, ip, **kw):
    return client.post("/api/intake", json=_payload(**kw),
                       headers={"CF-Connecting-IP": ip})


def _post_contact(client, ip, n):
    return client.post(
        "/api/contact",
        json={"name": "Jo Pine", "email": f"cm{n}@example.invalid",
              "message": "Hello — question about services."},
        headers={"CF-Connecting-IP": ip})


def _rows(mod, category="Intake wizard"):
    conn = sqlite3.connect(mod.DB_PATH, timeout=5)
    conn.row_factory = sqlite3.Row
    try:
        return [dict(r) for r in conn.execute(
            "SELECT * FROM tickets WHERE category=? ORDER BY id",
            (category,)).fetchall()]
    finally:
        conn.close()


def _seed(mod, email, created_at, category="Intake wizard", n=1):
    conn = sqlite3.connect(mod.DB_PATH, timeout=5)
    try:
        for _ in range(n):
            conn.execute(
                "INSERT INTO tickets(created_at,name,email,phone,"
                "category,priority,subject,message,ip) "
                "VALUES(?,?,?,?,?,?,?,?,?)",
                (created_at, "Seed Row", email, "", category,
                 "Normal", "seed", "seed", "192.0.2.1"))
        conn.commit()
    finally:
        conn.close()


def _today_bounds(mod):
    return mod._intake_day_bounds()


def _yesterday_iso(mod):
    start, _end = _today_bounds(mod)
    dt = datetime.fromisoformat(start) - timedelta(hours=1)
    return dt.astimezone(timezone.utc).isoformat(timespec="seconds")


def _today_count(mod):
    start, end = _today_bounds(mod)
    return sum(1 for r in _rows(mod)
               if start <= r["created_at"] < end)


# ------------------------------------------------------------ pins
def test_constants_pin_the_spec(vapp):
    # (1) is the audit's number verbatim; (2)'s figure is the
    # recorded coordinator interpretation (spec fixed no number).
    assert vapp._INTAKE_EMAIL_DAILY_CAP == 3
    assert vapp._INTAKE_DAILY_CEILING == 50


# ------------------------------------------------- day scoping
def test_yesterday_rows_do_not_count_toward_today(vapp):
    y = _yesterday_iso(vapp)
    for i in range(50):
        _seed(vapp, f"flood{i}@example.invalid", y)
    _seed(vapp, "capcase@example.invalid", y, n=3)
    before = len(_rows(vapp))
    with _client(vapp) as client:
        r = _post_intake(client, "203.0.113.10",
                         email="capcase@example.invalid")
    assert r.status_code == 200 and r.json().get("ticket_id")
    assert len(_rows(vapp)) == before + 1


# ------------------------------------------- (1) per-email cap
def test_email_cap_three_then_silent_drop_cross_ip(vapp):
    email = "capcase2@example.invalid"
    with _client(vapp) as client:
        for i, ip in enumerate(
                ("203.0.113.11", "203.0.113.12", "203.0.113.13")):
            r = _post_intake(client, ip, email=email)
            assert r.status_code == 200 and r.json().get("ticket_id"), i
        before = len(_rows(vapp))
        # 4th and 5th, each from a FRESH IP (cross-IP is the
        # point): silent drop — ok, no ticket_id, nothing stored.
        for ip in ("203.0.113.14", "203.0.113.15"):
            r = _post_intake(client, ip, email=email)
            assert r.status_code == 200 and r.json() == {"ok": True}
        assert len(_rows(vapp)) == before
        # The cap is per-email: a different address from one of
        # the capped IPs still files.
        r = _post_intake(client, "203.0.113.14",
                         email="someoneelse@example.invalid")
        assert r.status_code == 200 and r.json().get("ticket_id")


def test_email_cap_normalizes_like_the_pipeline(vapp):
    variants = ("Caps@Example.invalid", "caps@example.INVALID",
                " caps@example.invalid ")
    with _client(vapp) as client:
        for i, v in enumerate(variants):
            r = _post_intake(client, f"203.0.113.{20 + i}", email=v)
            assert r.status_code == 200 and r.json().get("ticket_id"), v
        before = len(_rows(vapp))
        r = _post_intake(client, "203.0.113.29",
                         email="CAPS@EXAMPLE.INVALID")
        assert r.status_code == 200 and r.json() == {"ok": True}
        assert len(_rows(vapp)) == before


def test_caps_count_only_intake_category(vapp):
    start, _end = _today_bounds(vapp)
    now_iso = datetime.fromisoformat(start).astimezone(
        timezone.utc).isoformat(timespec="seconds")
    _seed(vapp, "scoped@example.invalid", now_iso,
          category="Contact form", n=3)
    _seed(vapp, "scoped@example.invalid", now_iso,
          category="Booking", n=2)
    with _client(vapp) as client:
        r = _post_intake(client, "203.0.113.30",
                         email="scoped@example.invalid")
    assert r.status_code == 200 and r.json().get("ticket_id")


# ------------------------------------- (3) dedicated rate bucket
def test_intake_bucket_is_separate_from_shared_form_bucket(vapp):
    ip_a = "203.0.113.41"
    with _client(vapp) as client:
        for i in range(10):
            r = _post_intake(client, ip_a,
                             email=f"bucket{i}@example.invalid")
            assert r.status_code == 200, i
        r = _post_intake(client, ip_a, email="bucketx@example.invalid")
        assert r.status_code == 429
        assert "Too many requests" in r.json()["detail"]
        # The shared bucket never saw those hits: the contact
        # form from the same IP still answers.
        r = _post_contact(client, ip_a, 1)
        assert r.status_code == 200 and r.json()["ok"] is True
    ip_b = "203.0.113.42"
    with _client(vapp) as client:
        for i in range(20):
            r = _post_contact(client, ip_b, i)
            assert r.status_code == 200, i
        r = _post_contact(client, ip_b, 99)
        assert r.status_code == 429
        # And the intake bucket never saw THOSE hits either.
        r = _post_intake(client, ip_b, email="fresh@example.invalid")
        assert r.status_code == 200 and r.json().get("ticket_id")


# ------------------------------------------- (2) global ceiling
def test_daily_ceiling_fails_soft_to_contact_copy(vapp):
    start, _end = _today_bounds(vapp)
    now_iso = datetime.fromisoformat(start).astimezone(
        timezone.utc).isoformat(timespec="seconds")
    have = _today_count(vapp)
    need = vapp._INTAKE_DAILY_CEILING - have
    assert need > 0
    for i in range(need):
        _seed(vapp, f"ceiling{i}@example.invalid", now_iso)
    assert _today_count(vapp) == vapp._INTAKE_DAILY_CEILING
    before = len(_rows(vapp))
    with _client(vapp) as client:
        r = _post_intake(client, "203.0.113.50",
                         email="legit@example.invalid")
    assert r.status_code == 429
    detail = r.json()["detail"]
    assert "nothing was filed" in detail
    assert "contact us directly" in detail
    assert len(_rows(vapp)) == before  # nothing stored
