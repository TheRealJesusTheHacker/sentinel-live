"""Site polish pins (2026-10-25) — the themed browser 404.

A browser navigating to a missing page gets the site's own 404 in
the shared chrome; every other consumer keeps the app's plain JSON
error shape byte-for-byte in behavior:

  * a ROUTE-RAISED 404 with no explicit text/html Accept (API
    clients, the suite default) -> the route's JSON detail,
    exactly as before;
  * /api/* paths -> JSON even WITH a browser Accept;
  * /internal/* -> the gate's 404 is byte-identical to a ghost
    path's 404 in every caller class (SECAUDIT sameness law).
    Since NW404-FIX-2026-11-15 that shared shape is the Night
    Watch family page, not JSON — see the re-pin below;
  * non-404 errors (the admin gate's 403) -> JSON even WITH a
    browser Accept;
  * the themed page carries the canonical chrome and a real 404.

NW404-FIX-2026-11-15 (WITHOUT-ME-AUDIT-2026-11-15 §3, deliberate
re-pin): an UNMATCHED public path (no route claims it — the file
simply does not exist) now serves the Night Watch 404 family page
to EVERY GET/HEAD caller, including the suite-default */* Accept
that outside probes and link checkers send. The 2026-10-25
Accept gate left those callers with the framework's bare JSON,
so the family page read as missing. Route-raised 404s are NOT
affected by the re-pin — their JSON contract above stands.
"""
import importlib.util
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
    tmp = tmp_path_factory.mktemp("sl-polish404")
    return _load_app(tmp, "sl_app_polish404")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def test_browser_gets_themed_404(app_mod):
    resp = _client(app_mod).get("/no-such-page", headers=BROWSER)
    assert resp.status_code == 404
    assert "text/html" in resp.headers["content-type"]
    # NIGHT-WATCH-GNOMES-2026-11-08 (owner copy rule, deliberate
    # re-pin): the page's text is now the big error code + ONE
    # short everyday sentence — the old H1 "Nothing answers here."
    # is superseded by the owner's register.
    assert '<h1 class="code">404</h1>' in resp.text
    assert "That page wandered off." in resp.text
    # NIGHT-WATCH-2026-11-08 (deliberate re-pin): the 404 is now the
    # STANDALONE Night Watch page — the shared site chrome is gone
    # BY DESIGN (an error page must not depend on the machinery that
    # may be failing). The family's own route cards carry the way
    # back instead; this assertion FAILS against the old
    # chrome-coupled page (no nightwatch.css, no route cards), and
    # the old chrome href (/who-we-protect) must be ABSENT.
    assert "/static/nightwatch.css" in resp.text
    assert 'href="/report-issue"' in resp.text
    assert 'href="/services"' in resp.text
    assert 'href="/who-we-protect"' not in resp.text


def test_browser_404_for_unknown_insight_slug(app_mod):
    resp = _client(app_mod).get("/insights/no-such-note", headers=BROWSER)
    assert resp.status_code == 404
    assert "text/html" in resp.headers["content-type"]


def test_default_accept_keeps_plain_json_404(app_mod):
    client = _client(app_mod)
    # The app's raised 404 ("Not found.") for matched routes that
    # raise it survives byte-for-byte for non-browser callers.
    resp = client.get("/insights/no-such-note")
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not found."}


def test_unmatched_path_default_accept_gets_themed_404(app_mod):
    # NW404-FIX-2026-11-15 (deliberate re-pin; supersedes the
    # unmatched half of this file's original pin): with the suite
    # default */* Accept — the shape outside probes send — an
    # unmatched public path serves the Night Watch family page,
    # not the framework's bare {"detail": "Not Found"}.
    resp = _client(app_mod).get("/no-such-page")
    assert resp.status_code == 404
    assert "text/html" in resp.headers["content-type"]
    assert "/static/nightwatch.css" in resp.text
    assert '<h1 class="code">404</h1>' in resp.text
    assert "That page wandered off." in resp.text


def test_unmatched_es_path_default_accept_gets_themed_404_es(app_mod):
    # NW404-FIX-2026-11-15: same re-pin under /es — the Spanish
    # family page, real 404, no Accept declaration required.
    resp = _client(app_mod).get("/es/no-existe")
    assert resp.status_code == 404
    assert "text/html" in resp.headers["content-type"]
    assert "/static/nightwatch.css" in resp.text
    assert '<h1 class="code">404</h1>' in resp.text
    assert "Esa p&aacute;gina se escap&oacute;." in resp.text


def test_api_and_internal_stay_json_for_browsers(app_mod):
    client = _client(app_mod)
    resp = client.get("/api/does-not-exist", headers=BROWSER)
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not Found"}
    resp = client.get("/api/does-not-exist")
    assert resp.status_code == 404
    assert resp.json() == {"detail": "Not Found"}


def test_internal_404_matches_ghost_404(app_mod):
    # SECAUDIT-2026-10-25 sameness law, NW404-FIX-2026-11-15
    # deliberate re-pin: the internal gate's 404 must be
    # indistinguishable from a path that does not exist — same
    # status, same body, browser and plain callers alike. The
    # shared shape used to be the framework's JSON; since
    # unmatched public paths serve the Night Watch family page
    # to every caller, the gate's 404 serves the same page.
    # (Public raised 404s keep "Not found." above.)
    client = _client(app_mod)
    for headers in (BROWSER, {}):
        ghost = client.get("/no-such-page", headers=headers)
        gated = client.get("/internal/visitors", headers=headers)
        assert ghost.status_code == gated.status_code == 404
        assert gated.content == ghost.content
        assert "/static/nightwatch.css" in gated.text


def test_gate_403_stays_json_for_browsers(app_mod):
    resp = _client(app_mod).get("/admin", headers=BROWSER)
    assert resp.status_code == 403
    assert resp.json() == {"detail": "Admin access denied."}
