"""ES-CONFIANZA-PARITY-2026-11-28 pins.

Item 1 — /es/confianza reaches parity with /trust: the Spanish
Trust Center carries the same three inlined data sections
(audit scores, uptime history, changelog), fed by the same
loaders through the Spanish partials. The pins:

  * the three section anchors exist on /es/confianza and the
    jump nav links them (anchor integrity, same page);
  * the audit figures are the English page's figures — every
    score, weight and count of the static record, in Spanish
    prose (77.1 / 81.5 / 82.7 / 71.2 / 28.8 / +29.1, 91 de 91,
    123 de 123, the two audit dates in Spanish form);
  * template-level numeric parity between the EN and ES audit
    partials (the multiset of numeric tokens is identical —
    translate the words, never the data), Jinja-expression
    parity for the uptime partial, and equal entry counts in
    the EN/ES changelog entry files;
  * the legitimacy rails hold on the longer page: no insurance
    claim in either language ("insurance" / "póliza" absent);
  * /trust itself still renders its English sections.

Item 2 — sitemap inclusion verdicts for the paths the
2026-11-27 technical sweep found omitted from _SITEMAP_PATHS:
every one is a 301 redirect alias whose canonical target is
already listed, so the pin is that the aliases stay OUT and
the canonicals stay IN — a sitemap names canonical 200 pages,
never redirects (and never fragment URLs).

Loads app.py from a scratch copy the same way the other
suites do. Hermetic: TestClient only.
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
TPL = SRC / "templates"


def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights"):
        shutil.copytree(SRC / item, tmp / item)
    site = tmp / "site"
    (site / "report-issue").mkdir(parents=True)
    (site / "ticket").mkdir(parents=True)
    (site / "index.html").write_text("<html>home</html>",
                                     encoding="utf-8")
    (site / "report-issue" / "index.html").write_text(
        "<html>report</html>", encoding="utf-8")
    (site / "ticket" / "index.html").write_text(
        "<html>ticket</html>", encoding="utf-8")
    (tmp / "config.yaml").write_text('admin_key: "sekrit"\n',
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
def mapp(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-es-confianza-parity")
    return _load_app(tmp, "sl_app_es_confianza_parity")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=("127.0.0.1", 50000))


@pytest.fixture(scope="module")
def confianza(mapp):
    with _client(mapp) as client:
        r = client.get("/es/confianza")
    assert r.status_code == 200
    # Whitespace-normalized: the templates wrap prose at phrase
    # boundaries, and the rendered page reads with single
    # spaces — figure assertions compare the read text.
    return re.sub(r"\s+", " ", r.text)


def test_es_confianza_carries_the_three_hub_sections(confianza):
    for anchor in ('id="audit-scores"', 'id="uptime"',
                   'id="changelog"'):
        assert anchor in confianza, anchor
    # Spanish section prose for each of the three.
    assert "Lo que todavía resta puntos" in confianza
    assert "Registro de cambios" in confianza
    assert "Historial de disponibilidad" in confianza


def test_es_confianza_jump_nav_anchors_resolve(confianza):
    # Every hub anchor the jump nav names exists on the page.
    for frag in ("#audit-scores", "#uptime", "#changelog"):
        assert 'href="%s"' % frag in confianza, frag
        assert 'id="%s"' % frag[1:] in confianza, frag


def test_es_confianza_audit_figures_are_the_english_figures(confianza):
    # The score timeline and re-audit, exactly as published on
    # /trust — the words are Spanish, the numbers are the same.
    for s in ("77.1 (C+)", "81.5 (B−)", "82.7 (B−)", "71.2 (C−)",
              "28.8 puntos", "+29.1", "91 de 91", "123 de 123",
              "27 de octubre de 2026", "31 de octubre de 2026",
              "NIST SP 800-53", "OWASP ASVS", "CIS Benchmarks",
              "TLS 1.0/1.1", "p=none"):
        assert s in confianza, s


def test_es_confianza_changelog_entries_render(confianza):
    # First and last entries of the shared record, translated.
    assert "Comprobación de bots eliminada" in confianza
    assert "Enlaces sociales, un solo diseño" in confianza
    assert "17 de noviembre de 2026" in confianza


def test_es_confianza_uptime_section_is_honest(confianza):
    # Whichever branch the loader data supports in this
    # environment, the section renders one of its two honest
    # states — never a partial shell.
    assert ("Todavía no hay historial" in confianza
            or "El registro hasta ahora" in confianza)


def test_es_confianza_legitimacy_rails_hold(confianza):
    # The growth lane's rails, re-pinned on the longer page.
    assert "LC014522598" in confianza
    assert "insurance" not in confianza
    assert "póliza" not in confianza
    assert "Security+" not in confianza


def _jinja_exprs(path):
    text = path.read_text(encoding="utf-8")
    found = re.findall(r"\{\{.*?\}\}|\{%.*?%\}", text, re.S)
    return sorted(re.sub(r"\s+", " ", x).strip() for x in found)


def _numeric_tokens(path):
    # Content numbers only: Jinja expressions and HTML tags
    # (h2, viewBox, ...) are markup, not data — strip both.
    text = path.read_text(encoding="utf-8")
    text = re.sub(r"\{\{.*?\}\}|\{%.*?%\}", " ", text, flags=re.S)
    text = re.sub(r"<[^>]+>", " ", text)
    return sorted(re.findall(r"\d+(?:\.\d+)?", text))


def test_audit_partials_numeric_parity():
    assert (_numeric_tokens(TPL / "_hub_audit_scores.html")
            == _numeric_tokens(TPL / "_hub_audit_scores_es.html"))


def test_uptime_partials_jinja_parity():
    assert (_jinja_exprs(TPL / "_hub_uptime.html")
            == _jinja_exprs(TPL / "_hub_uptime_es.html"))


def test_changelog_entry_counts_match():
    en = (TPL / "_changelog_entries.html").read_text(
        encoding="utf-8")
    es = (TPL / "_changelog_entries_es.html").read_text(
        encoding="utf-8")
    assert en.count("<section") > 0
    assert es.count("<section") == en.count("<section")


def test_trust_page_still_renders_its_sections(mapp):
    with _client(mapp) as client:
        r = client.get("/trust")
    assert r.status_code == 200
    for anchor in ('id="audit-scores"', 'id="uptime"',
                   'id="changelog"'):
        assert anchor in r.text, anchor
    assert "What still deducts" in r.text


# ------------------------------------------- sitemap verdicts

# alias -> canonical target already in _SITEMAP_PATHS. Every
# alias answers 301 to hub#anchor; a sitemap lists canonical
# 200 pages only, so the aliases stay out and the canonicals
# stay in. (/verify's canonical /verified has been listed
# since the ROUND4 merge pass.)
_ALIASES = {
    "/assessment": "/protect-your-data",
    "/scam-check": "/tools",
    "/breach-check": "/tools",
    "/domain-check": "/tools",
    "/audit-scores": "/trust",
    "/availability": "/book",
    "/uptime": "/trust",
    "/changelog": "/trust",
    "/cyber-defcon": "/operations",
    "/geopolitical": "/operations",
    "/internet-weather": "/operations",
    "/flights": "/operations",
    "/training/phishing": "/protect-your-data",
    "/founding-clients": "/prices",
    "/verify": "/verified",
}


def test_sitemap_lists_canonicals_not_redirect_aliases(mapp):
    for alias, canonical in _ALIASES.items():
        assert alias not in mapp._SITEMAP_PATHS, alias
        assert canonical in mapp._SITEMAP_PATHS, canonical


def test_aliases_still_redirect_to_their_canonicals(mapp):
    with _client(mapp) as client:
        for alias, canonical in _ALIASES.items():
            r = client.get(alias, follow_redirects=False)
            assert r.status_code == 301, alias
            assert r.headers["location"].startswith(canonical), \
                (alias, r.headers["location"])
