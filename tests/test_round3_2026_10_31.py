"""Estate additions ROUND 3 pins (ROUND3-2026-10-31, lane A).

Item 1 — LIVE PULSE TICKER: a slim band under the header on every
app-rendered page (base.html), server-rendered from the real
stores and refreshed by ONE external script (static/js/pulse.js)
polling GET /api/pulse every 120s. Segments: current Cyber
DEFCON (level + the app's constant name), newest published
Sentinel News headline, newest KC scam alert, live status dot.
A source that is empty or off-shape loses its segment; when every
source is empty the band is not rendered at all.

Item 2 — THREAT MAP THAT MOVES: /threat-map keeps the SAME data
path (/api/threat-data, same payload, same 60s cadence) and gains
motion only: fresh-activity pulses for newly seen attacker IPs
and a slow cycling focus over the country volumes — all of it
gated on prefers-reduced-motion, under which NO animation timer
is started and the map behaves exactly as before.

Item 3 — ROTATING HERO INTEL: the operations homepage hero
rotates server-rendered cards (today's Cyber DEFCON, latest KC
scam alert, newest headline, latest audit score 82.7) on an ~8s
cadence; JS only rotates visibility; reduced-motion/no-JS leaves
the first card static; empty sources omit their card; every card
links to its own surface.

Item 7 — LAST-VERIFIED STAMPS: app-rendered pages carry a small
"Independently checked N minutes ago" stamp sourced from the
SAME sanitized monitor state as the status strip — one shared
parser (_monitor_state_compute), one staleness rule (20 min).
Fresh state renders with the monitor's own timestamp; stale
state hides the stamp; a poisoned log renders nothing dangerous.
"""
import importlib.util
import json
import re
import shutil
import sys
import time
from datetime import datetime, timezone
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
            shutil.copytree(SRC / item, tmp / item)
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


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-round3")
    return _load_app(tmp, "sl_app_round3")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _now_ms():
    return int(time.time() * 1000)


def _write_log(tmp_path, rows, name="log.jsonl"):
    path = tmp_path / name
    lines = [r if isinstance(r, str) else json.dumps(r) for r in rows]
    path.write_text("\n".join(lines) + ("\n" if lines else ""),
                    encoding="utf-8")
    return path


def _fresh_rows(now, overrides=None):
    targets = ["public_site", "live_loopback", "tunnel_public_dns",
               "mail_imap_993", "mail_submit_587", "mail_smtp_25"]
    overrides = overrides or {}
    return [{"ts": now - 60_000, "target": t,
             "ok": overrides.get(t, True), "ms": 3} for t in targets]


def _news_item(slug, title, scope="", tag="Threat Watch"):
    return {"slug": slug, "title": title, "url": "/sentinel-news/" + slug,
            "scope": scope, "tag": tag, "date": "2026-10-31",
            "updated_at": "2026-10-31T10:00:00", "summary": "s",
            "state": "published"}


def _seed_pulse(mod, monkeypatch, defcon=None, news=(), strip=None):
    monkeypatch.setattr(mod, "_get_cyber_defcon",
                        lambda: defcon)
    monkeypatch.setattr(mod, "_load_news", lambda: list(news))
    monkeypatch.setattr(mod, "_status_strip", lambda: strip)


DEFCON4 = {"defcon": 4, "name": "GUARDED", "score": 2,
           "parts": {"kev_points": 1, "news_points": 1, "feed_points": 0},
           # SWEEP4-FIX-B (F-M1): this fixture is a CURRENT level,
           # so its computed_at is stamped fresh at import time —
           # a fixed 2026-10-31 timestamp is (correctly) stale
           # under the 45-minute contract and the pulse omits it.
           "computed_at": datetime.now(
               timezone.utc).isoformat(timespec="seconds")}
NEWS = [_news_item("kc-scam-one", "KC utility-bill scam making the rounds",
                   scope="Kansas City"),
        _news_item("patch-tuesday", "Patch Tuesday fixes two zero-days")]


# ------------------------------------------------------ item 1: pulse
def test_pulse_builder_full_and_sanitized(app_mod, monkeypatch):
    _seed_pulse(app_mod, monkeypatch, defcon=DEFCON4, news=NEWS,
                strip=[{"label": "Website", "state": "Operational"},
                       {"label": "Mail", "state": "Degraded"}])
    pulse = app_mod._pulse_data()
    # ESTATE-SIMPLIFY-2026-11-02: /cyber-defcon and /availability
    # retired into hubs — the pulse points at /operations'
    # cyber-defcon section and /book's availability section.
    assert pulse["defcon"] == {"level": 4, "name": "GUARDED",
                               "url": "/operations#cyber-defcon"}
    assert pulse["headline"] == {
        "title": "KC utility-bill scam making the rounds",
        "url": "/sentinel-news/kc-scam-one"}
    assert pulse["kc_alert"]["title"] == \
        "KC utility-bill scam making the rounds"
    # worst whitelisted state wins for the overall dot
    assert pulse["status"] == {"state": "Degraded",
                               "url": "/book#availability"}


def test_pulse_omits_empty_sources(app_mod, monkeypatch):
    _seed_pulse(app_mod, monkeypatch, defcon=None, news=(), strip=None)
    assert app_mod._pulse_data() is None
    _seed_pulse(app_mod, monkeypatch, defcon=DEFCON4, news=(), strip=None)
    pulse = app_mod._pulse_data()
    assert set(pulse) == {"defcon"}  # only the live source renders


def test_pulse_defcon_name_must_match_the_constant(app_mod, monkeypatch):
    # A stored name that is not the app's own constant for the
    # level (poisoned or drifted state file) omits the segment —
    # the band never parrots a free-text level name.
    poisoned = {"defcon": 4, "name": "<script>alert(1)</script>"}
    _seed_pulse(app_mod, monkeypatch, defcon=poisoned, news=(), strip=None)
    assert app_mod._pulse_data() is None
    drifted = {"defcon": 4, "name": "ROUTINE"}
    _seed_pulse(app_mod, monkeypatch, defcon=drifted, news=(), strip=None)
    assert app_mod._pulse_data() is None
    bogus_level = {"defcon": 9, "name": "GUARDED"}
    _seed_pulse(app_mod, monkeypatch, defcon=bogus_level, news=(),
                strip=None)
    assert app_mod._pulse_data() is None


def test_pulse_status_state_whitelist(app_mod, monkeypatch):
    _seed_pulse(app_mod, monkeypatch, defcon=None, news=(),
                strip=[{"label": "Website", "state": "PWNED"},
                       {"label": "Mail", "state": "Down"}])
    pulse = app_mod._pulse_data()
    assert pulse["status"]["state"] == "Down"  # poisoned state ignored
    _seed_pulse(app_mod, monkeypatch, defcon=None, news=(),
                strip=[{"label": "Website", "state": "PWNED"}])
    assert app_mod._pulse_data() is None


def test_pulse_endpoint_shape(app_mod, monkeypatch):
    _seed_pulse(app_mod, monkeypatch, defcon=DEFCON4, news=NEWS,
                strip=[{"label": "Website", "state": "Operational"}])
    resp = _client(app_mod).get("/api/pulse")
    assert resp.status_code == 200
    data = resp.json()
    assert set(data) <= {"defcon", "headline", "kc_alert", "status"}
    # ESTATE-SIMPLIFY-2026-11-02: hub URLs, as in the builder pin.
    assert data["defcon"] == {"level": 4, "name": "GUARDED",
                              "url": "/operations#cyber-defcon"}
    assert data["status"] == {"state": "Operational",
                              "url": "/book#availability"}
    # nothing beyond the sanitized fields leaks into the payload
    raw = resp.text
    for leak in ("computed_at", "score", "summary", "public_site"):
        assert leak not in raw, leak


def test_pulse_endpoint_empty_when_all_sources_empty(app_mod, monkeypatch):
    _seed_pulse(app_mod, monkeypatch, defcon=None, news=(), strip=None)
    resp = _client(app_mod).get("/api/pulse")
    assert resp.status_code == 200
    assert resp.json() == {}


def test_pulse_band_rendered_and_hidden(app_mod, monkeypatch):
    _seed_pulse(app_mod, monkeypatch, defcon=DEFCON4, news=NEWS,
                strip=[{"label": "Website", "state": "Operational"}])
    body = _client(app_mod).get("/about").text
    assert 'id="pulse-band"' in body
    band = body[body.index('id="pulse-band"'):]
    band = band[:band.index("</div>")]
    assert "Cyber DEFCON" in band and "4 &mdash; GUARDED" in band
    assert 'href="/sentinel-news/kc-scam-one"' in band
    assert "KC utility-bill scam making the rounds" in band
    assert "Systems: Operational" in band
    # the band rides the shared chrome on a second page too
    assert 'id="pulse-band"' in _client(app_mod).get("/faq").text
    # every source empty -> no band markup at all
    _seed_pulse(app_mod, monkeypatch, defcon=None, news=(), strip=None)
    body = _client(app_mod).get("/about").text
    assert 'id="pulse-band"' not in body
    assert "pulse-band" not in body


def test_pulse_title_is_escaped_in_band(app_mod, monkeypatch):
    evil = _news_item("evil-one", "<script>alert(1)</script>")
    _seed_pulse(app_mod, monkeypatch, defcon=None, news=[evil], strip=None)
    body = _client(app_mod).get("/about").text
    band = body[body.index('id="pulse-band"'):]
    assert "<script>alert(1)</script>" not in band
    assert "&lt;script&gt;" in band


def test_pulse_js_contract():
    js = (SRC / "static" / "js" / "pulse.js").read_text(encoding="utf-8")
    assert "fetch('/api/pulse')" in js
    assert "120000" in js  # the sane 120s poll interval
    assert ".innerHTML" not in js  # textContent/createElement only
    assert "textContent" in js and "createElement" in js
    base = (SRC / "templates" / "base.html").read_text(encoding="utf-8")
    assert '<script src="/static/js/pulse.js?v=20261031-1"></script>' in base


# ------------------------------------------------- item 2: threat map
def test_threat_map_data_path_unchanged(app_mod):
    js = (SRC / "static" / "js" / "threat-map.js").read_text(
        encoding="utf-8")
    # same endpoint, same payload fields, same 60s refresh cadence
    assert "fetch('/api/threat-data')" in js
    assert "setInterval(load, 60000)" in js
    for field in ("d.attacks_today", "d.sources_today", "d.markers",
                  "d.arcs", "d.countries", "d.attack_types",
                  "d.families", "d.feed"):
        assert field in js, field
    resp = _client(app_mod).get("/threat-map")
    assert resp.status_code == 200
    assert 'id="tm-focus"' in resp.text


def test_threat_map_motion_is_reduced_motion_gated():
    js = (SRC / "static" / "js" / "threat-map.js").read_text(
        encoding="utf-8")
    assert "prefers-reduced-motion: reduce" in js
    assert "tmReduced" in js
    # the focus timer and the fresh-activity icon both sit behind
    # the reduced-motion gate — no timer starts when it is set
    assert "if (!tmReduced && focusEntries.length > 1)" in js
    assert "focusTimer = setInterval(cycleFocus, 6000)" in js
    assert "if (!tmReduced && seenAttackers)" in js
    assert "pulse-fresh" in js
    css = (SRC / "static" / "style.css").read_text(encoding="utf-8")
    assert ".pulse-fresh" in css and "@keyframes pulseFresh" in css
    # the stylesheet's blanket reduced-motion rule still stands
    assert "@media (prefers-reduced-motion: reduce)" in css


# ---------------------------------------------------- item 3: hero intel
def test_hero_intel_cards_links_and_order(app_mod, monkeypatch):
    _seed_pulse(app_mod, monkeypatch, defcon=DEFCON4, news=NEWS,
                strip=None)
    cards = app_mod._hero_intel()
    # ESTATE-SIMPLIFY-2026-11-02: the DEFCON card points at the
    # /operations hub section and the audit card at /trust's
    # audit-scores section; the KC and News surfaces did not move.
    assert [c["url"] for c in cards] == [
        "/operations#cyber-defcon", "/kc-scam-alerts", "/sentinel-news",
        "/trust#audit-scores"]
    assert cards[0]["title"] == "DEFCON 4 — GUARDED"
    assert cards[1]["title"] == "KC utility-bill scam making the rounds"
    assert cards[2]["title"] == "KC utility-bill scam making the rounds"
    assert app_mod._HERO_AUDIT_SCORE == "82.7"
    assert "82.7" in cards[3]["title"] and "latest audit" in cards[3]["title"]


def test_hero_intel_omits_empty_sources(app_mod, monkeypatch):
    _seed_pulse(app_mod, monkeypatch, defcon=None, news=(), strip=None)
    cards = app_mod._hero_intel()
    # the static-but-true audit card is the only one left
    # (ESTATE-SIMPLIFY-2026-11-02: at its /trust hub anchor)
    assert [c["url"] for c in cards] == ["/trust#audit-scores"]
    _seed_pulse(app_mod, monkeypatch, defcon=DEFCON4, news=(), strip=None)
    cards = app_mod._hero_intel()
    assert [c["url"] for c in cards] == [
        "/operations#cyber-defcon", "/trust#audit-scores"]


def test_hero_intel_rendered_on_operations_home(app_mod, monkeypatch):
    # ESTATE-SIMPLIFY-2026-11-02: /operations is now the Live Intel
    # hub and its absorbed Cyber DEFCON section renders the score
    # breakdown from cyber_defcon.inputs — a field every real
    # computed/migrated level carries (see _compute_cyber_defcon)
    # but the shared DEFCON4 pulse fixture omits. Seed the full
    # real shape here so the hub section renders as in production.
    full_defcon = dict(DEFCON4, inputs={
        "kev_added_7d": 9, "news_threat_watch_7d": 10,
        "news_patch_alert_7d": 5, "dshield_sources_today": 12345})
    _seed_pulse(app_mod, monkeypatch, defcon=full_defcon, news=NEWS,
                strip=None)
    body = _client(app_mod).get("/operations").text
    assert 'id="hi-rotator"' in body
    assert body.count("data-hi-card") == 4
    for url in ("/operations#cyber-defcon", "/kc-scam-alerts",
                "/sentinel-news", "/trust#audit-scores"):
        assert 'href="%s"' % url in body, url
    # exactly the first card starts visible — no-JS/reduced-motion
    # visitors get that static first card
    first = re.search(r'<a class="hi-card hi-active" href="([^"]+)" '
                      r'data-hi-card>', body)
    assert first and first.group(1) == "/operations#cyber-defcon"
    assert body.count("data-hi-card hidden") == 3
    assert '<script src="/static/js/hero-intel.js?v=20261031-1">' in body


def test_hero_intel_js_rotation_contract():
    js = (SRC / "static" / "js" / "hero-intel.js").read_text(
        encoding="utf-8")
    assert "8000" in js  # the calm ~8s cadence
    assert "prefers-reduced-motion: reduce" in js
    assert "SSG.reduced" in js
    # rotation touches visibility only — it builds no content
    assert "innerHTML" not in js and "fetch(" not in js


# ------------------------------------------------ item 7: verified stamp
def test_stamp_fresh_state_renders_monitor_age(app_mod, tmp_path):
    now = _now_ms()
    path = _write_log(tmp_path, _fresh_rows(now))
    stamp = app_mod._verified_stamp_compute(path, now)
    assert stamp == {"minutes": 1, "checked_ms": now - 60_000}
    # the shared parser agrees: same file, same verdict
    strip, newest = app_mod._monitor_state_compute(path, now)
    assert newest == now - 60_000 and strip is not None


def test_stamp_stale_state_hides(app_mod, tmp_path):
    now = _now_ms()
    stale = _write_log(
        tmp_path,
        [{"ts": now - 21 * 60 * 1000, "target": "public_site",
          "ok": True, "ms": 1}], "stale.jsonl")
    assert app_mod._verified_stamp_compute(stale, now) is None
    missing = tmp_path / "missing.jsonl"
    assert app_mod._verified_stamp_compute(missing, now) is None
    # exactly at the strip's threshold the stamp still stands
    edge = _write_log(
        tmp_path,
        [{"ts": now - 20 * 60 * 1000, "target": "public_site",
          "ok": True, "ms": 1}], "edge.jsonl")
    assert app_mod._verified_stamp_compute(edge, now) is not None


def test_stamp_rendered_and_hidden_on_pages(app_mod, tmp_path, monkeypatch):
    now = _now_ms()
    path = _write_log(tmp_path, _fresh_rows(now))
    monkeypatch.setattr(app_mod, "AVAILABILITY_LOG_PATH", path)
    app_mod._verified_stamp_cache.update({"key": None, "value": None})
    app_mod._status_strip_cache.update({"key": None, "value": None})
    body = _client(app_mod).get("/about").text
    assert 'id="verified-stamp"' in body
    assert 'data-checked-ms="%d"' % (now - 60_000) in body
    assert "Independently checked 1 minute ago" in body
    # stale: the stamp hides rather than lying
    stale = _write_log(
        tmp_path,
        [{"ts": now - 3600_000, "target": t, "ok": True, "ms": 1}
         for t in ("public_site", "mail_imap_993")], "stale2.jsonl")
    monkeypatch.setattr(app_mod, "AVAILABILITY_LOG_PATH", stale)
    app_mod._verified_stamp_cache.update({"key": None, "value": None})
    body = _client(app_mod).get("/about").text
    assert 'id="verified-stamp"' not in body
    assert "Independently checked" not in body


def test_stamp_poisoned_fixture_renders_nothing_dangerous(
        app_mod, tmp_path, monkeypatch):
    now = _now_ms()
    payload = "<script>alert(1)</script>"
    rows = _fresh_rows(now)
    rows += [
        {"ts": now - 5_000, "target": "secret_internal_probe",
         "ok": False, "ms": 1, "note": payload, "label": "PWNED",
         "detail": "127.0.0.1:8443 /opt/sentinel-live"},
        {"ts": now - 5_000, "target": payload, "ok": False, "ms": 1},
    ]
    path = _write_log(tmp_path, rows, "poison.jsonl")
    stamp = app_mod._verified_stamp_compute(path, now)
    assert stamp == {"minutes": 1, "checked_ms": now - 60_000}
    monkeypatch.setattr(app_mod, "AVAILABILITY_LOG_PATH", path)
    app_mod._verified_stamp_cache.update({"key": None, "value": None})
    body = _client(app_mod).get("/about").text
    assert 'id="verified-stamp"' in body
    for leak in (payload, "alert(1)", "PWNED", "secret_internal_probe",
                 "127.0.0.1", "/var/lib/sentinel-status"):
        assert leak not in body, leak


def test_stamp_shares_the_strip_parser(app_mod):
    # one parser, by source inspection: the stamp compute reads
    # _monitor_state_compute, and the strip compute is a wrapper
    # over the same function — there is no second log parser.
    src = (SRC / "app.py").read_text(encoding="utf-8")
    assert src.count("def _monitor_state_compute") == 1
    stamp_fn = src[src.index("def _verified_stamp_compute"):
                   src.index("def _verified_stamp()")]
    assert "_monitor_state_compute(path, now_ms)" in stamp_fn
    strip_fn = src[src.index("def _status_strip_compute"):
                   src.index("def _monitor_state_compute")]
    assert "_monitor_state_compute(path, now_ms)[0]" in strip_fn
    # exactly one place opens the monitor log for these surfaces
    assert src.count('open(path, "rb")') == 1


def test_verified_js_ticks_and_hides_when_stale():
    js = (SRC / "static" / "js" / "verified.js").read_text(encoding="utf-8")
    assert "data-checked-ms" in js  # value originates server-side
    assert "20 * 60 * 1000" in js  # the strip's own staleness rule
    assert "el.hidden = true" in js
    assert "fetch(" not in js  # the ticker never re-reads a source
    base = (SRC / "templates" / "base.html").read_text(encoding="utf-8")
    assert '<script src="/static/js/verified.js?v=20261031-1"></script>' \
        in base


# ------------------------------------------------------- cross-cutting
def test_no_inline_js_anywhere_new():
    for tpl in ("base.html", "index.html", "threat_map.html"):
        text = (SRC / "templates" / tpl).read_text(encoding="utf-8")
        for m in re.finditer(r"<script(?![^>]*\bsrc=)[^>]*>", text):
            # SEO-META-FIX-2026-11-25: JSON-LD data blocks (the base
            # site schema, live in production since SEO-2026-11-25)
            # are data, not executable inline JS — exempt by type.
            if "ld+json" in m.group(0):
                continue
            assert "src=" in m.group(0), (tpl, m.group(0))
    for name in ("pulse.js", "verified.js", "hero-intel.js",
                 "threat-map.js"):
        js = (SRC / "static" / "js" / name).read_text(encoding="utf-8")
        assert "eval(" not in js and "document.write" not in js


def test_palette_guard_new_css_uses_existing_tokens():
    css = (SRC / "static" / "style.css").read_text(encoding="utf-8")
    block = css[css.index("ROUND3-2026-10-31"):]
    for banned in ("purple", "#a855f7", "gold"):
        assert banned not in block.lower(), banned
    assert "var(--grn)" in block and "var(--panel" in block
