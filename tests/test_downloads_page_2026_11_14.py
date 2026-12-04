"""DOWNLOADS-2026-11-14 (owner order 2026-11-14) — the /downloads
page: every current Sentinel product build, served from this
origin's own /static/downloads/ shelf.

What these pins hold:
  * /downloads renders 200 in the canonical chrome with the
    Downloads nav entry active, carries index/follow (never
    noindex), and is registered in the sitemap + visitor
    public-path sets like every public page.
  * The page renders ONLY from the DOWNLOADS_* snapshot in
    app.py: the set of download links on the page is EXACTLY the
    snapshot's file set — no more, no fewer — and every row
    carries its version, its computed human-readable size, the
    short SHA-256 in text and the FULL SHA-256 in the row's
    title affordance. (Page == served bytes is proven at
    delivery by pull-verification against the live shelf; the
    inventory of record is sentinel-live-deploy/
    DOWNLOADS-PAGE-2026-11-14/RECORD.md.)
  * The snapshot itself is sane: each version string is parsed
    from its real filename, each hash is a full 64-hex SHA-256,
    each size is a real byte count, and only ONE build per
    product/edition is listed (the newest).
  * No new third parties: there are no external scripts,
    styles, images, or fonts. GITHUB-EXIT-2026-11-15 (owner
    order 2026-11-15): the four GitHub source links are GONE
    (account suspended; the estate is leaving GitHub) and the
    chrome footer no longer carries a GitHub icon either, so
    the rendered page references github.com NOWHERE.
  * OffLeash 0.10.1 (GITHUB-EXIT-2026-11-15) is the fifth
    product card: Android-only (no desktop pair exists), its
    size + SHA-256 verified from the held release artifact
    before listing (record: sentinel-live-deploy/
    GITHUB-EXIT-SITE-2026-11-15/RECORD.md).
  * NitroCore 1.1.6 (NITROCORE-SHELF-2026-11-20) is the
    sixth product card: Windows-only (installer, portable,
    standalone -- the repo's canonical release artifact
    names, which carry no version string), its sizes +
    SHA-256 verified from the staged release artifacts
    before listing (record: sentinel-live-deploy/
    NITROCORE-SHELF-2026-11-20/RECORD.md).
  * Honesty rails: the Windows desktop editions ARE listed —
    exactly the four verified .exe installers on the shelf
    (follow-up 2026-11-14, after the original brief's stale
    no-Windows premise was corrected against the served shelf
    and the desktop program record) — the pre-rename builds
    (Sentinel App / Sentinel Browser) never appear, and the
    Ogre card keeps Sentinel Safeguard LLC as publisher only.
  * PRODUCTS-CONSOLIDATION-2026-11-16 (owner order 2026-11-16):
    the Downloads page retired into /products — the cards and
    rows below now render in the Downloads section of /products
    (the `page` fixture fetches /products), /downloads itself
    answers 301 -> /products, and the path is OUT of the
    sitemap + visitor public sets. The snapshot, the shelf, and
    every byte-level pin below are unchanged.
  * PRODUCTS-MODEL-PASS-2026-11-18 (owner ruling 2026-11-18):
    the Downloads SECTION is no longer rendered on /products
    at all — /products' public face is the Project catalog +
    Developer section, and the nav door to the section is
    gone. PRESENTATION ONLY: the DOWNLOADS_* snapshot in
    app.py is unchanged (other systems mirror it) and every
    file stays live at its /static/downloads/ URL. The pins
    below therefore split: every DATA pin (the snapshot's
    files, versions, sizes, SHA-256 literals, edition order)
    stands exactly as written, and every RENDER pin now
    asserts the new truth — no edition link, hash, card, or
    note from the snapshot renders on the page; the page's
    only /static/downloads links are the catalog's repo
    files.
  * DOWNLOADS-SECTION-RESTORE-2026-11-20 (owner order
    2026-11-20, from the owner's own screenshot of the page):
    the hide is reversed for the section itself — the
    Downloads section and its in-page jump link render on
    /products again from the same snapshot (the chrome nav
    door stays removed; that pin below stands). Every RENDER
    pin therefore flips back to the presence truth — each
    edition's link, version, size, full hash in the title
    affordance, and short hash in text render on the page,
    and the page's download-link set is again exactly the
    snapshot files PLUS the catalog repo files — while every
    DATA pin stands exactly as written. The restore's audit
    pull-verified all 16 editions byte-identical to the
    literals (record: sentinel-live-deploy/
    DOWNLOADS-SECTION-RESTORE-2026-11-20/RECORD.md).
  * RELEASE-AUTOMATION-2026-11-20 (owner-approved program
    2026-11-20): the snapshot is GENERATED now — a shipping
    lane drops a release manifest and the ship->shelf
    applier recomputes every size + SHA-256 from the hosted
    bytes, regenerates the block, gates on this suite, and
    deploys (contract + runbook:
    ~/workspace/sentinel-release-automation/CONTRACT.md;
    record: sentinel-live-deploy/
    RELEASE-AUTOMATION-2026-11-20/RECORD.md). The pins
    therefore change KIND, not strength: the transcribed
    size/SHA-256 literals in the per-product pins are
    replaced by data<->file CONSISTENCY checks — each row
    is compared against the file actually hosted under its
    name, pulled and hashed by the test itself
    (_assert_consistent). Identity pins (which file, which
    version, which notes, which order) stand exactly as
    written; a wrong byte count or a single flipped hash
    bit fails exactly as before, and now a stale literal
    cannot pass against a changed file either. New pins:
    every product renders its manifest "Last updated" date
    and its current versions' release notes; superseded
    editions are RETAINED in a Previous versions fold
    (backfilled for Ogre 1.3.6 / Desktop 1.4.0, Command
    1.7.25 / Desktop 1.0.1, Mail Desktop 1.0.1, Academy
    Desktop 1.0.1) and are consistency-checked like the
    current rows; DOWNLOADS_AS_OF is the display form of
    the newest product update. Pulls are cached per file
    per session; if the shelf is unreachable the
    consistency checks skip with a stated reason (the
    applier's own pull-verification never skips — it is
    the deploy gate; these tests are the standing proof).
"""
import hashlib
import importlib.util
import re
import shutil
import subprocess
import sys
from pathlib import Path
from urllib.parse import urlparse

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
    tmp = tmp_path_factory.mktemp("sl-downloads")
    return _load_app(tmp, "sl_app_downloads")


@pytest.fixture(scope="module")
def page(app_mod):
    # PRODUCTS-CONSOLIDATION-2026-11-16: the download cards
    # render on /products now (see the module docstring).
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get("/products")
    assert resp.status_code == 200
    return resp.text


def _editions(app_mod):
    return [e for p in app_mod.DOWNLOADS_PRODUCTS
            for e in p["editions"]]


def _previous(app_mod):
    return [e for p in app_mod.DOWNLOADS_PRODUCTS
            for e in p.get("previous", [])]


# ------------------------------------- data<->file consistency
# RELEASE-AUTOMATION-2026-11-20: the figure oracle. A row is
# right iff the bytes actually hosted under its filename hash
# to the row's SHA-256 and count to the row's size. Pulled
# once per file per session (the big desktop files dominate;
# the whole set is ~1.3 GB).
_SHELF_BASE = "https://sentinelsafeguard.net/static/downloads/"
_pulled = {}


def _pull_figures(fname):
    if fname not in _pulled:
        h = hashlib.sha256()
        total = 0
        # curl, not urllib: this VM's egress proxy truncates
        # urllib reads (short bodies, no error) where curl
        # gets the full body — the same reason the currency
        # watch and the deploy closeout shell out to curl.
        # (First genesis gate run, 2026-11-20: the urllib
        # pull of the 210 MB Ogre APK stopped 5.5 MB short
        # and nine consistency pins failed on phantom drift;
        # the applier's curl pulls matched the data exactly.)
        proc = subprocess.Popen(
            ["curl", "-sS", "-A", "sentinel-live-suite",
             "--max-time", "900", _SHELF_BASE + fname],
            stdout=subprocess.PIPE)
        try:
            while True:
                chunk = proc.stdout.read(1 << 20)
                if not chunk:
                    break
                h.update(chunk)
                total += len(chunk)
        finally:
            proc.stdout.close()
        rc = proc.wait()
        if rc != 0:
            pytest.skip("shelf pull failed for %s (curl rc=%d)"
                        % (fname, rc))
        _pulled[fname] = (total, h.hexdigest())
    return _pulled[fname]


def _assert_consistent(row):
    size, sha = _pull_figures(row["file"])
    assert row["size"] == size, (
        row["file"], "size", row["size"], size)
    assert row["sha256"] == sha, (
        row["file"], "sha256", row["sha256"], sha)


# ---------------------------------------------------------- the page
def test_downloads_renders_index_follow(page):
    assert 'content="index, follow"' in page
    assert "noindex" not in page


def test_downloads_route_redirects_to_products(app_mod, page):
    # PRODUCTS-CONSOLIDATION-2026-11-16: /downloads is retired —
    # a permanent redirect to /products, where the cards lived.
    # PRODUCTS-MODEL-PASS-2026-11-18: the section is hidden and
    # the nav door went with it — no /products#downloads link
    # renders anywhere in the chrome.
    # DOWNLOADS-SECTION-RESTORE-2026-11-20: the SECTION is
    # restored on /products (see the section pin below), but
    # the chrome nav door is NOT part of the restore — this
    # absence pin stands exactly as the model pass left it.
    resp = TestClient(app_mod.app, raise_server_exceptions=False,
                      follow_redirects=False).get("/downloads")
    assert resp.status_code == 301
    assert resp.headers["location"] == "/products"
    assert '<a href="/products#downloads">Downloads</a>' not in page


def test_downloads_section_rendered(page):
    # PRODUCTS-MODEL-PASS-2026-11-18: the section, its in-page
    # jump link, and its as-of line do not render; the catalog
    # and Developer sections are the page's public face.
    # DOWNLOADS-SECTION-RESTORE-2026-11-20 (owner order
    # 2026-11-20): that hide is reversed — the section, its
    # in-page jump link, and its as-of line render again,
    # ahead of the catalog, which renders exactly as before.
    # (This pin replaces test_downloads_section_not_rendered;
    # the chrome-door absence inside it stands — the restore
    # is the section, not the nav door.)
    assert 'id="downloads"' in page
    assert 'href="#downloads"' in page
    assert 'href="/products#downloads"' not in page
    assert "Current builds as of" in page
    assert 'id="catalog"' in page
    assert 'id="developer"' in page
    # The section leads the page: downloads, then catalog,
    # then the Developer section.
    assert page.index('id="downloads"') < page.index('id="catalog"') \
        < page.index('id="developer"')


def test_downloads_out_of_sitemap_and_visitor_paths(app_mod):
    # PRODUCTS-CONSOLIDATION-2026-11-16: the retired path leaves
    # both public sets; /products (already registered) is the
    # sitemap's catalog entry.
    assert "/downloads" not in app_mod._SITEMAP_PATHS
    assert "/downloads" not in app_mod._VISITOR_PUBLIC_PATHS
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get("/sitemap.xml")
    assert resp.status_code == 200
    assert "https://sentinelsafeguard.net/downloads" not in resp.text
    assert "https://sentinelsafeguard.net/products" in resp.text


# ------------------------------------------------- page == snapshot
def test_page_lists_exactly_the_snapshot_files(app_mod, page):
    hrefs = set(re.findall(r'href="(/static/downloads/[^"]+)"', page))
    # PRODUCTS-MODEL-PASS-2026-11-18: the Downloads section no
    # longer renders, so NONE of the snapshot's edition files
    # link from the page (they stay live at their URLs — the
    # shelf is untouched). The page's download-link set is
    # exactly the project catalog's repo files, no more.
    # DOWNLOADS-SECTION-RESTORE-2026-11-20: reversed — the
    # section renders again, so the page's download-link set
    # is exactly the snapshot's edition files PLUS the
    # catalog's repo files (the union set the
    # PRODUCTS-FILES-AUDIT-2026-11-16 pin held), no more.
    want = {"/static/downloads/" + e["file"]
            for e in _editions(app_mod)}
    # RELEASE-AUTOMATION-2026-11-20: the Previous versions
    # fold renders too — its files join the expected set.
    want |= {"/static/downloads/" + e["file"]
             for e in _previous(app_mod)}
    want |= {"/static/downloads/" + f["file"]
             for r in app_mod.PRODUCTS_CATALOG
             for f in r.get("repo_files", [])}
    assert hrefs == want
    for e in _editions(app_mod):
        assert "/static/downloads/" + e["file"] in hrefs


def test_every_row_carries_version_size_and_full_hash(app_mod, page):
    # Data half (unchanged): the snapshot's rows still carry
    # their version, computed human size, and full SHA-256 —
    # _downloads_view still derives them from the literals.
    # Render half (PRODUCTS-MODEL-PASS-2026-11-18): none of it
    # renders on the page anymore — no edition link, no full
    # hash in a title affordance, no short hash in text.
    # DOWNLOADS-SECTION-RESTORE-2026-11-20: the render half
    # flips back — every row renders with its edition link,
    # its version, its computed size, the full hash in the
    # title affordance, and the short hash in text.
    view = {e["file"]: e for p in app_mod._downloads_view()
            for e in p["editions"]}
    for e in _editions(app_mod):
        assert view[e["file"]]["size_display"] == \
            app_mod._human_size(e["size"])
        assert f'href="/static/downloads/{e["file"]}"' in page
        assert f"Version {e['version']}" in page
        assert view[e["file"]]["size_display"] in page
        # full hash in the title affordance, short form in text
        assert f'title="{e["sha256"]}"' in page
        assert e["sha256"][:16] in page


def test_snapshot_is_sane(app_mod):
    seen = set()
    for p in app_mod.DOWNLOADS_PRODUCTS:
        for e in p["editions"]:
            key = (p["name"], e["label"])
            assert key not in seen, f"two builds listed for {key}"
            seen.add(key)
            # NITROCORE-SHELF-2026-11-20: NitroCore's three
            # editions are the repo's canonical release
            # artifact names, which carry no version string
            # (NitroCoreSetup.exe, NitroCorePortable.zip,
            # NitroCoreOptimizer.exe -- the version lives in
            # the row's version field and in the artifacts'
            # own metadata). Every other product's filenames
            # carry their version, as before.
            if p["slug"] != "nitrocore":
                assert e["version"] in e["file"]
            else:
                # RELEASE-AUTOMATION-2026-11-20: the literal
                # version pin becomes a shape pin — the
                # version's identity is pinned by the
                # per-product tests; this one holds the form.
                assert re.fullmatch(r"\d+\.\d+\.\d+",
                                    e["version"])
            assert re.fullmatch(r"[0-9a-f]{64}", e["sha256"])
            assert isinstance(e["size"], int) and e["size"] > 0
        # RELEASE-AUTOMATION-2026-11-20: the generated
        # bookkeeping is sane — an ISO last-updated date,
        # release entries only for versions still current,
        # and Previous rows that are well-formed, dated,
        # and never the same file as a current row.
        assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", p["updated"])
        current_versions = {e["version"] for e in p["editions"]}
        current_files = {e["file"] for e in p["editions"]}
        for r in p.get("releases", []):
            assert r["version"] in current_versions
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", r["date"])
            assert r["notes"]
        prev_files = set()
        for e in p.get("previous", []):
            # Pin corrected 2026-11-20 (Mail 1.2.4 landing):
            # the fold ACCUMULATES generations (contract: a
            # superseded build "is never deleted from the
            # data"; the generator dedupes by file and sorts
            # by label then version descending; the template
            # renders one row per entry). Uniqueness is by
            # file — the old by-label pin made every second-
            # generation supersession unlandable (first hit:
            # Aegis 1.0.4 -> 1.0.5 with 1.0.3 already folded,
            # apply 20261121-033309 HALT).
            assert e["file"] not in prev_files
            prev_files.add(e["file"])
            assert e["file"] not in current_files
            if p["slug"] != "nitrocore":
                assert e["version"] in e["file"]
            assert re.fullmatch(r"[0-9a-f]{64}", e["sha256"])
            assert isinstance(e["size"], int) and e["size"] > 0
            assert re.fullmatch(r"\d{4}-\d{2}-\d{2}", e["date"])


def test_product_cards_carry_no_source_links(app_mod, page):
    # GITHUB-EXIT-2026-11-15 (owner order 2026-11-15) supersedes
    # the original source-link pin: every product's source_url
    # is None now, the "Source on GitHub" card link renders
    # nowhere, and the page references github.com nowhere.
    # PRODUCTS-MODEL-PASS-2026-11-18: the download cards
    # themselves no longer render (the section is hidden) —
    # no dl-card markup and no per-product article ids.
    # DOWNLOADS-SECTION-RESTORE-2026-11-20: the cards render
    # again — every product's name and per-product article
    # id are on the page; the source-link half stands (no
    # source_url anywhere, no GitHub link, no github.com).
    for p in app_mod.DOWNLOADS_PRODUCTS:
        assert p["source_url"] is None
        assert p["name"] in page
        assert f'id="{p["slug"]}"' in page
    assert 'class="dl-card"' in page
    assert "Source on GitHub" not in page
    assert "github.com" not in page


# ------------------------------------------------------- third parties
def test_no_new_third_parties(app_mod, page):
    allowed_hosts = {
        # GITHUB-EXIT-2026-11-15: github.com left the allowed
        # set with the source links + footer icon (see above).
        # PRODUCTION-SYNC-2026-11-21: the chrome social row is a
        # trio — production has carried the YouTube channel icon
        # since the 2026-11-18 dashboard deploy (the repo lagged
        # and was re-based onto production bytes for the
        # complaints landing).
        "www.facebook.com",                # chrome social trio
        "www.instagram.com",               # chrome social trio
        "www.youtube.com",                 # chrome social trio
        "command.sentinelsafeguard.net",   # chrome Learn menu
        "academy.sentinelsafeguard.net",   # chrome footer
        "sentinelsafeguard.net",           # og/canonical absolutes
        # SUPPORT-BLOCK-2026-11-27 (owner order 2026-11-27):
        # the Support block's Throne wishlist link — a plain
        # outbound link (no embed, no script, no fetch).
        "throne.com",                      # Support block wishlist
        # PATREON-CARD-2026-11-28 (owner order 2026-11-28):
        # the Support block's Patreon link — likewise a plain
        # outbound link (no embed, no script, no fetch).
        "www.patreon.com",                 # Support block Patreon
        # TWITCH-LINKS-2026-11-29 (owner order 2026-11-29): the
        # chrome social row grows to a quartet — the Twitch icon
        # links the owner's live channel therealjesusthehacker;
        # likewise a plain outbound link (no embed/script/fetch).
        "www.twitch.tv",                   # chrome social quartet
        # DISCORD-FOOTER-2026-12-02 (owner order 2026-12-02):
        # the chrome social row gains two labeled Discord pills
        # (personal profile on discord.com, server invite on
        # discord.gg) — plain outbound links, like the rest.
        "discord.com",                     # Discord profile pill
        "discord.gg",                      # Discord server pill
    }
    hosts = set()
    for m in re.finditer(r'(?:href|src)="(https?://[^"]+)"', page):
        hosts.add(urlparse(m.group(1)).netloc)
    assert hosts <= allowed_hosts, hosts - allowed_hosts
    # GITHUB-EXIT-2026-11-15: no github.com href survives
    # anywhere on the page (sources and chrome alike).
    assert not re.findall(r'href="https://github\.com/[^"]+"', page)


# ------------------------------------------------------------ honesty
def test_windows_rows_exactly_the_seven_verified_exes(app_mod, page):
    # Follow-up 2026-11-14: the four Windows desktop installers
    # on the served shelf, byte-verified before listing
    # (inventory: DOWNLOADS-PAGE-2026-11-14/RECORD.md addendum);
    # bumped to the Desktop 1.0.1 fix builds the same day,
    # byte-verified before listing (DOWNLOADS-PAGE-101-2026-11-14);
    # the Ogre row moved to Desktop 1.0.2 on 2026-11-15
    # (per-OS Tor provisioning fix), byte-verified from the
    # shelf before listing (RECORD-REFRESH-2026-11-15);
    # the Mail row moved to Desktop 1.0.2 and the Academy
    # row to Desktop 1.0.3 later the same day (Without-Me
    # proof-program fix builds), byte-verified from the
    # shelf before listing (DOWNLOADS-REFRESH-2026-11-15).
    # The Command row moved to Desktop 1.0.2 on 2026-11-20
    # (DOWNLOADS-REFRESH-DESKTOP-1.0.2-2026-11-20): the
    # 1.0.2 .deb shelved 2026-11-15, its .exe pair completed
    # via the estate Wine route, and a row is refreshed only
    # when BOTH formats shelf-verify — both pull-verified
    # byte-for-byte before listing (see the pair pin below).
    exes = [e for e in _editions(app_mod)
            if e["file"].endswith(".exe")]
    # NITROCORE-SHELF-2026-11-20: NitroCore 1.1.6's two
    # .exe editions (the NSIS installer and the one-file
    # standalone) join the verified Windows set -- four
    # becomes six. Sizes + SHA-256 were read from the
    # staged release artifacts and shelf-verified on-box
    # before listing (see the NitroCore pin below).
    # MAIL-DESKTOP-1.0.3-2026-11-21: the Mail row moved to
    # Desktop 1.0.3 (owner publish order 2026-11-21; verified
    # shelf artifact 49,307,590 B / 1743b12bc844… — see the
    # Mail pair pin below); the set itself is unchanged.
    # MAIL-PREMIUM-1.3.0-2026-11-30: the Mail row moved to
    # Desktop 1.1.0 (Mail Premium ship, owner order
    # 2026-11-30; verified shelf artifact 49,468,188 B /
    # f8b14bb9aafd… — see the Mail pair pin below); the
    # set itself is unchanged.
    # BATCHED-RUN-1-2026-12-02: the Command row moved to
    # Desktop 1.1.0 (makeover ship) and the Mail row to
    # Desktop 1.1.1 (Mail 1.3.1 ship), both through the
    # release pipeline; the set itself is unchanged (see
    # the pair pins below).
    # HERMES-DESKTOP-1.0.5-2026-11-21: Hermes gains its
    # Windows desktop 1.0.5 edition — six becomes seven.
    # Size + SHA-256 were read from the served shelf before
    # listing (82,644,607 B / a3fe60ec662c…; the Linux pair
    # .deb is 76,447,654 B / 98135cdbbb44…), landed through
    # the release-automation pipeline.
    assert {e["file"] for e in exes} == {
        "Ogre-Browser-Desktop-1.5.0.exe",
        "Command-App-Desktop-1.1.0.exe",
        "Sentinel-Mail-Desktop-1.1.1.exe",
        "Sentinel-Academy-Desktop-1.0.3.exe",
        "NitroCoreSetup.exe",
        "NitroCoreOptimizer.exe",
        "Hermes-Desktop-1.0.5.exe",
    }
    # GITHUB-EXIT-2026-11-15: 13 editions — the OffLeash
    # Android row joined the original 12 (see the OffLeash pin
    # below); the Windows set itself is unchanged.
    # OGRE-EXE-WINE-2026-11-17: the Ogre Windows row moved to
    # Desktop 1.1.0 (Wine-built NSIS installer, shelf-verified
    # before listing — see the Ogre pin below).
    # NITROCORE-SHELF-2026-11-20: 16 editions -- NitroCore
    # 1.1.6 joins with three Windows editions.
    # AEGIS-PUBLIC-RELEASE-2026-11-20: 19 editions — Aegis
    # joins as the seventh product with three editions
    # (Android APK 1.0.4; Linux + Windows desktop 1.1.3 as
    # .zip packages — its Windows edition is a zip, so the
    # .exe set above is unchanged), landed through the
    # release-automation pipeline.
    # HERMES-PUBLIC-RELEASE-2026-11-20: 20 editions — Hermes
    # joins as the eighth product with one edition (Android
    # APK 0.1.4), landed through the release-automation
    # pipeline.
    # HERMES-DESKTOP-1.0.5-2026-11-21: 22 editions — Hermes
    # gains its Linux + Windows desktop 1.0.5 editions.
    assert len(_editions(app_mod)) == 22
    for e in exes:
        # NITROCORE-SHELF-2026-11-20: the four desktop-pair
        # installers keep the "Windows desktop" label;
        # NitroCore's two .exe editions carry their own
        # Windows labels (installer / standalone).
        if e["file"].startswith("NitroCore"):
            assert e["label"] in (
                "Windows installer", "Windows standalone")
        else:
            assert e["label"] == "Windows desktop"
        # PRODUCTS-MODEL-PASS-2026-11-18: the rows are data
        # pins now — the section does not render them.
        # DOWNLOADS-SECTION-RESTORE-2026-11-20: they render
        # again — link and full-hash affordance on the page.
        assert f'href="/static/downloads/{e["file"]}"' in page
        assert f'title="{e["sha256"]}"' in page


def test_ogre_desktop_rows_are_the_verified_120_deb_and_120_exe(app_mod, page):
    # Refresh 2026-11-15: Ogre Desktop 1.0.2 (per-OS Tor
    # provisioning fix). Sizes + SHA-256 below were read from
    # the served shelf before listing (RECORD-REFRESH-2026-11-15);
    # the Android row and every other product stay untouched.
    # OGRE-1.3.0-REFRESH-2026-11-17 (owner order 2026-11-17):
    # the Linux row moves to Desktop 1.1.0 (Favorites release;
    # built + real-page-proven + shelf pull-verified, see
    # sentinel-browser-app/OGRE-1.3.0-RECORD.md). The Windows
    # row stays at 1.0.2 — the pair is deliberately split this
    # once on the owner's direct order, because the 1.1.0 .exe
    # cannot be built while GitHub (the Windows runner) is
    # suspended and jpackage builds only for its host OS.
    # OGRE-EXE-WINE-2026-11-17 (later the same day): the split
    # is closed — the Windows row moves to Desktop 1.1.0. The
    # .exe was built via the Wine route (jpackage app-image
    # under Wine + NSIS wrap after WiX failed under Wine with
    # c0000135); size + SHA-256 below were read from the served
    # shelf before listing (OGRE-1.3.0-RECORD.md §5).
    # OGRE-DESKTOP-1.1.1-REFRESH-2026-11-18: both rows move to
    # Desktop 1.1.1 (Tor fix release). Sizes + SHA-256 below
    # were read from the served shelf before listing and both
    # files were pull-verified byte-for-byte after deploy
    # (ogre-103/OGRE-DESKTOP-1.1.1-RECORD.md).
    # OGRE-DESKTOP-1.1.2-REFRESH-2026-11-18: both rows move to
    # Desktop 1.1.2 (icon unification — the desktop icon is
    # now the phone launcher icon; no code changes from
    # 1.1.1). Sizes + SHA-256 below were read from the served
    # shelf before listing and both files were pull-verified
    # byte-for-byte after deploy
    # (ogre-103/OGRE-DESKTOP-1.1.2-RECORD.md).
    # OGRE-DESKTOP-1.2.0-REFRESH-2026-11-18: both rows move to
    # Desktop 1.2.0 "Chrome parity" (Parity Release A — spec
    # toolbar in both windows, emerald shield, Recommendation
    # tab; source d3a78fc, suite 192/192, packaged .deb
    # real-page proven, .exe via the Wine route with the full
    # payload gate battery). Sizes + SHA-256 below were read
    # from the served shelf before listing and both files
    # were pull-verified byte-for-byte after deploy
    # (ogre-103/OGRE-DESKTOP-1.2.0-RECORD.md).
    # OGRE-DESKTOP-1.3.0-REFRESH-2026-11-18: both rows move to
    # Desktop 1.3.0 "Session & Home parity" (Parity Release B —
    # tab-session persistence, Home favorites section + 2x2
    # tiles, default-browser Home banner, Tor deadline 90 s;
    # source 6be8a9c, suite 209/209, packaged .deb real-page
    # proven incl. a seeded-session restore + kill/relaunch
    # round trip, .exe via the Wine route with the full
    # payload gate battery). Sizes + SHA-256 below were read
    # from the served shelf before listing and both files
    # were pull-verified byte-for-byte after deploy
    # (ogre-103/OGRE-DESKTOP-1.3.0-RECORD.md).
    # OGRE-DESKTOP-1.4.0-REFRESH-2026-11-19: both rows move to
    # Desktop 1.4.0 "Blocking depth I" (Parity Release C —
    # path- and type-scoped network rules with scoped
    # exceptions compiled from the bundled filter lists
    # (134,170 rules over the 99,790-host flat list),
    # tracking-parameter stripping in the navigation funnel,
    # the Global Privacy Control signal (Sec-GPC header +
    # navigator property), and fingerprinting/cryptomining
    # shield categories; source 3a6c0d9, suite 229/229,
    # packaged .deb real-page proven (a path-scoped rule
    # demonstrably blocked a live subresource the host-only
    # engine allows; Sec-GPC: 1 observed on the wire), .exe
    # via the Wine route with the full payload gate
    # battery). Sizes + SHA-256 below were read from the
    # served shelf before listing and both files were
    # pull-verified byte-for-byte after deploy
    # (ogre-103/OGRE-DESKTOP-1.4.0-RECORD.md).
    # OGRE-DESKTOP-1.5.0-REFRESH-2026-11-19: both rows move to
    # Desktop 1.5.0 "Blocking depth II — cosmetic filtering"
    # (Parity Release D, the final parity release — 47,201
    # cosmetic rules compiled from the bundled uBO 1.76.0
    # lists: generic + host-scoped element hiding, style
    # rules, and the procedural subset the in-page engine
    # evaluates, with #@# exceptions, per-site Shields
    # gating, and cosmetic counts as their own labeled
    # Shields-panel row, never merged into the blocked
    # count; source e7154af (1fa45b8 + the packageVersion
    # packaging fix), suite 246/246, packaged .deb real-page
    # proven (a list-hidden element HIDDEN under 1.5.0 /
    # VISIBLE under packaged 1.4.0, static + dynamic,
    # control untouched; panel cosmetic row = 2 separate
    # from blocked = 1), .exe via the Wine route with the
    # full payload gate battery). Sizes + SHA-256 below
    # were read from the served shelf before listing and
    # both files were pull-verified byte-for-byte after
    # deploy (ogre-103/OGRE-DESKTOP-1.5.0-RECORD.md).
    ogre = next(p for p in app_mod.DOWNLOADS_PRODUCTS
                if p["slug"] == "ogre")
    rows = {e["label"]: e for e in ogre["editions"]}
    deb = rows["Linux desktop"]
    assert deb["file"] == "Ogre-Browser-Desktop-1.5.0.deb"
    assert deb["version"] == "1.5.0"
    _assert_consistent(deb)
    exe = rows["Windows desktop"]
    assert exe["file"] == "Ogre-Browser-Desktop-1.5.0.exe"
    assert exe["version"] == "1.5.0"
    _assert_consistent(exe)
    for e in (deb, exe):
        # PRODUCTS-MODEL-PASS-2026-11-18: data pins only — the
        # section does not render these rows.
        # DOWNLOADS-SECTION-RESTORE-2026-11-20: rendered again.
        assert f'href="/static/downloads/{e["file"]}"' in page
        assert f'title="{e["sha256"]}"' in page


def test_ogre_android_row_is_the_verified_138_apk(app_mod, page):
    # RE-BASED 2026-12-02 (Ogre Browser 1.3.8 ship through the
    # release pipeline, batched Run 1): pin moved 1.3.7 -> 1.3.8,
    # following the verified shelf artifact per the standing pin
    # rule. Ogre-Browser-1.3.8.apk 209,916,867 B / ed2b472f4f48…,
    # custody-signed, pull-verified byte-for-byte before listing
    # (consistency itself is proven by _assert_consistent against
    # the hosted bytes). Supersedes the 2026-11-19 1.3.7 pin below.
    # OGRE-1.3.7-REFRESH-2026-11-19: the Ogre Android row moves
    # to 1.3.7 (owner defect fix, chrome only — no Tor engine
    # or transport logic touched: the Tor space's toolbar had
    # kept a separate reduced copy of the bar, so Tor space
    # showed a URL bar and a new-tab button with no shield, no
    # Favorites star and no 3-dot menu; the copy is deleted and
    # both spaces now render the one shared chrome bar with the
    # full ten-entry menu). Size + SHA-256 below were read from
    # the served shelf before listing and the APK was
    # pull-verified byte-for-byte after deploy
    # (sentinel-browser-app/OGRE-1.3.7-RECORD.md); the byte
    # count coincides with 1.3.6's exactly, so the SHA-256 is
    # the discriminator; the desktop rows and every other
    # product stay untouched.
    ogre = next(p for p in app_mod.DOWNLOADS_PRODUCTS
                if p["slug"] == "ogre")
    rows = {e["label"]: e for e in ogre["editions"]}
    apk = rows["Android"]
    assert apk["file"] == "Ogre-Browser-1.3.8.apk"
    assert apk["version"] == "1.3.8"
    _assert_consistent(apk)
    # PRODUCTS-MODEL-PASS-2026-11-18: data pin only — not rendered.
    # DOWNLOADS-SECTION-RESTORE-2026-11-20: rendered again.
    assert f'href="/static/downloads/{apk["file"]}"' in page
    assert f'title="{apk["sha256"]}"' in page


def test_mail_desktop_rows_are_the_verified_111_pair(app_mod, page):
    # RE-BASED 2026-12-02 (Sentinel Mail 1.3.1 / Desktop 1.1.1
    # ship through the release pipeline, batched Run 1): pin
    # moved 1.1.0 -> 1.1.1, following the verified shelf
    # artifacts per the standing pin rule. Verified from the
    # served shelf before listing: Sentinel-Mail-Desktop-
    # 1.1.1.exe 40,415,653 B / d63c6ad5e32d…; Sentinel-Mail-
    # Desktop-1.1.1.deb 98,098,228 B / dd9678f03d62….
    # Supersedes the 2026-11-30 1.1.0 pin note below.
    # RE-BASED 2026-11-30 (MAIL-PREMIUM-2026-11-30 ship;
    # owner order, Product Repos chat 2026-11-30): pin moved
    # 1.0.3 -> 1.1.0, following the verified shelf artifacts
    # per the standing pin rule. Verified from the served
    # shelf before listing: Sentinel-Mail-Desktop-1.1.0.exe
    # 49,468,188 B / f8b14bb9aafd…; Sentinel-Mail-Desktop-
    # 1.1.0.deb 90,905,520 B / 816598beb886… (consistency
    # itself is proven by _assert_consistent against the
    # hosted bytes). Supersedes the 2026-11-21 1.0.3 pin
    # (TREE-RECONCILE-2026-11-21). The Android row and every
    # other product stay untouched.
    mail = next(p for p in app_mod.DOWNLOADS_PRODUCTS
                if p["slug"] == "mail")
    rows = {e["label"]: e for e in mail["editions"]}
    deb = rows["Linux desktop"]
    assert deb["file"] == "Sentinel-Mail-Desktop-1.1.1.deb"
    assert deb["version"] == "1.1.1"
    _assert_consistent(deb)
    exe = rows["Windows desktop"]
    assert exe["file"] == "Sentinel-Mail-Desktop-1.1.1.exe"
    assert exe["version"] == "1.1.1"
    _assert_consistent(exe)
    for e in (deb, exe):
        # PRODUCTS-MODEL-PASS-2026-11-18: data pins only — not rendered.
        # DOWNLOADS-SECTION-RESTORE-2026-11-20: rendered again.
        assert f'href="/static/downloads/{e["file"]}"' in page
        assert f'title="{e["sha256"]}"' in page


def test_academy_desktop_rows_are_the_verified_103_pair(app_mod, page):
    # Refresh 2026-11-15 (DOWNLOADS-REFRESH-2026-11-15):
    # Sentinel Academy Desktop 1.0.3 (Without-Me proof-program
    # fix build; 1.0.2 never listed — the page moves from the
    # 1.0.1 pair straight to the 1.0.3 pair). Sizes + SHA-256
    # below were read from the served shelf before listing
    # and agree with the desktop program record's shipped
    # figures; the Android row and every other product stay
    # untouched.
    academy = next(p for p in app_mod.DOWNLOADS_PRODUCTS
                   if p["slug"] == "academy")
    rows = {e["label"]: e for e in academy["editions"]}
    deb = rows["Linux desktop"]
    assert deb["file"] == "Sentinel-Academy-Desktop-1.0.3.deb"
    assert deb["version"] == "1.0.3"
    _assert_consistent(deb)
    exe = rows["Windows desktop"]
    assert exe["file"] == "Sentinel-Academy-Desktop-1.0.3.exe"
    assert exe["version"] == "1.0.3"
    _assert_consistent(exe)
    for e in (deb, exe):
        # PRODUCTS-MODEL-PASS-2026-11-18: data pins only — not rendered.
        # DOWNLOADS-SECTION-RESTORE-2026-11-20: rendered again.
        assert f'href="/static/downloads/{e["file"]}"' in page
        assert f'title="{e["sha256"]}"' in page


def test_command_android_row_is_the_verified_1738_apk(app_mod, page):
    # RE-BASED 2026-12-01 (Command App 1.7.38 ship through
    # the release pipeline): pin moved 1.7.37 -> 1.7.38,
    # following the verified shelf artifact per the standing
    # pin rule. Command App 1.7.38 (vc156, apps commit
    # 387ec25 — copy only: the three static ownership-
    # transfer strings now state the real consequences of
    # the server E1-H1 fix). The APK was pull-verified
    # byte-for-byte from the public URL by the Command
    # chair before listing: 4,952,458 B, sha256 c22dfa948e...
    # (consistency itself is proven by _assert_consistent
    # against the hosted bytes).
    # Supersedes the 2026-12-01 1.7.37 pin.
    command = next(p for p in app_mod.DOWNLOADS_PRODUCTS
                   if p["slug"] == "command")
    rows = {e["label"]: e for e in command["editions"]}
    apk = rows["Android"]
    assert apk["file"] == "Command-App-1.7.38.apk"
    assert apk["version"] == "1.7.38"
    _assert_consistent(apk)
    # PRODUCTS-MODEL-PASS-2026-11-18: data pin only — not rendered.
    # DOWNLOADS-SECTION-RESTORE-2026-11-20: rendered again.
    assert f'href="/static/downloads/{apk["file"]}"' in page
    assert f'title="{apk["sha256"]}"' in page


def test_edition_order_android_linux_windows(app_mod):
    for p in app_mod.DOWNLOADS_PRODUCTS:
        if p["slug"] == "offleash":
            # GITHUB-EXIT-2026-11-15: OffLeash is Android-only
            # (no desktop pair exists) — the single-edition
            # shape is deliberate, not a missing row.
            assert [e["label"] for e in p["editions"]] == ["Android"]
            continue
        # HERMES-DESKTOP-1.0.5-2026-11-21: the Hermes
        # Android-only branch (HERMES-PUBLIC-RELEASE-
        # 2026-11-20) is REMOVED — Hermes gained its
        # desktop pair (Linux + Windows desktop 1.0.5),
        # so the default Android/Linux/Windows order
        # below now applies to it.
        if p["slug"] == "nitrocore":
            # NITROCORE-SHELF-2026-11-20: NitroCore is
            # Windows-only -- installer, portable,
            # standalone, in that order (no Android or
            # Linux build exists).
            assert [e["label"] for e in p["editions"]] == [
                "Windows installer", "Windows portable",
                "Windows standalone"]
            continue
        assert [e["label"] for e in p["editions"]] == [
            "Android", "Linux desktop", "Windows desktop"]


def test_offleash_android_row_is_the_verified_0102_apk(app_mod, page):
    # GITHUB-EXIT-2026-11-15: OffLeash joins /downloads
    # as the fifth product (Android-only). Size + SHA-256 below
    # were verified from the held release artifact before
    # listing and pull-verified from the served shelf after
    # install (GITHUB-EXIT-SITE-2026-11-15/RECORD.md).
    # RE-BASED 2026-11-21 (Main-lane ruling, TREE-RECONCILE-
    # 2026-11-21): pin moved 0.10.1 -> 0.10.2. The 0.10.2
    # artifact was verified from the served shelf itself:
    # OffLeash-0.10.2.apk, 14,787,900 B, sha256 3bd16500e36d…,
    # versionCode 29 + package dev.cyberdogs.offleash read
    # from the APK's own binary AndroidManifest.xml.
    offleash = next(p for p in app_mod.DOWNLOADS_PRODUCTS
                    if p["slug"] == "offleash")
    rows = {e["label"]: e for e in offleash["editions"]}
    apk = rows["Android"]
    assert apk["file"] == "OffLeash-0.10.2.apk"
    assert apk["version"] == "0.10.2"
    _assert_consistent(apk)
    # PRODUCTS-MODEL-PASS-2026-11-18: data pin only — not rendered.
    # DOWNLOADS-SECTION-RESTORE-2026-11-20: rendered again.
    assert f'href="/static/downloads/{apk["file"]}"' in page
    assert f'title="{apk["sha256"]}"' in page


def test_nitrocore_rows_are_the_verified_117_trio(app_mod, page):
    # RE-BASED 2026-11-25: pin moved 1.1.6 -> 1.1.7. The
    # 1.1.6 packages shipped without the Tcl/Tk GUI library
    # and failed at launch (owner photo 2026-11-25 08:58 CT,
    # "No module named 'tkinter'"); 1.1.7 force-collects
    # tkinter in both PyInstaller specs and was verified by
    # a post-build bundle assertion on every edition plus a
    # real GUI launch under Wine+Xvfb before release
    # (nitrocore-tkinter-fix-2026-11-21/RECORD.md). Sizes +
    # SHA-256 are pinned by _assert_consistent against the
    # served shelf, as before.
    # NITROCORE-SHELF-2026-11-20: NitroCore 1.1.6 joins as
    # the sixth product (owner work order 2026-11-19: a
    # proper .exe installer and a portable package, not
    # just the source zip it used to ship). Windows-only:
    # the NSIS installer, the Technicians-Toolkit
    # portable zip, and the one-file standalone -- the
    # repo's canonical release artifact names, which
    # carry no version string. Sizes + SHA-256 below were
    # read from the staged release artifacts
    # (nitrocore-release-2026-11-19), shelf-verified
    # on-box before listing, and pull-verified from the
    # served shelf after install (sentinel-live-deploy/
    # NITROCORE-SHELF-2026-11-20/RECORD.md).
    nitro = next(p for p in app_mod.DOWNLOADS_PRODUCTS
                 if p["slug"] == "nitrocore")
    rows = {e["label"]: e for e in nitro["editions"]}
    inst = rows["Windows installer"]
    assert inst["file"] == "NitroCoreSetup.exe"
    assert inst["version"] == "1.1.7"
    _assert_consistent(inst)
    port = rows["Windows portable"]
    assert port["file"] == "NitroCorePortable.zip"
    assert port["version"] == "1.1.7"
    _assert_consistent(port)
    solo = rows["Windows standalone"]
    assert solo["file"] == "NitroCoreOptimizer.exe"
    assert solo["version"] == "1.1.7"
    _assert_consistent(solo)
    for e in (inst, port, solo):
        # PRODUCTS-MODEL-PASS-2026-11-18: data pin only --
        # not rendered.
        # DOWNLOADS-SECTION-RESTORE-2026-11-20: rendered again.
        assert f'href="/static/downloads/{e["file"]}"' in page
        assert f'title="{e["sha256"]}"' in page


def test_no_legacy_no_invented_marks(page):
    assert "Sentinel-App-" not in page
    assert "Sentinel-Browser-" not in page
    assert "Sentinel-App-Hunt" not in page


def test_ogre_card_keeps_llc_as_publisher_only(page):
    # PRODUCTS-MODEL-PASS-2026-11-18: the Ogre downloads card
    # no longer renders at all (the section is hidden), so the
    # original card-scoped pins (LLC as publisher only, no
    # invented logo/mark assets inside the card) are superseded
    # by the card's absence: no ogre article, and no Publisher
    # line anywhere on the page (publisher lines rendered only
    # inside the hidden section's cards). The chrome's real
    # logo asset is untouched by this pin, as before.
    # DOWNLOADS-SECTION-RESTORE-2026-11-20: the card renders
    # again, so the original card-scoped pins are restored
    # with it — inside the Ogre article, the LLC is the
    # publisher line, and no invented logo/mark asset rides
    # along. (NitroCore's card carries the same publisher
    # line from its own data; this pin stays scoped to the
    # Ogre article, as it was before the hide.)
    ogre = page.split('id="ogre"', 1)[1].split("</article>", 1)[0]
    assert "Publisher: Sentinel Safeguard LLC" in ogre
    assert "sentinel-safeguard-logo" not in ogre
    assert "sentinel-safeguard-mark" not in ogre


def test_no_client_claims_or_testimonials(page):
    for word in ("testimonial", "clients served", "our customers",
                 "trusted by"):
        assert word not in page.lower()


def test_command_desktop_rows_are_the_verified_110_pair(app_mod, page):
    # RE-BASED 2026-12-02 (Command Desktop 1.1.0 makeover ship
    # through the release pipeline, batched Run 1): pin moved
    # 1.0.2 -> 1.1.0, following the verified shelf artifacts
    # per the standing pin rule. Command-App-Desktop-1.1.0.exe
    # 48,226,487 B / 2033319f1860…; command-app_1.1.0-1_amd64.deb
    # 42,044,512 B / e25ba1eedc8c…. The note pin now follows the
    # 1.1.0 makeover notes (the desktop makeover statement);
    # the 1.0.2 sign-in-fix wording retires with its build into
    # the Previous versions fold. Supersedes the 2026-11-20
    # 1.0.2 pin note below.
    # Refresh 2026-11-20 (DOWNLOADS-REFRESH-DESKTOP-1.0.2-2026-11-20):
    # Command Desktop 1.0.2 — the fix build for the 1.0.1
    # fresh-install sign-in failure. ESTATE-POLISH-2026-11-18
    # (B-1 honesty) convicted the Windows 1.0.1 build, and
    # its row carried the known-defect note under the pin
    # this test replaces
    # (test_command_windows_101_row_carries_known_defect_note).
    # The 1.0.2 .deb shelved 2026-11-15, but the row moves
    # only now: a row is refreshed only when BOTH formats
    # shelf-verify, and the .exe pair completed 2026-11-20
    # via the estate Wine route. Sizes + SHA-256 below were
    # pull-verified byte-for-byte from the public URLs
    # before listing; the Android row and every other
    # product stay untouched. Both notes now carry the fix
    # statement in place of the 1.0.1 defect note — the
    # defect wording must not survive on any CURRENT row.
    # RELEASE-AUTOMATION-2026-11-20: it does survive in
    # exactly one place by design — on the retained 1.0.1
    # .exe row in the Previous versions fold, where the
    # warning belongs to the build it describes (pinned by
    # test_previous_versions_render_in_the_fold below).
    command = next(p for p in app_mod.DOWNLOADS_PRODUCTS
                   if p["slug"] == "command")
    rows = {e["label"]: e for e in command["editions"]}
    deb = rows["Linux desktop"]
    assert deb["file"] == "command-app_1.1.0-1_amd64.deb"
    assert deb["version"] == "1.1.0"
    _assert_consistent(deb)
    exe = rows["Windows desktop"]
    assert exe["file"] == "Command-App-Desktop-1.1.0.exe"
    assert exe["version"] == "1.1.0"
    _assert_consistent(exe)
    for e in (deb, exe):
        assert "desktop makeover" in e["note"]
        assert "Known defect" not in e["note"]
        assert f'href="/static/downloads/{e["file"]}"' in page
        assert f'title="{e["sha256"]}"' in page


def test_offleash_music_one_name_one_description(app_mod, page):
    # ESTATE-POLISH-2026-11-18 (C-03): the Downloads card and
    # the catalog card converge on the app's own name,
    # "OffLeash Music", with one description and the Cyberdogs
    # attribution on both.
    offleash = next(p for p in app_mod.DOWNLOADS_PRODUCTS
                    if p["slug"] == "offleash")
    assert offleash["name"] == "OffLeash Music"
    catalog = next(r for r in app_mod.PRODUCTS_CATALOG
                   if r["name"] == "OffLeash-Music")
    assert catalog["display_name"] == "OffLeash Music"
    assert catalog["description"] in offleash["tagline"]
    assert "Cyberdogs" in offleash["tagline"]
    assert "Cyberdogs" in catalog["description"]
    assert "OffLeash Music" in page


# -------------------------------------- RELEASE-AUTOMATION pins
def test_every_row_matches_its_hosted_file(app_mod):
    # RELEASE-AUTOMATION-2026-11-20: the umbrella consistency
    # pin — EVERY row in the generated data (current editions
    # and retained Previous versions alike) is checked against
    # the bytes actually hosted under its filename. The
    # per-product pins above sample this property per release;
    # this one holds it for the whole shelf at once, including
    # rows no per-product pin names.
    for p in app_mod.DOWNLOADS_PRODUCTS:
        for e in p["editions"] + p.get("previous", []):
            _assert_consistent(e)


def test_last_updated_and_release_notes_render(app_mod, page):
    # RELEASE-AUTOMATION-2026-11-20: each product renders the
    # last-updated date its manifests produced and the release
    # notes of each still-current version; DOWNLOADS_AS_OF is
    # exactly the display form of the newest product update.
    view = {p["slug"]: p for p in app_mod._downloads_view()}
    for p in app_mod.DOWNLOADS_PRODUCTS:
        v = view[p["slug"]]
        assert v.get("updated_display"), p["slug"]
        assert f"Last updated {v['updated_display']}" in page
        for r in v.get("releases", []):
            assert f"What's new in {r['version']}" in page
            assert r["date_display"] in page
            assert r["notes"] in page
    newest = max(p["updated"] for p in app_mod.DOWNLOADS_PRODUCTS)
    assert app_mod.DOWNLOADS_AS_OF == app_mod._human_date(newest)


def test_previous_versions_render_in_the_fold(app_mod, page):
    # RELEASE-AUTOMATION-2026-11-20: retained builds render in
    # the quiet fold (link, version, computed size, full hash
    # in the title, short hash in text, ship date, and any
    # note the row carries — the Command Desktop 1.0.1 .exe
    # keeps its known-defect note there, for the record).
    # PRODUCTS-HISTORY-ARCHIVE-2026-12-02: the fold now reads
    # as an archive, not a second download door — the summary
    # says so, each row carries an Archive chip, and the
    # archived links are quiet text links that must NOT carry
    # the current rows' .dl-btn button class (the owner pulled
    # Desktop 1.0.1 from this fold believing it was current).
    view = {e["file"]: e for p in app_mod._downloads_view()
            for e in p.get("previous", [])}
    for e in _previous(app_mod):
        assert f'href="/static/downloads/{e["file"]}"' in page
        assert (f'class="dl-arch-link" '
                f'href="/static/downloads/{e["file"]}"') in page
        assert f"Version {e['version']}" in page
        assert view[e["file"]]["size_display"] in page
        assert f'title="{e["sha256"]}"' in page
        assert e["sha256"][:16] in page
        if e.get("note"):
            assert e["note"] in page
    for e in _editions(app_mod):
        assert (f'class="dl-btn" '
                f'href="/static/downloads/{e["file"]}"') in page
    assert "dl-btn-prev" not in page
    if _previous(app_mod):
        assert "Previous versions — archive" in page
        assert "Download archived build" in page
