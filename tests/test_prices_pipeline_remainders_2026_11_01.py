"""REMAINDERS-2026-11-01 pins (Lane Prices).

The published price-book pipeline: Sentinel Command's price
book is the owner's ledger; /prices shows a figure only when
the owner deliberately publishes one through
tools/publish_prices.py, which writes data/prices.json from a
Command exportpricebook export. Until then every row stays
"By assessment" — the shipped, unloaded state.

Pins:
  (a) no prices.json -> all 11 rows "By assessment";
  (b) a fixture prices.json with one figured service -> exactly
      that row shows its figure, the other 10 stay
      "By assessment", and the framing copy describes the
      figures as starting prices published by Sentinel
      Safeguard (never as figures from a service's own page);
  (c) a malformed prices.json -> all "By assessment", HTTP 200
      (the loader treats the whole file as absent, never 500s);
  (d) the publish tool: a wrong export schema is rejected with
      a non-zero exit; an unknown item name is warned about and
      ignored; rateCents 0 publishes no figure; --dry-run
      writes nothing.
"""
import importlib.util
import json
import os
import re
import shutil
import subprocess
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
TOOL = SRC / "tools" / "publish_prices.py"

SERVICES = [
    "Penetration Testing",
    "Cybersecurity Consulting",
    "IT Services",
    "Computer & Network Installation",
    "Security Camera Installation",
    "Access Control Installation",
    "Data Analysis",
    "Digital Forensics",
    "Incident Response",
    "Cybersecurity Education",
    "Account Recovery",
    # SEO-GAPS-2026-11-25: the canonical set grew by two more —
    # Cyber Risk Assessment and Security Hardening.
    "Cyber Risk Assessment",
    "Security Hardening",
    # ESTATE-PROGRAM-2026-11-02 (Item 1): the canonical set grew
    # from 11 to 16 when the owner added the five hands-on home
    # services to the Command price book and ordered publication;
    # the rows-by-assessment pins below follow the set, as they
    # did when the set was eleven.
    "OS Reinstall (Delete & Reinstall)",
    "Virus & Malware Removal",
    "Computer Tune-Up & Cleanup",
    "New Computer Setup & Data Transfer",
    "Home Network & Wi-Fi Setup",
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
    tmp = tmp_path_factory.mktemp("sl-prices-pipeline")
    return _load_app(tmp, "sl_app_prices_pipeline")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _main(html):
    return html.split('<main id="main">', 1)[1].split("</main>", 1)[0]


def _rows(html):
    return re.findall(r'class="prices-figure">([^<]+)<', _main(html))


def _write_prices(app_mod, monkeypatch, tmp_path, payload):
    data = tmp_path / "data"
    data.mkdir(parents=True, exist_ok=True)
    if isinstance(payload, str):
        (data / "prices.json").write_text(payload, encoding="utf-8")
    else:
        (data / "prices.json").write_text(
            json.dumps(payload), encoding="utf-8")
    monkeypatch.setattr(app_mod, "DATA_DIR", data)


# ------------------------------------------------------------ (a)
def test_no_prices_file_all_by_assessment(app_mod, monkeypatch,
                                          tmp_path):
    monkeypatch.setattr(app_mod, "DATA_DIR", tmp_path / "empty")
    resp = _client(app_mod).get("/prices")
    assert resp.status_code == 200
    assert _rows(resp.text) == ["By assessment"] * len(SERVICES)
    main = _main(resp.text)
    # the no-figure framing copy stands as it did in Round 4
    assert "already appear elsewhere on this site" in main


# ------------------------------------------------------------ (b)
def test_one_figured_service_only_that_row(app_mod, monkeypatch,
                                           tmp_path):
    _write_prices(app_mod, monkeypatch, tmp_path, {
        "schema": 1,
        "items": [{"name": "Penetration Testing",
                   "rateCents": 125000, "unit": "",
                   "active": True}],
    })
    resp = _client(app_mod).get("/prices")
    assert resp.status_code == 200
    rows = _rows(resp.text)
    assert rows[0] == "Starting at $1,250"
    assert rows[1:] == ["By assessment"] * (len(SERVICES) - 1)
    main = _main(resp.text)
    flat = " ".join(main.split())
    # conditional framing: figures are described as starting
    # prices published by Sentinel Safeguard — the old claim
    # that figures appear on each service's own page is gone
    assert "starting prices published by Sentinel Safeguard" in flat
    assert "already appear elsewhere on this site" not in main
    assert "own page in the future" not in flat


def test_figure_formatting_cents_and_units(app_mod):
    fmt = app_mod._format_price_figure
    assert fmt(125000, "") == "Starting at $1,250"
    assert fmt(15050, "") == "Starting at $150.50"
    assert fmt(15050, "hour") == "Starting at $150.50 / hour"
    assert fmt(15050, "flat") == "Starting at $150.50"
    assert fmt(100000000, "") == "Starting at $1,000,000"


def test_inactive_and_zero_rate_items_have_no_figure(
        app_mod, monkeypatch, tmp_path):
    _write_prices(app_mod, monkeypatch, tmp_path, {
        "schema": 1,
        "items": [
            {"name": "Penetration Testing", "rateCents": 50000,
             "unit": "", "active": False},
            {"name": "IT Services", "rateCents": 0, "unit": "",
             "active": True},
        ],
    })
    resp = _client(app_mod).get("/prices")
    assert resp.status_code == 200
    assert _rows(resp.text) == ["By assessment"] * len(SERVICES)


# ------------------------------------------------------------ (c)
@pytest.mark.parametrize("payload", [
    "{not json",
    json.dumps(["not", "an", "object"]),
    json.dumps({"schema": 2, "items": []}),
    json.dumps({"schema": 1, "items": {"not": "a list"}}),
    json.dumps({"schema": 1, "items": [
        {"name": "IT Services", "rateCents": "500",
         "active": True}]}),
    json.dumps({"schema": 1, "items": [
        {"name": "IT Services", "rateCents": True,
         "active": True}]}),
    json.dumps({"schema": 1, "items": [
        {"name": 7, "rateCents": 500, "active": True}]}),
    json.dumps({"schema": 1, "items": ["not-an-object"]}),
])
def test_malformed_prices_file_all_by_assessment(
        app_mod, monkeypatch, tmp_path, payload):
    _write_prices(app_mod, monkeypatch, tmp_path, payload)
    resp = _client(app_mod).get("/prices")
    assert resp.status_code == 200
    assert _rows(resp.text) == ["By assessment"] * len(SERVICES)


# ------------------------------------------------------------ (d)
def _run_tool(export_path, dest, *extra, expect=0):
    env = dict(os.environ, SL_PRICES_PATH=str(dest))
    proc = subprocess.run(
        [sys.executable, str(TOOL), str(export_path), *extra],
        capture_output=True, text=True, env=env, timeout=60)
    assert proc.returncode == expect, (proc.stdout, proc.stderr)
    return proc


def _export(tmp_path, payload, name="export.json"):
    path = tmp_path / name
    path.write_text(json.dumps(payload), encoding="utf-8")
    return path


def test_publish_tool_rejects_wrong_schema(tmp_path):
    export = _export(tmp_path, {"schema": 2, "items": []})
    _run_tool(export, tmp_path / "out" / "prices.json", expect=2)


def test_publish_tool_unknown_name_warned_and_ignored(tmp_path):
    # SWEEP1-2026-11-03 retarget: the fixture now uses the current
    # export shape (canonical set in the "lines" map, B3-2026-11-02);
    # the assertions are the original ones, unweakened.
    export = _export(tmp_path, {
        "schema": 1, "generated_at": "2026-11-01T00:00:00Z",
        "lines": {n: {} for n in SERVICES},
        "items": [
            {"name": "Not A Real Service", "rateCents": 9900,
             "unit": "", "active": True},
            {"name": "IT Services", "rateCents": 20000,
             "unit": "", "active": True},
        ]})
    dest = tmp_path / "out" / "prices.json"
    proc = _run_tool(export, dest)
    assert "WARNING" in proc.stderr
    assert "Not A Real Service" in proc.stderr
    published = json.loads(dest.read_text(encoding="utf-8"))
    assert [i["name"] for i in published["items"]] == ["IT Services"]


def test_publish_tool_zero_rate_publishes_no_figure(tmp_path):
    export = _export(tmp_path, {
        "schema": 1, "generated_at": "2026-11-01T00:00:00Z",
        "items": [{"name": n, "description": "", "rateCents": 0,
                   "unit": "", "active": True} for n in SERVICES]})
    dest = tmp_path / "out" / "prices.json"
    proc = _run_tool(export, dest)
    assert "figures in export: 0" in proc.stdout
    published = json.loads(dest.read_text(encoding="utf-8"))
    assert published["items"] == []


def test_publish_tool_dry_run_writes_nothing(tmp_path):
    # SWEEP1-2026-11-03 retarget: current export shape (see above).
    export = _export(tmp_path, {
        "schema": 1, "generated_at": "2026-11-01T00:00:00Z",
        "lines": {n: {} for n in SERVICES},
        "items": [{"name": "IT Services", "rateCents": 20000,
                   "unit": "", "active": True}]})
    dest = tmp_path / "out" / "prices.json"
    proc = _run_tool(export, dest, "--dry-run")
    assert "GAIN" in proc.stdout and "IT Services" in proc.stdout
    assert not dest.exists()
    assert not dest.parent.exists() or \
        list(dest.parent.iterdir()) == []


def test_publish_tool_real_run_backs_up_previous_file(tmp_path):
    dest = tmp_path / "out" / "prices.json"
    dest.parent.mkdir(parents=True)
    dest.write_text(json.dumps({
        "schema": 1, "items": [{"name": "IT Services",
                                "rateCents": 10000, "unit": "",
                                "active": True}]}), encoding="utf-8")
    # SWEEP1-2026-11-03 retarget: current export shape (see above).
    export = _export(tmp_path, {
        "schema": 1, "generated_at": "2026-11-01T00:00:00Z",
        "lines": {n: {} for n in SERVICES},
        "items": [{"name": "IT Services", "rateCents": 20000,
                   "unit": "", "active": True}]})
    proc = _run_tool(export, dest)
    assert "CHANGE" in proc.stdout
    backups = list(dest.parent.glob("prices.json.bak-*"))
    assert len(backups) == 1
    assert json.loads(dest.read_text(encoding="utf-8"))["items"] == [
        {"name": "IT Services", "rateCents": 20000, "unit": "",
         "active": True}]
