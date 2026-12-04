"""FEATURE-WAVE-2026-11-09 (Site Lane 2): Items 9, 10, 15, 16, 18.

Item 9 — public status page (/system-status + /es/estado-del-
sistema): sanitized watchdog states ONLY (responding / not
responding + last-checked), fed from the published watchdog
snapshot; missing/malformed -> honest unavailable; >15 min ->
stale flag; unknown targets ignored; missing targets omitted,
never faked. The gated H-1 /status page is untouched (403 pin).
Item 10 — next-openings strip: derived from _booking_slots();
no snapshot -> honest zero-state; all booked -> says so; strip
on service + area pages (EN) and the ES services hub.
Item 15 — estimator share link: ?est=<slug>:<qty> validated
against the published price book (_estimator_view); round-trip
identical; tampered -> plain estimator, no phantom prices;
stateless (no endpoint, no storage).
Item 16 — service-area set: exactly the five areaServed cities
have pages + hub + sitemap entries; Kansas City stays the
business framing; no ES twins (the C-04 pattern).
Item 18 — guided home check: 5 rooms / 18 checks EN+ES parity,
priorities unique and ordered; stateless (the JS carries no
network or storage calls); guidance language only — the page
hands scores to the Scorecard and carries no score of its own.
"""
import importlib.util
import json
import re
import shutil
import sys
from datetime import datetime, timedelta, timezone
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
    (tmp / "config.yaml").write_text(
        'admin_key: "sekrit"\ntunnel:\n  enabled: true\n',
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
def wapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-wave-site2")
    mod = _load_app(tmp, "sl_app_wave_site2")
    import asyncio
    asyncio.run(mod.init_db())
    return mod


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


def _flat(text):
    import html as _html
    return " ".join(_html.unescape(text).split())


class _QP:
    def __init__(self, pairs):
        self._pairs = pairs

    def get(self, key, default=None):
        for k, v in self._pairs:
            if k == key:
                return v
        return default


# ------------------------------------------------------------ Item 9
def _wd_doc(generated_at, states):
    return {"schema": 1, "generated_at": generated_at,
            "history_since": "2026-11-03T18:06:22Z",
            "targets": [
                {"key": k, "state": s,
                 "last_change": "2026-11-03T19:23:16Z",
                 "windows": {}}
                for k, s in states.items()]}


_ALL_UP = {"website": "up", "academy": "up", "demo": "up",
           "command_gate": "up", "mail": "up", "mail_canary": "up",
           "estate_health": "up"}
_NOW_MS = int(datetime(2026, 11, 9, 15, 10,
                       tzinfo=timezone.utc).timestamp() * 1000)


def test_status_compute_seven_rows_and_down_state(wapp, tmp_path):
    p = tmp_path / "wd.json"
    states = dict(_ALL_UP, estate_health="down")
    p.write_text(json.dumps(_wd_doc("2026-11-09T15:07:00Z", states)),
                 encoding="utf-8")
    view = wapp._public_status_compute(path=p, now_ms=_NOW_MS)
    assert view["available"] is True
    assert [r["key"] for r in view["rows"]] == [
        "website", "academy", "demo", "command_gate", "mail",
        "mail_canary", "estate_health"]
    assert view["all_up"] is False
    assert view["rows"][-1]["up"] is False  # down shown honestly
    assert view["stale"] is False
    assert "November 9, 2026" in view["checked_long"]


def test_status_compute_stale_flag(wapp, tmp_path):
    p = tmp_path / "wd-stale.json"
    p.write_text(json.dumps(_wd_doc("2026-11-09T14:40:00Z", _ALL_UP)),
                 encoding="utf-8")
    view = wapp._public_status_compute(path=p, now_ms=_NOW_MS)
    assert view["available"] is True and view["stale"] is True


def test_status_compute_missing_malformed_unknown(wapp, tmp_path):
    assert wapp._public_status_compute(
        path=tmp_path / "nope.json", now_ms=_NOW_MS) == \
        {"available": False}
    bad = tmp_path / "wd-bad.json"
    bad.write_text("{not json", encoding="utf-8")
    assert wapp._public_status_compute(path=bad, now_ms=_NOW_MS) == \
        {"available": False}
    # unknown target ignored; a missing known target is omitted
    doc = _wd_doc("2026-11-09T15:07:00Z",
                  {"website": "up", "secret_probe": "up"})
    p = tmp_path / "wd-unk.json"
    p.write_text(json.dumps(doc), encoding="utf-8")
    view = wapp._public_status_compute(path=p, now_ms=_NOW_MS)
    assert [r["key"] for r in view["rows"]] == ["website"]


def test_status_pages_render_en_es(wapp, tmp_path, monkeypatch):
    gen = datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")
    p = tmp_path / "wd-live.json"
    states = dict(_ALL_UP, mail="down")
    p.write_text(json.dumps(_wd_doc(gen, states)), encoding="utf-8")
    monkeypatch.setenv("SENTINEL_WATCHDOG_UPTIME_FILE", str(p))
    wapp._public_status_cache["key"] = None
    c = _client(wapp)
    en = c.get("/system-status")
    assert en.status_code == 200
    flat = _flat(en.text)
    for label in ("Website", "Academy", "Demo",
                  "Sentinel Command gate", "Mail",
                  "Mail delivery check", "Estate health"):
        assert label in flat
    assert "Not responding" in flat and "Responding" in flat
    assert "Last checked" in flat
    # no internals: no HTTP codes, no IPs, no probe vocabulary
    for banned in ("302", "127.0.0.1", "172.105", "last_detail",
                   "curl", "/var/lib/"):
        assert banned not in en.text
    es = c.get("/es/estado-del-sistema")
    assert es.status_code == 200
    eflat = _flat(es.text)
    assert "Salud del conjunto" in eflat
    assert "Sin respuesta" in eflat and "Respondiendo" in eflat
    assert "/system-status" in es.text  # language switcher twin


def test_status_page_unavailable_is_honest(wapp, monkeypatch):
    monkeypatch.setenv("SENTINEL_WATCHDOG_UPTIME_FILE",
                       "/nonexistent/watchdog-uptime.json")
    wapp._public_status_cache["key"] = None
    resp = _client(wapp).get("/system-status")
    assert resp.status_code == 200
    assert "not available right now" in _flat(resp.text)
    assert "Responding" not in resp.text  # nothing faked


def test_gated_status_page_untouched(wapp):
    # BH-2026-10-23 (H-1): /status stays the gated operator page.
    resp = _client(wapp).get("/status")
    assert resp.status_code == 403


# ----------------------------------------------------------- Item 10
def _booking_doc(generated_at, busy):
    return {"schema": 1, "generated_at": generated_at, "busy": busy}


_FIXED_NOW = None  # built in-test from the module's Chicago tz


def _fixed_now(wapp):
    return datetime(2026, 11, 9, 9, 0,
                    tzinfo=wapp._CHICAGO_TZ)


def test_next_openings_derives_from_booking_slots(wapp, tmp_path,
                                                  monkeypatch):
    p = tmp_path / "booking.json"
    p.write_text(json.dumps(_booking_doc(
        "2026-11-09T14:55:00+00:00", [])), encoding="utf-8")
    monkeypatch.setenv("SENTINEL_LIVE_BOOKING_AVAIL_FILE", str(p))
    view = wapp._next_openings(now=_fixed_now(wapp))
    assert view["available"] is True
    assert len(view["slots"]) == 3
    assert [s["name"] for s in view["slots"]] == [
        "Morning", "Afternoon", "Evening"]
    assert view["slots"][0]["weekday"] == "Monday"
    es = wapp._next_openings(now=_fixed_now(wapp), lang="es")
    assert es["slots"][0]["name_es"] == "Mañana"
    assert es["slots"][0]["weekday"] == "Lunes"


def test_next_openings_skips_booked(wapp, tmp_path, monkeypatch):
    busy = [{"start": "2026-11-09T08:00:00-06:00",
             "end": "2026-11-09T12:00:00-06:00"}]  # Monday morning
    p = tmp_path / "booking2.json"
    p.write_text(json.dumps(_booking_doc(
        "2026-11-09T14:55:00+00:00", busy)), encoding="utf-8")
    monkeypatch.setenv("SENTINEL_LIVE_BOOKING_AVAIL_FILE", str(p))
    view = wapp._next_openings(now=_fixed_now(wapp))
    assert view["slots"][0]["name"] == "Afternoon"


def test_next_openings_no_snapshot_zero_state(wapp, monkeypatch):
    monkeypatch.setenv("SENTINEL_LIVE_BOOKING_AVAIL_FILE",
                       "/nonexistent/booking-availability.json")
    assert wapp._next_openings(now=_fixed_now(wapp)) == \
        {"available": False}
    resp = _client(wapp).get("/services/it-services")
    assert resp.status_code == 200
    flat = _flat(resp.text)
    assert 'id="next-openings"' in resp.text
    assert "rather than guessed" in flat
    assert "confirms every appointment by phone or email" in flat


def test_openings_strip_on_service_area_and_es_hub(wapp, tmp_path,
                                                  monkeypatch):
    p = tmp_path / "booking3.json"
    p.write_text(json.dumps(_booking_doc(
        "2026-11-09T14:55:00+00:00", [])), encoding="utf-8")
    monkeypatch.setenv("SENTINEL_LIVE_BOOKING_AVAIL_FILE", str(p))
    c = _client(wapp)
    for path in ("/services/penetration-testing",
                 "/service-areas/liberty", "/service-areas",
                 "/services"):
        resp = c.get(path)
        assert resp.status_code == 200, path
        assert 'id="next-openings"' in resp.text, path
    es = c.get("/es/servicios")
    assert es.status_code == 200
    assert 'id="next-openings"' in es.text
    assert "Próximos horarios libres" in _flat(es.text)


# ----------------------------------------------------------- Item 15
PRICES_FIXTURE = {"schema": 1, "items": [
    {"name": "Security Camera Installation", "rateCents": 22500,
     "unit": "per camera", "active": True},
    {"name": "IT Services", "rateCents": 10000,
     "unit": "per hour", "active": True},
    {"name": "Account Recovery", "rateCents": 7500,
     "unit": "flat", "active": True}]}


def _write_prices(wapp, monkeypatch, tmp_path):
    data = tmp_path / "wave-data"
    data.mkdir(exist_ok=True)
    (data / "prices.json").write_text(
        json.dumps(PRICES_FIXTURE), encoding="utf-8")
    monkeypatch.setattr(wapp, "DATA_DIR", data)
    return data


def test_estimator_restore_roundtrip(wapp, monkeypatch, tmp_path):
    _write_prices(wapp, monkeypatch, tmp_path)
    for slug, qty in (("security-camera-installation", 4),
                      ("it-services", 2), ("account-recovery", 1)):
        got = wapp._estimator_restore(_QP([("est", f"{slug}:{qty}")]))
        assert got == {"slug": slug, "qty": qty}, slug
    # encode side mirrors the same shape the JS builds
    row = wapp._estimator_view()[0]
    link = f"{row['slug']}:3"
    assert wapp._estimator_restore(_QP([("est", link)])) == \
        {"slug": row["slug"], "qty": 3}


def test_estimator_restore_tampered_degrades(wapp, monkeypatch,
                                             tmp_path):
    _write_prices(wapp, monkeypatch, tmp_path)
    for raw in ("no-such-service:2", "it-services:0",
                "it-services:1000", "it-services:abc",
                "it-services:", ":3", "it-services:2.5",
                "account-recovery:9"):  # flat: qty forced to 1 is
        got = wapp._estimator_restore(_QP([("est", raw)]))
        if raw == "account-recovery:9":
            assert got == {"slug": "account-recovery", "qty": 1}
        else:
            assert got is None, raw
    assert wapp._estimator_restore(_QP([])) is None


def test_estimator_share_link_pages(wapp, monkeypatch, tmp_path):
    _write_prices(wapp, monkeypatch, tmp_path)
    c = _client(wapp)
    ok = c.get("/prices",
               params={"est": "security-camera-installation:4"})
    assert ok.status_code == 200
    assert 'id="est-restored"' in ok.text
    assert 'id="est-share-btn"' in ok.text
    assert "selected" in ok.text and 'value="4"' in ok.text
    bad = c.get("/prices", params={"est": "phantom-service:7"})
    assert bad.status_code == 200
    assert 'id="est-restored"' not in bad.text
    assert "phantom" not in bad.text  # no phantom price/selection
    es = c.get("/precios", params={"est": "it-services:2"})
    assert es.status_code == 200
    assert 'id="est-restored"' in es.text
    assert 'id="est-share-btn"' in es.text
    # stateless: the share flow adds no endpoint
    assert c.post("/api/estimator-share", json={}).status_code in (
        404, 405)


def test_estimator_js_share_contract():
    js = (SRC / "static" / "js" / "estimator.js").read_text(
        encoding="utf-8")
    assert "?est=" in js and "est-share-btn" in js
    assert "localStorage" not in js and "sessionStorage" not in js
    assert "fetch(" not in js


# ----------------------------------------------------------- Item 16
AREAS = ["/service-areas/kansas-city", "/service-areas/liberty",
         "/service-areas/lees-summit",
         "/service-areas/overland-park",
         "/service-areas/smithville",
         # SEO-2026-11-25 (owner go-ahead): six more metro city
         # pages landed in production app.py (backups
         # app.py.bak-2026-11-25-seo..seo3) and were reconciled
         # into the repo 2026-11-25 (commit 9599659). This pin
         # follows the verified, owner-ordered expansion —
         # re-based 2026-11-25 during the Charon 1.0.6 ship
         # (apply run 20261125-222930 measured this test as the
         # suite's only failure at the reconciled HEAD).
         "/service-areas/independence",
         "/service-areas/blue-springs",
         "/service-areas/gladstone",
         "/service-areas/kansas-city-ks",
         "/service-areas/olathe",
         "/service-areas/lenexa"]


def test_service_area_set_matches_area_served(wapp):
    c = _client(wapp)
    hub = c.get("/service-areas")
    assert hub.status_code == 200
    for path in AREAS:
        assert path in hub.text, path
        resp = c.get(path)
        assert resp.status_code == 200, path
        # privacy rule: the area is a service area; the business
        # framing stays Kansas City, by appointment only
        flat = _flat(resp.text)
        assert "based in Kansas City, Missouri" in flat
        assert "by appointment only" in flat.lower()
    sitemap = c.get("/sitemap.xml").text
    for path in ["/service-areas"] + AREAS:
        assert path in sitemap, path
    # exactly the eleven owner-ordered areas: no invented area anywhere
    found = set(re.findall(r"/service-areas/[a-z-]+", sitemap))
    assert found == set(AREAS)


# ----------------------------------------------------------- Item 18
def test_home_check_structure_and_parity(wapp):
    c = _client(wapp)
    en = c.get("/home-check")
    assert en.status_code == 200
    for room in ("Router & Wi-Fi", "Cameras & doorbell",
                 "Computers & phones", "Passwords & accounts",
                 "Backups"):
        assert room in _flat(en.text)
    ids_en = re.findall(r'name="hc-([a-z_]+)"', en.text)
    assert len(set(ids_en)) == 18
    assert en.text.count('class="hc-check"') == 18
    assert "never stored, never sent" in _flat(en.text)
    assert "/security-scorecard" in en.text and "/book" in en.text
    assert "/es/revision-del-hogar" in en.text  # switcher twin
    es = c.get("/es/revision-del-hogar")
    assert es.status_code == 200
    ids_es = re.findall(r'name="hc-([a-z_]+)"', es.text)
    assert ids_es == ids_en  # full parity, same order
    assert "nunca se envían" in _flat(es.text) or \
        "nunca se envían" in es.text


def test_home_check_priorities_and_guidance_language(wapp):
    rooms = wapp._home_check_view()
    prios = [chk["priority"] for r in rooms for chk in r["checks"]]
    assert len(prios) == 18 and len(set(prios)) == 18
    by_id = {chk["id"]: chk["priority"]
             for r in rooms for chk in r["checks"]}
    # estate guidance order: MFA first, router default next tier,
    # tested backups ahead of camera/network niceties
    assert by_id["ac_mfa"] == 1 and by_id["ac_unique"] == 2
    assert by_id["bk_tested"] < by_id["cam_net"]
    body = (SRC / "templates" / "home_check.html").read_text(
        encoding="utf-8")
    flat = _flat(body).lower()
    assert "guidance" in flat
    # no score machinery of its own: no numeric score / grade ids
    assert "hc-score" not in body and "hc-grade" not in body


def test_home_check_stateless_js():
    js = (SRC / "static" / "js" / "home-check.js").read_text(
        encoding="utf-8")
    for banned in ("fetch(", "XMLHttpRequest", "sendBeacon",
                   "localStorage", "sessionStorage",
                   "document.cookie", "indexedDB"):
        assert banned not in js, banned
    assert 'id="home-check"' in (
        SRC / "templates" / "home_check.html").read_text(
            encoding="utf-8")


# ------------------------------------------------------- cross-cutting
def test_new_pages_in_sitemap_and_csp_unchanged(wapp):
    c = _client(wapp)
    sitemap = c.get("/sitemap.xml").text
    for path in ("/system-status", "/es/estado-del-sistema",
                 "/home-check", "/es/revision-del-hogar"):
        assert path in sitemap, path
    base = c.get("/prices")
    for path in ("/system-status", "/es/estado-del-sistema",
                 "/home-check", "/es/revision-del-hogar",
                 "/services/it-services"):
        resp = c.get(path)
        assert resp.status_code == 200, path
        assert resp.headers.get("content-security-policy") == \
            base.headers.get("content-security-policy"), path
