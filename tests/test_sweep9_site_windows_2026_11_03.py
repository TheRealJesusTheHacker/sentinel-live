"""SWEEP9-2026-11-03 site-window pins (Sweep 6 S6A items + Sweep 8
L-1/L-2 dispositions).

  * S6A-H1 — the F-M1 DEFCON staleness flag now survives end to
    end: both /api/*-defcon payloads carry a "stale" field computed
    from the same 45-minute contract, and defcon.js renders the
    F-M1 wording ("last computed … — treat as out of date") from it
    in renderBand / renderCyber / renderGeo. The Node rehearsal
    (tests/defcon_stale_rehearsal.js) executes the shipped JS
    against stale and fresh payloads; the pins below serve a
    >45-min-old computed_at through the template AND the API.
  * S6A-M2 — the three site form stacks (.contact-form in
    style.css and site-home.css, .ticket-form in site-forms.css)
    sit at 1rem (16px), at/above the iOS no-zoom threshold.
  * S6A-M1 — the KC Cyber Weather embed <pre> is guarded by
    `.tl-panel pre { overflow-x: auto }`.
  * S6A-L1/L2 — the /prices table and the KC readings-history
    table are wrapped in the estate's .tablewrap guard.
  * Sweep 8 L-1 — static/fonts/OFL-1.1.txt exists in the repo
    payload (its box landing is proven in the lane record).

Loads app.py from a scratch copy the same way the other suites do.
Hermetic: TestClient only, all network seams stubbed.
"""
import importlib.util
import re
import shutil
import subprocess
import sys
from datetime import datetime, timedelta, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
BROWSER = {"Accept": "text/html,application/xhtml+xml,"
                     "application/xml;q=0.9,*/*;q=0.8"}


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    shutil.copytree(SRC / "templates", tmp / "templates")
    shutil.copytree(SRC / "static", tmp / "static")
    if (SRC / "insights").is_dir():
        shutil.copytree(SRC / "insights", tmp / "insights")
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
    tmp = tmp_path_factory.mktemp("sl-sweep9")
    return _load_app(tmp, "sl_app_sweep9")


@pytest.fixture()
def defcon_env(app_mod, tmp_path, monkeypatch):
    monkeypatch.setattr(app_mod, "DATA_DIR", tmp_path / "data")
    monkeypatch.setitem(app_mod.store, "geo_defcon", None)
    monkeypatch.setitem(app_mod.store, "cyber_defcon", None)
    return tmp_path


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _iso_ago(**kw):
    return (datetime.now(timezone.utc)
            - timedelta(**kw)).isoformat(timespec="seconds")


def _full_cyber(iso):
    return {"defcon": 4, "name": "GUARDED", "score": 3,
            "parts": {"kev_points": 1, "news_points": 1,
                      "feed_points": 1},
            "inputs": {"kev_added_7d": 9,
                       "news_threat_watch_7d": 20,
                       "news_patch_alert_7d": 5,
                       "dshield_sources_today": 190000},
            "computed_at": iso}


def _full_geo(iso):
    return {"defcon": 4, "name": "GUARDED", "pressure": 3,
            "families": {"A": 1, "B": 1, "C": 0, "D": 1, "E": None},
            "elevated": [], "flags": {"confrontation": False,
                                      "imminent": False},
            "inputs": {"counts": {"A": 1, "B": 1, "C": 0},
                       "gdelt": "unavailable",
                       "clock_seconds": 100,
                       "clock_source": "last-known"},
            "clock_seconds": 100, "clock_source": "last-known",
            "gdelt": "unavailable", "computed_at": iso}


def _seed_both(app_mod, monkeypatch, iso):
    monkeypatch.setitem(app_mod.store, "cyber_defcon",
                        _full_cyber(iso))
    monkeypatch.setitem(app_mod.store, "geo_defcon",
                        _full_geo(iso))


def _flat(text):
    return " ".join(text.split())


# ------------------------------------------------------- S6A-H1

def test_defcon_apis_carry_stale_field(app_mod, defcon_env,
                                       monkeypatch):
    client = _client(app_mod)
    # >45-min-old computed_at: stale is true on BOTH payloads.
    _seed_both(app_mod, monkeypatch, _iso_ago(hours=2))
    cyber = client.get("/api/cyber-defcon").json()
    geo = client.get("/api/geo-defcon").json()
    assert cyber["stale"] is True
    assert geo["stale"] is True
    # Fresh levels: stale is false on both.
    _seed_both(app_mod, monkeypatch, _iso_ago(minutes=5))
    assert client.get("/api/cyber-defcon").json()["stale"] is False
    assert client.get("/api/geo-defcon").json()["stale"] is False
    # Pending (no level yet): the field exists and is false — the
    # JS never has to guess.
    monkeypatch.setitem(app_mod.store, "cyber_defcon", None)
    monkeypatch.setitem(app_mod.store, "geo_defcon", None)
    assert client.get("/api/cyber-defcon").json()["stale"] is False
    assert client.get("/api/geo-defcon").json()["stale"] is False


def test_stale_survives_template_and_api(app_mod, defcon_env,
                                         monkeypatch):
    iso = _iso_ago(hours=2)
    _seed_both(app_mod, monkeypatch, iso)
    client = _client(app_mod)
    # Template side: the server-rendered band flags it (F-M1).
    page = client.get("/kc-cyber-weather", headers=BROWSER)
    assert page.status_code == 200
    band = page.text[page.text.index('id="tl-band"'):]
    band = _flat(band[:band.index("</div>")])
    assert "last computed" in band
    assert "treat as out of date" in band
    # API side: the same instant reports stale on both payloads,
    # so the JS rebuild renders the same flagged presentation.
    assert client.get("/api/cyber-defcon").json()["stale"] is True
    assert client.get("/api/geo-defcon").json()["stale"] is True


def test_defcon_js_renders_stale_branch():
    js = (SRC / "static" / "js" / "defcon.js").read_text(
        encoding="utf-8")
    # The render branch exists and carries the exact F-M1 wording.
    assert "d.stale" in js
    assert "last computed " in js
    assert "treat as out of date" in js
    # Every render path goes through the one stamp helper:
    # cyber board + panel (2), geo board + panel + the band's
    # flagged geo segment (3), and the band's primary stamp.
    assert js.count("esc(stampText(cyber))") == 2
    assert js.count("esc(stampText(geo))") == 3
    assert "stampText(primary)" in js
    assert "stampText(geo)" in js
    # The fresh wording survives in exactly one place — the
    # helper's fresh branch; no unconditional "updated" remains.
    assert js.count("'updated '") == 1


def test_defcon_js_stale_rehearsal():
    if not shutil.which("node"):
        pytest.skip("node is not installed on this host (the "
                    "rehearsal runs where node exists — the VM)")
    proc = subprocess.run(
        ["node", str(SRC / "tests" / "defcon_stale_rehearsal.js")],
        capture_output=True, text=True, timeout=60)
    assert proc.returncode == 0, proc.stdout + proc.stderr
    assert "PASS" in proc.stdout


# ------------------------------------------------------- S6A-M2

def _rule(css, selector_frag):
    for m in re.finditer(r"([^{}]+)\{([^{}]*)\}", css):
        if selector_frag in m.group(1):
            return m.group(2)
    return ""


def test_site_form_inputs_are_16px():
    style = (SRC / "static" / "style.css").read_text(encoding="utf-8")
    body = _rule(style, ".contact-form input")
    assert "font-size: 1rem" in body
    assert ".95em" not in body
    home = (SRC / "static" / "site-home.css").read_text(
        encoding="utf-8")
    body = _rule(home, ".contact-form input")
    assert "font-size:1rem" in body
    assert ".95rem" not in body
    forms = (SRC / "static" / "site-forms.css").read_text(
        encoding="utf-8")
    body = _rule(forms, ".ticket-form input")
    assert "font-size:1rem" in body
    assert ".95rem" not in body


# ------------------------------------------------------- S6A-M1

def test_kc_pre_overflow_guard():
    style = (SRC / "static" / "style.css").read_text(encoding="utf-8")
    assert re.search(r"\.tl-panel\s+pre\s*\{\s*overflow-x:\s*auto",
                     style)
    tpl = (SRC / "templates" / "kc_cyber_weather.html").read_text(
        encoding="utf-8")
    # The guarded snippet is still the embed line inside a panel.
    assert "<pre><code>" in tpl
    assert "widget/kc-weather" in tpl


# ---------------------------------------------------- S6A-L1/L2

def test_prices_table_wrapped(app_mod):
    tpl = (SRC / "templates" / "prices.html").read_text(
        encoding="utf-8")
    wrap = tpl.index('<div class="tablewrap">')
    table = tpl.index('<table class="prices-table">')
    close = tpl.index("</table>")
    assert wrap < table
    assert "</div>" in tpl[close:close + 40]
    page = _client(app_mod).get("/prices", headers=BROWSER)
    assert page.status_code == 200
    served_wrap = page.text.index('class="tablewrap"')
    served_table = page.text.index('class="prices-table"')
    assert served_wrap < served_table


def test_kc_history_table_wrapped():
    tpl = (SRC / "templates" / "kc_cyber_weather.html").read_text(
        encoding="utf-8")
    wrap = tpl.index('<div class="tablewrap">')
    thead = tpl.index("Geopolitical DEFCON (est.)</th>")
    close = tpl.index("</table>")
    assert wrap < thead
    assert "</div>" in tpl[close:close + 40]


# ------------------------------------------------- Sweep 8 L-1

def test_ofl_licence_file_in_repo_payload():
    ofl = SRC / "static" / "fonts" / "OFL-1.1.txt"
    assert ofl.is_file()
    text = ofl.read_text(encoding="utf-8")
    assert "SIL OPEN FONT LICENSE" in text.upper()
