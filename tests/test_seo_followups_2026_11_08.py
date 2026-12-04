"""SEO follow-ups 2026-11-08 — owner "Do both" pins, as revised by
TOPICAL-RELEVANCE-2026-11-11 Lane A-SITE (owner order 2026-11-11
09:29 CT, reversing the sitewide-noindex decision FOR PUBLIC
CONTENT ONLY).

Part 1 (revised): the static trio is SPLIT, not uniform — the
hand-static homepage (site/index.html, served at /) is public
content and carries index,follow, while /report-issue/ and /ticket/
are utility forms and KEEP noindex,nofollow. Templated public
pages (via base.html / base_es.html) carry index,follow; the
keep-list surfaces — the widget embed fragments, the Night Watch
error/maintenance templates (asserted in
test_nightwatch_2026_11_08.py, untouched), the gated operator
pages (/admin, /status, /news — admin-key gated) and the
transactional result pages — keep noindex,nofollow through the
base templates' {% block robots %} override.

Part 2: /llms.txt — unchanged (factual, app-served well-known
file; pins hold it to the public-content honesty rails).
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

NOINDEX_META = 'name="robots" content="noindex, nofollow"'
INDEX_META = 'name="robots" content="index, follow"'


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
    tmp = tmp_path_factory.mktemp("sl-seo-followups")
    return _load_app(tmp, "sl_app_seo_followups")


def _client(app_mod):
    return TestClient(app_mod.app, raise_server_exceptions=False)


# ------------------------------------------------- part 1: static trio
# TOPICAL-RELEVANCE-2026-11-11: the trio is split by class, not
# uniform. The homepage is public content (indexable); the two
# utility forms keep noindex.
STATIC_INDEXABLE = (
    ("site/index.html", "/"),
)
STATIC_NOINDEX = (
    ("site/report-issue/index.html", "/report-issue/"),
    ("site/ticket/index.html", "/ticket/"),
)
# Keep-list surfaces rendered from templates (base-template robots
# block overrides, or standalone fragments): route -> expected meta.
KEEP_LIST_ROUTES = (
    "/widget/kc-weather", "/widget/kc-weather/es",
)
PUBLIC_TEMPLATED_SAMPLE = (
    "/", "/about", "/services", "/prices", "/library",
    "/kc-cyber-weather",
)


def test_static_homepage_indexable_file_and_served(app_mod):
    for rel, route in STATIC_INDEXABLE:
        text = (SRC / rel).read_text(encoding="utf-8")
        assert INDEX_META in text, rel
        assert NOINDEX_META not in text, rel
        resp = _client(app_mod).get(route)
        assert resp.status_code == 200, route
        assert INDEX_META in resp.text, route
        assert NOINDEX_META not in resp.text, route


def test_static_utility_forms_stay_noindex(app_mod):
    for rel, route in STATIC_NOINDEX:
        text = (SRC / rel).read_text(encoding="utf-8")
        assert NOINDEX_META in text, rel
        resp = _client(app_mod).get(route)
        assert resp.status_code == 200, route
        assert NOINDEX_META in resp.text, route


def test_templated_public_pages_indexable(app_mod):
    # the base templates' default robots block is index,follow
    client = _client(app_mod)
    for route in PUBLIC_TEMPLATED_SAMPLE:
        resp = client.get(route)
        assert resp.status_code == 200, route
        assert INDEX_META in resp.text, route
        assert NOINDEX_META not in resp.text, route


def test_widget_fragments_stay_noindex(app_mod):
    # the embed fragments are standalone (do not extend base);
    # their own meta keeps them out of the index.
    client = _client(app_mod)
    for route in KEEP_LIST_ROUTES:
        resp = client.get(route)
        assert resp.status_code == 200, route
        assert NOINDEX_META in resp.text, route
        assert INDEX_META not in resp.text, route


def test_base_templates_default_indexable_and_override_kept():
    # the mechanism itself: base default is index,follow, and the
    # keep-list templates override it through {% block robots %}.
    for rel in ("templates/base.html", "templates/base_es.html"):
        text = (SRC / rel).read_text(encoding="utf-8")
        assert '{% block robots %}index, follow{% endblock %}' in text, rel
        assert 'content="noindex, nofollow"' not in text, rel
    for rel in ("templates/admin.html", "templates/status.html",
                "templates/news.html", "templates/newsletter_confirm.html",
                "templates/newsletter_unsubscribe.html",
                "templates/subscribe_result.html",
                "templates/breach_watch_result.html",
                "templates/kc_alerts_result.html"):
        text = (SRC / rel).read_text(encoding="utf-8")
        assert '{% block robots %}noindex, nofollow{% endblock %}' in text, rel
    # the Night Watch error/maintenance templates keep their own
    # standalone noindex meta (header pins live in
    # test_nightwatch_2026_11_08.py).
    for rel in ("templates/404.html", "templates/404_es.html",
                "templates/500.html", "templates/500_es.html",
                "templates/maintenance.html", "templates/maintenance_es.html",
                "templates/widget_kc_weather.html",
                "templates/widget_kc_weather_es.html",
                "templates/widget_kc_weather_compact.html",
                "templates/widget_kc_weather_compact_es.html"):
        text = (SRC / rel).read_text(encoding="utf-8")
        assert NOINDEX_META in text, rel


# ------------------------------------------------------ part 2: llms.txt
def test_llms_txt_served(app_mod):
    resp = _client(app_mod).get("/llms.txt")
    assert resp.status_code == 200
    assert resp.headers["content-type"].startswith("text/plain")
    # the served bytes are the module constant, nothing rendered
    assert resp.text == app_mod.LLMS_TXT


def test_llms_txt_identity_block(app_mod):
    text = app_mod.LLMS_TXT
    assert text.startswith("# Sentinel Safeguard LLC\n")
    for fact in ("Kansas City, Missouri", "sentinel@sentinelsafeguard.net",
                 "(816) 533-8418", "By appointment only",
                 "by appointment only"):
        assert fact in text, fact
    for section in ("## Services", "## Booking & contact",
                    "## About & trust", "## Learn & free tools",
                    "## En español"):
        assert section in text, section


def test_llms_txt_names_full_published_catalog(app_mod):
    text = app_mod.LLMS_TXT
    for name, _path, _figure in app_mod.PRICES_SERVICES:
        assert name in text, name


def test_llms_txt_links_are_real_paths(app_mod):
    urls = re.findall(r"\((https://[^)\s]+)\)", app_mod.LLMS_TXT)
    assert len(urls) >= 20
    sitemap = {p.rstrip("/") for p in app_mod._SITEMAP_PATHS}
    external_ok = {"https://academy.sentinelsafeguard.net"}
    # R2-SITE-FIX-2026-11-11 (B-1) HONEST RE-PIN: /report-issue was
    # removed from _SITEMAP_PATHS because the page serves noindex
    # by owner design — a sitemap entry contradicted it. llms.txt
    # still names it because it IS a real, served path (the
    # intake form), so exactly this one llms link is exempt from
    # the sitemap-membership rule and is instead pinned as a
    # served 200 below. No other exemption is permitted.
    unsitemapped_ok = {"/report-issue"}
    seen_unsitemapped = set()
    for url in urls:
        if url in external_ok or url == "https://academy.sentinelsafeguard.net/":
            continue
        assert url.startswith("https://sentinelsafeguard.net"), url
        path = url[len("https://sentinelsafeguard.net"):] or "/"
        if path.rstrip("/") in unsitemapped_ok:
            seen_unsitemapped.add(path.rstrip("/"))
            continue
        assert path.rstrip("/") in sitemap, url
    assert seen_unsitemapped == unsitemapped_ok
    resp = TestClient(app_mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000)).get("/report-issue/")
    assert resp.status_code == 200


def test_llms_txt_honesty_rails(app_mod):
    low = app_mod.LLMS_TXT.lower()
    for banned in ("liberty", "testimonial", "review", "our clients",
                   "clients include", "satisfied", "insured", "bonded",
                   "security+", "guarantee"):
        assert banned not in low, banned
