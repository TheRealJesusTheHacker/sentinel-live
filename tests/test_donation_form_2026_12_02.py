"""DONATE-LINK-BUTTON-2026-12-03 pins (owner ruling 2026-12-03).

The card-donation channel on /support (and its twin
/es/apoyo) is no longer an on-site form: the owner is done
with the form entirely. The card carries ONE button — an
anchor in the .btn-send idiom — out to the Stripe Payment
Link created 2026-12-02 (plink_1UiL3PCAzPxnxm7nbEoie6ov on
the "Support Sentinel Safeguard" product
prod_VjmxcfMf9ER6uq), where the donor chooses the amount
on Stripe's own page. The link's after-completion redirect
returns the donor to /support?donated=1 — the thank-you
state the page still renders, now the link flow's return.

This file replaces the DONATION-FORM-2026-12-02 pins
wholesale (the form, its presets/custom validation, the
Checkout-Session seam, and the key-file degradation state
are all gone). The pins:

  * The card (EN + ES) contains the exact Payment Link URL
    exactly once, as the button anchor: .btn-send class,
    target _blank, rel noopener, the ruled labels
    ("Donate by card" / "Donar con tarjeta"), and the
    supporting line naming Stripe's page as where the
    amount is chosen.
  * No form machinery remains in the card: no <form>, no
    <input>, no radio — and the endpoint is gone with it:
    /support/donate answers exactly like every other
    unknown path (see the route test's note).
  * The return state survives the swap: ?donated=1 renders
    the thank-you note on both pages; the plain pages do
    not show it.
  * Copy rails unchanged: the gift framing and the
    not-tax-deductible sentence stand verbatim on the
    card; no Security+ anywhere; the channel count stays
    "four ways".

Hermetic: TestClient only; nothing calls Stripe — there
is no server-side Stripe call left to stub. Loads app.py
from a scratch copy the same way the other suites do.
"""
import importlib.util
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

LINK = "https://donate.stripe.com/aFa00icFZ5L07Y7dr0bfO01"
ANCHOR_EN = f'<a class="btn-send" href="{LINK}" ' \
            'target="_blank" rel="noopener">Donate by card</a>'
ANCHOR_ES = f'<a class="btn-send" href="{LINK}" ' \
            'target="_blank" rel="noopener">Donar con tarjeta</a>'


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
    tmp = tmp_path_factory.mktemp("sl-donate-link-button")
    return _load_app(tmp, "sl_app_donate_link_button")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


def _card(page: str, heading: str, last_text: str) -> str:
    """The card-donation card's markup: from its heading to
    the end of its closing copy (the tax sentence's </p>)."""
    start = page.index(heading)
    end = page.index(last_text) + len(last_text)
    return page[start:page.index("</p>", end) + len("</p>")]


# ------------------------------------------------------------ the card
def test_card_is_one_button_to_the_payment_link(app_mod):
    resp = _client(app_mod).get("/support")
    assert resp.status_code == 200
    page = resp.text
    assert "<h3>Card donation</h3>" in page
    # The exact link, exactly once on the page, as the
    # button anchor with the external-link pattern.
    assert page.count(LINK) == 1
    assert ANCHOR_EN in page
    # The supporting line: the amount is chosen on Stripe.
    assert "You'll choose your amount on Stripe's secure " \
           "donation page" in page
    card = _card(page, "<h3>Card donation</h3>",
                 "not tax-deductible.")
    assert "<form" not in card
    assert "<input" not in card
    assert "radio" not in card
    # Nothing of the old flow survives anywhere on the page.
    assert "/support/donate" not in page
    assert "amount_choice" not in page
    assert "custom_amount" not in page
    assert "Card donations are temporarily unavailable" \
        not in page
    # The claims rails, verbatim on the card.
    assert "Donations are gifts to Sentinel Safeguard LLC. " \
           "Sentinel is not a charity, and donations are not " \
           "tax-deductible." in card
    assert "Security+" not in page
    # Four channels still, and the original three untouched.
    assert "four ways to back the work" in page


def test_post_route_is_gone(app_mod):
    client = _client(app_mod)
    resp = client.post(
        "/support/donate",
        data={"amount_choice": "25", "lang": "en"},
        follow_redirects=False)
    # Gone means gone: never a 303 to a checkout again.
    # The status is 405, not 404 — in this app EVERY POST
    # to an unknown path is 405, because the root
    # StaticFiles mount (registered last, GET/HEAD only)
    # is what answers when no route matches; a GET on the
    # same path gets the app's 404 like any unknown page.
    # Both facts are pinned so the endpoint cannot quietly
    # come back in either method.
    assert resp.status_code == 405
    assert client.get("/support/donate").status_code == 404
    assert client.post("/no-such-thing-xyz",
                       follow_redirects=False).status_code \
        == resp.status_code


def test_return_state_renders(app_mod):
    client = _client(app_mod)
    thanks = client.get("/support?donated=1")
    assert thanks.status_code == 200
    assert "Thank you — your support keeps the free tools " \
           "and builds coming." in thanks.text
    # The button rides along on the return render too.
    assert ANCHOR_EN in thanks.text
    plain = client.get("/support")
    assert "Thank you — your support keeps" not in plain.text


# ------------------------------------------------------------ the twin
def test_es_parity(app_mod):
    client = _client(app_mod)
    resp = client.get("/es/apoyo")
    assert resp.status_code == 200
    page = resp.text
    assert "<h3>Donación con tarjeta</h3>" in page
    assert page.count(LINK) == 1
    assert ANCHOR_ES in page
    assert "Elegirás tu monto en la página segura de " \
           "donación de Stripe" in page
    card = _card(page, "<h3>Donación con tarjeta</h3>",
                 "no son deducibles de impuestos.")
    assert "<form" not in card
    assert "<input" not in card
    assert "radio" not in card
    assert "/support/donate" not in page
    assert "Las donaciones son regalos para Sentinel " \
           "Safeguard LLC." in card
    assert "no son deducibles de impuestos" in card
    assert "Security+" not in page
    # The twin renders the same return state for a donor
    # who lands there with the flag.
    thanks = client.get("/es/apoyo?donated=1")
    assert thanks.status_code == 200
    assert "Gracias — tu apoyo hace que las herramientas" \
        in thanks.text
    assert ANCHOR_ES in thanks.text


# --------------------------------------- the premium panel
# SUPPORT-THANKS-2026-12-03 (owner order 2026-12-03): the
# plain svc-note thank-you line becomes a premium animated
# panel — the .thanks-panel block (breathing emerald halo,
# self-drawing shield-and-check mark, staggered rise; scoped
# sheet static/support-thanks.css, loaded from the templates'
# head block; all motion collapses under
# prefers-reduced-motion). The pins above stand: the panel
# keeps the ruled thank-you sentences verbatim as its lead
# line and the honest gift line verbatim under them. The new
# pins: the panel renders only in the donated state, carries
# the mark, the onward button, and the scoped sheet — on
# both pages.
def test_thank_you_panel_premium(app_mod):
    client = _client(app_mod)
    thanks = client.get("/support?donated=1")
    assert thanks.status_code == 200
    page = thanks.text
    assert '<div class="thanks-panel">' in page
    assert 'class="thanks-shield"' in page
    assert 'class="thanks-check"' in page
    assert "It stays free because of you." in page
    assert "Academy's free track" in page
    assert '<a class="btn-send" href="/products">' \
           'See what your support keeps free' in page
    assert "/static/support-thanks.css?v=20261203-1" in page
    # The panel is the donated state only — never on the
    # plain page (the sheet link rides along; it styles
    # nothing else).
    plain = client.get("/support")
    assert "thanks-panel" not in plain.text
    assert "It stays free because of you." not in plain.text
    # The twin mirrors it.
    thanks_es = client.get("/es/apoyo?donated=1")
    assert thanks_es.status_code == 200
    assert '<div class="thanks-panel">' in thanks_es.text
    assert "Sigue siendo gratuito gracias a ti." \
        in thanks_es.text
    assert '<a class="btn-send" href="/products">' \
           'Mira lo que tu apoyo mantiene gratuito' \
        in thanks_es.text
    assert "/static/support-thanks.css?v=20261203-1" \
        in thanks_es.text
    assert "thanks-panel" not in client.get("/es/apoyo").text
