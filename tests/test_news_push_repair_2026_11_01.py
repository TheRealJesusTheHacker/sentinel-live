"""News-push repair pins (NEWS-PUSH-REPAIR-2026-11-01).

The incident: the 2026-10-31 Round 4 site deploy copied the repo
tree over the box wholesale, including this repo's config.yaml —
a secrets-free TEMPLATE — over the box's live config. The live
config lost news_push_key_sha256 (plus admin_key_sha256,
briefing_token, flight_api.api_key, turnstile.secret_key). The
push gate treats an unconfigured digest as "feature OFF" and
404s every push by design, so the Sentinel News automation's
publishes were refused and three desk items stranded as drafts —
while the suite stood at 811 green, because the endpoint's CODE
was always fine (test_sentinel_news_2026_10_26 pins it) and no
test looked at the deployment-shaped failure.

These pins cover the layer that actually broke:

  * the repo template contract — live secret values NEVER live
    in this repo's config.yaml (a committed secret here is both
    a leak and a sign the template/payload confusion is back);
  * the startup warnings — an app started without the push
    digest (or the admin key hash) says so loudly in its log,
    the same discipline as the turnstile L-1 warning, instead of
    failing silently;
  * the gate-alive discriminator the repair used — with a
    configured digest, the CORRECT key plus an incomplete
    payload is refused 400 (gate passed, payload rejected,
    nothing written), while a wrong key gets the plain 404; a
    404 for the correct key means the gate itself is dead;
  * the desk-shaped publish — the exact payload shape Sentinel
    Command's publish handler sends renders on the public page.

Hermetic: TestClient only, scratch copies like the other suites.
"""
import hashlib
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest
import yaml
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
KEY = "test-news-push-key"
KEY_HASH = hashlib.sha256(KEY.encode("utf-8")).hexdigest()
PEER = ("127.0.0.1", 50000)


def _load_app(tmp: Path, name: str, config_text: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights"):
        shutil.copytree(SRC / item, tmp / item)
    site = tmp / "site"
    (site / "report-issue").mkdir(parents=True)
    (site / "ticket").mkdir(parents=True)
    (site / "index.html").write_text("<html>home</html>",
                                     encoding="utf-8")
    (site / "report-issue" / "index.html").write_text(
        "<html>report</html>", encoding="utf-8")
    (site / "ticket" / "index.html").write_text(
        "<html>ticket</html>", encoding="utf-8")
    (tmp / "config.yaml").write_text(config_text, encoding="utf-8")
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
def configured(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-newspush-configured")
    mod = _load_app(tmp, "sl_app_newspush_configured",
                    'admin_key_sha256: "%s"\n'
                    'news_push_key_sha256: "%s"\n' % (KEY_HASH, KEY_HASH))
    return mod, tmp


@pytest.fixture(scope="module")
def unconfigured(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-newspush-unconfigured")
    mod = _load_app(tmp, "sl_app_newspush_unconfigured",
                    'admin_key: "sekrit"\n')
    return mod, tmp


def _client(mod):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=PEER)


# ------------------------------------------------------- template contract

def test_repo_template_carries_no_live_secrets():
    """The repo config.yaml is a template. If a live value ever
    lands in one of its secret fields, the suite fails — the
    2026-10-31 clobber happened because a deploy treated this
    file as a payload; the fields stay empty so the file can
    never BE the live config, and a non-empty value here is a
    leak in its own right."""
    cfg = yaml.safe_load((SRC / "config.yaml").read_text(
        encoding="utf-8")) or {}
    fields = {
        "news_push_key_sha256": cfg.get("news_push_key_sha256"),
        "admin_key_sha256": cfg.get("admin_key_sha256"),
        "briefing_token": cfg.get("briefing_token"),
        "turnstile.secret_key": (cfg.get("turnstile") or {}).get(
            "secret_key"),
        "flight_api.api_key": (cfg.get("flight_api") or {}).get(
            "api_key"),
        "threat_feeds.abuse_ch_auth_key": (
            cfg.get("threat_feeds") or {}).get("abuse_ch_auth_key"),
    }
    for name, value in fields.items():
        assert not str(value or "").strip(), (
            "repo config.yaml template carries a live value for "
            "%s — secrets belong only in the box's live config" % name)


# ------------------------------------------------------- startup warnings

def _startup_log(mod, tmp):
    with _client(mod):
        pass  # entering the context runs startup
    log_file = tmp / "logs" / "server.log"
    return log_file.read_text(encoding="utf-8") if log_file.exists() \
        else ""


def test_startup_warns_when_push_digest_unconfigured(unconfigured):
    mod, tmp = unconfigured
    text = _startup_log(mod, tmp)
    assert "news_push_key_sha256 is NOT configured" in text
    assert "admin_key_sha256 is NOT configured" in text


def test_startup_quiet_when_configured(configured):
    mod, tmp = configured
    text = _startup_log(mod, tmp)
    assert "news_push_key_sha256 is NOT configured" not in text
    assert "admin_key_sha256 is NOT configured" not in text


# ------------------------------------------------------- gate discriminator

def test_gate_alive_discriminator(configured):
    """The repair probe: correct key + incomplete payload = 400
    (gate alive, payload refused, nothing written). Wrong key =
    the same plain 404 as a dead gate. If the correct key ever
    gets 404 with a configured digest, the gate regressed."""
    mod, tmp = configured
    client = _client(mod)
    r = client.post("/internal/news", json={"slug": "probe"},
                    headers={"X-News-Key": KEY})
    assert r.status_code == 400
    assert not (tmp / "data" / "news" / "probe.json").exists()
    r = client.post("/internal/news", json={"slug": "probe"},
                    headers={"X-News-Key": "wrong-key"})
    assert r.status_code == 404
    r = client.post("/internal/news", json={"slug": "probe"})
    assert r.status_code == 404
    # tunnel-shaped traffic (CF-Connecting-IP present) is refused
    # even with the right key — the gate's loopback discipline.
    r = client.post("/internal/news", json={"slug": "probe"},
                    headers={"X-News-Key": KEY,
                             "CF-Connecting-IP": "203.0.113.9"})
    assert r.status_code == 404


def test_gate_dead_when_unconfigured(unconfigured):
    """With no digest configured, even the correct key gets the
    plain 404 — the exact production symptom of 2026-11-01."""
    mod, _tmp = unconfigured
    client = _client(mod)
    r = client.post("/internal/news",
                    json={"slug": "probe", "state": "published"},
                    headers={"X-News-Key": KEY})
    assert r.status_code == 404


# ------------------------------------------------------- desk-shaped publish

def test_desk_shaped_publish_renders(configured):
    """The exact payload Sentinel Command's publish handler
    sends (intake.py's do_publish shape) publishes and renders."""
    mod, tmp = configured
    client = _client(mod)
    payload = {
        "slug": "repair-pin-item",
        "date": "2026-11-01",
        "tag": "Threat Watch",
        "title": "Repair Pin Item Headline",
        "summary": "A summary written for the repair pin.",
        "body": "Body text for the repair pin item.",
        "state": "published",
        "sourceName": "The Hacker News",
        "sourceUrl": "https://example.com/repair-pin",
        "scope": "World",
    }
    r = client.post("/internal/news", json=payload,
                    headers={"X-News-Key": KEY})
    assert r.status_code == 200
    assert r.json().get("ok") is True
    assert (tmp / "data" / "news" / "repair-pin-item.json").exists()
    page = client.get("/sentinel-news/repair-pin-item")
    assert page.status_code == 200
    assert "Repair Pin Item Headline" in page.text
