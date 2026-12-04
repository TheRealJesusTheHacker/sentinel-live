"""LANE2-2026-10-31 pins: the ten canonical service pages, the
service-area hub, and the five city pages.

Copy discipline (owner's standing rules, carried onto the new
surfaces): capability/process copy only — no client history, no
testimonials, no results claims, no invented numbers. Pricing is
the site's established position (see /faq): no published figures;
any early figure is an estimate only and the final quote is
confirmed after assessment, in writing. No street/home address
anywhere; the business is Kansas City, MO based and by appointment
only; "Liberty" is named ONLY as a served community on the new
area/service surfaces — the pre-existing pages keep their
never-name-it pins untouched (test_design_pass.py et al.).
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

SERVICES = [
    ("/services/penetration-testing", "Penetration Testing"),
    ("/services/cybersecurity-consulting", "Cybersecurity Consulting"),
    ("/services/it-services", "IT Services"),
    ("/services/computer-network-installation",
     "Computer & Network Installation"),
    ("/services/security-camera-installation",
     "Security Camera Installation"),
    ("/services/access-control-installation",
     "Access Control Installation"),
    ("/services/data-analysis", "Data Analysis"),
    ("/services/digital-forensics", "Digital Forensics"),
    ("/services/incident-response", "Incident Response"),
    ("/services/cybersecurity-education", "Cybersecurity Education"),
]
AREAS = [
    ("/service-areas/kansas-city", "Kansas City"),
    ("/service-areas/liberty", "Liberty"),
    ("/service-areas/lees-summit", "Lee's Summit"),
    ("/service-areas/overland-park", "Overland Park"),
    ("/service-areas/smithville", "Smithville"),
]
ALL_NEW = [p for p, _ in SERVICES] + ["/service-areas"] + [p for p, _ in AREAS]

BANNED = ("trusted by", "testimonial", "our clients", "clients include",
          "satisfied clients", "businesses served", "starting at", "$",
          "guarantee", "our experts", "our team of", "cyberdogs",
          "offleash", "private security guard", "private investigation")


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
    tmp = tmp_path_factory.mktemp("sl-lane2")
    return _load_app(tmp, "sl_app_lane2")


def _client(app_mod):
    return TestClient(app_mod.app, raise_server_exceptions=False)


def _flat(text):
    return " ".join(text.split())
def _main(html: str) -> str:
    """The page's <main> content, lowercased.

    NAV-COVERAGE-2026-11-29: the prohibited-claims scans govern
    page COPY. Since the navigation fix, the shared chrome names
    every product (Products menu + the sitemap footer) on every
    page, so a whole-document scan would ban the chrome itself,
    not the copy. The BANNED scans below read <main> only; the
    chrome's contents stay pinned exactly by
    test_nav_consistency."""
    return html.split('<main id="main">', 1)[1].split(
        "</main>", 1)[0].lower()


def _jsonld(body):
    m = re.search(r'<script type="application/ld\+json">(.*?)</script>',
                  body, re.S)
    assert m, "JSON-LD block present"
    return json.loads(m.group(1))


@pytest.mark.parametrize("path,name", SERVICES)
def test_service_page_complete(app_mod, path, name):
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    body, flat = resp.text, _flat(resp.text)
    assert "What it is" in flat
    assert "How an engagement runs" in flat
    assert "Who it is for" in flat
    assert "What you walk away with" in flat
    assert "Areas served" in flat
    # pricing: estimate framing, final quote after assessment
    assert "estimate only" in flat
    assert "final quote is confirmed after the assessment" in flat
    # by appointment + phone + CTA destinations
    assert "by appointment only" in flat.lower()
    assert "816-533-8418" in flat
    # primary CTA retargeted /contact -> /book 2026-10-31
    # (Lane 1 booking follow-up); /contact remains in the
    # shared nav/footer chrome, not the page's primary CTA
    # MORE-CONTENT-2026-11-09 (item B7a): the primary CTA now
    # deep-links with the service pre-selected — still the booking
    # page, carrying the F1 estimator prefill.
    slug = path.rsplit("/", 1)[-1]
    assert ('class="btn-link" href="/book?svc=%s">'
            'Book an appointment' % slug) in body
    # JSON-LD: business + this service, five areas, phone, no street
    data = _jsonld(body)
    graph = {g["@type"]: g for g in data["@graph"]}
    assert graph["ProfessionalService"]["telephone"] == "+1-816-533-8418"
    addr = graph["ProfessionalService"]["address"]
    assert "streetAddress" not in addr
    assert addr["addressLocality"] == "Kansas City"
    assert graph["Service"]["name"] == name
    # AREASERVED-UNIFY-2026-11-27: pin reconciled to the unified
    # set. The Nov 25 SEO expansion grew the homepage head to the
    # 11 served cities + the metro (each city has its own
    # /service-areas page); the app-rendered pages still carried
    # the original five-city list until this pass unified every
    # business-coverage areaServed on the homepage set. Strict set
    # equality is kept — a dropped or added entry still fails —
    # and the metro entry's type is now pinned too.
    served = {a["name"] for a in graph["Service"]["areaServed"]}
    assert served == {"Kansas City, MO", "Liberty, MO",
                      "Lee's Summit, MO", "Overland Park, KS",
                      "Smithville, MO", "Independence, MO",
                      "Blue Springs, MO", "Gladstone, MO",
                      "Kansas City, KS", "Olathe, KS", "Lenexa, KS",
                      "Kansas City metropolitan area"}
    assert {a["name"]: a["@type"]
            for a in graph["Service"]["areaServed"]}[
                "Kansas City metropolitan area"] == "AdministrativeArea"
    low = _main(body)
    for banned in BANNED:
        assert banned not in low, (path, banned)


@pytest.mark.parametrize("path,city", AREAS)
def test_area_page_differentiated(app_mod, path, city):
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    body, flat = resp.text, _flat(resp.text)
    assert city in flat
    assert "The work, locally" in flat
    assert "How an appointment works here" in flat
    assert "by appointment" in flat.lower()
    assert "Kansas City, Missouri" in flat  # the stated base
    for svc_path, _ in SERVICES:
        assert f'href="{svc_path}"' in body, (path, svc_path)
    data = _jsonld(body)
    assert any(g["@type"] == "ProfessionalService"
               for g in data["@graph"])
    low = _main(body)
    for banned in BANNED:
        assert banned not in low, (path, banned)


def test_area_pages_are_not_copies(app_mod):
    client = _client(app_mod)
    bodies = set()
    for path, _ in AREAS:
        text = client.get(path).text
        main = text.split('class="svc rv"', 1)[1].split("</section>", 1)[0]
        bodies.add(main)
    assert len(bodies) == len(AREAS)


def test_hub_lists_all_cities_and_services(app_mod):
    body = _client(app_mod).get("/service-areas").text
    for path, _ in AREAS + SERVICES:
        assert f'href="{path}"' in body, path
    assert "no walk-in" in _flat(body)


def test_data_analysis_now_on_services_index(app_mod):
    body = _client(app_mod).get("/services").text
    assert 'href="/services/data-analysis"' in body
    assert 'id="data-analysis"' in body


def test_services_index_links_every_new_page(app_mod):
    body = _client(app_mod).get("/services").text
    for path, _ in SERVICES:
        assert f'href="{path}"' in body, path
    assert 'href="/service-areas"' in body


def test_new_pages_in_sitemap_and_visitor_paths(app_mod):
    body = _client(app_mod).get("/sitemap.xml").text
    for path in ALL_NEW:
        assert ("https://sentinelsafeguard.net" + path) in body, path
        assert path in app_mod._SITEMAP_PATHS, path
        assert path in app_mod._VISITOR_PUBLIC_PATHS, path


def test_titles_and_descriptions_unique(app_mod):
    client = _client(app_mod)
    titles, descs = [], []
    for path in ALL_NEW:
        body = client.get(path).text
        titles.append(re.search(r"<title>(.*?)</title>", body).group(1))
        descs.append(re.search(
            r'<meta name="description" content="(.*?)"', body).group(1))
    assert len(set(titles)) == len(ALL_NEW)
    assert len(set(descs)) == len(ALL_NEW)


def test_held_services_untouched_on_services_index(app_mod):
    # Owner-held taxonomy: custom websites & software stays exactly
    # as it was on /services; this lane adds nothing about it and
    # builds it no page of its own.
    body = _client(app_mod).get("/services").text
    assert 'id="custom-software"' in body
    assert "/services/custom-software" not in body
    resp = _client(app_mod).get("/services/data-recovery")
    assert resp.status_code == 404


# ------------------------------------------------ AREASERVED-UNIFY-2026-11-27
# Every business-coverage areaServed on the app-rendered pages is
# the homepage's set, exact names/order/types: the 11 served
# cities (each with its own /service-areas page) + the metro as
# AdministrativeArea. Two documented exceptions:
#  (1) pages under the never-name-Liberty rule carry the same set
#      MINUS Liberty — the owner's home city is named ONLY as a
#      served community on the service / service-area surfaces
#      (owner privacy rule, 2026-10-25). That covers the general
#      flagship pages /about, /services, /contact (pinned by
#      test_design_pass.py::test_public_pages_never_name_liberty)
#      and the KC doorway family (kc_* templates;
#      CONVERSION-2026-10-26, pinned by
#      test_conversion_layer_2026_10_26.py);
#  (2) the six Nov 25 city pages' Service node is city-scoped by
#      construction (name + url are that city's) and keeps its
#      single-city areaServed.
UNIFIED_AREASERVED = [
    ("Kansas City, MO", "City"), ("Liberty, MO", "City"),
    ("Lee's Summit, MO", "City"), ("Overland Park, KS", "City"),
    ("Smithville, MO", "City"), ("Independence, MO", "City"),
    ("Blue Springs, MO", "City"), ("Gladstone, MO", "City"),
    ("Kansas City, KS", "City"), ("Olathe, KS", "City"),
    ("Lenexa, KS", "City"),
    ("Kansas City metropolitan area", "AdministrativeArea"),
]
UNIFIED_NO_LIBERTY = [p for p in UNIFIED_AREASERVED
                      if p[0] != "Liberty, MO"]


def _served_pairs(node):
    return [(a["name"], a["@type"]) for a in node["areaServed"]]


@pytest.mark.parametrize("path", [
    "/service-areas", "/service-areas/kansas-city",
    "/service-areas/liberty", "/services/it-services",
    "/services/penetration-testing", "/es/servicios/iglesias",
    "/service-areas/blue-springs", "/service-areas/lenexa",
])
def test_areaserved_unified_on_business_nodes(app_mod, path):
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    graph = {g["@type"]: g for g in _jsonld(resp.text)["@graph"]}
    assert _served_pairs(graph["ProfessionalService"]) == \
        UNIFIED_AREASERVED, path
    if "Service" in graph and \
            graph["Service"].get("url", "").rstrip("/").rsplit("/", 1)[-1] \
            not in ("blue-springs", "gladstone", "independence",
                    "kansas-city-ks", "olathe", "lenexa"):
        assert _served_pairs(graph["Service"]) == \
            UNIFIED_AREASERVED, path


@pytest.mark.parametrize("path", [
    "/about", "/services", "/contact",
    "/services/cybersecurity-kansas-city",
    "/services/it-support-kansas-city",
    "/services/network-security-installs-kansas-city",
    "/services/computer-repair-kansas-city",
])
def test_areaserved_never_liberty_pages_omit_liberty(app_mod, path):
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    assert "Liberty" not in resp.text, path
    graph = {g["@type"]: g for g in _jsonld(resp.text)["@graph"]}
    for node in graph.values():
        if "areaServed" in node:
            assert _served_pairs(node) == UNIFIED_NO_LIBERTY, path


@pytest.mark.parametrize("path,city", [
    ("/service-areas/independence", "Independence, MO"),
    ("/service-areas/blue-springs", "Blue Springs, MO"),
    ("/service-areas/gladstone", "Gladstone, MO"),
    ("/service-areas/kansas-city-ks", "Kansas City, KS"),
    ("/service-areas/olathe", "Olathe, KS"),
    ("/service-areas/lenexa", "Lenexa, KS"),
])
def test_areaserved_new_city_service_node_stays_local(app_mod, path, city):
    resp = _client(app_mod).get(path)
    assert resp.status_code == 200, path
    graph = {g["@type"]: g for g in _jsonld(resp.text)["@graph"]}
    assert _served_pairs(graph["Service"]) == [(city, "City")], path


def test_primary_cta_points_to_book_on_all_new_pages(app_mod):
    # 2026-10-31 follow-up: Lane 1 shipped /book after Lane 2 built
    # these pages against /contact; the primary CTA on every new
    # page (services, hub, cities) is now the booking page.
    client = _client(app_mod)
    svc_paths = {p for p, _ in SERVICES}
    for path in ALL_NEW:
        body = client.get(path).text
        if path in svc_paths:
            # MORE-CONTENT-2026-11-09 (item B7a): service detail
            # pages deep-link with their service pre-selected.
            slug = path.rsplit("/", 1)[-1]
            assert ('class="btn-link" href="/book?svc=%s">'
                    'Book an appointment' % slug) in body, path
        else:
            assert ('class="btn-link" href="/book">Book an appointment'
                    in body), path
