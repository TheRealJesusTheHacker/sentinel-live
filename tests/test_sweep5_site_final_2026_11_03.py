"""SWEEP5-2026-11-03 (FINAL) pins — the /scam-check route contract,
stated canonically in one place, plus a final-state spot battery.

The contract (ESTATE-SIMPLIFY-2026-11-02, unchanged since):
  * Browser GET /scam-check -> 301, Location: /tools#scam-check —
    the identical bare-RedirectResponse mechanism as its retired
    siblings /breach-check and /domain-check (uniformity asserted).
  * There is NO POST /scam-check endpoint and no /api/scam* route:
    the checker analyses the pasted message entirely in the browser
    (static/js/scam-check.js makes no network calls) — that absence
    is the site's pinned privacy promise, not a gap.
  * The follow target /tools serves the working tool: the
    id="scam-check" section, the scam-check.js include, and the
    Sweep 3/4 band heading text "Scam check result".

Final-state spot battery: canonical + per-page description on key
pages, the Spanish 404, and the additive 180x180 touch icon — the
program's fixes, re-pinned at final state.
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
    tmp = tmp_path_factory.mktemp("sl-sweep5")
    return _load_app(tmp, "sl_app_sweep5")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


# ------------------------------------------------ route contract

def test_scam_check_get_is_301_to_tools_anchor(app_mod):
    resp = _client(app_mod).get("/scam-check", headers=BROWSER,
                                follow_redirects=False)
    assert resp.status_code == 301
    assert resp.headers["location"] == "/tools#scam-check"


def test_retired_check_urls_are_uniform(app_mod):
    client = _client(app_mod)
    for path, anchor in (("/breach-check", "/tools#breach-check"),
                         ("/domain-check", "/tools#domain-check"),
                         ("/scam-check", "/tools#scam-check")):
        resp = client.get(path, headers=BROWSER, follow_redirects=False)
        assert resp.status_code == 301, path
        assert resp.headers["location"] == anchor, path


def test_scam_check_post_stays_absent_by_design(app_mod):
    resp = _client(app_mod).post("/scam-check", json={"text": "urgent"})
    assert resp.status_code == 405
    src = (SRC / "app.py").read_text(encoding="utf-8")
    assert '"/api/scam' not in src


def test_tools_page_serves_the_working_scam_tool(app_mod):
    resp = _client(app_mod).get("/tools", headers=BROWSER)
    assert resp.status_code == 200
    assert 'id="scam-check"' in resp.text
    # FEATURE-WAVE-2026-11-09 (Item 2): the checker script was
    # extended (Spanish rule set + remote-access tell + honest
    # verdict wording), so the versioned-include pin — whose
    # intent is "the tools page serves the current checker
    # script" — moves to the new version with the change.
    assert "/static/js/scam-check.js?v=20261109-1" in resp.text
    m = re.search(r'<h3 class="scam-band" id="sk-band" tabindex="-1">([^<]*)</h3>',
                  resp.text)
    assert m and m.group(1).strip() == "Scam check result"


# ------------------------------------------- final-state spot pins

def test_final_state_canonical_and_description(app_mod):
    client = _client(app_mod)
    for path in ("/", "/about", "/tools", "/operations"):
        resp = client.get(path, headers=BROWSER)
        assert resp.status_code == 200, path
        canon = "https://sentinelsafeguard.net" + ("" if path == "/" else path)
        assert f'<link rel="canonical" href="{canon}">' in resp.text \
            or f'<link rel="canonical" href="{canon}/">' in resp.text, path
        m = re.search(r'<meta name="description" content="([^"]+)"', resp.text)
        assert m and len(m.group(1)) > 40, path


def test_final_state_spanish_404(app_mod):
    resp = _client(app_mod).get("/es/no-existe-esto", headers=BROWSER)
    assert resp.status_code == 404
    assert '<html lang="es">' in resp.text
    # NIGHT-WATCH-2026-11-08: the standalone family's ES title is
    # entity-spelled in source ("P&aacute;gina no encontrada") —
    # same rendered text; pin updated to the source spelling.
    assert "P&aacute;gina no encontrada" in resp.text


def test_final_state_touch_icon_additive(app_mod):
    resp = _client(app_mod).get("/", headers=BROWSER)
    assert resp.status_code == 200
    assert ('<link rel="apple-touch-icon" sizes="180x180" '
            'href="/assets/apple-touch-icon.png">') in resp.text
