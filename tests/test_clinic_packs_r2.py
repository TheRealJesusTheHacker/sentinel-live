"""Round 2 item 8 — Clinic family packs, site side (2026-10-31).

The /clinic page gains a "take-home family packs" section linking
the four printable packs on the Academy (under /family/packs/<slug>,
one per /family theme) plus the packs index and the Academy family
pack itself. The clinic still promises NO date: "to be announced"
stays pinned and no month-and-day date appears anywhere on the page.
No new endpoint, store, or handler — links only.
"""
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
ACADEMY = "https://academy.sentinelsafeguard.net"
PACK_SLUGS = (
    "household-passwords",
    "kids-phones-school",
    "gaming-young-players",
    "grandparent-fraud",
)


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
    tmp = tmp_path_factory.mktemp("sl-clinic-packs")
    return _load_app(tmp, "sl_app_clinic_packs")


def _flat(text):
    import html as _html
    return " ".join(_html.unescape(text).split())


def test_clinic_links_all_four_packs(app_mod):
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get(
        "/clinic")
    assert resp.status_code == 200
    body, flat = resp.text, _flat(resp.text)
    assert 'id="packs"' in body
    assert "Take-home family packs" in flat
    for slug in PACK_SLUGS:
        assert '%s/family/packs/%s' % (ACADEMY, slug) in body, slug
    # the packs index and the Academy family pack itself
    assert '%s/family/packs"' % ACADEMY in body
    assert '%s/family"' % ACADEMY in body
    # each pack is named by its /family theme
    for theme in ("Household passwords & account hygiene",
                  "Kids' accounts, phones & school devices",
                  "Gaming & the scams aimed at young players",
                  "Grandparent fraud: the scams that target "
                  "grandparents"):
        assert theme in flat, theme


def test_clinic_still_promises_no_date(app_mod):
    resp = TestClient(app_mod.app, raise_server_exceptions=False).get(
        "/clinic")
    flat = _flat(resp.text)
    assert "First clinic date: to be announced." in flat
    assert not re.search(r"\b(January|February|March|April|May|June|"
                         r"July|August|September|October|November|"
                         r"December) \d", flat)
    # the packs section itself implies no schedule
    packs = resp.text.split('id="packs"', 1)[1].split(
        '<section class="svc rv">', 1)[0]
    low = packs.lower()
    for word in ("every month on", "monthly on the", "next pack",
                 "schedule", "calendar"):
        assert word not in low, word
