"""SHADOWBROKER-ADOPT-2026-12-01 pins — the three Sentinel Live
adoptions from the ShadowBroker evaluation (phase 1: built, not
deployed):

  * item 1 — GPS interference layer: the pure NAC-P grid fold
    (thresholds, sample floor, trailing-window expiry, junk records
    never count), the bake riding fetch_live_flights (a mocked
    upstream fetch writes the grid file; the flights payload is
    untouched), the /api/gps-interference read endpoint (empty
    state is an empty layer, never an error), and the page wiring
    (overlay registration + legend + caption);
  * item 2 — IODA outage layer on the threat map: the overlay is
    registered in the layer control and rendered from the EXISTING
    /api/internet-weather payload (no new upstream anywhere), with
    the attribution + staleness caption on the page;
  * item 3 — /data-sources: the published attribution table renders
    with every source the live views actually use, is linked from
    the footer, and is in the sitemap.

Hermetic: the ADS-B upstream is monkeypatched; no test reaches the
network for the paths under test.
"""
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent


def _load_app(tmp: Path, name: str, config_text: str = "server:\n  port: 8443\n"):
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


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-shadowbroker")
    return _load_app(tmp, "sl_app_shadowbroker")


@pytest.fixture(autouse=True)
def _fresh_state(app_mod):
    feeds = app_mod.feeds
    feeds._live_cache.clear()
    feeds._live_last_fetch = 0.0
    feeds._live_lock = None
    app_mod._hits.clear()
    # the GPS grid file lives in the sandbox's own data dir
    feeds._gps_state_path().unlink(missing_ok=True)
    yield


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _ac(lat, lon, nacp, hex_="abc123"):
    rec = {"hex": hex_, "lat": lat, "lon": lon, "alt_baro": 30000,
           "gs": 400, "track": 90, "squawk": "1200"}
    if nacp is not None:
        rec["nac_p"] = nacp
    return rec


# ------------------------------------------------ item 1: pure fold
def test_gps_fold_levels_and_floors(app_mod):
    feeds = app_mod.feeds
    now = 1_700_000_000.0
    records = []
    # cell (50, 14): 20 reports, 6 degraded -> 30% -> likely
    records += [_ac(50.1 + i * 0.01, 14.2, 5) for i in range(6)]
    records += [_ac(50.3 + i * 0.01, 14.4, 10) for i in range(14)]
    # cell (39, -95): 10 reports, 1 degraded -> 10% -> possible
    records += [_ac(39.2, -94.6, 3)]
    records += [_ac(39.3 + i * 0.01, -94.7, 9) for i in range(9)]
    # cell (10, 20): 9 degraded reports — under the sample floor
    records += [_ac(10.5, 20.5, 2) for i in range(9)]
    # junk: no nac_p, no position, out-of-range nac_p — never counts
    records += [_ac(50.5, 14.5, None), {"hex": "x", "nac_p": 4},
                _ac(50.5, 14.5, 42), "junk", None]
    state = feeds.gps_fold_records({"buckets": {}}, records, now)
    payload = feeds.gps_public_payload(state, now)
    cells = {(c["lat"], c["lon"]): c for c in payload["cells"]}
    assert cells[(50, 14)]["level"] == "likely"
    assert cells[(50, 14)]["share_pct"] == 30.0
    assert cells[(50, 14)]["samples"] == 20
    assert cells[(39, -95)]["level"] == "possible"
    assert cells[(39, -95)]["share_pct"] == 10.0
    assert (10, 20) not in cells                 # sample floor holds
    assert payload["cells_observed"] == 2        # only floored cells
    assert payload["aircraft_sampled"] == 39     # junk never counted
    assert payload["window_minutes"] == 60
    assert payload["method"]["degraded_nacp_max"] == 7
    assert payload["method"]["min_samples"] == 10


def test_gps_fold_window_merges_then_expires(app_mod):
    feeds = app_mod.feeds
    t0 = 1_700_000_000.0
    recs_a = [_ac(50.2, 14.3, 10) for _ in range(8)]
    recs_b = [_ac(50.2, 14.3, 4) for _ in range(4)]
    state = feeds.gps_fold_records({"buckets": {}}, recs_a, t0)
    # one bucket later: totals merge across the trailing window
    state = feeds.gps_fold_records(state, recs_b, t0 + 1800)
    payload = feeds.gps_public_payload(state, t0 + 1800)
    assert payload["cells"][0]["samples"] == 12
    assert payload["cells"][0]["level"] == "likely"   # 4/12 = 33%
    # two buckets past the newest data: the window has moved on
    payload = feeds.gps_public_payload(state, t0 + 1800 * 3 + 60)
    assert payload["cells"] == []
    assert payload["aircraft_sampled"] == 0
    # and a later fold physically drops the expired buckets
    state = feeds.gps_fold_records(state, [], t0 + 1800 * 3 + 60)
    assert state["buckets"] == {} or all(
        int(k) >= int((t0 + 1800 * 3 + 60) // 1800) - 1
        for k in state["buckets"])


def test_gps_public_payload_tolerates_garbage(app_mod):
    feeds = app_mod.feeds
    for junk in (None, "x", {"buckets": "no"}, {"buckets": {"1": "no"}},
                 {"buckets": {"999999999": {"50,14": ["a", "b"]}}}):
        payload = feeds.gps_public_payload(junk, 1_700_000_000.0)
        assert payload["cells"] == []
        assert payload["aircraft_sampled"] == 0


# ------------------------------------------- item 1: bake + endpoint
GPS_RAW = {"ac": [_ac(50.1 + i * 0.01, 14.2, 5) for i in range(6)]
           + [_ac(50.3 + i * 0.01, 14.4, 10) for i in range(14)],
           "total": 20, "now": 1792920630500, "msg": "No error"}


def test_gps_bake_rides_flights_fetch(app_mod, monkeypatch):
    feeds = app_mod.feeds

    async def fake(lat, lon, dist, timeout):
        return GPS_RAW

    monkeypatch.setattr(feeds, "_fetch_live_upstream", fake)
    c = _client(app_mod)
    body = c.get("/api/live-flights").json()
    assert body["total"] == 20 and len(body["aircraft"]) == 20
    # the fetch baked the grid file inside the sandbox data dir
    assert feeds._gps_state_path().exists()
    resp = c.get("/api/gps-interference")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["source"] == "adsb.lol"
    assert payload["generated_at"]
    assert len(payload["cells"]) == 1
    cell = payload["cells"][0]
    assert (cell["lat"], cell["lon"]) == (50, 14)
    assert cell["level"] == "likely" and cell["samples"] == 20


def test_gps_endpoint_empty_state_is_empty_layer(app_mod):
    resp = _client(app_mod).get("/api/gps-interference")
    assert resp.status_code == 200
    payload = resp.json()
    assert payload["cells"] == [] and payload["aircraft_sampled"] == 0


def test_gps_layer_wired_on_flights_page(app_mod):
    resp = _client(app_mod).get("/flights")
    assert resp.status_code == 200
    for marker in ('id="gps-note"', "GPS interference",
                   "/data-sources"):
        assert marker in resp.text, marker
    js = _client(app_mod).get("/static/js/gps-layer.js").text
    for marker in ("/api/gps-interference", "addOverlay",
                   "GPS interference (ADS-B)"):
        assert marker in js, marker
    fmap_js = _client(app_mod).get("/static/js/flights-map.js").text
    assert "__fmapLayers" in fmap_js


# ------------------------------------------------- item 2: IODA layer
def test_threat_map_has_ioda_layer(app_mod):
    resp = _client(app_mod).get("/threat-map")
    assert resp.status_code == 200
    for marker in ('id="ioda-note"', 'id="ioda-updated"',
                   "Internet outages (IODA)", "Georgia Tech",
                   "/data-sources"):
        assert marker in resp.text, marker
    js = _client(app_mod).get("/static/js/threat-map.js").text
    for marker in ("/api/internet-weather", "outageLayer",
                   "Internet outages (IODA)", "loadOutages",
                   "IODA overall score"):
        assert marker in js, marker


# ------------------------------------------- item 3: attribution page
def test_data_sources_page_renders_full_table(app_mod):
    resp = _client(app_mod).get("/data-sources")
    assert resp.status_code == 200
    for marker in ("adsb.lol", "AviationStack", "DShield", "ip-api",
                   "ThreatFox", "IODA", "RIPEstat", "CISA", "GDELT",
                   "Doomsday Clock", "Al Jazeera", "KCUR", "YouTube",
                   "Esri", "Leaflet", "CNBC", "Nasdaq", "Binance",
                   "Fiscal Data", "World Bank", "NAC-P",
                   'href="/data-sources"'):   # footer link, from base
        assert marker in resp.text, marker
    # claim discipline: the page adopts a pattern, not a brand, and
    # never presents the interference layer as a measurement
    assert "ShadowBroker" not in resp.text
    assert "never a measurement" in resp.text


def test_data_sources_in_sitemap(app_mod):
    resp = _client(app_mod).get("/sitemap.xml")
    assert resp.status_code == 200
    assert "/data-sources" in resp.text
