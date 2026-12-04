"""Motion & Quality Design Program pins (MOTION-2026-11-04), SITE lane.

Covers: the shared motion system (M-01 press-sink, M-05 ease-out
350 ms expand, M-15 origin-anchored menus, M-09 capped stagger,
M-03 rolling digits hooks, M-06/M-08 submit morph wiring), the
/uptime SLO presentation (Reel 5 Level 6 — real watchdog data vs
the stated 99.9% target, target line on the history chart), the
news-search zero-results shape (plain statement, then suggestions
in a separate labeled block), draft preservation hooks, and the
correlation-ID middleware (Reel 5 Level 4, first step: accept-or-
mint, echo header, request-log line shape in the source).

Hermetic: TestClient only, scratch copies like the other suites.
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
def mapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-motion")
    return _load_app(tmp, "sl_app_motion",
                     'admin_key: "sekrit"\ntunnel:\n  enabled: true\n')


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


# ---------------------------------------------------------- assets

def test_motion_assets_exist_and_are_linked():
    css = (SRC / "static/motion.css").read_text(encoding="utf-8")
    js = (SRC / "static/js/motion.js").read_text(encoding="utf-8")
    assert "prefers-reduced-motion" in css
    assert "prefers-reduced-motion" in js
    for tpl in ("base.html", "base_es.html"):
        t = (SRC / "templates" / tpl).read_text(encoding="utf-8")
        assert "/static/motion.css?v=20261107-1" in t, tpl
        assert "/static/js/motion.js?v=20261104-1" in t, tpl
    home = (SRC / "site/index.html").read_text(encoding="utf-8")
    assert "/static/motion.css?v=20261107-1" in home
    assert "/static/js/motion.js?v=20261104-1" in home


def test_motion_css_patterns_and_rails():
    css = (SRC / "static/motion.css").read_text(encoding="utf-8")
    assert "scale(.95)" in css                      # M-01 press sink
    assert "350ms" in css and "--ease-out" in css   # M-05 expand
    assert "transform-origin: top left" in css      # M-15 origin menu
    assert "70ms" in css                            # M-09 stagger step
    assert "m-draw-circle" in css                   # M-06 tick draw
    assert "is-working" in css                      # M-08 submit morph
    assert "skeleton" in css                        # loading state
    assert "field-error" in css                     # inline validation
    # Rails: the motion layer introduces no color outside the
    # estate tokens (the theme-palette suite pins the full palette).
    hexes = set(re.findall(r"#[0-9a-fA-F]{6}\b", css))
    assert hexes <= {"#00e676", "#060806", "#00c853", "#0a0d0a",
                     "#0e130e", "#f2f7f2", "#ff8a80", "#ff5252",
                     "#ffb300", "#04150a", "#9db8a4"}, hexes


def test_motion_js_patterns():
    js = (SRC / "static/js/motion.js").read_text(encoding="utf-8")
    assert "morphStart" in js and "morphDone" in js and "morphFail" in js
    assert "tickSVG" in js                          # M-06
    assert "data-roll" in js                        # M-03
    assert "data-roll-current" in js  # roll only on genuine change
    assert "ssg-draft-intake-form" in js or "ssg-draft-" in js
    assert "validateField" in js


def test_submit_morph_wired_in_intake_and_book():
    for name in ("intake.js", "book.js"):
        js = (SRC / "static/js" / name).read_text(encoding="utf-8")
        assert "SSG.morphStart" in js, name
        assert "SSG.morphDone" in js, name
        assert "SSG.morphFail" in js, name
        assert "What happens next" in js, name  # success states the next step


# ---------------------------------------------------------- templates

def test_roll_hooks_on_number_surfaces():
    audit = (SRC / "templates/audit_scores.html").read_text(encoding="utf-8")
    assert audit.count('data-roll="82.7"') == 2
    assert 'data-roll="77.1"' in audit and 'data-roll="71.2"' in audit
    kc = (SRC / "templates/kc_cyber_weather.html").read_text(encoding="utf-8")
    assert 'data-roll="{{ cyber_defcon.defcon }}"' in kc
    assert 'data-roll="{{ geo_defcon.defcon }}"' in kc
    hub = (SRC / "templates/_hub_uptime.html").read_text(encoding="utf-8")
    assert 'data-roll="{{ row.pct }}"' in hub
    assert 'data-roll="{{ win.pct }}"' in hub


def test_news_lists_stagger():
    news = (SRC / "templates/sentinel_news.html").read_text(encoding="utf-8")
    assert "stagger-list" in news
    search = (SRC / "templates/sentinel_news_search.html").read_text(
        encoding="utf-8")
    assert "stagger-list" in search


def test_search_zero_results_shape():
    t = (SRC / "templates/sentinel_news_search.html").read_text(
        encoding="utf-8")
    # Plain statement first, suggestions in a separate labeled block.
    assert "<strong>No results.</strong>" in t
    assert "search-suggestions" in t
    assert "Suggestions — separate from the results" in t
    assert t.index("<strong>No results.</strong>") < t.index(
        "search-suggestions")


def test_slo_section_in_uptime_hub():
    t = (SRC / "templates/_hub_uptime.html").read_text(encoding="utf-8")
    assert "service-level objective" in t
    assert "watchdog.slo.headline_pct" in t
    assert "99.9%" in t
    assert "slo-chart" in t and "uptime.chart.target_y" in t
    assert "meets the 99.9% target" in t


# ---------------------------------------------------------- app logic

def test_watchdog_slo_computation(mapp):
    wins = {n: {"pct": "100", "checks": 10, "span_hours": 24.0,
                "full": True} for n in ("24h", "7d", "30d", "90d")}
    wins["30d"] = {"pct": "99.95", "checks": 100, "span_hours": 720.0,
                   "full": True}
    data = {"schema": 1, "generated_at": "2026-11-04T18:00:00Z",
            "history_since": "2026-10-27T00:00:00Z",
            "targets": [{"key": "website", "state": "up",
                         "last_change": "2026-11-04T17:00:00Z",
                         "windows": wins}]}
    import tempfile
    from datetime import datetime, timezone
    now_ms = int(datetime(2026, 11, 4, 18, 5,
                          tzinfo=timezone.utc).timestamp() * 1000)
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "wd.json"
        p.write_text(json.dumps(data), encoding="utf-8")
        res = mapp._watchdog_uptime_compute(path=p, now_ms=now_ms)
    assert res is not None and res["slo"] is not None
    assert res["slo"]["target"] == "99.9"
    assert res["slo"]["headline_pct"] == "99.95"
    assert res["slo"]["headline_met"] is True
    assert res["rows"][0]["slo_met"] is True


def test_uptime_chart_geometry(mapp):
    import tempfile
    from datetime import datetime, timezone
    day1 = int(datetime(2026, 11, 2, 12, 0,
                        tzinfo=timezone.utc).timestamp() * 1000)
    day2 = int(datetime(2026, 11, 3, 12, 0,
                        tzinfo=timezone.utc).timestamp() * 1000)
    lines = []
    for ts in (day1, day2):
        for target in ("public_site", "live_loopback",
                       "tunnel_public_dns"):
            lines.append(json.dumps({"ts": ts, "target": target,
                                     "ok": True}))
    with tempfile.TemporaryDirectory() as d:
        p = Path(d) / "log.jsonl"
        p.write_text("\n".join(lines), encoding="utf-8")
        res = mapp._uptime_history_compute(path=p, now_ms=day2 + 1000)
    assert res["available"] is True
    assert res["chart"] is not None
    assert res["chart"]["target"] == "99.9"
    assert res["chart"]["target_y"] == "11.0"
    assert len(res["chart"]["points"].split()) == 2


def test_correlation_id_minted_and_echoed(mapp):
    client = _client(mapp)
    r = client.get("/sentinel-news", headers={"accept": "text/html"})
    rid = r.headers.get("x-request-id", "")
    assert re.fullmatch(r"req_[0-9a-f]{24}", rid), rid


def test_correlation_id_accepted_when_wellformed(mapp):
    client = _client(mapp)
    r = client.get("/sentinel-news",
                   headers={"accept": "text/html",
                            "x-request-id": "trace-abc-1234567890"})
    assert r.headers.get("x-request-id") == "trace-abc-1234567890"


def test_correlation_id_rejects_hostile_value(mapp):
    client = _client(mapp)
    r = client.get("/sentinel-news",
                   headers={"accept": "text/html",
                            "x-request-id": "bad id with spaces!!"})
    rid = r.headers.get("x-request-id", "")
    assert re.fullmatch(r"req_[0-9a-f]{24}", rid), rid


def test_correlation_middleware_source_shape():
    src = (SRC / "app.py").read_text(encoding="utf-8")
    assert "class _RequestIdMiddleware" in src
    assert 'log.info("request rid=%s' in src
    assert "_REQUEST_ID_RE" in src
