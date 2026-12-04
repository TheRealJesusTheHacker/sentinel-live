"""GROWTH-2026-11-07 (Lane 3) — "What We Found" story series pins.

The series machinery: stories are data files in stories/ (YAML
front matter + EN/ES marked body sections, the Insights file
pattern) with the Sentinel News state discipline — only
state: published renders anywhere. Pins cover:

  * the series indexes render EN (/what-we-found) and ES
    (/es/lo-que-encontramos) with the published story's own
    language fields, service line, and cost line;
  * the "What We Found" section renders on /insights;
  * a story renders EN + ES at its two URLs (bodies, cost line,
    Spanish chrome + Spanish date on the ES page);
  * a DRAFT story renders NOWHERE public: not on /insights, not
    on either index, 404 at both story URLs, absent from the
    sitemap; an unknown slug is the same plain 404;
  * a story with no cost fields renders no cost line;
  * the language switcher twins the series index and swaps the
    prefix on story pages (same story, other language);
  * the sitemap regen mirror lists published stories in both
    languages and never drafts.

Loads app.py from a scratch copy the same way the other suites
do; the stories/ directory is seeded hermetically by the fixture
(the repo ships machinery + README only — story records are the
content lane's). Hermetic: no network.
"""
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

_PUBLISHED = """---
slug: fixture-locked-laptop
date: 2026-11-07
state: published
service: Account Recovery
title_en: The locked-out laptop, opened without a wipe
title_es: La laptop bloqueada, abierta sin borrarla
dek_en: A forgotten password on a local account, recovered in place.
dek_es: Una contraseña olvidada en una cuenta local, recuperada en el lugar.
cost_en: "Cost at the standard rate: $75"
cost_es: "Costo a la tarifa estándar: $75"
---

<!-- en -->
## What was wrong
The owner was locked out of the machine.
## What we did
The password was reset in place. Nothing was wiped.
## What it cost
The standard rate for account recovery.
## The lesson
A forgotten password is recoverable — call before trying random tools.

<!-- es -->
## Qué estaba mal
La propietaria no podía entrar a la máquina.
## Qué hicimos
La contraseña se restableció en el lugar. No se borró nada.
## Cuánto costó
La tarifa estándar de recuperación de cuentas.
## La lección
Una contraseña olvidada se puede recuperar — llama antes de probar herramientas al azar.
"""

_NO_COST = """---
slug: fixture-quiet-router
date: 2026-11-06
state: published
service: Home Network & Wi-Fi Setup
title_en: The router still wearing its factory password
title_es: El router que seguía con su contraseña de fábrica
dek_en: A home network running on the password printed on the box.
dek_es: Una red doméstica con la contraseña impresa en la caja.
---

<!-- en -->
## What was wrong
The factory password was still in charge.
## What we did
A long unique password replaced it.
## The lesson
The password on the box is public knowledge.

<!-- es -->
## Qué estaba mal
La contraseña de fábrica seguía al mando.
## Qué hicimos
Una contraseña larga y única la reemplazó.
## La lección
La contraseña de la caja es conocimiento público.
"""

_DRAFT = """---
slug: fixture-secret-draft
date: 2026-11-07
state: draft
service: Virus & Malware Removal
title_en: DRAFTMARKER headline that must never render
title_es: DRAFTMARKER titular que nunca debe verse
dek_en: DRAFTMARKER dek that must never render.
dek_es: DRAFTMARKER resumen que nunca debe verse.
---

<!-- en -->
## What was wrong
DRAFTMARKER body.

<!-- es -->
## Qué estaba mal
DRAFTMARKER cuerpo.
"""


def _load_app(tmp: Path, name: str,
              config_text: str = "server:\n  port: 8443\n"):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        shutil.copytree(SRC / item, tmp / item)
    stories = tmp / "stories"
    stories.mkdir()
    (stories / "fixture-locked-laptop.md").write_text(
        _PUBLISHED, encoding="utf-8")
    (stories / "fixture-quiet-router.md").write_text(
        _NO_COST, encoding="utf-8")
    (stories / "fixture-secret-draft.md").write_text(
        _DRAFT, encoding="utf-8")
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
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-stories")
    return _load_app(tmp, "sl_app_stories")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _flat(html_text: str) -> str:
    return " ".join(html_text.split())


# ------------------------------------------------------------- loader

def test_loader_returns_published_only_newest_first(app_mod):
    stories = app_mod._load_stories()
    assert [s["slug"] for s in stories] == [
        "fixture-locked-laptop", "fixture-quiet-router"]
    first = stories[0]
    assert first["service"] == "Account Recovery"
    assert first["url"] == "/what-we-found/fixture-locked-laptop"
    assert first["url_es"] == \
        "/es/lo-que-encontramos/fixture-locked-laptop"
    assert first["date_long"] == "November 7, 2026"
    assert first["date_long_es"] == "7 de noviembre de 2026"
    assert "What was wrong" in first["html_en"]
    assert "Qué estaba mal" in first["html_es"]
    assert stories[1]["cost_en"] == "" and stories[1]["cost_es"] == ""


# ------------------------------------------------------------- indexes

def test_series_index_renders_en(app_mod):
    resp = _client(app_mod).get("/what-we-found")
    assert resp.status_code == 200
    body = _flat(resp.text)
    assert "What We" in body and "Found" in body
    assert "The locked-out laptop, opened without a wipe" in body
    assert "Account Recovery" in body
    assert "Cost at the standard rate: $75" in body
    assert 'href="/what-we-found/fixture-locked-laptop"' in resp.text
    assert 'href="/what-we-found/fixture-quiet-router"' in resp.text


def test_series_index_renders_es(app_mod):
    resp = _client(app_mod).get("/es/lo-que-encontramos")
    assert resp.status_code == 200
    assert '<html lang="es">' in resp.text
    body = _flat(resp.text)
    assert "Lo que" in body and "encontramos" in body
    assert "La laptop bloqueada, abierta sin borrarla" in body
    assert "Costo a la tarifa estándar: $75" in body
    assert "7 de noviembre de 2026" in body
    assert 'href="/es/lo-que-encontramos/fixture-locked-laptop"' \
        in resp.text


def test_insights_carries_the_series_section(app_mod):
    resp = _client(app_mod).get("/insights")
    assert resp.status_code == 200
    assert 'id="what-we-found"' in resp.text
    body = _flat(resp.text)
    assert "What We Found" in body
    assert "The locked-out laptop, opened without a wipe" in body
    assert 'href="/what-we-found"' in resp.text
    assert 'href="/what-we-found/fixture-locked-laptop"' in resp.text


# ------------------------------------------------------------- story pages

def test_story_renders_en(app_mod):
    resp = _client(app_mod).get("/what-we-found/fixture-locked-laptop")
    assert resp.status_code == 200
    body = _flat(resp.text)
    assert "The locked-out laptop, opened without a wipe" in body
    assert "What was wrong" in body
    assert "The password was reset in place" in body
    assert "The lesson" in body
    assert "Account Recovery" in body
    # the cost line renders as its own block, verbatim
    assert "Cost at the standard rate: $75" in body
    assert 'class="wwf-cost"' in resp.text


def test_story_renders_es(app_mod):
    resp = _client(app_mod).get(
        "/es/lo-que-encontramos/fixture-locked-laptop")
    assert resp.status_code == 200
    assert '<html lang="es">' in resp.text
    body = _flat(resp.text)
    assert "La laptop bloqueada, abierta sin borrarla" in body
    assert "Qué estaba mal" in body
    assert "La contraseña se restableció en el lugar" in body
    assert "La lección" in body
    assert "Costo a la tarifa estándar: $75" in body
    assert "7 de noviembre de 2026" in body


def test_story_without_cost_renders_no_cost_line(app_mod):
    for path in ("/what-we-found/fixture-quiet-router",
                 "/es/lo-que-encontramos/fixture-quiet-router"):
        resp = _client(app_mod).get(path)
        assert resp.status_code == 200, path
        assert 'class="wwf-cost"' not in resp.text, path
    index = _flat(_client(app_mod).get("/what-we-found").text)
    assert "Cost at the standard rate" in index  # the other story's


# ------------------------------------------------------------- drafts

def test_draft_story_renders_nowhere_public(app_mod):
    client = _client(app_mod)
    for path in ("/what-we-found/fixture-secret-draft",
                 "/es/lo-que-encontramos/fixture-secret-draft"):
        resp = client.get(path)
        assert resp.status_code == 404, path
    for path in ("/insights", "/what-we-found",
                 "/es/lo-que-encontramos"):
        body = client.get(path).text
        assert "fixture-secret-draft" not in body, path
        assert "DRAFTMARKER" not in body, path
    sitemap = client.get("/sitemap.xml").text
    assert "fixture-secret-draft" not in sitemap
    assert "fixture-locked-laptop" in sitemap


def test_unknown_story_slug_is_plain_404(app_mod):
    client = _client(app_mod)
    assert client.get("/what-we-found/no-such-story").status_code == 404
    assert client.get(
        "/es/lo-que-encontramos/no-such-story").status_code == 404


# ------------------------------------------------------------- switcher + sitemap

def test_switcher_twins_indexes_and_story_pages(app_mod):
    client = _client(app_mod)
    en_idx = client.get("/what-we-found").text
    assert 'href="/es/lo-que-encontramos"' in en_idx
    es_idx = client.get("/es/lo-que-encontramos").text
    assert 'href="/what-we-found"' in es_idx
    en_story = client.get("/what-we-found/fixture-locked-laptop").text
    assert 'href="/es/lo-que-encontramos/fixture-locked-laptop"' \
        in en_story
    es_story = client.get(
        "/es/lo-que-encontramos/fixture-locked-laptop").text
    assert 'href="/what-we-found/fixture-locked-laptop"' in es_story


def test_sitemap_lists_published_story_in_both_languages(app_mod):
    sitemap = _client(app_mod).get("/sitemap.xml").text
    assert "https://sentinelsafeguard.net/what-we-found" in sitemap
    assert ("https://sentinelsafeguard.net/es/lo-que-encontramos"
            in sitemap)
    assert ("https://sentinelsafeguard.net/what-we-found/"
            "fixture-locked-laptop") in sitemap
    assert ("https://sentinelsafeguard.net/es/lo-que-encontramos/"
            "fixture-locked-laptop") in sitemap
    assert "<lastmod>2026-11-07</lastmod>" in sitemap


def test_quoted_colon_dek_parses_and_renders(tmp_path):
    # Regression pin (seed fix, 2026-11-07): a dek containing
    # ": " is valid ONLY quoted — the founding seed's unquoted
    # form was unparseable YAML and the loader correctly skipped
    # the whole record (the story 404'd live until quoted). The
    # quoted form must parse and render.
    mod = _load_app(tmp_path, "sl_app_stories_colon")
    story = _client(mod).get("/what-we-found/fixture-locked-laptop")
    assert story.status_code == 200
    quoted = tmp_path / "stories" / "fixture-quoted-dek.md"
    quoted.write_text(
        _PUBLISHED.replace("fixture-locked-laptop",
                           "fixture-quoted-dek").replace(
            "dek_en: A forgotten password on a local account, "
            "recovered in place.",
            'dek_en: "The honest fix is a clean start: '
            'everything in place."'),
        encoding="utf-8")
    stories = mod._load_stories()
    by_slug = {s["slug"]: s for s in stories}
    assert "fixture-quoted-dek" in by_slug
    assert by_slug["fixture-quoted-dek"]["dek_en"] == \
        "The honest fix is a clean start: everything in place."


def test_seeded_founding_stories_parse_published(tmp_path):
    # The founding seed (coordinator's content record): the two
    # committed records in the repo's stories/ must parse through
    # the real loader as published, with on-book services and
    # their documented standard-rate cost lines. Hermetic: its
    # own app instance, the repo seed files copied alongside the
    # fixture records.
    mod = _load_app(tmp_path, "sl_app_stories_seed")
    repo_stories = SRC / "stories"
    seeded = {p.name for p in repo_stories.glob("*.md")} - {"README.md"}
    assert seeded == {"the-locked-out-laptop.md",
                      "the-delete-and-reinstall.md",
                      "the-failed-downloads.md",
                      # MORE-CONTENT-2026-11-09: story #4 (the
                      # F-SEC-1 SSRF find-and-fix, Elevation record)
                      # + the expansion bench story (the 1.4.0
                      # notification-permission find, 1.4.1 fix).
                      "the-inspector-that-pointed-inward.md",
                      "the-permission-that-never-asked.md"}
    dest = Path(mod._STORIES_DIR)
    for name in seeded:
        shutil.copy(repo_stories / name, dest / name)
    stories = {s["slug"]: s for s in mod._load_stories()}
    a = stories["the-locked-out-laptop"]
    assert a["service"] == "Account Recovery"
    assert a["cost_en"] == "Cost at the standard rate: $75"
    assert a["cost_es"] == "Costo a la tarifa estándar: $75"
    d = stories["the-inspector-that-pointed-inward"]
    assert d["service"] == "Cybersecurity Consulting"
    assert d["cost_en"] == "" and d["cost_es"] == ""
    e = stories["the-permission-that-never-asked"]
    assert e["service"] == "IT Services"
    assert e["cost_en"] == "" and e["cost_es"] == ""
    b = stories["the-delete-and-reinstall"]
    assert b["service"] == "OS Reinstall (Delete & Reinstall)"
    assert b["cost_en"] == "Cost at the standard rate: $125"
    assert "clean start: everything deleted" in b["dek_en"]


def test_regen_mirror_lists_published_never_drafts(tmp_path):
    spec = importlib.util.spec_from_file_location(
        "sitemap_regen_stories", SRC / "tools" / "sitemap_regen.py")
    sreg = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(sreg)
    stories = tmp_path / "stories"
    stories.mkdir()
    (stories / "fixture-locked-laptop.md").write_text(
        _PUBLISHED, encoding="utf-8")
    (stories / "fixture-secret-draft.md").write_text(
        _DRAFT, encoding="utf-8")
    found = sreg.story_items(str(stories))
    assert found == [("fixture-locked-laptop", "2026-11-07")]
    xml_text = sreg.render([], [], [], found)
    assert "/what-we-found/fixture-locked-laptop" in xml_text
    assert "/es/lo-que-encontramos/fixture-locked-laptop" in xml_text
    assert "fixture-secret-draft" not in xml_text
