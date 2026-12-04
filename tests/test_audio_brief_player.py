"""Audio Cyber Brief player pins (ADDITIONS ROUND 2, item 14).

The /sentinel-news player block + audio route:
  * no published episodes -> the block is omitted entirely
    (honest empty state, the KC-headlines precedent);
  * a published episode renders a native <audio> player and its
    same-origin file serves as audio/mpeg;
  * a DRAFT episode never renders and its file never serves, even
    when the mp3 is already staged in the audio dir;
  * a file present in the dir but named by NO published entry
    404s (the episodes index is the allowlist);
  * the enforcing CSP already carries media-src 'self' — pinned
    here so a future CSP edit cannot silently break the player
    (no CSP change is part of this feature).
"""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

MP3_BYTES = b"ID3\x03\x00\x00\x00\x00\x00\x00\x00fake-mp3-for-tests"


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
    tmp = tmp_path_factory.mktemp("sl-audio-brief")
    return _load_app(tmp, "sl_app_audio_brief")


@pytest.fixture()
def audio_dir(app_mod, tmp_path):
    d = tmp_path / "audio-brief"
    d.mkdir()
    app_mod._AUDIO_DIR = d
    return d


def _stage(audio_dir, entries, files=()):
    (audio_dir / "episodes.json").write_text(
        json.dumps({"episodes": entries}), encoding="utf-8")
    for name in files:
        (audio_dir / name).write_bytes(MP3_BYTES)


def _entry(**kw):
    e = {"slug": "episode-001",
         "title": "Sentinel Audio Cyber Brief — Episode 1",
         "date": "2026-10-31", "state": "published",
         "audio_file": "episode-001.mp3", "duration_seconds": 213.4}
    e.update(kw)
    return e


def test_no_episodes_no_player(app_mod, audio_dir):
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    r = client.get("/sentinel-news")
    assert r.status_code == 200
    assert "<audio" not in r.text
    assert "Audio Cyber Brief" not in r.text


def test_published_episode_renders_and_serves(app_mod, audio_dir):
    _stage(audio_dir, [_entry()], files=("episode-001.mp3",))
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    r = client.get("/sentinel-news")
    assert r.status_code == 200
    assert "<audio" in r.text
    assert 'src="/sentinel-news/audio/episode-001.mp3"' in r.text
    a = client.get("/sentinel-news/audio/episode-001.mp3")
    assert a.status_code == 200
    assert a.headers["content-type"].startswith("audio/")
    assert a.content == MP3_BYTES


def test_draft_episode_never_renders_or_serves(app_mod, audio_dir):
    _stage(audio_dir, [_entry(state="draft")],
           files=("episode-001.mp3",))
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    r = client.get("/sentinel-news")
    assert r.status_code == 200
    assert "<audio" not in r.text
    a = client.get("/sentinel-news/audio/episode-001.mp3")
    assert a.status_code == 404


def test_unlisted_file_404s(app_mod, audio_dir):
    _stage(audio_dir, [_entry()], files=("episode-001.mp3",
                                         "unlisted.mp3"))
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    assert client.get("/sentinel-news/audio/unlisted.mp3").status_code == 404
    assert client.get("/sentinel-news/audio/nope.mp3").status_code == 404


def test_csp_already_allows_self_hosted_media(app_mod, audio_dir):
    client = TestClient(app_mod.app, raise_server_exceptions=False)
    r = client.get("/sentinel-news")
    csp = r.headers.get("content-security-policy", "")
    assert "media-src 'self'" in csp
