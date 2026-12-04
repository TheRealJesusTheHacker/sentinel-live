"""SWEEP3-2026-11-03 pins — R3 heading order + R4 apple-touch-icon.

  * /operations no longer skips a heading level: the four card
    titles that rendered as h3 before the page's first h2 are now
    h2, and style.css carries a .card h2 rule reproducing the old
    .card h3 rendering exactly (pixel-identical promotion).
  * The /tools scam-check band heading (populated by JS) is no
    longer empty in the served markup.
  * Pages carry an additive 180x180 PNG apple-touch-icon alongside
    the existing JPG icon links (which are unchanged).
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
BROWSER = {"Accept": "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"}


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    shutil.copytree(SRC / "templates", tmp / "templates")
    shutil.copytree(SRC / "static", tmp / "static")
    if (SRC / "insights").is_dir():
        shutil.copytree(SRC / "insights", tmp / "insights")
    (tmp / "config.yaml").write_text("server:\n  port: 8443\n", encoding="utf-8")
    feeds_spec = importlib.util.spec_from_file_location("feeds", tmp / "feeds.py")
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
    tmp = tmp_path_factory.mktemp("sl-sweep3")
    return _load_app(tmp, "sl_app_sweep3")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _headings(body):
    return re.findall(r"<(h[1-4])\b", body)


def test_operations_no_heading_skip_before_first_h2(app_mod):
    body = _client(app_mod).get("/operations", headers=BROWSER).text
    heads = _headings(body)
    assert heads[0] == "h1"
    first_h2 = heads.index("h2")
    assert all(h in ("h1", "h2") for h in heads[:first_h2 + 1])
    for title in ("Live Threat Map", "Geopolitical Feed",
                  "Flight Tracker", "Sentinel News"):
        assert f"<h2>{title}</h2>" in body, title
        assert f"<h3>{title}</h3>" not in body, title


def test_card_h2_rule_reproduces_card_h3_rendering():
    css = (SRC / "static" / "style.css").read_text(encoding="utf-8")
    assert ".card h3 { margin: 0 0 .4em; color: var(--grn); font-weight: 700; }" in css
    m = re.search(r"\.card h2 \{ ([^}]+) \}", css)
    assert m, ".card h2 rule missing"
    rule = m.group(1)
    for decl in ("margin: 0 0 .4em", "color: var(--grn)", "font-weight: 700",
                 "font-size: 1.17em", "letter-spacing: normal",
                 "border-bottom: 0", "padding-bottom: 0", "background: none"):
        assert decl in rule, decl


def test_tools_scam_band_heading_not_empty(app_mod):
    body = _client(app_mod).get("/tools", headers=BROWSER).text
    m = re.search(r'<h3 class="scam-band" id="sk-band" tabindex="-1">([^<]*)</h3>', body)
    assert m, "sk-band heading missing"
    assert m.group(1).strip(), "sk-band heading is empty"
    assert m.group(1).strip() == "Scam check result"
    # the JS hooks are untouched
    assert 'id="sk-band"' in body and 'id="sk-results" hidden' in body


def test_apple_touch_icon_png_referenced_additively(app_mod):
    client = _client(app_mod)
    for path in ("/about", "/tools", "/operations"):
        body = client.get(path, headers=BROWSER).text
        assert ('<link rel="apple-touch-icon" sizes="180x180" '
                'href="/assets/apple-touch-icon.png">') in body, path
        # existing JPG links kept
        assert ('<link rel="apple-touch-icon" '
                'href="/assets/sentinel-safeguard-mark.jpg">') in body, path
        assert ('<link rel="icon" type="image/jpeg" '
                'href="/assets/sentinel-safeguard-mark.jpg">') in body, path
    es = client.get("/es/servicios", headers=BROWSER).text
    assert 'sizes="180x180" href="/assets/apple-touch-icon.png"' in es


def test_apple_touch_icon_asset_is_180x180_png():
    # IHDR parse only — the hash-locked test venv carries no PIL.
    import struct
    icon = SRC / "site" / "assets" / "apple-touch-icon.png"
    assert icon.is_file()
    data = icon.read_bytes()
    assert data[:8] == b"\x89PNG\r\n\x1a\n"
    assert data[12:16] == b"IHDR"
    width, height = struct.unpack(">II", data[16:24])
    assert (width, height) == (180, 180)
