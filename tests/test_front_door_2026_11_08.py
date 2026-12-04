"""FRONT-DOOR-2026-11-08 (owner order 2026-11-08) — the public
front door assembled in one change: reviews (proof) + GitHub
(community) + direct help (contact).

What these pins hold:

  * /reviews carries a "Leave a review" section in BOTH states
    (empty store and published fixture) with the two verified
    outbound review links — the Yelp direct write-a-review URL
    (verified live 2026-11-08 by an actual browser click) and
    the Facebook Page's reviews tab (Page identity confirmed
    through the Facebook connector: "Sentinel Safeguard LLC.",
    profile id 61554735587784 — the same id the footer social
    link pins). NO Google review link: no live Google listing
    could be verified (checked 2026-11-02 and again 2026-11-08),
    so none is linked. The published-reviews area itself is
    untouched — still honest, still empty until Command exports
    real reviews (the R4 pins in test_reviews_r4_2026_10_31.py
    continue to hold that side).
  * The same section carries the compact support line:
    support@ (the staffed support mailbox) and /report-issue.
  * /products' Support-the-Work section gains the GitHub
    follow-along block: follow the profile, star OffLeash Music
    and the Technician's Toolkit — every repository href is a
    snapshot repo URL (the PRODUCTS-2026-10-30 pin's rule), and
    NO GitHub Sponsors link appears: github.com/sponsors/
    TheRealJesusTheHacker renders the plain profile (no Sponsors
    program), verified 2026-11-08.
  * /contact and /es/contacto publish support@sentinelsafeguard.net
    in the Direct section — the support mailbox was previously
    published NOWHERE on the site. The private mailbox
    (skyler@) and the technical postmaster@ appear on none of
    these surfaces, in the rendered pages or the templates.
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

YELP_REVIEW_URL = ("https://www.yelp.com/writeareview/biz/"
                   "9asKSGaPn5N6HPnxpuPKCg")
FACEBOOK_REVIEWS_HREF = ("https://www.facebook.com/profile.php"
                         "?id=61554735587784&amp;sk=reviews")
# ESTATE-POLISH-2026-11-18: the 2026-11-08 support@ pin is
# superseded — the standing rule (2026-11-06) is that
# sentinel@sentinelsafeguard.net is THE public email
# everywhere, so the compact help line and the contact pages
# now publish sentinel@. The constant keeps its historical
# name; its value is the one public address.
SUPPORT_MAILTO = "mailto:sentinel@sentinelsafeguard.net"
EMPTY_STATE = "Reviews will appear here as clients leave them."

FIXTURE_REVIEWS = [
    {"business_name": "Fixture Widgets As Provided LLC",
     "rating": 5,
     "text": "Fixture review text — prompt, careful, and clear.",
     "month_year": "October 2026",
     "published_at": 1761955200000},
]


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
    tmp = tmp_path_factory.mktemp("sl-front-door")
    return _load_app(tmp, "sl_app_front_door")


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False)


@pytest.fixture()
def reviews_file(tmp_path, monkeypatch):
    path = tmp_path / "reviews.json"
    monkeypatch.setenv("SENTINEL_LIVE_REVIEWS_FILE", str(path))
    return path


def _leave_section(html):
    assert 'id="leave-a-review"' in html
    return html.split('id="leave-a-review"', 1)[1]


def _check_review_links(html):
    section = _leave_section(html)
    assert f'href="{YELP_REVIEW_URL}"' in section
    assert f'href="{FACEBOOK_REVIEWS_HREF}"' in section
    # No Google review link (no verifiable live listing) and no
    # other platform's review funnel sneaks in.
    assert "google" not in section.lower()
    assert "g.page" not in section
    # The compact support line rides in the same section.
    assert f'href="{SUPPORT_MAILTO}"' in section
    assert 'href="/report-issue"' in section


def test_reviews_empty_state_carries_leave_a_review(
        app_mod, reviews_file):
    assert not reviews_file.exists()
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    assert EMPTY_STATE in resp.text
    _check_review_links(resp.text)


def test_reviews_published_state_carries_leave_a_review(
        app_mod, reviews_file):
    reviews_file.write_text(
        json.dumps({"schema": 1, "reviews": FIXTURE_REVIEWS}),
        encoding="utf-8")
    resp = _client(app_mod).get("/reviews")
    assert resp.status_code == 200
    assert "Fixture Widgets As Provided LLC" in resp.text
    _check_review_links(resp.text)


def test_products_carries_no_github_links(app_mod):
    # PRODUCTS-CONSOLIDATION-2026-11-16 supersedes the
    # FRONT-DOOR-2026-11-08 follow-along pin: the GitHub account
    # stands suspended, the estate has left GitHub, and /products
    # is now the catalog — it references github.com nowhere and
    # carries no follow-along block.
    resp = _client(app_mod).get("/products")
    assert resp.status_code == 200
    page = re.sub(r"\s+", " ", resp.text)
    assert "Follow along on GitHub" not in page
    assert "github.com" not in page
    assert not re.findall(r'href="https://github\.com/[^"]+"', page)


def test_contact_pages_publish_the_public_mailbox(app_mod):
    for path in ("/contact", "/es/contacto"):
        resp = _client(app_mod).get(path)
        assert resp.status_code == 200, path
        assert f'href="{SUPPORT_MAILTO}"' in resp.text, path
        assert 'href="/report-issue"' in resp.text, path
        # Exclusions: the owner's private mailbox and the
        # technical postmaster are never published.
        assert "skyler@sentinelsafeguard.net" not in resp.text, path
        assert "postmaster@" not in resp.text, path


def test_public_mailbox_in_direct_section(app_mod):
    html = _client(app_mod).get("/contact").text
    direct = html.split('id="direct"', 1)[1].split("</section>", 1)[0]
    assert f'href="{SUPPORT_MAILTO}"' in direct


def test_templates_carry_no_private_addresses():
    for rel in ("reviews.html", "products.html", "contact.html",
                "es_contact.html"):
        text = (SRC / "templates" / rel).read_text(encoding="utf-8")
        assert "skyler@" not in text, rel
        assert "postmaster@" not in text, rel
