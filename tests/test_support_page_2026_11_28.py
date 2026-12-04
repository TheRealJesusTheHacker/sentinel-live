"""SUPPORT-PAGE-2026-11-28 pins (owner order 2026-11-28).

/support stops being the 301 alias for the /products Support
block (SUPPORT-BLOCK-2026-11-27) and serves a dedicated
Support page — the single home for every support channel:
Bitcoin, the Throne wishlist, and Patreon, plus whatever the
owner adds next (a future channel is one more card in
templates/support.html). The pins:

  * /support serves 200 (no redirect) carrying the three
    cards with their exact content and behavior — the Bitcoin
    address byte-identical, in the copyable code block and
    the bitcoin: wallet link, with the copy button + status
    line static/js/products.js drives, and the self-hosted
    QR of the same address (served bytes == the shipped
    file); the Throne and Patreon anchors exact, once each,
    new tab + noopener; the gift framing stated on the page.
  * /es/apoyo is the Spanish twin: same cards, same address
    and links byte-identical, framing translated; the pair is
    wired in _ES_COUNTERPARTS both ways, and each page's
    hreflang + language switcher point at the other.
  * /support and /es/apoyo are in the sitemap set (and the
    served sitemap) and the visitor public-path set.
  * /about carries the Support section — a plain invitation
    in the page's voice and a working link to /support.
  * No new third parties: the page's outbound hosts stay
    within the estate's allowed set.

The /products side of the move (the compact pointer under
the #support anchor, the cards' absence) is pinned in
tests/test_products_page_2026_10_30.py.

Loads app.py from a scratch copy the same way the other
suites do. Hermetic: TestClient only.
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path
from urllib.parse import urlparse

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

BTC = "bc1qvydns2fmyjzj55wzxq7ta28nxdhcmu9l9m6yg0"
THRONE = "https://throne.com/theonecalledjesus"
PATREON = "https://www.patreon.com/c/JesusTheHacker"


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
    tmp = tmp_path_factory.mktemp("sl-support-page")
    return _load_app(tmp, "sl_app_support_page")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


@pytest.fixture(scope="module")
def page(app_mod):
    resp = _client(app_mod).get("/support")
    assert resp.status_code == 200
    return resp.text


@pytest.fixture(scope="module")
def page_es(app_mod):
    resp = _client(app_mod).get("/es/apoyo")
    assert resp.status_code == 200
    return resp.text


# ------------------------------------------------------------ the page
def test_support_route_serves_the_page(app_mod):
    resp = _client(app_mod).get("/support", follow_redirects=False)
    assert resp.status_code == 200
    assert "Support Sentinel" in resp.text


def test_bitcoin_card(page):
    # The app literal is the owner's established address,
    # byte-for-byte (his profile README Donations section).
    # BTC: the address renders in the copyable code block and
    # in the bitcoin: wallet link — exactly those two places;
    # the copy button + status line carry the ids
    # static/js/products.js drives.
    assert f'<code id="btc-addr">{BTC}</code>' in page
    assert f'href="bitcoin:{BTC}"' in page
    assert page.count(BTC) == 2
    assert 'id="btc-copy"' in page
    assert 'id="btc-status"' in page
    assert "/static/js/products.js?v=20261127-1" in page
    # The wallet-match caution travels with the card.
    assert "Confirm the address in your wallet matches" in page


def test_bitcoin_qr(page, app_mod):
    # The Bitcoin card carries the self-hosted QR of the same
    # address, captioned in the card's own dim voice. The
    # served bytes are the shipped file's bytes. (The QR's
    # payload was decode-verified against the address when it
    # landed — SUPPORT-BLOCK-2026-11-27; the suite carries no
    # QR-decoder dependency.)
    assert '<img src="/static/img/bitcoin-donate-qr.png" ' \
           'alt="QR code for the Bitcoin donation address" ' \
           'width="160" height="160"' in page
    assert "Scan to donate" in page
    qr_file = SRC / "static" / "img" / "bitcoin-donate-qr.png"
    assert qr_file.read_bytes()[:8] == b"\x89PNG\r\n\x1a\n"
    resp = _client(app_mod).get("/static/img/bitcoin-donate-qr.png")
    assert resp.status_code == 200
    assert resp.content == qr_file.read_bytes()


def test_throne_and_patreon_cards(page):
    # Exact URLs, exactly once each, new tab, noopener — the
    # link-out pattern the cards carried on /products. The
    # Patreon card names no tiers, perks, or patron counts;
    # it just links.
    assert page.count(f'href="{THRONE}"') == 1
    assert f'href="{THRONE}" target="_blank" rel="noopener"' in page
    assert "Support via my Throne wishlist" in page
    assert page.count(f'href="{PATREON}"') == 1
    assert f'href="{PATREON}" target="_blank" rel="noopener"' in page
    assert "Support via my Patreon" in page
    # DONATION-FORM-2026-12-02: the card-donation card is the
    # fourth channel (its own pins live in
    # tests/test_donation_form_2026_12_02.py).
    # DONATE-LINK-BUTTON-2026-12-03: the card is a link-out
    # button to the Stripe Payment Link now — still the
    # fourth channel, so this pin stands unchanged.
    assert "four ways to back the work" in page


def test_gift_framing(page):
    # Honest framing, as the 2026-10-30 block first carried
    # it: support is a gift; it buys no service.
    assert "buys no service and promises nothing in return" in page
    # The page is the whole list — future channels land here.
    assert "this page is the whole list" in page


def test_no_new_third_parties(page):
    allowed_hosts = {
        "www.facebook.com",                # chrome social trio
        "www.instagram.com",               # chrome social trio
        "www.youtube.com",                 # chrome social trio
        "command.sentinelsafeguard.net",   # chrome Learn menu
        "academy.sentinelsafeguard.net",   # chrome footer
        "sentinelsafeguard.net",           # og/canonical absolutes
        "throne.com",                      # Throne wishlist card
        "www.patreon.com",                 # Patreon card
        # TWITCH-LINKS-2026-11-29 (owner order 2026-11-29): the
        # chrome social row is now a quartet (Twitch icon added).
        "www.twitch.tv",                   # chrome social quartet
        # DISCORD-FOOTER-2026-12-02 (owner order 2026-12-02):
        # two labeled Discord pills join the chrome social row
        # (profile on discord.com, server invite on discord.gg).
        "discord.com",                     # Discord profile pill
        "discord.gg",                      # Discord server pill
        # DONATE-LINK-BUTTON-2026-12-03 (owner ruling
        # 2026-12-03): the card-donation card's button links
        # out to the Stripe Payment Link — donate.stripe.com
        # joins the page's sanctioned outbound hosts.
        "donate.stripe.com",               # Stripe Payment Link
    }
    hosts = set()
    for m in re.finditer(r'(?:href|src)="(https?://[^"]+)"', page):
        hosts.add(urlparse(m.group(1)).netloc)
    assert hosts <= allowed_hosts, hosts - allowed_hosts
    assert not re.findall(r'href="https://github\.com/[^"]+"', page)


# ------------------------------------------------------------ the twin
def test_es_twin_carries_the_same_cards(page_es):
    # Same address, same links, byte-identical — only the
    # prose is translated.
    assert f'<code id="btc-addr">{BTC}</code>' in page_es
    assert f'href="bitcoin:{BTC}"' in page_es
    assert page_es.count(BTC) == 2
    assert 'id="btc-copy"' in page_es
    assert 'id="btc-status"' in page_es
    assert page_es.count(f'href="{THRONE}"') == 1
    assert f'href="{THRONE}" target="_blank" rel="noopener"' in page_es
    assert page_es.count(f'href="{PATREON}"') == 1
    assert f'href="{PATREON}" target="_blank" rel="noopener"' in page_es
    assert '<img src="/static/img/bitcoin-donate-qr.png"' in page_es
    # The framing, translated.
    assert "no compra ningún servicio ni promete nada a cambio" \
        in page_es
    assert "Apoya a Sentinel" in page_es


def test_language_pairing(app_mod, page, page_es):
    assert app_mod._lang_paths("/support") == ("/support", "/es/apoyo")
    assert app_mod._lang_paths("/es/apoyo") == ("/support", "/es/apoyo")
    assert app_mod._lang_paired("/support")
    assert app_mod._lang_paired("/es/apoyo")
    # Each page's hreflang set names the pair, and the
    # switcher on each page points at the other.
    assert 'hreflang="es-US" ' \
           'href="https://sentinelsafeguard.net/es/apoyo"' in page
    assert 'hreflang="en-US" ' \
           'href="https://sentinelsafeguard.net/support"' in page_es
    assert '<a href="/es/apoyo">ES</a>' in page
    assert '<a href="/support">EN</a>' in page_es


# ------------------------------------------------------------ wiring
def test_sitemap_and_visitor_sets(app_mod):
    assert "/support" in app_mod._SITEMAP_PATHS
    assert "/es/apoyo" in app_mod._SITEMAP_PATHS
    body = _client(app_mod).get("/sitemap.xml").text
    assert "https://sentinelsafeguard.net/support" in body
    assert "https://sentinelsafeguard.net/es/apoyo" in body
    assert "/support" in app_mod._VISITOR_PUBLIC_PATHS
    assert "/es/apoyo" in app_mod._VISITOR_PUBLIC_PATHS


def test_about_page_is_the_door(app_mod):
    resp = _client(app_mod).get("/about")
    assert resp.status_code == 200
    # The About page presents the Support page: the section's
    # own invitation text and its working link (the chrome
    # carries /support links too — the section's btn-link is
    # the door this pin guards).
    assert "every support channel" in resp.text
    assert '<a class="btn-link" href="/support">' \
           'Support Sentinel &rarr;</a>' in resp.text
