"""Estate additions wave 2 pins (ADDITIONS2-2026-10-31, owner order).

Item 2 — the 10-minute self-check on /assessment: a guided,
one-question-at-a-time walk ADDED alongside the existing ten-
question form (which is untouched and keeps working exactly as
before). The walk's scoring is client-side only, in an external
script that makes no network calls at all; the result is a banded
plain-English read (what is solid / fix first, in priority order),
never a pseudo-precise score, and it closes at the /book CTA.

Item 5 — the public status strip in the shared footer: rendered
from the availability monitor's JSONL log, sanitized at the app
layer by an explicit whitelist table ({Website, Academy, Demo,
Mail} x {Operational, Degraded, Down}). Internal target names,
ports, IPs, paths, and free text from the log never reach the
page — the log contributes only booleans + timestamps for named
targets. Missing or stale (>20 min; the probe writes about every
5 minutes) state renders NO strip rather than a guessed state.
Academy and Demo are whitelisted but have no monitor target, so
they are omitted — no data, no claim.

ITEM 5c (ADDITIONS3-2026-10-31, probes-crew handoff): the monitor
now writes academy_loopback and demo_loopback lines, so the strip
table maps Academy and Demo to their own targets and all four
labels render when the log carries fresh lines for them. The
poisoned-fixture guarantees below are unchanged: internal names
never render, only the four public labels, and a service with no
fresh line of its own is still omitted — no data, no claim.
"""
import importlib.util
import json
import re
import shutil
import sys
import time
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
    tmp = tmp_path_factory.mktemp("sl-additions2")
    return _load_app(tmp, "sl_app_additions2")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(text.split())


WALK_KEYS = ["router", "updates", "backups", "mfa", "passwords",
             "wifi", "locks", "training", "antivirus", "plan"]

ALL_TARGETS = ["public_site", "live_loopback", "command_gate",
               "command_loopback", "mail_imap_993", "mail_submit_587",
               "mail_smtp_25", "tunnel_public_dns"]


def _now_ms():
    return int(time.time() * 1000)


def _write_log(tmp_path, rows, name="availability.jsonl"):
    p = tmp_path / name
    p.write_text("".join(
        (r if isinstance(r, str) else json.dumps(r)) + "\n"
        for r in rows), encoding="utf-8")
    return p


def _fresh_rows(now, ok_map=None):
    ok_map = ok_map or {}
    return [{"ts": now - 60_000, "target": t,
             "ok": ok_map.get(t, True), "ms": 10} for t in ALL_TARGETS]


# ------------------------------------------------------- item 2: walk
def test_walk_structure_is_additive(app_mod):
    body = _client(app_mod).get("/assessment").text
    assert 'id="self-check"' in body
    # ten steps, in the form's question order, keys matching
    steps = re.findall(r'class="sc-step" data-key="([a-z]+)"', body)
    assert steps == WALK_KEYS
    # every step offers the same three large-target answers
    assert body.count('data-value="yes"') == 10
    assert body.count('data-value="no"') == 10
    assert body.count('data-value="unsure"') == 10
    walk = body[body.index('id="self-check"'):body.index('id="questions"')]
    assert "<form" not in walk  # the walk is not a form; nothing submits
    assert walk.count('type="button"') == 32  # 30 answers + Back + restart
    assert 'id="sc-progress"' in walk and 'max="10"' in walk
    assert 'id="sc-back"' in walk
    assert "<noscript>" in walk  # graceful no-JS state is spelled out
    # the result panel: banded read + solid/fix-first + /book CTA
    assert 'id="sc-results" hidden' in body
    assert 'id="sc-band"' in body
    assert "What is solid" in body
    assert "Fix first, in this order" in body
    results = body[body.index('id="sc-results"'):]
    assert 'href="/book"' in results
    # the walk's script is external (strict CSP) and versioned
    assert "/static/js/self-check.js?v=20261031-1" in body
    # the existing form is untouched and still fully present
    assert 'id="assess-form"' in body
    assert body.count('class="assess-q"') == 10
    assert "/static/js/assessment.js?v=20261031-1" in body
    assert 'id="assess-submit"' in body


def test_walk_questions_are_server_rendered_no_js_needed():
    # Core content without JS: every walk question is in the
    # template bytes themselves, not injected by the script.
    tpl = (SRC / "templates" / "assessment.html").read_text(
        encoding="utf-8")
    for needle in ("admin password on your router",
                   "install updates on their own",
                   "could you get your files back",
                   "a second step",
                   "kept in a password manager",
                   "guest Wi-Fi a separate network",
                   "screens lock themselves",
                   "spot a fake invoice email",
                   "protective software running",
                   "the first call to make"):
        assert needle in tpl, needle
    js = (SRC / "static" / "js" / "self-check.js").read_text(
        encoding="utf-8")
    assert "admin password on your router" not in js


def test_self_check_js_makes_no_network_calls_at_all():
    js = (SRC / "static" / "js" / "self-check.js").read_text(
        encoding="utf-8")
    for bad in ("fetch(", "XMLHttpRequest", "sendBeacon", "WebSocket",
                "EventSource", "/api/", "import("):
        assert bad not in js, bad
    # answers live and die in a page-local object
    assert "var answers = {}" in js
    assert "answers[key]" in js


def test_self_check_js_result_is_banded_and_prioritized():
    js = (SRC / "static" / "js" / "self-check.js").read_text(
        encoding="utf-8")
    # banded plain-English reads — and no numeric score anywhere
    for band in ("Strong basics", "A solid start", "Several gaps",
                 "A clear starting point"):
        assert band in js, band
    assert "/ 100" not in js and "/100" not in js
    assert "Score:" not in js and "out of 100" not in js
    # fix-first order is an explicit priority table, MFA + backups
    # (account takeover, unrecoverable data) ahead of hygiene
    m = re.search(r"var PRIORITY = \[(.*?)\];", js, re.S)
    assert m, "PRIORITY table"
    order = re.findall(r'"([a-z]+)"', m.group(1))
    assert order == ["mfa", "backups", "router", "passwords",
                     "updates", "antivirus", "wifi", "locks",
                     "training", "plan"]
    # result lists are built with textContent, never an HTML sink
    assert "textContent" in js
    assert "innerHTML" not in js


def test_self_check_controls_are_large_and_keyboard_native():
    css = (SRC / "static" / "style.css").read_text(encoding="utf-8")
    for sel in (".sc-answer", ".sc-back"):
        m = re.search(re.escape(sel) + r"(?:\s*\{|,[^{]*\{)([^}]*)", css)
        assert m and "min-height: 44px" in m.group(1), sel
    # answers/back/restart are real <button type="button"> elements
    # (focusable, Enter/Space native) — pinned in the structure test
    # via type="button" counts; the script wires click handlers and
    # moves focus as the walk advances.
    js = (SRC / "static" / "js" / "self-check.js").read_text(
        encoding="utf-8")
    assert 'addEventListener("click"' in js
    assert "first.focus()" in js
    assert 'setAttribute("aria-pressed"' in js


# ------------------------------------------------- item 5: status strip
def test_whitelist_table_is_exact_and_uses_real_targets(app_mod):
    labels = [label for label, _ in app_mod._STATUS_STRIP_SERVICES]
    # HERMES-COVERAGE-2026-11-21: Hermes joins the strip (audit
    # blocker #2 fix), mapped to hermes_loopback only.
    assert labels == ["Website", "Academy", "Demo", "Mail", "Hermes"]
    known = {t for t, _ in app_mod._AVAIL_TARGETS}
    # ITEM 5c (ADDITIONS3-2026-10-31): academy_loopback and
    # demo_loopback are real monitor-written probe names (verified
    # live by the probes crew) that are deliberately NOT in
    # _AVAIL_TARGETS — that table is the /availability page's
    # display set, and 5c changes the strip only. They are the
    # exact, only exceptions to the membership pin below.
    # HERMES-COVERAGE-2026-11-21: hermes_loopback is the third
    # exception, on the same terms (real monitor-written probe,
    # strip-only, not an /availability display target).
    known |= {"academy_loopback", "demo_loopback", "hermes_loopback"}
    for _label, targets in app_mod._STATUS_STRIP_SERVICES:
        for t in targets:
            assert t in known, t  # mapped targets are real probes
    # internal-only probes are never mapped to a public label
    mapped = {t for _l, ts in app_mod._STATUS_STRIP_SERVICES for t in ts}
    assert "command_gate" not in mapped
    assert "command_loopback" not in mapped
    assert app_mod._STATUS_STRIP_STALE_MS == 20 * 60 * 1000


def test_strip_all_operational(app_mod, tmp_path):
    now = _now_ms()
    path = _write_log(tmp_path, _fresh_rows(now))
    strip = app_mod._status_strip_compute(path, now)
    # Academy/Demo have no monitor target: omitted, never guessed
    assert strip == [{"label": "Website", "state": "Operational"},
                     {"label": "Mail", "state": "Operational"}]


def test_strip_degraded_and_down(app_mod, tmp_path):
    now = _now_ms()
    rows = _fresh_rows(now, {"mail_smtp_25": False})
    strip = app_mod._status_strip_compute(_write_log(tmp_path, rows), now)
    assert {"label": "Mail", "state": "Degraded"} in strip
    assert {"label": "Website", "state": "Operational"} in strip
    rows = _fresh_rows(now, {"mail_imap_993": False,
                             "mail_submit_587": False,
                             "mail_smtp_25": False,
                             "tunnel_public_dns": False})
    strip = app_mod._status_strip_compute(
        _write_log(tmp_path, rows, "b.jsonl"), now)
    assert {"label": "Mail", "state": "Down"} in strip
    assert {"label": "Website", "state": "Degraded"} in strip


def test_strip_uses_latest_entry_per_target(app_mod, tmp_path):
    now = _now_ms()
    rows = _fresh_rows(now)
    rows.append({"ts": now - 30_000, "target": "public_site",
                 "ok": False, "ms": 9})  # newer failure wins
    strip = app_mod._status_strip_compute(_write_log(tmp_path, rows), now)
    assert {"label": "Website", "state": "Degraded"} in strip


def test_strip_missing_empty_or_stale_renders_nothing(app_mod, tmp_path):
    now = _now_ms()
    assert app_mod._status_strip_compute(
        tmp_path / "missing.jsonl", now) is None
    empty = _write_log(tmp_path, [], "empty.jsonl")
    assert app_mod._status_strip_compute(empty, now) is None
    stale = _write_log(
        tmp_path,
        [{"ts": now - 21 * 60 * 1000, "target": t, "ok": True, "ms": 1}
         for t in ALL_TARGETS], "stale.jsonl")
    assert app_mod._status_strip_compute(stale, now) is None
    # just inside the threshold (19 min) still renders
    freshish = _write_log(
        tmp_path,
        [{"ts": now - 19 * 60 * 1000, "target": t, "ok": True, "ms": 1}
         for t in ALL_TARGETS], "freshish.jsonl")
    assert app_mod._status_strip_compute(freshish, now) is not None


def test_strip_ignores_torn_future_and_nonbool_lines(app_mod, tmp_path):
    now = _now_ms()
    rows = _fresh_rows(now)
    rows.append('{"ts": torn')
    rows.append({"ts": now - 10_000, "target": "public_site",
                 "ok": "yes", "ms": 1})  # non-boolean ok: ignored
    rows.append({"ts": now + 3600_000, "target": "public_site",
                 "ok": False, "ms": 1})  # future-dated: ignored
    strip = app_mod._status_strip_compute(_write_log(tmp_path, rows), now)
    assert {"label": "Website", "state": "Operational"} in strip


def test_strip_poisoned_fixture_renders_only_whitelist(
        app_mod, tmp_path, monkeypatch):
    now = _now_ms()
    payload = "<script>alert(1)</script>"
    rows = _fresh_rows(now)
    rows += [
        # extra internal target, failing, with free-text payloads
        {"ts": now - 5_000, "target": "secret_internal_probe",
         "ok": False, "ms": 1, "note": payload, "label": "PWNED",
         "state": "PWNED", "detail": "127.0.0.1:8443 /opt/sentinel-live"},
        # a target literally named like a public label is NOT a key
        {"ts": now - 5_000, "target": "Website", "ok": False, "ms": 1},
        # a payload as the target name itself
        {"ts": now - 5_000, "target": payload, "ok": False, "ms": 1},
        # the gated Command probes failing must not surface either
        {"ts": now - 5_000, "target": "command_gate", "ok": False,
         "ms": 1},
    ]
    path = _write_log(tmp_path, rows)
    strip = app_mod._status_strip_compute(path, now)
    assert strip == [{"label": "Website", "state": "Operational"},
                     {"label": "Mail", "state": "Operational"}]
    monkeypatch.setattr(app_mod, "AVAILABILITY_LOG_PATH", path)
    app_mod._status_strip_cache.update({"key": None, "value": None})
    body = _client(app_mod).get("/about").text
    assert 'class="status-strip"' in body
    assert "Website: Operational" in body
    assert "Mail: Operational" in body
    for leak in (payload, "alert(1)", "PWNED", "secret_internal_probe",
                 "public_site", "live_loopback", "tunnel_public_dns",
                 "mail_imap_993", "mail_submit_587", "mail_smtp_25",
                 "command_gate", "command_loopback", "127.0.0.1",
                 "/var/lib/sentinel-status"):
        assert leak not in body, leak
    # whitelisted-but-unmonitored services render nothing at all
    strip_html = body[body.index('class="status-strip"'):]
    strip_html = strip_html[:strip_html.index("</div>")]
    assert "Academy" not in strip_html and "Demo" not in strip_html
    # the strip rides the shared chrome: a second page carries it too
    assert 'class="status-strip"' in _client(app_mod).get("/faq").text


def test_strip_absent_from_page_when_state_missing_or_stale(
        app_mod, tmp_path, monkeypatch):
    now = _now_ms()
    monkeypatch.setattr(app_mod, "AVAILABILITY_LOG_PATH",
                        tmp_path / "missing.jsonl")
    app_mod._status_strip_cache.update({"key": None, "value": None})
    body = _client(app_mod).get("/about").text
    assert body.find('class="status-strip"') == -1
    assert "Systems:" not in body
    stale = _write_log(
        tmp_path,
        [{"ts": now - 3600_000, "target": t, "ok": True, "ms": 1}
         for t in ALL_TARGETS], "stale.jsonl")
    monkeypatch.setattr(app_mod, "AVAILABILITY_LOG_PATH", stale)
    app_mod._status_strip_cache.update({"key": None, "value": None})
    body = _client(app_mod).get("/about").text
    assert 'class="status-strip"' not in body
    assert "Operational" not in body


# ------------------------------------------- item 5c: strip closeout
def test_strip_academy_demo_render_from_their_own_targets(
        app_mod, tmp_path, monkeypatch):
    # ITEM 5c (ADDITIONS3-2026-10-31): fixture lines for the two
    # loopback targets the monitor now writes make Academy and
    # Demo render alongside Website and Mail — each from its OWN
    # target only (Demo down while Academy stays operational).
    now = _now_ms()
    rows = _fresh_rows(now)
    rows.append({"ts": now - 60_000, "target": "academy_loopback",
                 "ok": True, "ms": 4})
    rows.append({"ts": now - 60_000, "target": "demo_loopback",
                 "ok": False, "ms": 4})
    path = _write_log(tmp_path, rows, "with5c.jsonl")
    strip = app_mod._status_strip_compute(path, now)
    assert strip == [
        {"label": "Website", "state": "Operational"},
        {"label": "Academy", "state": "Operational"},
        {"label": "Demo", "state": "Down"},
        {"label": "Mail", "state": "Operational"},
    ]
    # rendered: all four public labels, and the internal target
    # names still never reach the page (poison discipline intact)
    monkeypatch.setattr(app_mod, "AVAILABILITY_LOG_PATH", path)
    app_mod._status_strip_cache.update({"key": None, "value": None})
    body = _client(app_mod).get("/about").text
    strip_html = body[body.index('class="status-strip"'):]
    strip_html = strip_html[:strip_html.index("</div>")]
    for text in ("Website: Operational", "Academy: Operational",
                 "Demo: Down", "Mail: Operational"):
        assert text in strip_html, text
    for leak in ("academy_loopback", "demo_loopback", "public_site",
                 "mail_imap_993"):
        assert leak not in body, leak
    # and with NO fresh line of their own, Academy/Demo are still
    # omitted — the mapping alone never invents a state
    bare = app_mod._status_strip_compute(
        _write_log(tmp_path, _fresh_rows(now), "bare5c.jsonl"), now)
    assert bare == [{"label": "Website", "state": "Operational"},
                    {"label": "Mail", "state": "Operational"}]
