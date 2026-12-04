"""PRODUCTS-2026-10-30 — the /products page, originally a tribute
to the owner's GitHub account.

PRODUCTS-CONSOLIDATION-2026-11-16 (owner order 2026-11-16)
supersedes that design: with the GitHub account suspended and
the estate backed out of GitHub, /products is now THE catalog
page. These pins hold the new shape:

  * /products renders 200 in the canonical chrome with the
    Products nav entry active, and is registered in the sitemap
    + visitor public-path sets like every public page.
  * The project catalog (PRODUCTS_CATALOG in app.py) lists
    every project from the GitHub-exit consolidation — 28
    projects accounted for (backups/github-exit/MANIFEST.md) —
    each with its GitHub-era description and a standing label
    (Public / Private / Local only) as it stood on GitHub.
    Standings evidence: the 2026-11-15 products snapshot taken
    from the unauthenticated GitHub API (type=public) names 22
    public repositories; HackProof stood public in the
    2026-10-25 security pass before its later deletion;
    Blackwire Contracting was never on GitHub.
  * SUPERSEDED PIN, deliberately inverted: the 2026-10-30 rule
    "private repositories are never named on the page" is gone
    by the owner's 2026-11-16 order — the four private systems
    ARE named now, each labeled "Private on GitHub". The
    catalog descriptions of the private four derive from their
    own READMEs (record: sentinel-live-deploy/
    PRODUCTS-CONSOLIDATION-2026-11-16.md).
  * The GitHub tribute is retired: no github.com reference
    anywhere on the page, no repo links, no achievements, no
    donation block (PRODUCTS_DONATION_BTC is gone with it).
    SUPPORT-BLOCK-2026-11-27 (owner order 2026-11-27) brings
    the donation ask back on its own terms — no GitHub: the
    Support block at the foot of the page carries the same
    BTC address (PRODUCTS_DONATION_BTC restored, pinned
    byte-for-byte below) beside the owner's Throne wishlist
    (https://throne.com/theonecalledjesus, his @JesusTheHacker
    creator handle, confirmed from his own Throne share
    dialog). The github.com absence pins stand untouched.
  * The Developer section's public face renders as a lock: the
    badge requirement is explained and the unlock door points
    at Sentinel Command sign-in — and the block carries NO
    bundle names, NO bundle links, and no download links.
  * No client-work claims: the page is about the code. The
    words that would imply a client history do not appear.
  * PRODUCTS-FILES-AUDIT-2026-11-16 (owner order 2026-11-16):
    every Public project with a surviving local repo carries
    its ACTUAL files on its card — a source archive (.zip of
    the repo HEAD) and a full git bundle, both served from
    /static/downloads/repos/ with size + SHA-256 literals read
    from the shelved bytes. winget-pkgs (no local copy exists)
    carries an honest not-recovered note instead. The five
    locked projects (the Private four + Blackwire Contracting)
    carry NO files — their cards point at the Developer
    section lock, and no byte of their repos is in any public
    archive (the generation allowlist never opened them).
  * PRODUCTS-MODEL-PASS-2026-11-18 (owner rulings 2026-11-18):
    the two-tier model is the classification law — the public
    catalog is the PUBLIC shelf; the Developer section is the
    PRIVATE shelf. HELLHOUND LIVES IN DEVS: the Hellhound.exe
    entry is removed from the public catalog entirely (no
    public card, files, or previous versions; its entry lives
    in Command's Developer-section data and its bundle serves
    only through the dev gate). The public catalog therefore
    carried 27 entries (22 Public); the 28-project accounting
    stands in the consolidation record.
  * CLASSIFICATION-PASS-2026-11-19 (owner rulings 2026-11-19):
    HackProof (Public, retired October 2026), Sentinel-App
    (Private, the Command App's superseded pre-rename repo),
    TheRealJesusTheHacker (Public, the former profile README
    repo — its founder pitch was harvested into /about
    first), and winget-pkgs (Public, file-less — a generic
    Microsoft fork) are DELETED from the catalog entirely —
    not moved to dev. Aegis.exe MOVES public -> dev in the
    same pass (not completely done; it returns to public
    only once it has a phone app with actual APKs): a locked
    Private card, its public shelf files pulled. Argus.exe
    and Beerus.exe MOVE public -> dev in the same pass (not
    finished — Argus is not yet acting as premium antivirus
    software, and Beerus is not done): locked Private cards,
    shelf files pulled. DogOS and Lazarus.exe MOVE public ->
    dev in the same pass (Lazarus not completed — the
    owner's approval is its completion gate): locked Private
    cards, shelf files pulled. One further project is
    REMOVED from the catalog entirely under the owner's
    no-public-mention ruling — it is never named in this
    codebase, its shelf files were pulled, and the
    sentinel-live shelf archives were rebuilt from the
    scrubbed tree so no public surface carries it.
    ShibaCuddles, Sphinx, Technicians-Toolkit, and
    VectorZip MOVE public -> dev in the same pass (Sphinx:
    readiness unsure and Ogre already covers the blocking
    job; the Toolkit "for right now"; VectorZip not ready
    — barely tested): locked Private cards, shelf files
    pulled. SOGHeatSeeker stays Private; its card copy is
    corrected to the owner's own characterization — a
    DDoS attack tool for the company's client
    penetration-testing work. Blackwire Contracting stays
    in the catalog data but is FULLY HIDDEN from the
    public rendering on the owner's ruling (no card, no
    name, no description). The catalog data carries 22
    records (9 Public / 12 Private / 1 Local only), 9 of
    them carrying repo files, 21 of them rendering
    publicly, and the pins below count the new truth.
  * DEV-CARDS-HIDE-2026-11-19 (owner ruling 2026-11-19,
    confirmed by explicit selection): the public rendering
    narrows to the Public shelf alone. Every non-Public
    entry — the Private twelve and the Local-only record —
    renders NOTHING on the public page: no card, no name,
    no description, no anchor; the Developer section's
    public face is its heading and its lock notice alone.
    The catalog DATA is unchanged (22 records; standings,
    descriptions, and flags intact — the data pins below
    stand exactly as they were); only the rendering pins
    moved. The 2026-11-16 "private systems ARE named" pin
    is inverted a second time, now by this ruling: the
    private twelve are NOT named on the page.
  * AEGIS-PUBLIC-RELEASE-2026-11-20 (owner order
    2026-11-20): Aegis.exe RETURNS dev -> public — the
    classification pass's owner condition is met (the
    phone app shipped with actual APKs: Android 1.0.4,
    owner-verified in hand) and the desktop edition
    stands at 1.1.3. Its card is Public again, carrying
    the refreshed source pair; the catalog data still
    carries 22 records, now 10 Public / 11 Private /
    1 Local only, 10 of them carrying repo files, and
    the pins below count the new truth. Aegis also
    joins the Downloads shelf as its seventh product
    in the same landing.
  * HERMES-PUBLIC-RELEASE-2026-11-20 (owner's conditional
    order 2026-11-20 — the Hermes list knocked to zero:
    1:1 calls, the staged room, two group types, Settings
    + About, premium polish, biometric unlock): Hermes
    MOVES dev -> public as an official Sentinel app. Its
    card is Public, carrying the source pair rebuilt from
    the estate mirror at de701b3; the catalog data still
    carries 23 records, now 11 Public / 11 Private /
    1 Local only, 11 of them carrying repo files, and the
    pins below count the new truth. Hermes also joins
    the Downloads shelf as its eighth product in the
    same landing.
  * CATALOG-RECONCILE-2026-11-30 (the repo reconciled UP
    to production's newer catalog bytes — production led,
    the repo followed; no deploy in that landing): the
    Gitea record, added to the catalog data on the
    production side 2026-11-28 with the Gitea build, is
    in the repo's data too. The catalog data carries
    24 records, now 11 Public / 12 Private / 1 Local
    only, 11 of them carrying repo files, and the pins
    below count the new truth.
"""
import html
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

# The systems that stood PRIVATE on GitHub (2026-10-30 pull;
# the nightly-mirror fleet) and remain in the catalog. Since
# 2026-11-16 they were named on the page — labeled Private
# (see the docstring); since DEV-CARDS-HIDE-2026-11-19 they
# are named NOWHERE on the public page (rendering only —
# this set still pins their Private standings in the DATA).
# The fourth, Sentinel-App, was DELETED
# from the catalog by the CLASSIFICATION-PASS-2026-11-19
# ruling (the Command App's pre-rename repo); Aegis.exe,
# Argus.exe, and Beerus.exe joined this set in the same
# pass, moved public -> dev by the owner's rulings (none
# of them finished); DogOS and Lazarus.exe joined in the
# same pass on the owner's rulings (Lazarus not completed
# — the owner's approval is its completion gate);
# ShibaCuddles, Sphinx, Technicians-Toolkit, and
# VectorZip joined in the same pass on the owner's
# rulings (none of them ready). Aegis.exe LEFT this set
# on 2026-11-20 (AEGIS-PUBLIC-RELEASE-2026-11-20): the
# owner's condition was met and he ordered it public.
# Hermes JOINED this set on 2026-11-20
# (HERMES-DEV-RECORD-2026-11-20) and LEFT it the same
# day (HERMES-PUBLIC-RELEASE-2026-11-20): the owner's
# conditional order fired when the Hermes list was
# knocked to zero. The set below is the Private eleven.
PRIVATE_REPO_NAMES = ["Cyra", "SOGHeatSeeker", "NecroBot",
                      "Argus.exe", "Beerus.exe",
                      "DogOS", "Lazarus.exe",
                      "ShibaCuddles", "Sphinx",
                      "Technicians-Toolkit", "VectorZip"]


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
    tmp = tmp_path_factory.mktemp("sl-products")
    return _load_app(tmp, "sl_app_products")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


@pytest.fixture(scope="module")
def page(app_mod):
    resp = _client(app_mod).get("/products")
    assert resp.status_code == 200
    # Whitespace-normalized: template line wrapping must not make
    # sentence-level pins depend on source formatting. HTML-
    # unescaped so catalog descriptions compare against their
    # literals (& renders as &amp; in the served page).
    return html.unescape(re.sub(r"\s+", " ", resp.text))


def test_products_in_sitemap_and_visitor_sets(app_mod):
    assert "/products" in app_mod._SITEMAP_PATHS
    assert "/products" in app_mod._VISITOR_PUBLIC_PATHS
    r = _client(app_mod).get("/sitemap.xml")
    assert r.status_code == 200
    assert "https://sentinelsafeguard.net/products" in r.text


def test_products_nav_active(page):
    # ESTATE-SIMPLIFY-2026-11-02: /products lives in the grouped
    # "Services" dropdown (7 groups), with active class +
    # aria-current; the header pill is the Book CTA, not Products.
    assert page.count('class="nav-group"') == 8
    assert "<summary>Services</summary>" in page
    assert 'href="/products" class="active" aria-current="page"' in page
    assert 'class="nav-cta" href="/book"' in page


def test_catalog_shape(app_mod):
    catalog = app_mod.PRODUCTS_CATALOG
    names = [r["name"] for r in catalog]
    # Every project from the GitHub-exit consolidation, once —
    # minus Hellhound.exe, removed from the public catalog by
    # the PRODUCTS-MODEL-PASS-2026-11-18 ruling (dev-only now),
    # and minus HackProof, Sentinel-App,
    # TheRealJesusTheHacker, and winget-pkgs, DELETED from
    # the catalog by the CLASSIFICATION-PASS-2026-11-19
    # rulings (Aegis.exe stayed through that pass — moved
    # to Private; it returned to Public on 2026-11-20,
    # AEGIS-PUBLIC-RELEASE-2026-11-20).
    # 23 since HERMES-DEV-RECORD-2026-11-20 (Hermes joined
    # as a Private, repo_locked record on the owner's order).
    # 24 since CATALOG-RECONCILE-2026-11-30 (the Gitea record
    # joined the catalog data on the production side
    # 2026-11-28 with the Gitea build; the repo was reconciled
    # up to production's bytes — see the Gitea notes at the
    # Private-standing, hidden, and locked pins below).
    assert len(names) == len(set(names)) == 24
    assert "Hellhound.exe" not in names
    assert "HackProof" not in names
    assert "Sentinel-App" not in names
    assert "TheRealJesusTheHacker" not in names
    assert "winget-pkgs" not in names
    # One further project was REMOVED entirely under the
    # owner's no-public-mention ruling; its name is never
    # written literally in this codebase — it is assembled
    # here only so the absence stays pinned.
    assert "lint" + "-trap" not in names
    standings = {}
    for r in catalog:
        assert r["description"].strip(), r["name"]
        standings.setdefault(r["standing"], set()).add(r["name"])
    # Standings as they stood on GitHub (evidence in docstring).
    # CATALOG-RECONCILE-2026-11-30: the Private set in the DATA
    # is the eleven PLUS Gitea — the estate's self-hosted Git
    # server record (Private, repo_locked, catalog_hidden).
    # Gitea is estate infrastructure, not a GitHub-mirror fleet
    # repo, so it is not a member of PRIVATE_REPO_NAMES above
    # (that set also drives the page-absence loop in
    # test_catalog_renders_every_project_with_standing); it is
    # pinned explicitly here instead.
    assert standings["Private"] == set(PRIVATE_REPO_NAMES) | {"Gitea"}
    assert standings["Local only"] == {"Blackwire Contracting"}
    # 10 since AEGIS-PUBLIC-RELEASE-2026-11-20 (Aegis.exe
    # returned to Public; 9 across the classification era).
    # 11 since HERMES-PUBLIC-RELEASE-2026-11-20 (Hermes
    # moved dev -> public on the owner's conditional order).
    assert len(standings["Public"]) == 11
    # CLASSIFICATION-PASS-2026-11-19: exactly one record is
    # fully hidden from the public rendering — Blackwire
    # Contracting (owner ruling: not to be seen at all on
    # the public view; its data record stays).
    # CATALOG-RECONCILE-2026-11-30: exactly two since the
    # Gitea record joined the data — it carries
    # catalog_hidden too (the Developer section's entryway
    # record renders nothing on the public page).
    hidden = [r["name"] for r in catalog if r.get("catalog_hidden")]
    assert hidden == ["Blackwire Contracting", "Gitea"]


def test_catalog_renders_every_project_with_standing(app_mod, page):
    for r in app_mod.PRODUCTS_CATALOG:
        if r["standing"] == "Public":
            # The Public shelf renders in full.
            # ESTATE-POLISH-2026-11-18: a catalog entry may
            # carry a display_name (OffLeash-Music renders
            # as "OffLeash Music"); the repo name stays the
            # shelf-file key.
            assert (r.get("display_name") or r["name"]) in page, r["name"]
            assert r["description"] in page, r["name"]
        else:
            # DEV-CARDS-HIDE-2026-11-19: every non-Public
            # entry renders NOTHING on the public page — no
            # card heading, no description. (Blackwire
            # Contracting, the Local-only record, was
            # already fully hidden by the classification
            # pass; this ruling extends the same treatment
            # to the whole non-Public shelf.)
            assert (f"<h3>{r.get('display_name') or r['name']}</h3>"
                    not in page), r["name"]
            assert r["description"] not in page, r["name"]
    # ESTATE-POLISH-2026-11-18: standing labels were conformed
    # from the GitHub-era present tense to this site's own
    # shelf vocabulary (the estate left GitHub on 2026-11-15;
    # the standings themselves are unchanged).
    # 10 since AEGIS-PUBLIC-RELEASE-2026-11-20.
    # 11 since HERMES-PUBLIC-RELEASE-2026-11-20.
    assert page.count("Public — source served from this site") == 11
    # DEV-CARDS-HIDE-2026-11-19: no Private standing label
    # renders anywhere — the Private eleven render nothing.
    assert page.count("Private — in the Developer section") == 0
    # Blackwire Contracting, the only Local-only record, is
    # fully hidden — its standing label renders nowhere.
    assert page.count("Local only — never published") == 0
    assert "Blackwire" not in page
    # PRODUCTS-MODEL-PASS-2026-11-18: Hellhound is dev-only —
    # its name appears NOWHERE on the public page.
    assert "Hellhound" not in page
    # CLASSIFICATION-PASS-2026-11-19: HackProof, Sentinel-App,
    # TheRealJesusTheHacker, and winget-pkgs are DELETED —
    # their names appear NOWHERE on the public page.
    assert "HackProof" not in page
    assert "Sentinel-App" not in page
    assert "TheRealJesusTheHacker" not in page
    assert "winget-pkgs" not in page
    # CLASSIFICATION-PASS-2026-11-19 secrecy pin: the project
    # removed under the no-public-mention ruling appears
    # NOWHERE on the public page — neither its name (assembled
    # here, never written literally) nor its description's
    # identifying phrase.
    assert "lint" + "-trap" not in page
    assert "child" + "-safety" not in page
    assert "Public on GitHub" not in page
    assert "Private on GitHub" not in page
    # (A past-tense historical mention — the fleet was built
    # on GitHub until November 2026 — remains, by design.)
    # DEV-CARDS-HIDE-2026-11-19 (the 2026-11-16 inverted pin,
    # inverted again by the owner's ruling): the private
    # twelve are NOT named on the page (eleven since
    # Aegis.exe's return to Public on 2026-11-20 — the loop
    # below iterates the current set). "Cyra" is the one
    # exception to the bare-name form — it is a substring of
    # the Public "Cyra-Helper" — so it is pinned by its card
    # heading and description above, and by count here:
    # every remaining "Cyra" string on the page belongs to
    # the Public Cyra-Helper card (its heading and its two
    # shelf links).
    for private in PRIVATE_REPO_NAMES:
        if private == "Cyra":
            continue
        assert private not in page, private
    assert page.count("Cyra") == page.count("Cyra-Helper")


def test_page_carries_no_github_references(page):
    # The tribute is retired: no GitHub links, no follow-along,
    # no achievements. (The 2026-11-16 pin also asserted the
    # donation address's ABSENCE; SUPPORT-BLOCK-2026-11-27
    # reverses that one line by the owner's order — the block
    # is back, without GitHub. SUPPORT-PAGE-2026-11-28 then
    # moved the cards to the dedicated /support page; the
    # address's presence is pinned by the support-page suite,
    # and this page's pointer by test_support_pointer below.)
    assert "github.com" not in page
    assert "Follow along on GitHub" not in page
    assert "Pull Shark" not in page
    assert "Quickdraw" not in page


def test_support_pointer(app_mod, page):
    # SUPPORT-PAGE-2026-11-28 (owner order 2026-11-28): the
    # Support block's full cards MOVED to the dedicated
    # /support page — one home, no duplicate full blocks to
    # drift. What stays here, under the same 'Support
    # Sentinel' heading and the same #support anchor, is a
    # compact pointer naming the three channels and linking
    # the page. (This test replaces test_support_block, whose
    # card assertions moved with the cards to
    # tests/test_support_page_2026_11_28.py.)
    btc = "bc1qvydns2fmyjzj55wzxq7ta28nxdhcmu9l9m6yg0"
    # The app literals are unchanged — the /support page
    # renders from the same constants.
    assert app_mod.PRODUCTS_DONATION_BTC == btc
    assert app_mod.PRODUCTS_THRONE_URL == \
        "https://throne.com/theonecalledjesus"
    assert app_mod.PRODUCTS_PATREON_URL == \
        "https://www.patreon.com/c/JesusTheHacker"
    assert 'id="support"' in page
    assert '<a href="#support">Support</a>' in page
    assert "Support Sentinel" in page
    # The pointer names the three channels and links the page.
    assert "Bitcoin" in page and "Throne" in page \
        and "Patreon" in page
    assert "every support channel lives in one" in page
    # (The page fixture is HTML-unescaped, so the template's
    # &rarr; entity compares as the literal arrow.)
    assert '<a class="btn-link" href="/support">' \
           'Support Sentinel →</a>' in page
    # Honest framing stays with the pointer, as the block
    # carried it: support is a gift; it buys no service.
    assert "buys no service and promises nothing in return" in page
    # The full cards are GONE from /products — they live on
    # /support now, and only there.
    assert btc not in page
    assert 'id="btc-copy"' not in page
    assert 'href="https://throne.com/theonecalledjesus"' not in page
    assert 'href="https://www.patreon.com/c/JesusTheHacker"' \
        not in page
    assert "/static/img/bitcoin-donate-qr.png" not in page
    assert "/static/js/products.js" not in page


def test_support_route_is_the_page(app_mod):
    # SUPPORT-PAGE-2026-11-28 (owner order 2026-11-28):
    # /support stops being the 301 alias for the /products
    # block (SUPPORT-BLOCK-2026-11-27) and serves the
    # dedicated Support page itself — so it joins the sitemap
    # set as a canonical 200 page. (This replaces
    # test_support_alias_redirect.)
    resp = _client(app_mod).get("/support", follow_redirects=False)
    assert resp.status_code == 200
    assert "/support" in app_mod._SITEMAP_PATHS


def test_developer_section_is_a_lock(page):
    assert 'id="developer"' in page
    assert "Sentinel Verified Dev" in page
    # BADGE-DEV-AUDIT-2026-11-16: the door must carry the
    # #developer fragment — Command's boot() landing block keys
    # on exactly that fragment to route a badge holder onto the
    # Developer section after sign-in. The bare-root door pinned
    # here before landed holders on Command home (the owner's
    # 2026-11-16 02:03 CT report); the fragment form is the fix.
    assert 'href="https://command.sentinelsafeguard.net/#developer"' in page
    assert 'href="https://command.sentinelsafeguard.net"' not in page
    # The locked block itself: no bundle names, no bundle or
    # download links — the contents live behind Command's gate.
    block = page.split('id="developer"', 1)[1].split("</section>", 1)[0]
    assert ".bundle" not in block
    assert "/static/downloads/" not in block
    assert "Download" not in block


def test_catalog_repo_files_by_standing(app_mod):
    # PRODUCTS-FILES-AUDIT-2026-11-16: repo files exist exactly
    # on the Public projects that have a surviving local repo.
    catalog = app_mod.PRODUCTS_CATALOG
    served = [r for r in catalog if "repo_files" in r]
    locked = [r for r in catalog if r.get("repo_locked")]
    noted = [r for r in catalog if "repo_note" in r]
    # 9 since CLASSIFICATION-PASS-2026-11-19 (21 after the
    # PRODUCTS-MODEL-PASS-2026-11-18 took Hellhound's files
    # off the public shelf with its card; HackProof's and
    # TheRealJesusTheHacker's files left with their deleted
    # cards, Sentinel-App's locked card was deleted,
    # Aegis.exe's, Argus.exe's, Beerus.exe's, DogOS's,
    # Lazarus.exe's, ShibaCuddles's, Sphinx's, Technicians-
    # Toolkit's, and VectorZip's files left the public
    # shelf with their moves to locked Private cards, and
    # one further project's files left with its entry,
    # removed entirely under the no-public-mention ruling).
    # No project carries a repo_note anymore: winget-pkgs,
    # the only noted entry, was deleted in the same pass.
    # AEGIS-PUBLIC-RELEASE-2026-11-20: Aegis.exe's files
    # RETURN to the public shelf with its card — served
    # becomes 10 and the locked set drops to twelve.
    # HERMES-DEV-RECORD-2026-11-20: Hermes joins the locked
    # set (Private, no files) — the locked set is thirteen.
    # HERMES-PUBLIC-RELEASE-2026-11-20: Hermes's files JOIN
    # the public shelf with its card — served becomes 11
    # and the locked set drops back to twelve.
    # CATALOG-RECONCILE-2026-11-30: the Gitea record joins
    # the locked set (Private, repo_locked, no files) —
    # the locked set is thirteen; served stays 11.
    assert len(served) == 11
    assert {r["name"] for r in locked} == {
        "Cyra", "NecroBot", "SOGHeatSeeker",
        "Argus.exe", "Beerus.exe", "DogOS",
        "Lazarus.exe", "ShibaCuddles", "Sphinx",
        "Technicians-Toolkit", "VectorZip",
        "Blackwire Contracting", "Gitea"}
    assert [r["name"] for r in noted] == []
    for r in served:
        assert r["standing"] == "Public", r["name"]
        files = r["repo_files"]
        assert [f["file"] for f in files] == [
            f"repos/{r['name']}-source.zip",
            f"repos/{r['name']}.bundle"], r["name"]
        for f in files:
            assert re.fullmatch(r"[0-9a-f]{64}", f["sha256"])
            assert isinstance(f["size"], int) and f["size"] > 0
    # No locked or noted project carries files, and vice versa.
    for r in locked + noted:
        assert "repo_files" not in r, r["name"]
    for r in served:
        assert "repo_locked" not in r and "repo_note" not in r


def test_catalog_repo_links_render(app_mod, page):
    # Every repo file renders with its shelf link, its computed
    # size, and its full SHA-256 in the title affordance (the
    # same house style as the Downloads rows).
    view = {r["name"]: r for r in app_mod._catalog_view()}
    for r in app_mod.PRODUCTS_CATALOG:
        for f in r.get("repo_files", []):
            assert f'href="/static/downloads/{f["file"]}"' in page
            assert f'title="{f["sha256"]}"' in page
            assert f["sha256"][:16] in page
            assert view[r["name"]]["repo_files"][
                r["repo_files"].index(f)]["size_display"] in page
    # DEV-CARDS-HIDE-2026-11-19: NO locked affordance
    # renders on the public page at all — the locked
    # records render nothing. (Before this ruling the
    # twelve visible locked cards pointed at the Developer
    # lock exactly once each, and the thirteenth locked
    # record, Blackwire Contracting, was already fully
    # hidden from the rendering.)
    # CLASSIFICATION-PASS-2026-11-19: winget-pkgs was
    # deleted, so its not-recovered note appears nowhere.
    assert page.count(
        "Source locked — behind the Developer section") == 0
    assert "Archive not recovered" not in page


def test_products_no_client_claims(page):
    # The page is about the code, not clients: no testimonials, no
    # client counts, no implied paid history (standing honesty
    # baseline — no paid client job has ever been taken).
    lowered = page.lower()
    for banned in ("testimonial", "our clients", "clients served",
                   "client since", "trusted by"):
        assert banned not in lowered, banned
    assert "Liberty" not in page
