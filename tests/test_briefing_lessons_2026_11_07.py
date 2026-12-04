"""BRIEFING-LESSONS-2026-11-07 (Lane F) pins — takedown is not
remediation.

From the Nov 5-7 cyber briefings (X.CPE lesson: Google killed
the botnet's command servers, but the backdoor stayed in the
firmware on 1.3M+ devices): the /protect-your-data hub's
consumer-IoT note (landed 2026-11-03, pinned by
test_briefing_lessons_2026_11_03.py) now also tells readers
that a takedown headline does not clean a device already in
the building — the backdoor can outlive the servers it
answered to, and the remediation is the device itself:
remove it, replace it, or keep it isolated. The note states
no statistics, names no botnet or brand, and claims no
client history. These pins hold the added phrases.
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
    tmp = tmp_path_factory.mktemp("sl-briefing-lessons-2026-11-07")
    return _load_app(tmp, "sl_app_briefing_lessons_2026_11_07")


def _flat(text):
    return " ".join(text.split())


PHRASES = (
    "that alone does not clean a device already in your "
    "building",
    "the hidden backdoor can still be sitting in it after "
    "the servers it answered to are gone",
    "The fix is the device itself",
    "keep it isolated on that guest network for good",
)


def test_takedown_note_served_on_protect_hub(app_mod):
    resp = TestClient(app_mod.app,
                      raise_server_exceptions=False).get(
                          "/protect-your-data")
    assert resp.status_code == 200
    flat = _flat(resp.text)
    for phrase in PHRASES:
        assert phrase in flat, phrase


def test_takedown_note_in_template_source():
    src = (SRC / "templates" / "_hub_assessment.html").read_text(
        encoding="utf-8")
    flat = _flat(src)
    for phrase in PHRASES:
        assert phrase in flat, phrase


def test_takedown_note_states_no_statistics():
    src = (SRC / "templates" / "_hub_assessment.html").read_text(
        encoding="utf-8")
    flat = _flat(src)
    # The note must stay number-free about the outside world:
    # no device counts, no botnet or brand names.
    for banned in ("1.3 million", "million", "X.CPE", "botnet's "
                   "command"):
        assert banned not in flat, banned
