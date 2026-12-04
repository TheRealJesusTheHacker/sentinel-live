"""Lane A public-site sweep pins (2026-10-30).

Accuracy fixes from the owner-ordered full-estate sweep, Lane A:
  * /who-we-protect and /faq no longer phrase their examples as an
    existing call history (baseline: the first paid booking is
    still ahead — capability framing only).
  * /privacy names every third party a visitor can actually touch:
    the fourth map page (Internet Weather), the Breach Check
    services (XposedOrNot, HIBP Pwned Passwords), and the static
    homepage's Google Fonts load; the form-fields sentence matches
    both forms; the date moved with the change.
  * /cyber-defcon carries the same not-the-official-level label
    the geopolitical page carries.
  * /threat-map no longer leaks internal key-configuration
    language to visitors.
  * The public /operations board no longer links visitors into
    the gated /news briefing; its news card goes to the public
    Sentinel News page.
"""
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent


@pytest.fixture(scope="module")
def app_mod(tmp_path_factory):
    work = tmp_path_factory.mktemp("lanea") / "app"
    shutil.copytree(SRC, work, ignore=shutil.ignore_patterns(
        ".venv*", "__pycache__", "data", "logs", ".git"))
    spec = importlib.util.spec_from_file_location("lanea_app", work / "app.py")
    mod = importlib.util.module_from_spec(spec)
    sys.modules["lanea_app"] = mod
    spec.loader.exec_module(mod)
    return mod


def _flat(client, path):
    import re
    body = client.get(path).text
    return re.sub(r"\s+", " ", body)


def test_who_we_protect_examples_not_call_history(app_mod):
    body = _flat(TestClient(app_mod.app), "/who-we-protect").lower()
    assert "common calls" not in body
    assert "calls commonly come from" not in body
    assert "kinds of places sentinel is built to protect" in body
    assert "it was never a fence" in body


def test_faq_no_implied_history(app_mod):
    body = _flat(TestClient(app_mod.app), "/faq").lower()
    assert "most common starting point" not in body
    assert "first call usually starts with" not in body


def test_privacy_names_all_third_parties(app_mod):
    body = _flat(TestClient(app_mod.app), "/privacy")
    # SITE-CONTENT-AUDIT-2026-10-31: "Google Fonts" was pinned here
    # while /privacy disclosed the static homepage's Google Fonts
    # loading. No surface loads Google Fonts anymore (typefaces are
    # self-hosted; test_design_pass/test_theme_palette pin that no
    # Google Fonts URL may appear), so the disclosure sentence was
    # removed as false and this pin now follows the corrected text.
    for phrase in ("four map pages", "Internet Weather",
                   "XposedOrNot", "Pwned Passwords", "one stated",
                   "Last updated: October 31, 2026."):
        assert phrase in body, phrase


def test_cyber_defcon_not_official_label(app_mod):
    body = _flat(TestClient(app_mod.app), "/cyber-defcon")
    assert "official U.S. DEFCON level is classified" in body


def test_threat_map_no_internal_config_language(app_mod):
    body = _flat(TestClient(app_mod.app), "/threat-map")
    assert "abuse.ch key is configured" not in body
    assert "key is configured" not in body


def test_operations_news_card_is_public(app_mod):
    body = _flat(TestClient(app_mod.app), "/operations")
    assert 'href="/news"' not in body
    assert 'href="/sentinel-news"' in body
