"""FEATURE-WAVE-2026-11-09 (item 17) — KC Week one-pager PDF.

Pins: the weekly builder renders the prior Mon-Sun week's
PUBLISHED Kansas City items into exactly ONE page carrying the
real logo bytes; drafts / other scopes / other weeks never
appear; a zero-item week produces NO file and records the skip;
the overflow tiers keep even a 60-item week on one page with
the full-week pointer; the KC Cyber Week pages (EN+ES) link the
most recent one-pager only when a file actually exists; the
systemd pair carries the estate's wiring (svclive, OnFailure,
Monday CT calendar).

Hermetic: the builder runs against scratch news/out dirs; the
app loads from a scratch copy the house way. No network.
"""
import importlib.util
import json
import shutil
import sys
from datetime import date
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
MONDAY = date(2026, 11, 2)


def _builder():
    spec = importlib.util.spec_from_file_location(
        "build_kcweek", SRC / "tools" / "kcweek" / "build_kcweek.py")
    mod = importlib.util.module_from_spec(spec)
    spec.loader.exec_module(mod)
    return mod


def _item(slug, day, scope="Kansas City", state="published",
          title="Fixture headline", summary="Fixture summary."):
    return {"slug": slug, "date": day, "scope": scope,
            "state": state, "tag": "Threat Watch", "title": title,
            "summary": summary, "sourceName": "Fixture News",
            "sourceUrl": "https://example.com/x", "body": "b",
            "updatedAt": "2026-11-05T00:00:00+00:00"}


def _seed(news_dir, items):
    news_dir.mkdir(parents=True, exist_ok=True)
    for it in items:
        (news_dir / (it["slug"] + ".json")).write_text(
            json.dumps(it), encoding="utf-8")


def _run_builder(tmp_path, items, monday=MONDAY):
    mod = _builder()
    news = tmp_path / "news"
    out = tmp_path / "out"
    _seed(news, items)
    mod.NEWS_DIR = news
    mod.OUT_DIR = out
    mod.MANIFEST = out / "kc-week-manifest.json"
    status, _detail = mod.run(monday, today=date(2026, 11, 9))
    return mod, status, out


def test_build_one_page_branded(tmp_path):
    items = [
        _item("kc-one", "2026-11-04", title="KC headline one",
              summary="Claim-style summary as published."),
        _item("kc-two", "2026-11-06", title="KC headline two"),
        _item("kc-draft", "2026-11-05", state="draft",
              title="DRAFT NEVER PRINTS"),
        _item("world-one", "2026-11-05", scope="World",
              title="WORLD NEVER PRINTS"),
        _item("kc-old", "2026-10-20", title="OLD NEVER PRINTS"),
    ]
    _mod, status, out = _run_builder(tmp_path, items)
    assert status == "built"
    pdf = (out / "kc-week-2026-11-02.pdf").read_bytes()
    assert pdf.startswith(b"%PDF-1.4")
    assert b"/Count 1" in pdf                    # exactly one page
    assert b"DCTDecode" in pdf                   # real logo JPEG
    logo = (SRC / "site" / "assets"
            / "sentinel-safeguard-logo.jpg").read_bytes()
    assert logo in pdf                           # the asset itself
    assert b"KC headline one" in pdf
    assert b"KC headline two" in pdf
    assert b"Week of November 2, 2026" in pdf
    assert b"DRAFT NEVER PRINTS" not in pdf
    assert b"WORLD NEVER PRINTS" not in pdf
    assert b"OLD NEVER PRINTS" not in pdf
    manifest = json.loads(
        (out / "kc-week-manifest.json").read_text(encoding="utf-8"))
    entry = manifest["weeks"]["2026-11-02"]
    assert entry["count"] == 2 and entry["file"] in str(
        out / "kc-week-2026-11-02.pdf")


def test_zero_week_skips_and_records(tmp_path):
    _mod, status, out = _run_builder(tmp_path, [])
    assert status == "skip"
    assert not (out / "kc-week-2026-11-02.pdf").exists()
    manifest = json.loads(
        (out / "kc-week-manifest.json").read_text(encoding="utf-8"))
    assert manifest["skips"]["2026-11-02"]["count"] == 0
    assert "2026-11-02" not in manifest["weeks"]


def test_existing_week_is_not_rewritten(tmp_path):
    items = [_item("kc-one", "2026-11-04")]
    _mod, status, out = _run_builder(tmp_path, items)
    assert status == "built"
    _mod2, status2, _out2 = _run_builder(tmp_path, items)
    assert status2 == "exists"


def test_overflow_week_stays_one_page(tmp_path):
    items = [
        _item("kc-bulk-%02d" % i, "2026-11-0%d" % (2 + i % 6),
              title="Bulk headline number %d about a test event" % i,
              summary="Bulk summary %d." % i)
        for i in range(60)
    ]
    _mod, status, out = _run_builder(tmp_path, items)
    assert status == "built"
    pdf = (out / "kc-week-2026-11-02.pdf").read_bytes()
    assert b"/Count 1" in pdf
    assert b"the full week stands at" in pdf     # overflow pointer


# ------------------------------------------------------------ app

def _load_app(tmp: Path, name: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site",
                 "stories", "library"):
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
    tmp = tmp_path_factory.mktemp("sl-kcweek-pdf")
    return _load_app(tmp, "sl_app_kcweek_pdf")


def test_week_pages_link_only_when_pdf_exists(app_mod):
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    en = client.get("/kc-cyber-week")
    assert en.status_code == 200
    assert "/static/downloads/kc-week/" not in en.text
    folder = (Path(app_mod.__file__).parent / "static" / "downloads"
              / "kc-week")
    folder.mkdir(parents=True, exist_ok=True)
    (folder / "kc-week-2026-11-02.pdf").write_bytes(b"%PDF-fake")
    (folder / "kc-week-2026-10-26.pdf").write_bytes(b"%PDF-fake")
    en = client.get("/kc-cyber-week")
    assert en.status_code == 200
    # The MOST RECENT week is the one linked.
    assert 'href="/static/downloads/kc-week/kc-week-2026-11-02.pdf"' \
        in en.text
    assert "kc-week-2026-10-26" not in en.text
    assert "November 2, 2026" in en.text
    es = client.get("/es/semana-ciberseguridad")
    assert es.status_code == 200
    assert 'href="/static/downloads/kc-week/kc-week-2026-11-02.pdf"' \
        in es.text


def test_units_carry_estate_wiring():
    units = SRC / "tools" / "kcweek" / "units"
    service = (units / "sentinel-kcweek-pdf.service").read_text(
        encoding="utf-8")
    timer = (units / "sentinel-kcweek-pdf.timer").read_text(
        encoding="utf-8")
    assert "User=svclive" in service
    assert "OnFailure=sentinel-unit-failure@%n.service" in service
    assert "kcweek_regen.py" in service
    assert "static/downloads/kc-week" in service
    assert "OnCalendar=Mon" in timer
    assert "America/Chicago" in timer
    assert "Persistent=true" in timer
