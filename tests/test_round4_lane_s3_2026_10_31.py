"""ROUND 4 Lane S3 pins (ESTATE ADDITIONS ROUND 4, 2026-10-31):
items 5 (KC Scam Alert flyer) and 6 (KC Partner Directory).

Item 5:
  * /kc-scam-alerts/flyer renders the CURRENT Chicago month's
    real KC Scam Alerts (the _kc_scam_alerts store: scope
    "Kansas City" + tag "Threat Watch", published only) — a
    fixture month with 2 alerts renders both, and a prior-month
    alert, a same-month KC Patch Alert, and a same-month
    non-KC Threat Watch item all stay OFF the poster.
  * The QR code is generated server-side (vendored stdlib
    encoder in app.py — no external QR service): the poster
    carries the inline SVG, sized for the flyer URL
    (version 4 at EC level M = 33x33 modules).
  * An empty month renders the honest edition ("No scams
    reported to us this month — stay alert") with the standing
    safety tips, marked data-edition="empty".
  * Print CSS (static/flyer.css) carries the one-sheet print
    rules: @page, @media print, chrome hidden.
  * The monthly job (tools/r3/flyer_monthly.py) snapshots the
    rendered flyer as ONE self-contained HTML file (styles
    inlined, scripts stripped), logs the edition to
    editions.jsonl, logs an EMPTY edition as an edition, and
    fails loud (exit 1 + marker) when the site does not answer.

Item 6:
  * /partners renders the standard shared footer (the three
    social hrefs pinned, as on every new page — ITEM 19(c)).
  * The qualifying set is pinned EMPTY: the Round 4 records
    research (see the lane evidence file) found no business
    with an actual recorded relationship — every candidate is
    a prospect at pitch stage. Every excluded candidate name
    is asserted ABSENT from the rendered page.
"""
import hashlib
import importlib.util
import json
import re
import shutil
import sys
import threading
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

SOCIAL_HREFS = (
    "https://www.facebook.com/profile.php?id=61554735587784",
    "https://www.instagram.com/jesusthehacker/",
    # GITHUB-EXIT-2026-11-15 (owner order 2026-11-15): the
    # GitHub footer icon is gone (account suspended; the estate
    # is leaving GitHub) — the shared footer row is the
    # Facebook + Instagram pair now.
)


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
    if (SRC / "clinic_config.json").is_file():
        shutil.copy(SRC / "clinic_config.json", tmp / "clinic_config.json")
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


def _load_tool(rel, name):
    spec = importlib.util.spec_from_file_location(name, SRC / rel)
    mod = importlib.util.module_from_spec(spec)
    sys.modules[name] = mod
    spec.loader.exec_module(mod)
    return mod


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-r4s3")
    return _load_app(tmp, "sl_app_r4s3")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


def _flat(text):
    return " ".join(text.split())


def _write_news(d: Path, slug: str, **kw):
    item = {"slug": slug, "date": "2026-10-15", "tag": "Threat Watch",
            "title": "Title " + slug, "summary": "Summary " + slug,
            "body": "Body of " + slug, "state": "published",
            "scope": "Kansas City", "sourceName": "", "sourceUrl": "",
            "updatedAt": "2026-10-15T12:00:00+00:00"}
    item.update(kw)
    (d / (slug + ".json")).write_text(json.dumps(item),
                                      encoding="utf-8")
    return item


@pytest.fixture()
def month_store(app_mod, tmp_path):
    """News store holding a two-alert current month plus three
    near-miss items that must never reach the poster."""
    d = tmp_path / "news"
    d.mkdir()
    app_mod._NEWS_DIR = d
    app_mod._news_cache = {"key": None, "items": []}
    today = app_mod._chicago_today()
    this_month = "%04d-%02d" % (today.year, today.month)
    if today.month == 1:
        last_month = "%04d-12" % (today.year - 1)
    else:
        last_month = "%04d-%02d" % (today.year, today.month - 1)
    _write_news(d, "gift-card-drain",
                date=this_month + "-03",
                title="Gift card drain calls hitting Kansas City",
                summary="Callers posing as deputies demand gift cards.")
    _write_news(d, "fake-bank-texts",
                date=this_month + "-11",
                title="Fake bank texts target Kansas City accounts",
                summary="Texts link to a look-alike bank sign-in page.")
    _write_news(d, "last-month-scam",
                date=last_month + "-15",
                title="LAST MONTH ONLY SCAM TITLE",
                summary="This one is from last month.")
    _write_news(d, "kc-patch-item",
                date=this_month + "-09", tag="Patch Alert",
                title="KC PATCH ITEM NOT A SCAM ALERT",
                summary="A patch item, not a threat watch alert.")
    _write_news(d, "national-threat",
                date=this_month + "-09", scope="National",
                title="NATIONAL THREAT NOT KC SCOPED",
                summary="A national item, not Kansas City scoped.")
    return d


# ------------------------------------------------------------ item 5: page

def test_flyer_renders_fixture_month(app_mod, month_store):
    with _client(app_mod) as client:
        r = client.get("/kc-scam-alerts/flyer")
    assert r.status_code == 200
    body = r.text
    assert 'data-edition="alerts"' in body
    assert 'data-alert-count="2"' in body
    assert "Gift card drain calls hitting Kansas City" in body
    assert "Callers posing as deputies demand gift cards." in body
    assert "Fake bank texts target Kansas City accounts" in body
    assert "Texts link to a look-alike bank sign-in page." in body
    # standing what-to-do guidance under the alerts
    assert "What to do:" in body
    # nothing outside the fixture month + store definition
    assert "LAST MONTH ONLY SCAM TITLE" not in body
    assert "KC PATCH ITEM NOT A SCAM ALERT" not in body
    assert "NATIONAL THREAT NOT KC SCOPED" not in body


def test_flyer_poster_alerts_equal_fixture_exactly(app_mod, month_store):
    with _client(app_mod) as client:
        body = client.get("/kc-scam-alerts/flyer").text
    titles = re.findall(r'<section class="flyer-alert">\s*<h2>(.*?)</h2>',
                        body, re.DOTALL)
    assert sorted(titles) == [
        "Fake bank texts target Kansas City accounts",
        "Gift card drain calls hitting Kansas City",
    ]


def test_flyer_qr_present_and_self_contained(app_mod, month_store):
    with _client(app_mod) as client:
        body = client.get("/kc-scam-alerts/flyer").text
    assert 'class="flyer-qr"' in body
    assert "sentinelsafeguard.net/kc-scam-alerts" in body
    # the QR is inline SVG generated on the server — no external
    # QR API, no image fetched from anywhere
    assert "api.qrserver.com" not in body
    assert "chart.googleapis.com" not in body
    svg = app_mod._qr_svg(app_mod._FLYER_URL)
    assert svg.startswith("<svg")
    assert "<path" in svg and 'fill="#000000"' in svg
    # deterministic: same input, same code, byte for byte
    assert app_mod._qr_svg(app_mod._FLYER_URL) == svg
    # the flyer URL at EC level M is a version-4 code: 33 modules
    matrix = app_mod._qr_matrix_build(app_mod._FLYER_URL)
    assert len(matrix) == 33
    assert all(len(row) == 33 for row in matrix)
    # finder patterns in the three corners
    assert matrix[0][0] and matrix[0][6] and matrix[6][0]
    assert matrix[0][-1] and matrix[-1][0]


def test_flyer_empty_month_honest_edition(app_mod, tmp_path):
    d = tmp_path / "news-empty"
    d.mkdir()
    app_mod._NEWS_DIR = d
    app_mod._news_cache = {"key": None, "items": []}
    _write_news(d, "old-one", date="2020-01-15",
                title="ANCIENT SCAM TITLE", summary="Long gone.")
    with _client(app_mod) as client:
        body = client.get("/kc-scam-alerts/flyer").text
    assert 'data-edition="empty"' in body
    assert 'data-alert-count="0"' in body
    flat = _flat(body)
    assert "No scams reported to us this month" in flat
    assert "stay alert" in flat
    # standing safety tips ride the empty edition
    assert "Gift cards are never a payment method" in flat
    assert "Turn on multi-factor authentication" in flat
    # the poster itself holds no alert at all (the shared pulse
    # band elsewhere on the page is the site's chrome, not the
    # flyer — the no-foreign-alerts rule binds the poster)
    poster = re.search(
        r'<article class="flyer-poster".*?</article>', body,
        re.DOTALL).group(0)
    assert "ANCIENT SCAM TITLE" not in poster
    assert "flyer-alert" not in poster
    assert 'class="flyer-qr"' in body


def test_flyer_print_css_and_footer(app_mod, month_store):
    css = (SRC / "static" / "flyer.css").read_text(encoding="utf-8")
    assert "@media print" in css
    assert "@page" in css
    assert ".topbar" in css and "display: none" in css
    with _client(app_mod) as client:
        body = client.get("/kc-scam-alerts/flyer").text
    assert "/static/flyer.css" in body
    # ITEM 19(c): the standard shared footer, the pinned social
    # hrefs (a pair since GITHUB-EXIT-2026-11-15)
    for href in SOCIAL_HREFS:
        assert href in body


# ------------------------------------------------------------ item 5: job

_FLYER_FIXTURE = (
    "<html><head>"
    '<link rel="stylesheet" href="/static/flyer.css?v=1">'
    '<script src="/static/js/site.js"></script>'
    "</head><body>"
    '<article class="flyer-poster" data-edition="%s" '
    'data-alert-count="%d"><h1>KC Scam Alerts</h1></article>'
    "<script>var x = 1;</script>"
    "</body></html>")


class _StubHandler(BaseHTTPRequestHandler):
    routes = {}

    def do_GET(self):
        body = self.routes.get(self.path)
        if body is None:
            self.send_response(404)
            self.end_headers()
            return
        raw = body.encode("utf-8")
        self.send_response(200)
        self.send_header("Content-Type", "text/html; charset=utf-8")
        self.send_header("Content-Length", str(len(raw)))
        self.end_headers()
        self.wfile.write(raw)

    def log_message(self, *a):
        pass


@pytest.fixture()
def flyer_tool(tmp_path):
    mod = _load_tool("tools/r3/flyer_monthly.py", "r4_flyer_monthly")
    data = tmp_path / "data"
    mod.DATA_DIR = data
    mod.FLYERS_DIR = data / "flyers"
    mod.LOG_PATH = data / "flyers" / "editions.jsonl"
    mod.STATE_DIR = data / "r3"
    mod.FAIL_MARKER = data / "r3" / "flyer_monthly.failed"
    return mod


def _serve(routes):
    _StubHandler.routes = routes
    server = ThreadingHTTPServer(("127.0.0.1", 0), _StubHandler)
    thread = threading.Thread(target=server.serve_forever, daemon=True)
    thread.start()
    return server, "http://127.0.0.1:%d" % server.server_address[1]


def test_flyer_job_snapshots_and_logs(flyer_tool):
    server, base = _serve({
        "/kc-scam-alerts/flyer": _FLYER_FIXTURE % ("alerts", 2),
        "/static/flyer.css?v=1": ".flyer-poster { color: #000; }",
    })
    try:
        flyer_tool.BASE_URL = base
        assert flyer_tool.main([]) == 0
    finally:
        server.shutdown()
    snaps = list(flyer_tool.FLYERS_DIR.glob("flyer-*.html"))
    assert len(snaps) == 1
    snap = snaps[0].read_text(encoding="utf-8")
    assert ".flyer-poster { color: #000; }" in snap  # CSS inlined
    assert "<script" not in snap                     # scripts stripped
    assert 'data-edition="alerts"' in snap
    lines = flyer_tool.LOG_PATH.read_text(encoding="utf-8").splitlines()
    assert len(lines) == 1
    record = json.loads(lines[0])
    assert record["edition"] == "alerts"
    assert record["alerts"] == 2
    assert record["file"] == snaps[0].name
    assert record["sha256"] == hashlib.sha256(
        snap.encode("utf-8")).hexdigest()
    assert not flyer_tool.FAIL_MARKER.exists()


def test_flyer_job_logs_empty_edition(flyer_tool):
    server, base = _serve({
        "/kc-scam-alerts/flyer": _FLYER_FIXTURE % ("empty", 0),
        "/static/flyer.css?v=1": ".flyer-poster { color: #000; }",
    })
    try:
        flyer_tool.BASE_URL = base
        assert flyer_tool.main([]) == 0
    finally:
        server.shutdown()
    record = json.loads(
        flyer_tool.LOG_PATH.read_text(encoding="utf-8").splitlines()[0])
    assert record["edition"] == "empty"
    assert record["alerts"] == 0


def test_flyer_job_failure_is_loud(flyer_tool):
    server, base = _serve({})  # every path 404s
    try:
        flyer_tool.BASE_URL = base
        assert flyer_tool.main([]) == 1
    finally:
        server.shutdown()
    assert flyer_tool.FAIL_MARKER.exists()
    assert not flyer_tool.LOG_PATH.exists()


def test_flyer_units_exist():
    svc = SRC / "tools" / "r3" / "units" / "sentinel-r3-flyer-monthly.service"
    tmr = SRC / "tools" / "r3" / "units" / "sentinel-r3-flyer-monthly.timer"
    assert "tools/r3/flyer_monthly.py" in svc.read_text(encoding="utf-8")
    timer = tmr.read_text(encoding="utf-8")
    assert "OnCalendar=*-*-01" in timer
    assert "America/Chicago" in timer


# ------------------------------------------------------------ item 6

# The pinned qualifying set: EMPTY at Round 4 build time (basis
# table in the lane evidence file). Every name below is a
# researched-and-excluded candidate; none may appear on the page.
EXCLUDED_NAMES = (
    "Central Systems IT", "John Vasquez",
    "KCMO Fence", "Evan Walthall",
    "Brent Dry",
    "CoPro Solutions", "Christopher Coleman",
)


def test_partners_page_honest_empty(app_mod):
    assert app_mod._PARTNER_DIRECTORY == ()
    with _client(app_mod) as client:
        r = client.get("/partners")
    assert r.status_code == 200
    body = r.text
    flat = _flat(body)
    assert "Partner Directory" in flat
    assert "local businesses we recommend" in flat.lower()
    assert "no listings yet" in flat.lower()
    # no listing cards are rendered for an empty directory
    assert "ins-card" not in body


def test_partners_excluded_names_absent(app_mod):
    with _client(app_mod) as client:
        body = client.get("/partners").text
    for name in EXCLUDED_NAMES:
        assert name not in body, name


def test_partners_footer_socials(app_mod):
    with _client(app_mod) as client:
        body = client.get("/partners").text
    for href in SOCIAL_HREFS:
        assert href in body


def test_partners_no_invented_claims(app_mod):
    with _client(app_mod) as client:
        flat = _flat(client.get("/partners").text).lower()
    # no claim of clients, endorsements, or partnerships that
    # the records do not support
    assert "trusted by" not in flat
    assert "our clients" not in flat
    assert "official partner" not in flat
