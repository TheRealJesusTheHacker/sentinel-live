"""BRIEFING-LESSONS-2026-11-03 (Lane F) pins — consumer IoT guidance.

From the Nov 1-3 cyber briefings (X.CPE Android TV botnet lesson:
consumer IoT can ship compromised): the /protect-your-data hub's
self-check section carries a plain-language note telling readers
that cheap smart TVs, cameras, and other connected gadgets can
arrive already compromised, to treat them as untrusted on a home
or business network by default, and to put them on the guest
Wi-Fi away from computers and records. The note states no
statistics, names no botnet or brand, and claims no client
history. These pins hold the note's key phrases at the same
strength as the surrounding page pins.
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
    tmp = tmp_path_factory.mktemp("sl-briefing-lessons")
    return _load_app(tmp, "sl_app_briefing_lessons")


def _flat(text):
    return " ".join(text.split())


def test_iot_guidance_note_served_on_protect_hub(app_mod):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(
                          "/protect-your-data")
    assert resp.status_code == 200
    flat = _flat(resp.text)
    for phrase in (
        "cheap smart TVs, cameras, and other connected devices "
        "can arrive already compromised",
        "treat them as untrusted on a home or business network "
        "by default",
        "Put them on the guest Wi-Fi",
        "away from the computers and records that matter",
    ):
        assert phrase in flat, phrase


def test_iot_guidance_note_in_template_source():
    src = (SRC / "templates" / "_hub_assessment.html").read_text(
        encoding="utf-8")
    flat = _flat(src)
    assert "can arrive already compromised" in flat
    assert "as untrusted on a home or business network" in flat
