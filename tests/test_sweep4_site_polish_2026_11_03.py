"""SWEEP4-2026-11-03 pin — standalone scam-check twin of the R3b fix.

The standalone template templates/scam_check.html carried the same
empty JS-populated band heading that /tools had (fixed in Sweep 3).
It now carries the identical initial text "Scam check result"; the
markup, ids, classes, tabindex and hidden container are unchanged,
and scam-check.js overwrites the text on every run just as on /tools.

Note: since ESTATE-SIMPLIFY-2026-11-02 the /scam-check route 301s to
/tools#scam-check and no route renders this template; the pin guards
the template source so the twin cannot silently regress if the page
is ever re-mounted, and pins the redirect chain that serves users.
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
    tmp = tmp_path_factory.mktemp("sl-sweep4")
    return _load_app(tmp, "sl_app_sweep4")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def test_standalone_scam_check_band_heading_not_empty():
    body = (SRC / "templates" / "scam_check.html").read_text(encoding="utf-8")
    m = re.search(r'<h3 class="scam-band" id="sk-band" tabindex="-1">([^<]*)</h3>', body)
    assert m, "sk-band heading missing from standalone template"
    assert m.group(1).strip(), "sk-band heading is empty in standalone template"
    assert m.group(1).strip() == "Scam check result"
    # the JS hooks are untouched, mirroring the /tools twin
    assert 'id="sk-band"' in body and 'id="sk-results" hidden' in body
    assert "scam-check.js" in body


def test_scam_check_route_redirects_to_tools_band(app_mod):
    client = _client(app_mod)
    resp = client.get("/scam-check", headers=BROWSER, follow_redirects=False)
    assert resp.status_code == 301
    assert resp.headers["location"] == "/tools#scam-check"
    final = client.get("/tools", headers=BROWSER)
    assert final.status_code == 200
    m = re.search(r'<h3 class="scam-band" id="sk-band" tabindex="-1">([^<]*)</h3>',
                  final.text)
    assert m and m.group(1).strip() == "Scam check result"
