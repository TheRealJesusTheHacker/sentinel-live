"""SUROWSKI-2026-11-08 pins — S-1 origin throttle + Umami wiring.

S-1 (finding F-L2-1, the crew-reachable half): the site app carries
an origin-side throttle that counts ONLY 404-class responses per
real client IP and answers 429 + Retry-After past the configured
budget. The shipped default is OFF (DEFAULT_CONFIG + this suite's
minimal config), so production behavior changes only where the box
config opts in.

Umami (UMAMI-DESIGN §3.2): the tracker tag renders on base-template
pages EN+ES only when analytics is enabled AND a well-formed
website id is configured; the /tools page (hosting the sensitive
Breach Check / Scam Check / Domain Check tools) NEVER carries it;
POST /api/send is a same-origin, fail-soft proxy (404 while the
feature is off — indistinguishable from a nonexistent path; when
on, it forwards the real visitor IP and absorbs upstream failure
as a quiet 204). The privacy page states the self-hosted truth.
"""
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
WID = "11111111-2222-3333-4444-555555555555"


def _load_app(tmp: Path, name: str, extra_cfg: str = ""):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
    (tmp / "config.yaml").write_text(
        "server:\n  port: 8443\n" + extra_cfg, encoding="utf-8")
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


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(text.split())


@pytest.fixture(scope="module")
def app_default(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-surowski-default")
    return _load_app(tmp, "sl_app_surowski_default")


@pytest.fixture(scope="module")
def app_throttled(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-surowski-throttle")
    return _load_app(tmp, "sl_app_surowski_throttle",
                     "enum_throttle:\n  enabled: true\n"
                     "  max_404: 5\n  window: 600\n")


@pytest.fixture(scope="module")
def app_throttled_types(tmp_path_factory):
    # YAML parses an UNQUOTED `enabled: true` to a real bool; the
    # fixture above relies on that. This variant feeds the config
    # validator a QUOTED bool + string budget — the S3-1 type-
    # confusion shape the estate guards elsewhere (tunnel,
    # turnstile): the throttle must stay OFF.
    tmp = tmp_path_factory.mktemp("sl-surowski-throttle-types")
    return _load_app(tmp, "sl_app_surowski_throttle_types",
                     "enum_throttle:\n  enabled: \"true\"\n"
                     "  max_404: \"5\"\n  window: 600\n")


def test_s1_quoted_bool_never_arms_throttle(app_throttled_types):
    # White-box pin: the validator normalized the quoted values back
    # to the OFF defaults (the end-to-end burst test cannot see this
    # instance's state because the shared peer's counter is global).
    cfg = app_throttled_types.config["enum_throttle"]
    assert cfg["enabled"] is False
    assert cfg["max_404"] == 100


@pytest.fixture(scope="module")
def app_analytics(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-surowski-analytics")
    return _load_app(tmp, "sl_app_surowski_analytics",
                     "analytics:\n  enabled: true\n"
                     "  website_id: \"%s\"\n"
                     "  upstream: \"http://127.0.0.1:9\"\n" % WID)


# ---------------------------------------------------------- S-1 pins
def test_s1_default_off_burst_unthrottled(app_default):
    c = _client(app_default)
    codes = [c.get("/surowski-probe-%02d" % i).status_code
             for i in range(12)]
    assert codes == [404] * 12


def test_s1_enabled_throttles_after_budget(app_throttled):
    c = _client(app_throttled)
    codes = [c.get("/surowski-scan-%02d" % i).status_code
             for i in range(5)]
    assert codes == [404] * 5
    r = c.get("/surowski-scan-99")
    assert r.status_code == 429
    assert int(r.headers.get("retry-after", "0")) >= 1
    # everything from this IP is throttled now — even a real page
    assert c.get("/").status_code == 429


def test_s1_legit_200s_never_counted(app_throttled):
    # The default TestClient peer ("testclient") is already over
    # budget from the burst test above, so read through a DIFFERENT
    # client peer: its counter starts empty, and a run of pure 200s
    # must never trip the throttle (a 200 is not an enumeration
    # signal — only 404-class responses are counted).
    c = TestClient(app_throttled.app, raise_server_exceptions=False,
                   client=("203.0.113.9", 50000))
    for _ in range(8):
        assert c.get("/privacy").status_code == 200


# ------------------------------------------------------- analytics
def test_tracker_absent_by_default(app_default):
    c = _client(app_default)
    assert "sentinel-analytics" not in c.get("/about").text
    assert "sentinel-analytics" not in c.get("/es/confianza").text


def test_tracker_present_en_es_when_configured(app_analytics):
    c = _client(app_analytics)
    for path in ("/about", "/es/confianza"):
        body = c.get(path).text
        assert "sentinel-analytics.js" in body, path
        assert 'data-website-id="%s"' % WID in body, path
        assert "async" in body.split("sentinel-analytics.js")[0][-200:], path


def test_tracker_excluded_on_tools_page(app_analytics):
    body = _client(app_analytics).get("/tools").text
    assert "sentinel-analytics" not in body


# ------------------------------------------- static front door
# The tracked public surface is NOT only the base templates: the
# front door itself is the hand-static site/index.html, served
# byte-for-byte by FileResponse. It carries the same vendored
# tracker as a hardcoded tag (same shape the base templates render
# when configured — the static file cannot read config). The
# website id in it must match the deployed property, and the asset
# it names is the hash-pinned vendored file. report-issue/ticket
# stay untracked: they are noindex form pages (F-02 trio discipline).
def test_static_homepage_carries_tracker():
    text = (SRC / "site/index.html").read_text(encoding="utf-8")
    tag = ('<script async src="/static/js/sentinel-analytics.js" '
           'data-website-id="b5a11986-6774-4199-a60e-634429f57c21" '
           'data-host-url="/"></script>')
    assert tag in text
    assert (SRC / "static/js/sentinel-analytics.js").is_file()


def test_send_is_plain_404_while_disabled(app_default):
    r = _client(app_default).post(
        "/api/send", content=b"{}", headers={
            "content-type": "application/json",
            "user-agent": "surowski-test"})
    assert r.status_code == 404
    assert len(r.content) == 22  # the uniform refusal body


def test_send_fail_soft_when_upstream_dead(app_analytics):
    # upstream is 127.0.0.1:9 (nothing listening): the beacon must
    # still answer quietly — 204, never a visitor-facing error.
    r = _client(app_analytics).post(
        "/api/send",
        content=json.dumps({"type": "event", "payload": {
            "website": WID, "url": "/about"}}).encode(),
        headers={"content-type": "application/json",
                 "user-agent": "surowski-test"})
    assert r.status_code == 204


def test_privacy_page_states_self_hosted_analytics(app_default):
    flat = _flat(_client(app_default).get("/privacy").text)
    assert "Our own analytics, on our own server" in flat
    assert "cookieless" in flat
    assert "never counted" in flat
    assert "no Google Analytics, no Meta pixel" in flat
