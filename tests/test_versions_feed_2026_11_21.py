"""ITEM-3-UPDATE-SIGNAL-2026-11-21 — /api/versions.json, the
in-app update feed for the Sentinel Android app family.

Pins:
  * The route serves 200 JSON with schema 1 and a pointer at
    the /products page.
  * The feed's app set is EXACTLY the products that carry an
    Android edition in DOWNLOADS_PRODUCTS (NitroCore, which
    has none, is absent) PLUS one "<slug>-desktop" entry per
    product carrying a current "Windows desktop" edition —
    the feed is a pure derivation of the generated downloads
    data, so it cannot drift from the shelf the release
    pipeline maintains.
  * Every entry's versionName / file / size / sha256 equals
    its DOWNLOADS_PRODUCTS Android row, its apkUrl is that
    file's shelf URL, its notes are that version's release
    notes, and its date is the product's last-updated date.
  * Every Android entry carries a verified versionCode
    (positive int) and package name — the release applier
    verifies both against the hosted APK's own binary
    manifest before they may enter the data, and the apps
    compare versionCodes, never version-name strings.
  * Desktop entries (DESKTOP-FEED-2026-12-02) mirror their
    Windows desktop row: versionName / file / size / sha256,
    an absolute downloadUrl at that file's shelf URL, notes
    from the release entry matching the desktop version
    (falling back to the edition's own note), the product's
    last-updated date, and NO package/versionCode keys. A
    product with a desktop edition but no Android edition
    still emits its desktop entry.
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
    tmp = tmp_path_factory.mktemp("sl-versions-feed")
    return _load_app(tmp, "sl_app_versions_feed")


@pytest.fixture(scope="module")
def feed(app_mod):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(
                          "/api/versions.json")
    assert resp.status_code == 200
    assert "max-age=900" in resp.headers.get("cache-control", "")
    return resp.json()


def _android_rows(app_mod):
    rows = {}
    for p in app_mod.DOWNLOADS_PRODUCTS:
        ed = next((e for e in p["editions"]
                   if e["label"] == "Android"), None)
        if ed is not None:
            rows[p["slug"]] = (p, ed)
    return rows


def _desktop_rows(app_mod):
    rows = {}
    for p in app_mod.DOWNLOADS_PRODUCTS:
        ed = next((e for e in p["editions"]
                   if e["label"] == "Windows desktop"), None)
        if ed is not None:
            rows[p["slug"] + "-desktop"] = (p, ed)
    return rows


def test_feed_shape(feed):
    assert feed["schema"] == 1
    assert feed["productsPage"] == \
        "https://sentinelsafeguard.net/products"
    assert isinstance(feed["apps"], dict) and feed["apps"]


def test_feed_app_set_is_exactly_the_android_products(app_mod, feed):
    expected = set(_android_rows(app_mod)) | set(_desktop_rows(app_mod))
    assert set(feed["apps"]) == expected
    assert "nitrocore" not in feed["apps"]
    assert "nitrocore-desktop" not in feed["apps"]


def test_feed_entries_match_the_generated_data(app_mod, feed):
    for slug, (prod, ed) in _android_rows(app_mod).items():
        entry = feed["apps"][slug]
        assert entry["name"] == prod["name"]
        assert entry["versionName"] == ed["version"]
        assert entry["file"] == ed["file"]
        assert entry["size"] == ed["size"]
        assert entry["sha256"] == ed["sha256"]
        assert entry["apkUrl"] == (
            "https://sentinelsafeguard.net/static/downloads/"
            + ed["file"])
        assert entry["date"] == prod.get("updated")
        notes = next((r["notes"] for r in prod.get("releases", [])
                      if r["version"] == ed["version"]), None)
        assert entry["notes"] == notes


def test_feed_entries_carry_verified_version_codes(app_mod, feed):
    for slug in _android_rows(app_mod):
        entry = feed["apps"][slug]
        vc = entry["versionCode"]
        assert isinstance(vc, int) and not isinstance(vc, bool)
        assert vc > 0, slug
        assert isinstance(entry["package"], str)
        assert "." in entry["package"], slug


def test_feed_desktop_entries_match_the_generated_data(app_mod, feed):
    rows = _desktop_rows(app_mod)
    assert rows, "expected at least one Windows desktop product"
    for key, (prod, ed) in rows.items():
        entry = feed["apps"][key]
        assert entry["name"] == prod["name"]
        assert entry["versionName"] == ed["version"]
        assert entry["file"] == ed["file"]
        assert entry["size"] == ed["size"]
        assert entry["sha256"] == ed["sha256"]
        assert entry["downloadUrl"] == (
            "https://sentinelsafeguard.net/static/downloads/"
            + ed["file"])
        assert entry["date"] == prod.get("updated")
        # Desktop entries carry no Android-only signal keys.
        assert "package" not in entry
        assert "versionCode" not in entry
        assert "apkUrl" not in entry


def test_feed_desktop_notes_prefer_the_matching_release(app_mod, feed):
    for key, (prod, ed) in _desktop_rows(app_mod).items():
        entry = feed["apps"][key]
        notes = next((r["notes"] for r in prod.get("releases", [])
                      if r["version"] == ed["version"]), None)
        if notes is None:
            notes = ed.get("note")
        assert entry["notes"] == notes


def _synthetic_products():
    return [
        {"slug": "synth-a", "name": "Synth A", "updated": "2026-12-02",
         "editions": [
             {"label": "Android", "version": "1.0.0",
              "file": "SynthA-1.0.0.apk", "size": 111,
              "sha256": "a" * 64, "package": "net.example.syntha",
              "versionCode": 7},
             {"label": "Windows desktop", "version": "2.0.0",
              "file": "SynthA-Desktop-2.0.0.exe", "size": 222,
              "sha256": "b" * 64, "note": "edition note A"}],
         "releases": [{"version": "2.0.0", "notes": "release notes A"},
                      {"version": "1.0.0", "notes": "release notes A1"}]},
        {"slug": "synth-b", "name": "Synth B", "updated": "2026-12-01",
         "editions": [
             {"label": "Windows desktop", "version": "3.1.0",
              "file": "SynthB-Desktop-3.1.0.exe", "size": 333,
              "sha256": "c" * 64, "note": "edition note B"}],
         "releases": [{"version": "9.9.9", "notes": "unrelated"}]},
        {"slug": "synth-c", "name": "Synth C", "updated": "2026-11-30",
         "editions": [
             {"label": "Android", "version": "4.0.0",
              "file": "SynthC-4.0.0.apk", "size": 444,
              "sha256": "d" * 64, "package": "net.example.synthc",
              "versionCode": 3}],
         "releases": []},
    ]


def test_feed_desktop_emission_synthetic(app_mod, monkeypatch):
    monkeypatch.setattr(app_mod, "DOWNLOADS_PRODUCTS",
                        _synthetic_products())
    feed = app_mod._versions_feed()
    apps = feed["apps"]
    # Android + desktop products emit both entries.
    assert apps["synth-a"]["versionName"] == "1.0.0"
    desk = apps["synth-a-desktop"]
    assert desk["versionName"] == "2.0.0"
    assert desk["downloadUrl"] == (
        "https://sentinelsafeguard.net/static/downloads/"
        "SynthA-Desktop-2.0.0.exe")
    assert desk["file"] == "SynthA-Desktop-2.0.0.exe"
    assert desk["size"] == 222
    assert desk["sha256"] == "b" * 64
    assert desk["date"] == "2026-12-02"
    # A release entry matching the desktop version wins.
    assert desk["notes"] == "release notes A"
    # A desktop-only product (no Android edition) still emits
    # its desktop entry, and no bare-slug entry.
    assert "synth-b" not in apps
    desk_b = apps["synth-b-desktop"]
    assert desk_b["versionName"] == "3.1.0"
    # No release matches the desktop version: the edition's
    # own note is the fallback.
    assert desk_b["notes"] == "edition note B"
    # An Android-only product emits no desktop entry.
    assert "synth-c" in apps
    assert "synth-c-desktop" not in apps
