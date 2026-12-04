"""Nav consistency guard (2026-10-25) — EVERY public surface carries
the same navigation, pinned once, everywhere.

Why this file exists: the site's pages live behind two different
chromes. The app pages share templates/base.html; the static front
door (site/index.html — the homepage) and the static pair
(site/report-issue + site/ticket) each carry their OWN header/footer
markup. Every 2026-10-25 page build wired only the shared chrome, so
the front door silently fell five pages behind — the owner found the
new pages missing from the homepage nav by eye. These pins define
the canonical destination set ONCE and assert it, in order, on every
surface's header nav and footer: the base template, the three static
files as committed, and every page as rendered. Adding a page now
fails this file on every surface until all of them are updated —
which is the point.

The static site/ tree is committed in the repo (it was box-only
before this fix) so the bytes the suite pins are the bytes that ship:
repo first, then server, like everything else.
"""
import importlib.util
import re
import shutil
import sys
from html.parser import HTMLParser
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
LIBRARY = "https://command.sentinelsafeguard.net/library"

# The canonical destination set, in order — mirrored from the shared
# chrome (templates/base.html is asserted against this below, so the
# reference and the pin cannot drift apart silently).
CANONICAL_NAV = [
    # NAV-COVERAGE-2026-11-29 (owner order, Dark web chat):
    # "fix the navigation bar ... all of our pages able to be
    # navigated to" + "everything informational, orderly and
    # organized". The header is now 8 grouped menus (Services /
    # Products — split out of Services / Protect Yourself / Live
    # Intel / Kansas City / Learn / About / Contact) + the pulse
    # link + the Book CTA. Services carries the hub, Service
    # Areas, the three audience kits and ALL 20 service pages in
    # the /services hub's established order; Products carries
    # the hub, all 8 product pages and Get the Widget; Protect
    # Yourself gains the four tool pages (Email in a Breach,
    # Password Checkup, Home Check, Security Scorecard); Kansas
    # City gains KC Cyber Week + Scam Archive; Learn gains What
    # We Found + While You Sleep; About gains the founder page
    # and the /onion page. The footer is no longer a slim row:
    # it is a categorized sitemap (Services / Products /
    # Company / Resources / Legal & Help columns) carrying
    # every key page plus the utility set. The pre-change sets
    # are in git history at 873d759.
    ('/services', 'Services'),
    ('/service-areas', 'Service Areas'),
    ('/kits/landlords', 'For Landlords'),
    ('/kits/churches', 'For Churches'),
    ('/kits/medical-offices', 'For Medical Offices'),
    ('/services/cybersecurity-kansas-city', 'Cybersecurity in Kansas City'),
    ('/services/it-support-kansas-city', 'IT Support in Kansas City'),
    ('/services/network-security-installs-kansas-city', 'Network Installs in Kansas City'),
    ('/services/penetration-testing', 'Penetration Testing'),
    ('/services/cyber-risk-assessment', 'Cyber Risk Assessment'),
    ('/services/security-hardening', 'Security Hardening'),
    ('/services/cybersecurity-consulting', 'Cybersecurity Consulting'),
    ('/services/it-services', 'IT Services'),
    ('/services/cybersecurity-education', 'Cybersecurity Education'),
    ('/services/security-camera-installation', 'Security Camera Installation'),
    ('/services/access-control-installation', 'Access Control Installation'),
    ('/services/computer-network-installation', 'Computer & Network Installation'),
    ('/services/incident-response', 'Incident Response'),
    ('/services/digital-forensics', 'Digital Forensics'),
    ('/services/account-recovery', 'Account Recovery'),
    ('/services/data-analysis', 'Data Analysis'),
    ('/services/landlords-property-managers', 'For Landlords & Property Managers'),
    ('/services/churches', 'For Churches'),
    ('/services/small-medical-offices', 'For Small Medical Offices'),
    ('/services/computer-repair-kansas-city', 'Computer Repair in Kansas City'),
    ('/products', 'Products'),
    ('/products/ogre-browser', 'Ogre Browser'),
    ('/products/command-app', 'Command App'),
    ('/products/sentinel-mail', 'Sentinel Mail'),
    ('/products/sentinel-academy', 'Sentinel Academy'),
    ('/products/offleash-music', 'OffLeash Music'),
    ('/products/nitrocore', 'NitroCore'),
    ('/products/aegis', 'Aegis'),
    ('/products/hermes', 'Hermes'),
    ('/get-the-widget', 'Get the Widget'),
    ('/protect-your-data', 'Protect Your Data'),
    ('/tools', 'Checkers & Tools'),
    ('/email-in-a-breach', 'Email in a Breach'),
    ('/password-checkup', 'Password Checkup'),
    ('/home-check', 'Home Check'),
    ('/security-scorecard', 'Security Scorecard'),
    ('/protect-your-data#self-check', '10-Minute Self-Check'),
    ('/protect-your-data#phishing-training', 'Phishing Training'),
    ('/hacked', 'Think You’ve Been Hacked?'),
    ('/operations', 'Live Operations'),
    ('/threat-map', 'Threat Map'),
    ('/operations#internet-weather', 'Internet Weather'),
    ('/operations#cyber-defcon', 'Cyber DEFCON'),
    ('/operations#geopolitical', 'Geopolitical'),
    ('/geopolitical-cameras', 'Geopolitical Cameras'),
    ('/markets', 'Markets'),
    ('/us-debt-clock', 'US Debt Clock'),
    ('/operations#flights', 'Flights'),
    ('/kc-cyber-weather', 'KC Cyber Weather'),
    ('/kc-cyber-week', 'KC Cyber Week'),
    ('/kc-scam-alerts', 'KC Scam Alerts'),
    ('/kc-scam-alerts/flyer', 'Scam Alerts Flyer'),
    ('/scam-of-the-week', 'Scam of the Week'),
    ('/scam-archive', 'Scam Archive'),
    ('/clinic', 'Security Clinic'),
    ('/sentinel-news', 'Sentinel News'),
    ('/sentinel-news/archive', 'News Archive'),
    ('/insights', 'Insights'),
    ('/library', 'Security Library'),
    ('/what-we-found', 'What We Found'),
    ('/while-you-sleep', 'While You Sleep'),
    ('/ask-a-hacker', 'Ask a Hacker'),
    ('/academy-for-business', 'Academy for Business'),
    (LIBRARY, 'Library'),
    ('/about', 'About'),
    ('/about/skyler-henderson', 'Skyler Henderson'),
    ('/who-we-protect', 'Who We Protect'),
    ('/how-it-works', 'How It Works'),
    ('/faq', 'FAQ'),
    ('/reviews', 'Reviews'),
    ('/partners', 'Partners'),
    ('/trust', 'Trust Center'),
    ('/support', 'Support'),
    ('/verified', 'Verified Register'),
    ('/prices', 'Prices'),
    ('/onion', 'Onion Site (Tor)'),
    ('/contact', 'Contact'),
    ('/start-a-project', 'Start a Project'),
    ('/refer', 'Refer a Business'),
    ('/report-issue', 'Report an Issue'),
    ('/kc-threat-pulse', 'KC Threat Pulse'),
    ('/book', 'Book an Appointment'),
]

CANONICAL_FOOTER = [
    ('/services', 'Services'),
    ('/service-areas', 'Service Areas'),
    ('/kits/landlords', 'For Landlords'),
    ('/kits/churches', 'For Churches'),
    ('/kits/medical-offices', 'For Medical Offices'),
    ('/services/cybersecurity-kansas-city', 'Cybersecurity in Kansas City'),
    ('/services/it-support-kansas-city', 'IT Support in Kansas City'),
    ('/services/network-security-installs-kansas-city', 'Network Installs in Kansas City'),
    ('/services/penetration-testing', 'Penetration Testing'),
    ('/services/cyber-risk-assessment', 'Cyber Risk Assessment'),
    ('/services/security-hardening', 'Security Hardening'),
    ('/services/cybersecurity-consulting', 'Cybersecurity Consulting'),
    ('/services/it-services', 'IT Services'),
    ('/services/cybersecurity-education', 'Cybersecurity Education'),
    ('/services/security-camera-installation', 'Security Camera Installation'),
    ('/services/access-control-installation', 'Access Control Installation'),
    ('/services/computer-network-installation', 'Computer & Network Installation'),
    ('/services/incident-response', 'Incident Response'),
    ('/services/digital-forensics', 'Digital Forensics'),
    ('/services/account-recovery', 'Account Recovery'),
    ('/services/data-analysis', 'Data Analysis'),
    ('/services/landlords-property-managers', 'For Landlords & Property Managers'),
    ('/services/churches', 'For Churches'),
    ('/services/small-medical-offices', 'For Small Medical Offices'),
    ('/services/computer-repair-kansas-city', 'Computer Repair in Kansas City'),
    ('/products', 'Products'),
    ('/products/ogre-browser', 'Ogre Browser'),
    ('/products/command-app', 'Command App'),
    ('/products/sentinel-mail', 'Sentinel Mail'),
    ('/products/sentinel-academy', 'Sentinel Academy'),
    ('/products/offleash-music', 'OffLeash Music'),
    ('/products/nitrocore', 'NitroCore'),
    ('/products/aegis', 'Aegis'),
    ('/products/hermes', 'Hermes'),
    ('/get-the-widget', 'Get the Widget'),
    ('https://academy.sentinelsafeguard.net', 'Sentinel Academy'),
    ('/about', 'About'),
    ('/about/skyler-henderson', 'Skyler Henderson'),
    ('/who-we-protect', 'Who We Protect'),
    ('/how-it-works', 'How It Works'),
    ('/reviews', 'Reviews'),
    ('/partners', 'Partners'),
    ('/trust', 'Trust Center'),
    ('/verified', 'Verified Register'),
    ('/support', 'Support'),
    ('/onion', 'Onion Site (Tor)'),
    ('/insights', 'Insights'),
    ('/sentinel-news', 'Sentinel News'),
    ('/sentinel-news/archive', 'News Archive'),
    ('/library', 'Security Library'),
    ('/what-we-found', 'What We Found'),
    ('/while-you-sleep', 'While You Sleep'),
    ('/ask-a-hacker', 'Ask a Hacker'),
    ('/academy-for-business', 'Academy for Business'),
    ('/faq', 'FAQ'),
    ('/prices', 'Prices'),
    ('/tools', 'Checkers & Tools'),
    ('/operations', 'Live Operations'),
    ('/threat-map', 'Threat Map'),
    ('/kc-scam-alerts', 'KC Scam Alerts'),
    ('/scam-archive', 'Scam Archive'),
    ('/kc-cyber-week', 'KC Cyber Week'),
    ('/kc-threat-pulse', 'KC Threat Pulse'),
    ('/clinic', 'Security Clinic'),
    ('/hacked', 'Think You’ve Been Hacked?'),
    ('/privacy', 'Privacy'),
    ('/terms', 'Terms'),
    # SHADOWBROKER-ADOPT-2026-12-01 (item 3): Data Sources footer link.
    ('/data-sources', 'Data Sources'),
    ('/disclosure', 'Disclosure'),
    ('/protect-your-data', 'How We Protect Your Data'),
    ('/system-status', 'System Status'),
    ('/complaints', 'Complaints'),
    ('/contact', 'Contact'),
    ('/start-a-project', 'Start a Project'),
    ('/refer', 'Refer a Business'),
    ('/report-issue', 'Report an Issue'),
    ('/book', 'Book an Appointment'),
]


class _Anchors(HTMLParser):
    """Collect (href, label) pairs from an HTML fragment, in order."""

    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.anchors = []
        self._href = None
        self._cls = ""
        self._text = []

    def handle_starttag(self, tag, attrs):
        if tag == "a":
            d = dict(attrs)
            self._href = d.get("href")
            self._cls = d.get("class") or ""
            self._text = []

    def handle_data(self, data):
        if self._href is not None:
            self._text.append(data)

    def handle_endtag(self, tag):
        if tag == "a" and self._href is not None:
            label = " ".join("".join(self._text).split())
            if "brand" not in self._cls.split():
                self.anchors.append((self._href, label))
            self._href = None


def _region(html: str, start_pat: str) -> str:
    m = re.search(start_pat, html)
    assert m, f"region not found: {start_pat}"
    end = html.index("</nav>", m.start())
    return html[m.start():end]


def _parse(fragment: str):
    p = _Anchors()
    p.feed(fragment)
    return p.anchors


def nav_of(html: str, chrome: str):
    """The header destination sequence of a rendered page or file:
    every anchor inside the header nav except the brand mark, in
    document order (grouped-menu anchors flatten in menu order;
    the Book CTA pill is the last anchor)."""
    region = _region(html, r'<nav class="(?:mainnav|site-nav)"')
    return _parse(region)


def footer_of(html: str):
    return _parse(_region(html, r'<nav class="foot-links"'))


# ------------------------------------------------------- source bytes
def test_base_template_matches_canonical():
    html = (SRC / "templates" / "base.html").read_text(encoding="utf-8")
    assert nav_of(html, "mainnav") == CANONICAL_NAV
    assert footer_of(html) == CANONICAL_FOOTER


@pytest.mark.parametrize("rel", ["site/index.html",
                                 "site/report-issue/index.html",
                                 "site/ticket/index.html"])
def test_static_files_match_canonical(rel):
    html = (SRC / rel).read_text(encoding="utf-8")
    assert nav_of(html, "site-nav") == CANONICAL_NAV
    assert footer_of(html) == CANONICAL_FOOTER


def test_static_pair_stays_byte_identical():
    a = (SRC / "site" / "report-issue" / "index.html").read_bytes()
    b = (SRC / "site" / "ticket" / "index.html").read_bytes()
    assert a == b


# ---------------------------------------------------- rendered pages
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
    tmp = tmp_path_factory.mktemp("sl-navconsistency")
    return _load_app(tmp, "sl_app_navconsistency")


APP_PAGES = ["/operations", "/threat-map",
             # SWEEP1-2026-11-03 retarget: "/geopolitical" and
             # "/flights" were retired by ESTATE-SIMPLIFY-2026-11-02
             # (301 -> /operations hubs); their chrome pins move to
             # live pages not previously in this list. Assertions
             # unchanged (200 + canonical nav + canonical footer).
             # PRODUCTS-CONSOLIDATION-2026-11-16 retarget:
             # "/downloads" retired (301 -> /products); its
             # chrome pin is the /products entry beside it.
             "/products", "/service-areas",
             "/about", "/services", "/who-we-protect", "/how-it-works",
             "/insights", "/insights/patch-day-is-today", "/contact",
             "/privacy", "/assessment", "/tools",
             # SWEEP1 retarget: "/training/phishing" -> 301
             # /protect-your-data#phishing-training; pin moves to
             # the live Reviews page.
             "/reviews",
             "/faq", "/disclosure",
             # SWEEP1 retarget: "/availability" -> 301
             # /book#availability; pin moves to the live Partners
             # page. "/book" itself is pinned below.
             "/partners", "/sentinel-news",
             # COMPLAINTS-2026-11-21: the complaints page renders
             # the same canonical chrome.
             "/complaints",
             # NEW-PAGES-2026-10-27: the two new app pages render
             # the same canonical chrome.
             "/kc-scam-alerts",
             # SWEEP1 retarget: "/internet-weather" -> 301
             # /operations#internet-weather; pin moves to a live
             # kits page.
             "/kits/landlords",
             # DEFCON-RESHAPE-2026-10-27: the two DEFCON pages
             # rendered the same canonical chrome; both were
             # retired to /operations anchors by the simplify, so
             # SWEEP1 moves their pins to the remaining live kits
             # pages.
             "/kits/churches", "/kits/medical-offices",
             # BREACH-CHECK-2026-10-27: the Breach Check page
             # rendered the same canonical chrome; retired to
             # /tools#breach-check by the simplify — SWEEP1 moves
             # its pin to the flyer page. BOOKING-2026-10-31: the
             # Book page renders the same canonical chrome.
             "/kc-scam-alerts/flyer", "/book",
             # ADDITIONS-2026-10-31: the two new pages render the
             # same canonical chrome. SWEEP1: "/audit-scores" was
             # retired to /trust#audit-scores; its pin moves to
             # Ask a Hacker.
             "/kc-cyber-weather", "/ask-a-hacker",
             # ADDITIONS3-2026-10-31: the Scam Check, Clinic, and
             # Account Recovery pages render the same chrome.
             # SWEEP1: "/scam-check" was retired to
             # /tools#scam-check; its pin moves to Academy for
             # Business.
             "/academy-for-business", "/clinic", "/services/account-recovery",
             # ADDITIONS4-2026-10-31: the three vertical landing
             # pages + How We Protect Your Data render the same
             # canonical chrome.
             "/services/landlords-property-managers",
             "/services/churches", "/services/small-medical-offices",
             "/protect-your-data",
             # ADDITIONS-R2-2026-10-31: the four Round 2 pages
             # render the same canonical chrome. SWEEP1:
             # "/changelog" and "/uptime" were retired to
             # /trust anchors; their pins move to the Verified
             # register and a live service page.
             "/trust", "/refer", "/verified", "/services/penetration-testing",
             # SUPPORT-PAGE-2026-11-28: the Support page renders
             # the same canonical chrome.
             "/support",
             # ROUND4-2026-10-31 (Lane S1): the three Round 4
             # pages render the same canonical chrome. SWEEP1:
             # "/founding-clients" was retired to
             # /prices#founding-clients; its pin moves to a live
             # service page.
             "/hacked", "/services/cybersecurity-consulting", "/prices",
             # EXPANSION-2026-11-03: the intake wizard and the
             # Scam of the Week archive render the same chrome.
             "/start-a-project", "/scam-of-the-week",
             # GEOCAMS-2026-11-06: the cameras page renders the
             # same canonical chrome.
             "/geopolitical-cameras",
             # GROWTH-2026-11-07 (Lane SITE-A): the scorecard
             # renders the same canonical chrome.
             "/security-scorecard",
             # MORE-CONTENT-2026-11-09: the library, the Threat
             # Pulse, and the week archive carry the same chrome.
             "/library", "/kc-threat-pulse",
             "/kc-cyber-week/archive",
             # NAV-COVERAGE-2026-11-29: the pages this change
             # wired into the nav render the same new chrome.
             "/onion", "/products/aegis", "/scam-archive",
             "/security-scorecard", "/email-in-a-breach",
             "/what-we-found", "/while-you-sleep",
             "/about/skyler-henderson", "/get-the-widget"]
STATIC_PAGES = ["/", "/index.html", "/report-issue", "/ticket"]


@pytest.mark.parametrize("path", APP_PAGES)
def test_rendered_app_pages_carry_canonical_chrome(app_mod, path):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(path)
    assert resp.status_code == 200, path
    assert nav_of(resp.text, "mainnav") == CANONICAL_NAV, path
    assert footer_of(resp.text) == CANONICAL_FOOTER, path


@pytest.mark.parametrize("path", STATIC_PAGES)
def test_rendered_static_pages_carry_canonical_chrome(app_mod, path):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(path)
    assert resp.status_code == 200, path
    assert nav_of(resp.text, "site-nav") == CANONICAL_NAV, path
    assert footer_of(resp.text) == CANONICAL_FOOTER, path


def test_homepage_keeps_its_contact_form(app_mod):
    # The Contact pill now routes to /contact like everywhere else;
    # the homepage's own form section stays (the fix brief forbids
    # removing it).
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get("/")
    assert resp.status_code == 200
    assert 'id="contact"' in resp.text
    assert 'id="contact-form"' in resp.text


@pytest.mark.parametrize("path", ["/report-issue", "/ticket"])
def test_ticket_pages_keep_their_form(app_mod, path):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(path)
    assert resp.status_code == 200
    assert 'id="ticket-form"' in resp.text


# ------------------------------------------------- NAV-HUNT-2026-11-07
# Pins for the bug classes the 2026-11-07 live navigation hunt found:
# the app chrome's dropdown panels were clipped invisible by an
# overflow rule at every real viewport (B-01); the static chrome's
# nav overflowed unreachable in the mid-width band and its sheets
# carried dead pre-simplification rules (B-02/B-05); open panels
# could run off small-phone viewports (B-03); /ticket carried a
# hard-coded aria-current for another page (B-04); several groups
# could stay open at once (B-06); the static pages lacked the app
# chrome's skip link and language switch (C-01/C-02/C-03). The ES
# chrome and the error pages were covered by NO pin at all — the ES
# canonical sets below and the rendered error-page checks close
# that gap too.

CANONICAL_NAV_ES = [
    # NAV-COVERAGE-2026-11-29: the ES chrome mirrors the EN
    # reorganization — Productos is its own group (hub + the 8
    # /es/productos pages + Obtener el widget); Servicios
    # carries all 20 services in hub order (the three audience
    # slots use the ES twins, the rest link the EN pages with
    # Spanish labels, the established Live Intel pattern);
    # Protégete gains the five ES tool pages; Kansas City gains
    # Semana de ciberseguridad + Archivo de estafas; Aprende
    # gains Lo que encontramos + Mientras duermes; Acerca de
    # gains the founder page and /onion, and its Trust /
    # Support entries move to the real ES twins (/es/confianza,
    # /es/apoyo — the GROWTH-2026-11-07 /precios precedent);
    # Contacto's Refer entry moves to its twin /es/recomendar.
    # The ES footer is the same categorized sitemap in Spanish.
    ('/es/servicios', 'Servicios'),
    ('/service-areas', 'Áreas de servicio'),
    ('/services/cybersecurity-kansas-city', 'Ciberseguridad en Kansas City'),
    ('/services/it-support-kansas-city', 'Soporte de TI en Kansas City'),
    ('/services/network-security-installs-kansas-city', 'Instalación de redes en Kansas City'),
    ('/services/penetration-testing', 'Pruebas de penetración'),
    ('/services/cyber-risk-assessment', 'Evaluación de riesgos cibernéticos'),
    ('/services/security-hardening', 'Fortalecimiento de seguridad'),
    ('/services/cybersecurity-consulting', 'Consultoría de ciberseguridad'),
    ('/services/it-services', 'Servicios de TI'),
    ('/services/cybersecurity-education', 'Educación en ciberseguridad'),
    ('/services/security-camera-installation', 'Instalación de cámaras de seguridad'),
    ('/services/access-control-installation', 'Instalación de control de acceso'),
    ('/services/computer-network-installation', 'Instalación de computadoras y redes'),
    ('/services/incident-response', 'Respuesta a incidentes'),
    ('/services/digital-forensics', 'Informática forense'),
    ('/services/account-recovery', 'Recuperación de cuentas'),
    ('/services/data-analysis', 'Análisis de datos'),
    ('/es/servicios/propietarios-y-administradores', 'Para propietarios'),
    ('/es/servicios/iglesias', 'Para iglesias'),
    ('/es/servicios/consultorios-medicos-pequenos', 'Para consultorios médicos'),
    ('/services/computer-repair-kansas-city', 'Reparación de computadoras en Kansas City'),
    ('/products', 'Productos'),
    ('/es/productos/ogre-browser', 'Ogre Browser'),
    ('/es/productos/command-app', 'Command App'),
    ('/es/productos/sentinel-mail', 'Sentinel Mail'),
    ('/es/productos/sentinel-academy', 'Sentinel Academy'),
    ('/es/productos/offleash-music', 'OffLeash Music'),
    ('/es/productos/nitrocore', 'NitroCore'),
    ('/es/productos/aegis', 'Aegis'),
    ('/es/productos/hermes', 'Hermes'),
    ('/es/obtener-el-widget', 'Obtener el widget'),
    ('/protect-your-data', 'Protege tus datos'),
    ('/tools', 'Herramientas de revisión'),
    ('/es/es-una-estafa', '¿Es una estafa?'),
    ('/es/correo-en-una-filtracion', 'Correo en una filtración'),
    ('/es/revision-de-contrasenas', 'Revisión de contraseñas'),
    ('/es/revision-del-hogar', 'Revisión del hogar'),
    ('/es/evaluacion-de-seguridad', 'Evaluación de seguridad'),
    ('/protect-your-data#self-check', 'Autoevaluación de 10 minutos'),
    ('/protect-your-data#phishing-training', 'Práctica de phishing'),
    ('/hacked', '¿Crees que te hackearon?'),
    ('/operations', 'Operaciones en vivo'),
    ('/threat-map', 'Mapa de amenazas'),
    ('/operations#internet-weather', 'Clima de internet'),
    ('/operations#cyber-defcon', 'DEFCON cibernético'),
    ('/operations#geopolitical', 'Geopolítica'),
    ('/es/camaras-geopoliticas', 'Cámaras geopolíticas'),
    ('/markets', 'Mercados'),
    ('/us-debt-clock', 'Reloj de la deuda'),
    ('/operations#flights', 'Vuelos'),
    ('/kc-cyber-weather', 'Clima cibernético de KC'),
    ('/es/semana-ciberseguridad', 'Semana de ciberseguridad en KC'),
    ('/kc-scam-alerts', 'Alertas de estafas en KC'),
    ('/kc-scam-alerts/flyer', 'Folleto de alertas'),
    ('/es/archivo-de-estafas', 'Archivo de estafas'),
    ('/clinic', 'Clínica de seguridad'),
    ('/sentinel-news', 'Noticias Sentinel'),
    ('/es/noticias/archivo', 'Archivo de noticias'),
    ('/insights', 'Artículos'),
    ('/es/biblioteca', 'Biblioteca de seguridad'),
    ('/es/lo-que-encontramos', 'Lo que encontramos'),
    ('/es/mientras-duermes', 'Mientras duermes'),
    ('/ask-a-hacker', 'Pregúntale a un hacker'),
    ('/academy-for-business', 'Academy para empresas'),
    (LIBRARY, 'Biblioteca'),
    ('/about', 'Acerca de'),
    ('/about/skyler-henderson', 'Skyler Henderson'),
    ('/who-we-protect', 'A quién protegemos'),
    ('/how-it-works', 'Cómo funciona'),
    ('/faq', 'Preguntas frecuentes'),
    ('/reviews', 'Reseñas'),
    ('/partners', 'Socios'),
    ('/es/confianza', 'Centro de confianza'),
    ('/es/apoyo', 'Apoyo'),
    ('/verified', 'Registro Verified'),
    ('/precios', 'Precios'),
    ('/onion', 'Sitio Onion (Tor)'),
    ('/es/contacto', 'Contacto'),
    ('/es/recomendar', 'Recomendar un negocio'),
    ('/report-issue', 'Reportar un problema'),
    ('/es/pulso-de-amenazas', 'Pulso de amenazas KC'),
    ('/es/reservar', 'Reservar una cita'),
]

CANONICAL_FOOTER_ES = [
    ('/es/servicios', 'Servicios'),
    ('/service-areas', 'Áreas de servicio'),
    ('/services/cybersecurity-kansas-city', 'Ciberseguridad en Kansas City'),
    ('/services/it-support-kansas-city', 'Soporte de TI en Kansas City'),
    ('/services/network-security-installs-kansas-city', 'Instalación de redes en Kansas City'),
    ('/services/penetration-testing', 'Pruebas de penetración'),
    ('/services/cyber-risk-assessment', 'Evaluación de riesgos cibernéticos'),
    ('/services/security-hardening', 'Fortalecimiento de seguridad'),
    ('/services/cybersecurity-consulting', 'Consultoría de ciberseguridad'),
    ('/services/it-services', 'Servicios de TI'),
    ('/services/cybersecurity-education', 'Educación en ciberseguridad'),
    ('/services/security-camera-installation', 'Instalación de cámaras de seguridad'),
    ('/services/access-control-installation', 'Instalación de control de acceso'),
    ('/services/computer-network-installation', 'Instalación de computadoras y redes'),
    ('/services/incident-response', 'Respuesta a incidentes'),
    ('/services/digital-forensics', 'Informática forense'),
    ('/services/account-recovery', 'Recuperación de cuentas'),
    ('/services/data-analysis', 'Análisis de datos'),
    ('/es/servicios/propietarios-y-administradores', 'Para propietarios'),
    ('/es/servicios/iglesias', 'Para iglesias'),
    ('/es/servicios/consultorios-medicos-pequenos', 'Para consultorios médicos'),
    ('/services/computer-repair-kansas-city', 'Reparación de computadoras en Kansas City'),
    ('/products', 'Productos'),
    ('/es/productos/ogre-browser', 'Ogre Browser'),
    ('/es/productos/command-app', 'Command App'),
    ('/es/productos/sentinel-mail', 'Sentinel Mail'),
    ('/es/productos/sentinel-academy', 'Sentinel Academy'),
    ('/es/productos/offleash-music', 'OffLeash Music'),
    ('/es/productos/nitrocore', 'NitroCore'),
    ('/es/productos/aegis', 'Aegis'),
    ('/es/productos/hermes', 'Hermes'),
    ('/es/obtener-el-widget', 'Obtener el widget'),
    ('https://academy.sentinelsafeguard.net', 'Sentinel Academy'),
    ('/about', 'Acerca de'),
    ('/about/skyler-henderson', 'Skyler Henderson'),
    ('/who-we-protect', 'A quién protegemos'),
    ('/how-it-works', 'Cómo funciona'),
    ('/reviews', 'Reseñas'),
    ('/partners', 'Socios'),
    ('/es/confianza', 'Centro de confianza'),
    ('/verified', 'Registro Verified'),
    ('/es/apoyo', 'Apoyo'),
    ('/onion', 'Sitio Onion (Tor)'),
    ('/insights', 'Artículos'),
    ('/sentinel-news', 'Noticias Sentinel'),
    ('/es/noticias/archivo', 'Archivo de noticias'),
    ('/es/biblioteca', 'Biblioteca de seguridad'),
    ('/es/lo-que-encontramos', 'Lo que encontramos'),
    ('/es/mientras-duermes', 'Mientras duermes'),
    ('/ask-a-hacker', 'Pregúntale a un hacker'),
    ('/academy-for-business', 'Academy para empresas'),
    ('/faq', 'Preguntas frecuentes'),
    ('/precios', 'Precios'),
    ('/tools', 'Herramientas de revisión'),
    ('/operations', 'Operaciones en vivo'),
    ('/threat-map', 'Mapa de amenazas'),
    ('/kc-scam-alerts', 'Alertas de estafas en KC'),
    ('/es/archivo-de-estafas', 'Archivo de estafas'),
    ('/es/semana-ciberseguridad', 'Semana de ciberseguridad en KC'),
    ('/es/pulso-de-amenazas', 'Pulso de amenazas KC'),
    ('/clinic', 'Clínica de seguridad'),
    ('/hacked', '¿Crees que te hackearon?'),
    ('/privacy', 'Privacidad'),
    ('/terms', 'Términos'),
    # SHADOWBROKER-ADOPT-2026-12-01 (item 3): Data Sources footer link.
    ('/data-sources', 'Fuentes de datos'),
    ('/disclosure', 'Divulgación'),
    ('/protect-your-data', 'Cómo protegemos tus datos'),
    ('/es/estado-del-sistema', 'Estado del sistema'),
    ('/es/quejas', 'Quejas'),
    ('/es/contacto', 'Contacto'),
    ('/es/recomendar', 'Recomendar un negocio'),
    ('/report-issue', 'Reportar un problema'),
    ('/es/reservar', 'Reservar una cita'),
]


def test_base_es_template_matches_canonical_es():
    html = (SRC / "templates" / "base_es.html").read_text(encoding="utf-8")
    assert nav_of(html, "mainnav") == CANONICAL_NAV_ES
    assert footer_of(html) == CANONICAL_FOOTER_ES


@pytest.mark.parametrize("path", ["/es", "/es/servicios", "/es/contacto",
                                  "/es/reservar", "/es/camaras-geopoliticas",
                                  # GROWTH-2026-11-07 (Lane SITE-A):
                                  # the new ES pages carry the same
                                  # canonical ES chrome, with the
                                  # Prices entry at /precios.
                                  "/precios", "/es/evaluacion-de-seguridad",
                                  "/es/confianza",
                                  # MORE-CONTENT-2026-11-09: the new
                                  # ES surfaces carry the ES chrome.
                                  "/es/biblioteca",
                                  # COMPLAINTS-2026-11-21: the
                                  # complaints twin carries the
                                  # canonical ES chrome.
                                  "/es/quejas",
                                  # SUPPORT-PAGE-2026-11-28: the
                                  # support twin carries the
                                  # canonical ES chrome.
                                  "/es/apoyo",
                                  "/es/pulso-de-amenazas",
                                  "/es/semana-ciberseguridad/archivo",
                                  # NAV-COVERAGE-2026-11-29: the
                                  # newly wired ES surfaces carry
                                  # the same new ES chrome.
                                  "/es/apoyo", "/es/productos/aegis",
                                  "/es/archivo-de-estafas",
                                  "/es/lo-que-encontramos",
                                  "/es/obtener-el-widget"])
def test_rendered_es_pages_carry_canonical_es_chrome(app_mod, path):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(path)
    assert resp.status_code == 200, path
    assert nav_of(resp.text, "mainnav") == CANONICAL_NAV_ES, path
    assert footer_of(resp.text) == CANONICAL_FOOTER_ES, path


def test_rendered_error_pages_carry_canonical_chrome(app_mod):
    # NIGHT-WATCH-2026-11-08 (deliberate re-pin): error pages no
    # longer carry the shared chrome AT ALL — the standalone Night
    # Watch family replaces it by design (an error page must not
    # depend on the machinery that may be failing; DESIGN.md Part
    # B). The canonical-nav pin is INVERTED: the chrome must be
    # ABSENT and the family's own furniture present, in both
    # languages. This fails against the old chrome-coupled page
    # (which carries mainnav + canonical footer and no nightwatch).
    browser = {"Accept": "text/html"}
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    en = client.get("/nav-hunt-no-such-page", headers=browser)
    assert en.status_code == 404
    assert "mainnav" not in en.text
    assert "/static/nightwatch.css" in en.text
    assert 'href="/report-issue"' in en.text
    es = client.get("/es/nav-hunt-no-such-page", headers=browser)
    assert es.status_code == 404
    assert "mainnav" not in es.text
    assert "/static/nightwatch.css" in es.text
    assert 'href="/es/servicios"' in es.text


def test_rendered_error_pages_switcher_has_real_hrefs(app_mod):
    # A-02 (law kept): a rendered error page must never carry a dead
    # language switcher. NIGHT-WATCH-2026-11-08 shape: the family
    # footer carries ONE switch link to the other language (the
    # base chrome's lang-switch widget is gone with the chrome).
    # C-04 fallback law unchanged: untwinned -> /es; ES on an
    # untwinned path -> EN home.
    browser = {"Accept": "text/html"}
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    en = client.get("/nav-hunt-no-such-page", headers=browser)
    assert 'href="">' not in en.text
    assert '<a href="/es">Espa&ntilde;ol</a>' in en.text
    es = client.get("/es/nav-hunt-no-such-page", headers=browser)
    assert 'href="">' not in es.text
    assert '<a href="/">English</a>' in es.text


@pytest.mark.parametrize("path", STATIC_PAGES)
def test_static_pages_carry_skip_link_main_and_lang_switch(app_mod, path):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(path)
    assert resp.status_code == 200, path
    assert 'class="skip-link" href="#main"' in resp.text, path
    assert '<main id="main">' in resp.text, path
    assert 'class="lang-switch"' in resp.text, path


def test_nav_css_keeps_panels_unclipped_and_onscreen():
    css = (SRC / "static" / "nav-simplify.css").read_text(encoding="utf-8")
    # B-01: the app nav must never become a scroll container again.
    assert ".mainnav { overflow: visible; flex-wrap: wrap; }" in css
    # B-03: panels stay inside small-phone viewports. The anchor
    # threshold is n+3, not n+4: the brand anchor is an element
    # sibling before the <details> groups, so :nth-of-type counts
    # shift by one (coordinator replica finding, 2026-11-07).
    assert "max-width: calc(100vw - 24px)" in css
    assert "nth-of-type(n+3)" in css


@pytest.mark.parametrize("rel", ["static/site-home.css",
                                 "static/site-forms.css"])
def test_static_css_has_no_dead_nav_ul_rules_and_wraps(rel):
    css = (SRC / rel).read_text(encoding="utf-8")
    # B-05: the grouped markup has no <ul>; the dead rules stay gone
    # (a rule is a selector followed by "{" — the hunt comment that
    # documents their removal legitimately names them).
    assert ".site-nav ul{" not in css
    assert ".site-nav ul " not in css.replace(".site-nav ul rules", "")
    # B-02: the static nav wraps in the mid-width band.
    assert "@media (max-width: 1560px) and (min-width: 681px)" in css
    # C-01/C-02/C-03: skip-link + lang-switch patterns are carried.
    assert ".skip-link" in css
    assert ".lang-switch" in css


def test_nav_groups_script_is_loaded_by_every_chrome():
    # B-06: one-open-group behaviour ships on all four chrome surfaces.
    for rel in ("templates/base.html", "templates/base_es.html",
                "site/index.html", "site/report-issue/index.html",
                "site/ticket/index.html"):
        text = (SRC / rel).read_text(encoding="utf-8")
        assert "nav-groups.js" in text, rel


# ------------------------------------------------- ELEVATION-2026-11-07
# A-05 (nav-hunt recorded observation, fixed in the Elevation
# program): service-detail and service-area subpages lit their nav
# GROUP (data-active) but no LINK carried .active/aria-current,
# because the hub links exact-matched only. The hub links now
# prefix-light on their subpages — the same pattern the Sentinel
# News / Insights links already used — while a subpage that has
# its own nav link keeps exactly that one active.

def _active_hrefs(html):
    import re as _re
    return _re.findall(
        r'<a href="([^"]+)" class="active" aria-current="page"', html)


@pytest.mark.parametrize("path,hub", [
    # NAV-COVERAGE-2026-11-29: penetration-testing,
    # account-recovery and landlords-property-managers gained
    # their OWN Services-menu links, so they moved to the
    # own-link pin below; the hub-lighting pin keeps the two
    # service-area children, which still have no link of their
    # own. The law is unchanged: exactly one active link, the
    # right one.
    ("/service-areas/kansas-city", "/service-areas"),
    ("/service-areas/liberty", "/service-areas"),
])
def test_subpages_light_their_hub_link(app_mod, path, hub):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(path)
    assert resp.status_code == 200, path
    assert _active_hrefs(resp.text) == [hub], path


@pytest.mark.parametrize("path,own", [
    # NAV-COVERAGE-2026-11-29: three more service pages keep a
    # single active — now their own link, not the hub's.
    ("/services/penetration-testing", "/services/penetration-testing"),
    ("/services/account-recovery", "/services/account-recovery"),
    ("/services/landlords-property-managers",
     "/services/landlords-property-managers"),
    ("/services/cybersecurity-kansas-city",
     "/services/cybersecurity-kansas-city"),
    ("/services/it-support-kansas-city",
     "/services/it-support-kansas-city"),
    ("/services/network-security-installs-kansas-city",
     "/services/network-security-installs-kansas-city"),
    ("/es/servicios/iglesias", "/es/servicios/iglesias"),
    ("/es/servicios/propietarios-y-administradores",
     "/es/servicios/propietarios-y-administradores"),
])
def test_subpages_with_own_link_keep_single_active(app_mod, path, own):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(path)
    assert resp.status_code == 200, path
    assert _active_hrefs(resp.text) == [own], path
