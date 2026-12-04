"""Estate Expansion pins (EXPANSION-19/20, 2026-11-03), lane infra-web.

Item 19 — /uptime (Trust hub) gains the OFF-BOX watchdog's record:
the VM watchdog's history store is summarized by a redacted
exporter (~/workspace/sentinel-watchdog/export_uptime.py) into
/var/lib/sentinel-status/watchdog-uptime.json; app.py's loader
validates it (whitelisted keys, app-constant labels, numbers and
timestamps only) and the hub renders current state + window
percentages with the covered span stated. Missing/malformed export
-> section omitted, never guessed; stale export -> flagged.

Item 20 — /audit-scores (Trust hub) gains an auto-refreshed
"latest program" block from the audit-programs store, written only
by tools/audit_scores/import_scores.py from a program's scores.json
sidecar (contract in that tool's README). Figures render EXACTLY as
recorded (no blending); the static 2026-10-27/2026-10-31 record
stays intact below it; a malformed sidecar is refused with the
last-good store byte-identical.

Loads app.py from a scratch copy the same way the other suites do.
Hermetic: no network (TestClient only), data files in tmp dirs.
"""
import asyncio
import importlib.util
import json
import os
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
IMPORTER_PATH = SRC / "tools" / "audit_scores" / "import_scores.py"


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
def xapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-exp-infra")
    mod = _load_app(tmp, "sl_app_exp_infra",
                    'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')
    asyncio.run(mod.init_db())
    return mod


def _client(mod, ip="127.0.0.1"):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=(ip, 50000))


def _flat(text):
    return " ".join(text.split())


def _win(pct, checks, span, full):
    return {"pct": pct, "checks": checks, "span_hours": span, "full": full}


def _export(now="2026-11-03T18:06:34Z"):
    wins = {n: _win("100", 3, 0.5, False)
            for n in ("24h", "7d", "30d", "90d")}
    wins["24h"] = _win("100", 3, 24.0, True)
    return {
        "schema": 1, "generated_at": now,
        "history_since": "2026-11-03T18:06:22Z",
        "targets": [
            {"key": "website", "state": "up",
             "last_change": "2026-11-03T18:06:22Z", "windows": wins},
            {"key": "mail", "state": "down",
             "last_change": "2026-11-03T17:56:22Z",
             "windows": {n: _win("92.31", 13, 2.0, False)
                         for n in ("24h", "7d", "30d", "90d")}},
            {"key": "evil_internal", "state": "up",
             "last_change": "2026-11-03T18:06:22Z", "windows": wins},
        ]}


NOW_MS = 1793729194000  # 2026-11-03T18:06:34Z, matches _export()


# ---------------------------------------------------------- item 19

def test_watchdog_compute_rows_labels_spans(xapp, tmp_path):
    p = tmp_path / "wd.json"
    p.write_text(json.dumps(_export()), encoding="utf-8")
    out = xapp._watchdog_uptime_compute(path=p, now_ms=NOW_MS)
    assert out is not None and out["stale"] is False
    labels = [r["label"] for r in out["rows"]]
    # whitelist order, unknown key dropped, absent targets omitted
    assert labels == ["Website", "Mail"], labels
    web, mail = out["rows"]
    assert web["state"] == "Up" and mail["state"] == "Down"
    w24 = web["windows"][0]
    assert w24["pct"] == "100" and w24["span_label"] == "full window"
    w90 = web["windows"][3]
    assert "hour" in w90["span_label"]  # partial window says its span
    assert mail["windows"][0]["pct"] == "92.31"


def test_watchdog_compute_stale_flag(xapp, tmp_path):
    p = tmp_path / "wd-stale.json"
    p.write_text(json.dumps(_export()), encoding="utf-8")
    out = xapp._watchdog_uptime_compute(path=p,
                                        now_ms=NOW_MS + 31 * 60 * 1000)
    assert out is not None and out["stale"] is True


def test_watchdog_compute_malformed_is_none(xapp, tmp_path):
    p = tmp_path / "wd-bad.json"
    p.write_text('{"schema": 2, "targets": "nope"}', encoding="utf-8")
    assert xapp._watchdog_uptime_compute(path=p, now_ms=NOW_MS) is None
    p.write_text("not json at all", encoding="utf-8")
    assert xapp._watchdog_uptime_compute(path=p, now_ms=NOW_MS) is None
    assert xapp._watchdog_uptime_compute(
        path=tmp_path / "absent.json", now_ms=NOW_MS) is None


def test_watchdog_bad_pct_target_skipped(xapp, tmp_path):
    data = _export()
    data["targets"][0]["windows"]["24h"]["pct"] = "100; DROP"
    p = tmp_path / "wd-badpct.json"
    p.write_text(json.dumps(data), encoding="utf-8")
    out = xapp._watchdog_uptime_compute(path=p, now_ms=NOW_MS)
    assert [r["label"] for r in out["rows"]] == ["Mail"]


def test_trust_page_renders_watchdog_section(xapp, tmp_path, monkeypatch):
    p = tmp_path / "wd-page.json"
    p.write_text(json.dumps(_export()), encoding="utf-8")
    monkeypatch.setenv("SENTINEL_WATCHDOG_UPTIME_FILE", str(p))
    body = _flat(_client(xapp).get("/trust").text)
    assert "Checked from outside, by a separate machine" in body
    assert "Mail delivery check" not in body  # absent target, no claim
    assert "Down since" in body and "92.31%" in body
    assert "evil_internal" not in body
    # redaction: no probe internals on the page
    for bad in ("172.105", "watchdog-uptime.json", "/var/lib"):
        assert bad not in body


def test_trust_page_omits_watchdog_when_no_export(xapp, monkeypatch):
    monkeypatch.setenv("SENTINEL_WATCHDOG_UPTIME_FILE",
                       "/nonexistent/definitely-absent.json")
    xapp._watchdog_uptime_cache["key"] = None
    body = _flat(_client(xapp).get("/trust").text)
    assert "Checked from outside, by a separate machine" not in body


# ---------------------------------------------------------- item 20

SEED = {
    "schema": 1, "program": "Estate Audit — 2026-10-31",
    "date": "2026-10-31", "kind": "audit",
    "composites": [
        {"label": "Frozen-rubric composite", "score": 82.7, "grade": "B−"},
        {"label": "HARD-rubric composite", "score": 71.2, "grade": "C−"},
        {"label": "HARD scope-extension composite (Academy folded in)",
         "score": 67.0}],
    "legs": [{"label": "NIST SP 800-53 (frozen)", "score": 59.09},
             {"label": "ASVS-hard (Level 3)", "score": 94.69}],
    "surfaces": [{"label": "Sentinel Command", "score": 91}],
    "findings": {"high": 3, "medium": 8, "low": 11},
    "source_records": ["ESTATE-AUDIT-2026-10-31.md"],
}


def _importer_mod():
    spec = importlib.util.spec_from_file_location(
        "import_scores", IMPORTER_PATH)
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def test_importer_roundtrip_seed(tmp_path):
    imp = _importer_mod()
    rec = tmp_path / "records"
    rec.mkdir()
    (rec / "scores.json").write_text(json.dumps(SEED), encoding="utf-8")
    out = tmp_path / "audit_programs.json"
    entry = imp.import_sidecar(str(rec), str(out))
    assert entry["program"] == SEED["program"]
    store = json.loads(out.read_text(encoding="utf-8"))
    assert store["schema"] == 1 and len(store["programs"]) == 1
    # re-import: replaces its own entry, never duplicates
    imp.import_sidecar(str(rec), str(out))
    store = json.loads(out.read_text(encoding="utf-8"))
    assert len(store["programs"]) == 1


def test_importer_refuses_malformed_store_untouched(tmp_path):
    imp = _importer_mod()
    rec = tmp_path / "records"
    rec.mkdir()
    (rec / "scores.json").write_text(json.dumps(SEED), encoding="utf-8")
    out = tmp_path / "audit_programs.json"
    imp.import_sidecar(str(rec), str(out))
    before = out.read_bytes()
    bad = dict(SEED)
    bad["composites"] = [{"label": "X", "score": 140}]
    (rec / "scores.json").write_text(json.dumps(bad), encoding="utf-8")
    with pytest.raises(imp.ContractError):
        imp.import_sidecar(str(rec), str(out))
    assert out.read_bytes() == before  # last-good persists, byte-exact
    bad2 = dict(SEED)
    bad2["composties"] = bad2.pop("composites")  # typo key
    (rec / "scores.json").write_text(json.dumps(bad2), encoding="utf-8")
    with pytest.raises(imp.ContractError):
        imp.import_sidecar(str(rec), str(out))
    assert out.read_bytes() == before


def test_latest_program_loader_exact_figures(xapp, tmp_path):
    store = {"schema": 1, "programs": [dict(SEED)]}
    p = tmp_path / "audit_programs.json"
    p.write_text(json.dumps(store), encoding="utf-8")
    out = xapp._latest_audit_program(path=p)
    assert out["program"] == "Estate Audit — 2026-10-31"
    assert out["date_long"] == "October 31, 2026"
    scores = [c["score"] for c in out["composites"]]
    # both rubrics presented as recorded, never blended
    assert scores == ["82.7", "71.2", "67"], scores
    assert out["findings"] == {"high": 3, "medium": 8, "low": 11}
    p.write_text('{"schema": 1, "programs": [{"program": 5}]}',
                 encoding="utf-8")
    assert xapp._latest_audit_program(path=p) is None
    assert xapp._latest_audit_program(path=tmp_path / "nope.json") is None


def test_trust_page_latest_program_and_record_preserved(
        xapp, tmp_path, monkeypatch):
    store = tmp_path / "audit_programs.json"
    store.write_text(json.dumps({"schema": 1, "programs": [dict(SEED)]}),
                     encoding="utf-8")
    monkeypatch.setenv("SENTINEL_LIVE_AUDIT_PROGRAMS_FILE", str(store))
    body = _flat(_client(xapp).get("/trust").text)
    assert "Latest program results — auto-refreshed" in body
    assert "Estate Audit — 2026-10-31 — October 31, 2026" in body
    assert "HARD-rubric composite — 71.2 (C−)" in body
    assert "Frozen-rubric composite — 82.7 (B−)" in body
    # the static audit record below is preserved intact
    assert "Re-audit — October 31, 2026: two numbers, on purpose" in body
    assert "The score timeline — October 27, 2026" in body


def test_trust_page_no_latest_program_no_block(xapp, monkeypatch):
    monkeypatch.setenv("SENTINEL_LIVE_AUDIT_PROGRAMS_FILE",
                       "/nonexistent/definitely-absent.json")
    body = _flat(_client(xapp).get("/trust").text)
    assert "Latest program results — auto-refreshed" not in body
    assert "Re-audit — October 31, 2026: two numbers, on purpose" in body
