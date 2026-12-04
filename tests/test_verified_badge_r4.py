"""ADDITIONS-R4-2026-10-31 (item 11, site half) — Sentinel Verified.

Pins:
 * /verified with no code renders the form + honest explainer
   (not a certification / accreditation / guarantee) and the
   shared footer with the three ITEM-19c social hrefs.
 * Lookup renders the exporter facts EXACTLY (business, scope
   category, verification date) with status computed here:
   active+in-date -> Valid, past expiry -> Expired, record
   revoked -> Revoked (revoked wins over dates).
 * EMPTY export (valid file, zero records) -> not-found for any
   code — today's truth, production ships with zero records.
 * MISSING export file -> fail-closed "cannot verify right now",
   never a not-found. STALE export (generated_at > 30 days old)
   and MALFORMED export -> the same fail-closed state.
 * The badge SVG serves 200 with an SVG content type, carries
   "Sentinel Verified", and uses black/white/green only (no gold).
"""
import importlib.util
import json
import re
import shutil
import sys
from datetime import date, timedelta
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
    (tmp / "config.yaml").write_text("server:\n  port: 8443\n",
                                     encoding="utf-8")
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
    tmp = tmp_path_factory.mktemp("sl-verified-r4")
    return _load_app(tmp, "sl_app_verified_r4")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


TODAY = date.today()
CODE = "SV-ABC234-XYZ789"
REC = {"code": CODE, "business_name": "Fixture Hardware LLC",
       "category": "Security Assessment",
       "issued": (TODAY - timedelta(days=30)).isoformat(),
       "expiry": (TODAY + timedelta(days=335)).isoformat(),
       "status": "active"}


def _export(mod, monkeypatch, tmp_path, records, generated=None):
    p = tmp_path / "verifications.json"
    p.write_text(json.dumps({
        "schema": 1,
        "generated_at": (generated or TODAY).isoformat()
        if isinstance(generated or TODAY, date) else generated,
        "verifications": records}), encoding="utf-8")
    monkeypatch.setenv("SENTINEL_LIVE_VERIFICATIONS_FILE", str(p))
    return p


def test_verified_page_form_and_footer(app_mod):
    r = _client(app_mod).get("/verified")
    assert r.status_code == 200
    body = r.text
    assert 'name="code"' in body
    assert "not</strong> a certification" in body
    assert "accreditation" in body and "guarantee" in body
    assert "Kansas City" in body
    # ITEM 19c: the shared footer's social hrefs.
    assert "facebook.com/profile.php?id=61554735587784" in body
    assert "instagram.com/jesusthehacker" in body
    # GITHUB-EXIT-2026-11-15: the GitHub href is asserted ABSENT
    # now — the footer icon came off with the GitHub exit.
    assert "github.com/TheRealJesusTheHacker" not in body


def test_lookup_renders_exporter_facts_exactly(app_mod, monkeypatch,
                                               tmp_path):
    _export(app_mod, monkeypatch, tmp_path, [REC])
    r = _client(app_mod).get("/verified", params={"code": CODE.lower()})
    assert r.status_code == 200
    for fact in (REC["business_name"], REC["category"], REC["issued"],
                 REC["expiry"], CODE, "Valid"):
        assert fact in r.text, fact
    state, result = app_mod._verified_lookup(CODE)
    assert state == "found" and result["business_name"] == REC["business_name"]
    assert result["status_label"] == "Valid"


def test_lookup_expired_computed_from_dates(app_mod, monkeypatch, tmp_path):
    old = dict(REC, issued=(TODAY - timedelta(days=400)).isoformat(),
               expiry=(TODAY - timedelta(days=35)).isoformat())
    _export(app_mod, monkeypatch, tmp_path, [old])
    state, result = app_mod._verified_lookup(CODE)
    assert state == "found" and result["status_label"] == "Expired"
    r = _client(app_mod).get("/verified", params={"code": CODE})
    assert "Expired" in r.text


def test_lookup_revoked_is_permanent_and_wins(app_mod, monkeypatch, tmp_path):
    rev = dict(REC, status="revoked")
    _export(app_mod, monkeypatch, tmp_path, [rev])
    state, result = app_mod._verified_lookup(CODE)
    assert state == "found" and result["status_label"] == "Revoked"
    r = _client(app_mod).get("/verified", params={"code": CODE})
    assert "Revoked" in r.text and "never reinstated" in r.text


def test_empty_export_every_code_not_found(app_mod, monkeypatch, tmp_path):
    _export(app_mod, monkeypatch, tmp_path, [])
    state, _ = app_mod._verified_lookup(CODE)
    assert state == "not_found"
    state2, _ = app_mod._verified_lookup("SV-ZZZ999-ZZZ999")
    assert state2 == "not_found"
    r = _client(app_mod).get("/verified", params={"code": CODE})
    assert "No verification found" in r.text
    assert "cannot verify right now" not in r.text


def test_missing_export_fails_closed(app_mod, monkeypatch, tmp_path):
    monkeypatch.setenv("SENTINEL_LIVE_VERIFICATIONS_FILE",
                       str(tmp_path / "no-such-file.json"))
    state, result = app_mod._verified_lookup(CODE)
    assert state == "unavailable" and result is None
    r = _client(app_mod).get("/verified", params={"code": CODE})
    assert r.status_code == 200
    assert "cannot verify right now" in r.text
    assert "No verification found" not in r.text


def test_stale_and_malformed_export_fail_closed(app_mod, monkeypatch,
                                                tmp_path):
    _export(app_mod, monkeypatch, tmp_path, [REC],
            generated=TODAY - timedelta(days=31))
    assert app_mod._verified_lookup(CODE)[0] == "unavailable"
    p = tmp_path / "verifications.json"
    p.write_text("{not json", encoding="utf-8")
    assert app_mod._verified_lookup(CODE)[0] == "unavailable"
    p.write_text(json.dumps({"schema": 1,
                             "generated_at": TODAY.isoformat(),
                             "verifications": [dict(REC, status="gold")]}),
                 encoding="utf-8")
    assert app_mod._verified_lookup(CODE)[0] == "unavailable"


def test_badge_svg_serves(app_mod):
    r = _client(app_mod).get("/static/verified-badge.svg")
    assert r.status_code == 200
    assert "image/svg+xml" in r.headers["content-type"]
    assert "Sentinel Verified" in r.text
    low = r.text.lower()
    assert "#000000" in low and "#ffffff" in low and "#00c853" in low
    assert "gold" not in low and "#ffd700" not in low \
        and "#c9a227" not in low


def test_verified_in_sitemap(app_mod):
    assert "/verified" in app_mod._SITEMAP_PATHS


def test_verify_alias_redirects_to_verified(app_mod):
    # ELEVATION-2026-11-07 (held /verify 301, landed in the
    # consolidation window): /verify is a permanent alias only —
    # 301 to /verified, which still renders 200.
    client = _client(app_mod)
    redir = client.get("/verify", follow_redirects=False)
    assert redir.status_code == 301
    assert redir.headers["location"] == "/verified"
    assert client.get("/verified").status_code == 200
