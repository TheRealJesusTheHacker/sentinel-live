"""F-02 pins (2026-11-08) — Turnstile render gating.

Finding F-02: the Cloudflare Turnstile widget + api.js rendered
unconditionally on every form page while turnstile.enabled=false
in config — an unjustified third-party script on form pages.
Server-side verification (_verify_turnstile) was already a
correct no-op when disabled; only the render side was ungated.

The fix (prepared patch F02-PREPARED-PATCH.patch, applied
2026-11-08):
- app.py _ctx() exposes "turnstile_enabled" from
  config["turnstile"]["enabled"].
- Every widget div and api.js script tag in the 20 form
  templates is wrapped in {% if turnstile_enabled %}…{% endif %},
  markup inside byte-identical, so enabling restores today's
  exact rendering.
- Static trio (site/index.html, site/report-issue/index.html,
  site/ticket/index.html) — recommendation (b): widget+script
  removed while disabled (no render step exists to gate them;
  the server check is a no-op while disabled, and enabling
  Turnstile restores them in the same change).

Pins:
1. Disabled (the test-config default): each affected route
   renders with NO cf-turnstile and NO challenges.cloudflare.com.
2. Enabled via monkeypatched config: the same routes render the
   widget + script exactly as before (sitekey asserted) — this
   also proves every render path passes through _ctx(), because
   a falsy Undefined would hide the widget even when enabled.
3. Source pins: no unguarded Turnstile markup remains in any
   template, and the static trio carries none at all.
"""
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

SITEKEY = "0x4AAAAAAFuAUo_GmKdNKvjF"
WIDGET = "cf-turnstile"
SCRIPT_HOST = "challenges.cloudflare.com"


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
    tmp = tmp_path_factory.mktemp("sl-f02-turnstile-gating")
    return _load_app(tmp, "sl_app_f02_turnstile_gating")


# One route per Turnstile-bearing template family (EN + ES),
# including the hub partials via /tools and /breach-check.
ROUTES = (
    "/contact",                      # contact.html
    "/book",                         # book.html
    "/start-a-project",              # start_project.html
    "/refer",                        # refer.html
    "/ask-a-hacker",                 # ask_a_hacker.html
    "/clinic",                       # clinic.html
    "/sentinel-news",                # sentinel_news.html
    "/kc-scam-alerts",               # kc_scam_alerts.html
    "/breach-check",                 # breach_check.html + hub partial
    "/domain-check",                 # domain_check.html + hub partial
    "/tools",                        # tools.html + hub partials
    "/security-scorecard",           # scorecard.html
    "/newsletter/unsubscribe",       # subscribe_result.html (form mode)
    "/es/contacto",                  # es_contact.html
    "/es/reservar",                  # es_book.html
    "/es/recomendar",                # es_refer.html
    "/es/evaluacion-de-seguridad",   # es_scorecard.html
)


@pytest.mark.parametrize("route", ROUTES)
def test_no_turnstile_markup_when_disabled(app_mod, route):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(route)
    assert resp.status_code == 200, route
    assert WIDGET not in resp.text, route
    assert SCRIPT_HOST not in resp.text, route


@pytest.mark.parametrize("route", ROUTES)
def test_turnstile_renders_when_enabled(app_mod, route, monkeypatch):
    monkeypatch.setitem(
        app_mod.config, "turnstile",
        {"enabled": True, "secret_key": "f02-test-secret"})
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(route)
    assert resp.status_code == 200, route
    assert WIDGET in resp.text, route
    assert SITEKEY in resp.text, route
    assert SCRIPT_HOST in resp.text, route


def test_ctx_exposes_turnstile_flag():
    src = (SRC / "app.py").read_text(encoding="utf-8")
    assert '"turnstile_enabled": bool(' in src
    assert '(config.get("turnstile") or {}).get("enabled")' in src


TURNSTILE_TEMPLATES = (
    "_hub_breach_check.html", "_hub_domain_check.html",
    "ask_a_hacker.html", "book.html", "breach_check.html",
    "clinic.html", "contact.html", "domain_check.html",
    "es_book.html", "es_contact.html", "es_refer.html",
    "es_scorecard.html", "kc_scam_alerts.html",
    "newsletter_unsubscribe.html", "refer.html", "scorecard.html",
    "sentinel_news.html", "start_project.html",
    "subscribe_result.html", "tools.html",
)


@pytest.mark.parametrize("name", TURNSTILE_TEMPLATES)
def test_template_turnstile_markup_is_guarded(name):
    lines = (SRC / "templates" / name).read_text(
        encoding="utf-8").splitlines()
    hits = [ln for ln in lines if WIDGET in ln or SCRIPT_HOST in ln]
    assert hits, name  # the template really carries Turnstile markup
    for ln in hits:
        assert "turnstile_enabled" in ln, (name, ln)


def test_no_unguarded_turnstile_anywhere_in_templates():
    offenders = []
    for path in sorted((SRC / "templates").rglob("*.html")):
        for ln in path.read_text(encoding="utf-8").splitlines():
            if (WIDGET in ln or SCRIPT_HOST in ln) \
                    and "turnstile_enabled" not in ln:
                offenders.append((path.name, ln.strip()))
    assert offenders == []


STATIC_TRIO = (
    "site/index.html",
    "site/report-issue/index.html",
    "site/ticket/index.html",
)


@pytest.mark.parametrize("rel", STATIC_TRIO)
def test_static_trio_carries_no_turnstile_while_disabled(rel):
    text = (SRC / rel).read_text(encoding="utf-8")
    assert WIDGET not in text, rel
    assert SCRIPT_HOST not in text, rel
