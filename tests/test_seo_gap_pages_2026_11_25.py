"""SEO-GAPS-2026-11-25 pins (owner keyword targets, 2026-11-25).

The owner's ten SEO keyword targets had three gaps: no page for
"cyber risk assessment", no page for "security hardening", and
"security systems" served only sideways by the install cluster.
This lane closes the three:

* /services/cyber-risk-assessment and /services/security-hardening
  join the canonical service pages in the established pattern
  (route, sitemap, visitor set, price-book rows with no figure,
  hub + doorway internal links), capability/process copy only —
  no client history, no testimonials, no published prices.
* The install cluster (services hub Service 03, the KC network
  installs doorway, the camera and access-control pages) now
  carries the "security systems" phrase and cross-links so the
  phrase is genuinely served without disturbing the pages' own
  keyword focus.
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

NEW_PAGES = [
    ("/services/cyber-risk-assessment", "Cyber Risk Assessment",
     "svc_cyber_risk_assessment.html"),
    ("/services/security-hardening", "Security Hardening",
     "svc_security_hardening.html"),
]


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
    tmp = tmp_path_factory.mktemp("sl-seo-gaps")
    return _load_app(tmp, "sl_app_seo_gaps")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _main(html):
    return html.split('<main id="main">', 1)[1].split("</main>", 1)[0]


def _visible(html):
    text = re.sub(r"<script.*?</script>", " ", html, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return re.sub(r"\s+", " ", text)


# ------------------------------------------------------- the pages
@pytest.mark.parametrize("path,name,_tpl", NEW_PAGES)
def test_new_service_page_renders_with_target_phrase(app_mod, path,
                                                     name, _tpl):
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    main = _main(resp.text)
    title = re.search(r"<title>([^<]+)</title>", resp.text).group(1)
    assert f"{name} in Kansas City" in title
    h1 = re.search(r"<h1>(.*?)</h1>", main, flags=re.S).group(1)
    assert name.lower() in _visible(h1).lower()
    visible = _visible(main)
    # the shared service-page furniture, same as every sibling
    assert "By appointment only" in visible
    assert "816-533-8418" in visible
    assert "What you walk away with" in visible
    assert "Pricing — estimates, then a written quote" in visible
    assert "Areas served" in visible
    slug = path.rsplit("/", 1)[1]
    assert f'href="/book?svc={slug}"' in main


@pytest.mark.parametrize("path,name,_tpl", NEW_PAGES)
def test_new_service_page_copy_discipline(app_mod, path, name, _tpl):
    resp = _client(app_mod).get(path)
    main = _main(resp.text)
    visible = _visible(main)
    # the site-wide census discipline: no published figure, no
    # invented history, nothing from the banned list
    assert "$" not in visible
    assert "starting at" not in visible.lower()
    assert "Security+" not in resp.text
    assert "testimonial" not in visible.lower()
    assert "our clients" not in visible.lower()


def test_new_pages_wired_into_the_machinery(app_mod):
    svc_paths = {p for p, _t in app_mod._SVC_AREA_PAGES}
    for path, name, tpl in NEW_PAGES:
        assert path in svc_paths, path
        assert (path, tpl) in app_mod._SVC_AREA_PAGES
        assert path in app_mod._SITEMAP_PATHS, path
        assert path in app_mod._VISITOR_PUBLIC_PATHS, path
        rows = {n: (p, f) for n, p, f in app_mod.PRICES_SERVICES}
        assert rows[name] == (path, None), name
        slug = app_mod._service_slug(name)
        assert slug == path.rsplit("/", 1)[1]
        assert app_mod.ESTIMATOR_PREFILL_BY_SLUG[slug] == name
        assert app_mod.ESTIMATOR_TO_BOOKING_SERVICE[name] == \
            "Cybersecurity & IT"


def test_new_pages_in_live_sitemap(app_mod):
    text = _client(app_mod).get("/sitemap.xml").text
    for path, _name, _tpl in NEW_PAGES:
        assert f"https://sentinelsafeguard.net{path}" in text, path


def test_new_pages_cross_link_each_other(app_mod):
    client = _client(app_mod)
    ra = _main(client.get("/services/cyber-risk-assessment").text)
    sh = _main(client.get("/services/security-hardening").text)
    assert 'href="/services/security-hardening"' in ra
    assert 'href="/services/cyber-risk-assessment"' in sh
    # the risk assessment keeps the honest line between itself
    # and a penetration test, and links there too
    assert 'href="/services/penetration-testing"' in ra
    assert "not a penetration test" in _visible(ra)


# ------------------------------------------------- hub + doorways
def test_hub_links_and_security_systems_section(app_mod):
    main = _main(_client(app_mod).get("/services").text)
    for path, _name, _tpl in NEW_PAGES:
        assert f'href="{path}"' in main, path
        slug = path.rsplit("/", 1)[1]
        assert f'href="/book?svc={slug}"' in main, slug
    installs = main.split('id="security-installs"', 1)[1]
    installs = installs.split("</section>", 1)[0]
    assert "Security systems" in _visible(installs)


def test_kc_doorways_link_the_new_pages(app_mod):
    main = _main(_client(app_mod).get(
        "/services/cybersecurity-kansas-city").text)
    assert 'href="/services/cyber-risk-assessment"' in main
    assert 'href="/services/security-hardening"' in main


# ------------------------------------------- security-systems cluster
def test_install_cluster_serves_security_systems(app_mod):
    client = _client(app_mod)
    doorway = _main(client.get(
        "/services/network-security-installs-kansas-city").text)
    assert "Security systems" in _visible(doorway)
    assert 'href="/services/security-camera-installation"' in doorway
    assert 'href="/services/access-control-installation"' in doorway

    camera = _main(client.get(
        "/services/security-camera-installation").text)
    assert "security system" in _visible(camera).lower()
    assert 'href="/services/network-security-installs-kansas-city"' \
        in camera
    # the camera page keeps its own keyword focus
    # (SEO-META-FIX-2026-11-25: title trimmed to the audit limit —
    # the service phrase leads, the city rides the suffix/description)
    assert "Security Camera Installation — KC" in \
        client.get("/services/security-camera-installation").text

    access = _main(client.get(
        "/services/access-control-installation").text)
    assert "security system" in _visible(access).lower()
    assert 'href="/services/security-camera-installation"' in access


# ------------------------------------------------- Spanish hub twin
def test_spanish_hub_mirrors_the_new_links(app_mod):
    """The /es/servicios twin mirrors the hub changes: the two new
    booking links, the two new own-page links in Service 02, the
    'sistemas de seguridad' lead, and the computer-help section the
    production English hub already carried (structure parity)."""
    es = _client(app_mod).get("/es/servicios")
    assert es.status_code == 200
    assert "/es/reservar?svc=cyber-risk-assessment" in es.text
    assert "/es/reservar?svc=security-hardening" in es.text
    assert "/services/cyber-risk-assessment" in es.text
    assert "/services/security-hardening" in es.text
    assert "Sistemas de seguridad" in es.text
    assert 'id="computer-help"' in es.text
