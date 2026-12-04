"""LEGITIMACY-2026-11-03 pins — the /trust "Verify Sentinel
Safeguard LLC" section (owner order 2026-11-03).

The Trust Center gains one section that states the company's
public-record facts and where to check each one: the Missouri
Secretary of State register entry (Charter No. LC014522598,
status Active, formed January 28, 2024), the Kansas City
business license (category "Other Computer Related Services,"
effective through December 31, 2026), the business-card identity
block, links to the independent checks anyone can run, and a
plain statement of what is deliberately NOT posted.

Privacy rails pinned here at full strength: the QuickTax
account number, license letter ID, and CID that exist in the
owner's private records must never appear on the public page;
no insurance claim ("insured"/"bonded") may appear; the section
states no street address and never names Liberty (the page-wide
banned-claims pin in test_additions_round2_2026_10_31 also
covers this page and is untouched).

Loads app.py from a scratch copy the same way the other suites
do. Hermetic: no network (TestClient only).
"""
import importlib.util
import shutil
import sys
from pathlib import Path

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
    tmp = tmp_path_factory.mktemp("sl-legitimacy")
    return _load_app(tmp, "sl_app_legitimacy")


def _flat(text):
    return " ".join(text.split())


def _trust_body(app_mod):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get("/trust")
    assert resp.status_code == 200
    return resp.text


def test_verify_section_served_on_trust(app_mod):
    body = _trust_body(app_mod)
    assert 'id="verify-company"' in body
    assert 'href="#verify-company"' in body
    flat = _flat(body)
    assert "Verify Sentinel Safeguard LLC" in flat
    assert "nothing here asks to be taken on this page's word" in flat


def test_verify_section_states_the_public_record(app_mod):
    flat = _flat(_trust_body(app_mod))
    for phrase in (
        "Missouri Secretary of State's business register",
        "Charter No. LC014522598",
        "status Active",
        "formed January 28, 2024",
        "Business Entity Search",
        "Licensed in Kansas City",
        '"Other Computer Related Services,"',
        "effective through December 31, 2026",
        "KC QuickTax portal",
    ):
        assert phrase in flat, phrase


def test_verify_section_business_card_block(app_mod):
    flat = _flat(_trust_body(app_mod))
    for phrase in (
        "SENTINEL SAFEGUARD LLC",
        "Kansas City, Missouri",
        "(816) 533-8418",
        "sentinel@sentinelsafeguard.net",
        "By appointment only",
    ):
        assert phrase in flat, phrase


def test_verify_section_check_links(app_mod):
    body = _trust_body(app_mod)
    for href in (
        'href="https://bsd.sos.mo.gov/BusinessEntity/BESearch.aspx?SearchType=0"',
        'href="/trust#audit-scores"',
        'href="/trust#uptime"',
        'href="https://academy.sentinelsafeguard.net/verify"',
        'href="https://demo.sentinelsafeguard.net"',
    ):
        assert href in body, href


def test_verify_section_states_what_is_not_posted(app_mod):
    flat = _flat(_trust_body(app_mod))
    for phrase in (
        "What is deliberately not on this page",
        "tax ID numbers, ownership documents, and any street address",
        "the State of Missouri and the City of Kansas City hold "
        "the records",
    ):
        assert phrase in flat, phrase


def test_verify_section_privacy_rails(app_mod):
    body = _trust_body(app_mod)
    # The QuickTax identifiers live in the owner's private
    # records only — never on the public page.
    for secret in ("0763843200", "L0773197952", "91176092800"):
        assert secret not in body, secret
    low = body.lower()
    # No insurance claim exists on any record; none may appear.
    assert "insured" not in low
    assert "bonded" not in low
    # The registered-agent name is public record but deliberately
    # left out; the principal street address never appears.
    assert "united states corporation agents" not in low
    assert "college st" not in low


def test_verify_section_in_template_source():
    src = (SRC / "templates" / "trust.html").read_text(
        encoding="utf-8")
    flat = _flat(src)
    assert 'id="verify-company"' in src
    assert "Charter No. LC014522598" in flat
    assert "0763843200" not in src
    assert "L0773197952" not in src
