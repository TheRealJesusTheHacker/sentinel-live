"""R4-S5-2026-10-31 — Item 14 (Breach-Check Domain Watch) and
Item 16 (Embeddable KC Weather Widget).

Item 14: /breach-check reads NO local breach store — its card
details come from the cached XposedOrNot /v1/breaches metadata
corpus (_breach_corpus). The watch therefore diffs THAT corpus
shape ({name, date, domain, exposed_data, ...}). Double opt-in
mirrors the KC scam-alerts subscriptions; the send seam is the
app's own _kc_send_email, monkeypatched and captured here —
hermetic, no real mail ever leaves a test.

Item 16: /widget/kc-weather is a script-free standalone embed
fragment rendered from the same stores as /kc-cyber-weather.
Its scoped header override (frame-ancestors *, no
X-Frame-Options) is the program's ONE deliberate CSP
exception; the global policy on other routes is pinned
byte-for-byte below.
"""
import asyncio
import hashlib
import importlib.util
import json
import re
import shutil
import sqlite3
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
ADDR = "owner@shop.example.com"
DOMAIN = "example.com"

# GITHUB-EXIT-2026-11-15 (owner order 2026-11-15): the footer
# social row is Facebook + Instagram only now — the GitHub icon
# came off (account suspended; the estate is leaving GitHub).
# PRODUCTION-SYNC-2026-11-21: the YouTube channel icon has been
# live in the production footer since the 2026-11-18 dashboard
# deploy; the repo lagged and was re-based onto production
# bytes for the complaints landing — the row is a trio again
# (GitHub stays off).
# TWITCH-LINKS-2026-11-29 (owner order 2026-11-29): Twitch is
# the fourth icon now. Channel handle confirmed by live check
# 2026-11-29 (therealjesusthehacker is his live channel; the
# retired former channel no longer exists).
SOCIAL_HREFS = (
    "https://www.facebook.com/profile.php?id=61554735587784",
    "https://www.instagram.com/jesusthehacker/",
    "https://www.youtube.com/@JesusTheHacker",
    "https://www.twitch.tv/therealjesusthehacker",
)

GLOBAL_CSP = (
    "default-src 'none'; "
    "script-src 'self' https://challenges.cloudflare.com; "
    "style-src 'self'; "
    "img-src 'self' data: https://server.arcgisonline.com; "
    "font-src 'self'; "
    "connect-src 'self' https://challenges.cloudflare.com; "
    "frame-src https://challenges.cloudflare.com; "
    "frame-ancestors 'none'; "
    "object-src 'none'; "
    "base-uri 'self'; "
    "form-action 'self'; "
    "worker-src 'self'; "
    "manifest-src 'self'; "
    "media-src 'self'")


def _load_app(tmp: Path, name: str, config_text: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        shutil.copytree(SRC / item, tmp / item)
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
def app_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-r4-s5")
    mod = _load_app(tmp, "sl_app_r4_s5", 'admin_key: "sekrit"\n')
    mod._r4_tmp = tmp
    return mod


@pytest.fixture()
def mail(app_mod, monkeypatch):
    sent = []

    def fake_send(to, subject, body, headers=()):
        sent.append({"to": to, "subject": subject, "body": body,
                     "headers": headers})
        return True

    monkeypatch.setattr(app_mod, "_kc_send_email", fake_send)
    return sent


@pytest.fixture()
def clean_db(app_mod):
    with TestClient(app_mod.app):
        pass  # startup creates the schema
    conn = sqlite3.connect(app_mod.DB_PATH)
    for table in ("breach_watches", "breach_watch_sends",
                  "breach_watch_seen"):
        conn.execute("DELETE FROM " + table)
    conn.commit()
    conn.close()
    yield


def _client(mod, ip="192.0.2.10"):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=(ip, 50000))


def _token_from(message):
    m = re.search(r"token=([A-Za-z0-9_-]+)", message["body"])
    assert m, message["body"]
    return m.group(1)


def _watch_rows(mod):
    conn = sqlite3.connect(mod.DB_PATH)
    rows = conn.execute(
        "SELECT email, domain, status FROM breach_watches").fetchall()
    conn.close()
    return rows


def _subscribe(mod, ip, addr=ADDR, domain=DOMAIN):
    return _client(mod, ip).post(
        "/api/breach-watch/subscribe",
        json={"email": addr, "domain": domain})


def _confirm(mod, mail, ip):
    _subscribe(mod, ip)
    token = _token_from(mail[-1])
    r = _client(mod, ip).get("/breach-watch/confirm",
                             params={"token": token})
    assert r.status_code == 200
    return token


def _entry(name, domain, date="2026-10-15",
           exposed=("Email addresses", "Passwords")):
    # The _breach_corpus card shape, plus a trap field carrying a
    # leak URL: a notice must never emit it (the notice builder
    # reads only the allowed fields).
    return {"name": name, "date": date, "domain": domain,
            "exposed_data": list(exposed), "password_risk": "low",
            "exposed_records": 1234,
            "leak_url": "https://leak.example.invalid/dump"}


# ------------------------------------------------------------ pages / 19(c)

def test_breach_check_page_carries_watch_form(app_mod, clean_db):
    page = _client(app_mod).get("/breach-check")
    assert page.status_code == 200
    for needle in ('id="bw-watch-form"', 'id="bw-email"',
                   'id="bw-domain"',
                   "breach-watch.js", "double opt-in",
                   "never sold or shared"):
        assert needle in page.text, needle
    # F-02 (2026-11-08): the watch form's Turnstile widget
    # renders only while turnstile_enabled (disabled here).
    assert "cf-turnstile" not in page.text
    # ITEM 19(c): the full page renders the shared footer with
    # the pinned social hrefs (a pair since GITHUB-EXIT-2026-11-15;
    # a trio since PRODUCTION-SYNC-2026-11-21 — see SOCIAL_HREFS;
    # a quartet since TWITCH-LINKS-2026-11-29).
    # DISCORD-FOOTER-RESTYLE-2026-12-03: the bare social-link
    # count is six — the two Discord entries became bare glyph
    # buttons (labeled pills, outside this count, before).
    for href in SOCIAL_HREFS:
        assert 'href="%s"' % href in page.text, href
    assert page.text.count('class="social-link"') == 6


def test_watch_result_pages_render_shared_footer_socials(app_mod,
                                                         clean_db):
    confirm = _client(app_mod).get(
        "/breach-watch/confirm", params={"token": "bogus"})
    assert confirm.status_code == 400
    unsub = _client(app_mod).get(
        "/breach-watch/unsubscribe", params={"token": "bogus"})
    assert unsub.status_code == 200
    for page in (confirm, unsub):
        for href in SOCIAL_HREFS:
            assert 'href="%s"' % href in page.text, href
        # GITHUB-EXIT-2026-11-15: two social links (see above).
        # PRODUCTION-SYNC-2026-11-21: three with the YouTube
        # icon production has carried since 2026-11-18.
        # TWITCH-LINKS-2026-11-29: four with the Twitch icon.
        # DISCORD-FOOTER-RESTYLE-2026-12-03: six with the two
        # Discord glyph buttons (see above).
        assert page.text.count('class="social-link"') == 6


# ------------------------------------------------------------ subscribe

def test_subscribe_rejects_bad_email_and_domain(app_mod, clean_db,
                                                mail):
    r = _subscribe(app_mod, "192.0.2.61", addr="not-an-email")
    assert r.status_code == 400
    r = _subscribe(app_mod, "192.0.2.62", domain="not a domain")
    assert r.status_code == 400
    r = _subscribe(app_mod, "192.0.2.63", domain="nodot")
    assert r.status_code == 400
    assert _watch_rows(app_mod) == []
    assert mail == []


def test_subscribe_turnstile_fail_closed_when_enabled(
        app_mod, clean_db, mail, monkeypatch):
    monkeypatch.setitem(app_mod.config["turnstile"],
                        "enabled", True)
    monkeypatch.setitem(app_mod.config["turnstile"],
                        "secret_key", "test-secret")
    r = _subscribe(app_mod, "192.0.2.64")
    assert r.status_code == 400
    assert _watch_rows(app_mod) == []
    assert mail == []


# ------------------------------------------------------------ match rule

@pytest.mark.parametrize("watched,entry,expected", [
    ("example.com", "example.com", True),          # exact
    ("shop.example.com", "example.com", True),     # entry = parent
    ("example.com", "mail.example.com", True),     # same registrable
    ("www.example.com", "EXAMPLE.com", True),      # normalization
    ("https://shop.example.com/path", "example.com", True),
    ("example.co.uk", "shop.example.co.uk", True),
    ("example.com", "example.com.evil.com", False),
    ("example.com", "other.com", False),
    ("example.co.uk", "other.co.uk", False),
    ("example.com", "", False),
    ("example.com", "not a domain", False),
])
def test_domain_match_rule(app_mod, watched, entry, expected):
    assert app_mod._bw_domains_match(watched, entry) is expected


# ------------------------------------------------------------ the diff

def test_watch_flow_notices(app_mod, clean_db, mail):
    ip = "192.0.2.71"
    # Baseline: the historical corpus is seeded, never mailed.
    baseline = app_mod._bw_diff_sync(
        {"OldBreach": _entry("OldBreach", "example.com",
                             date="2020-01-01")})
    assert baseline["baseline"] is True and mail == []

    # Subscribe (double opt-in step one): PENDING, one confirm mail.
    r = _subscribe(app_mod, ip)
    assert r.status_code == 200 and r.json() == {"ok": True}
    rows = _watch_rows(app_mod)
    assert rows == [(ADDR, DOMAIN, "pending")]
    assert len(mail) == 1
    assert mail[0]["subject"].startswith("Confirm your Breach Watch")
    token = _token_from(mail[0])

    # An UNCONFIRMED watch receives nothing for a new entry.
    res = app_mod._bw_diff_sync(
        {"PendingEra": _entry("PendingEra", "example.com")})
    assert res["new"] == 1 and res["sent"] == 0
    assert len(mail) == 1

    # Wrong token confirms nothing; the real one confirms once.
    r = _client(app_mod, ip).get("/breach-watch/confirm",
                                 params={"token": "bogus-token"})
    assert r.status_code == 400
    assert _watch_rows(app_mod)[0][2] == "pending"
    r = _client(app_mod, ip).get("/breach-watch/confirm",
                                 params={"token": token})
    assert r.status_code == 200
    assert "Your Breach Watch is active" in r.text
    assert _watch_rows(app_mod)[0][2] == "confirmed"
    mail.clear()

    # Confirmed watch + a new matching entry (subdomain of the
    # watched domain) -> exactly ONE notice, allowed fields only.
    fixture = {"ShopBreach": _entry("ShopBreach", "shop.example.com")}
    res = app_mod._bw_diff_sync(fixture)
    assert res["new"] == 1 and res["sent"] == 1
    assert len(mail) == 1
    notice = mail[0]
    assert notice["to"] == ADDR
    assert "ShopBreach" in notice["subject"]
    body = notice["body"]
    for needle in ("ShopBreach", "shop.example.com", "example.com",
                   "2026-10-15", "Email addresses", "Passwords",
                   "XposedOrNot", "First seen by this watch:"):
        assert needle in body, needle
    # NEVER a link to leaked data / no upstream URL: every URL in
    # the notice is Sentinel's own.
    urls = re.findall(r"https?://[^\s]+", body)
    assert urls and all(
        u.startswith("https://sentinelsafeguard.net/")
        for u in urls), urls
    assert "leak.example" not in body
    assert "xposedornot.com" not in body
    assert "haveibeenpwned" not in body
    assert any(h.startswith("List-Unsubscribe: <")
               for h in notice["headers"])
    unsub = _token_from(notice)

    # Replay of the same diff -> no duplicates.
    res = app_mod._bw_diff_sync(fixture)
    assert res["new"] == 0 and res["sent"] == 0
    assert len(mail) == 1

    # A non-matching entry -> no notice (but it is consumed).
    res = app_mod._bw_diff_sync(
        {"OtherBreach": _entry("OtherBreach", "unrelated.org")})
    assert res["new"] == 1 and res["sent"] == 0
    assert len(mail) == 1

    # Unsubscribe deletes the watch and kills future notices.
    r = _client(app_mod, ip).get(
        "/breach-watch/unsubscribe", params={"token": unsub})
    assert r.status_code == 200
    assert "Your Breach Watch is removed" in r.text
    assert _watch_rows(app_mod) == []
    res = app_mod._bw_diff_sync(
        {"LaterBreach": _entry("LaterBreach", "example.com")})
    assert res["sent"] == 0
    assert len(mail) == 1


def test_parent_domain_match_end_to_end(app_mod, clean_db, mail):
    ip = "192.0.2.72"
    assert app_mod._bw_diff_sync({})["baseline"] is True
    # The only watcher is on a SUBDOMAIN; the entry below names
    # its registrable parent.
    _subscribe(app_mod, ip, addr="sub@shop.example.com",
               domain="shop.example.com")
    token = _token_from(mail[-1])
    r = _client(app_mod, ip).get("/breach-watch/confirm",
                                 params={"token": token})
    assert r.status_code == 200
    mail.clear()
    # Entry names the registrable parent of the watched domain.
    res = app_mod._bw_diff_sync(
        {"ParentBreach": _entry("ParentBreach", "example.com")})
    assert res["sent"] == 1
    assert [m["to"] for m in mail] == ["sub@shop.example.com"]
    assert "Your watched domain: shop.example.com" in mail[0]["body"]


def test_watch_run_unavailable_corpus_seeds_nothing(
        app_mod, clean_db, mail, monkeypatch):
    async def fake_corpus():
        return {}, False

    monkeypatch.setattr(app_mod, "_breach_corpus", fake_corpus)
    result = asyncio.run(app_mod._bw_watch_run())
    assert result["available"] is False
    assert result["sent"] == 0 and mail == []
    conn = sqlite3.connect(app_mod.DB_PATH)
    n = conn.execute(
        "SELECT COUNT(*) FROM breach_watch_seen").fetchone()[0]
    conn.close()
    assert n == 0  # an unavailable corpus is never a baseline


def test_watch_tool_and_units(app_mod, tmp_path):
    tools_dir = app_mod._r4_tmp / "tools"
    tools_dir.mkdir(exist_ok=True)
    for item in ("breach_watch_diff.py",
                 "sentinel-breach-watch.service",
                 "sentinel-breach-watch.timer"):
        shutil.copy(SRC / "tools" / item, tools_dir / item)
    service = (tools_dir / "sentinel-breach-watch.service"
               ).read_text(encoding="utf-8")
    timer = (tools_dir / "sentinel-breach-watch.timer"
             ).read_text(encoding="utf-8")
    assert "tools/breach_watch_diff.py" in service
    assert "User=svclive" in service
    assert "OnCalendar=" in timer and "Persistent=true" in timer

    prev = sys.modules.pop("app", None)
    try:
        spec = importlib.util.spec_from_file_location(
            "bw_tool_r4_s5", tools_dir / "breach_watch_diff.py")
        tool = importlib.util.module_from_spec(spec)
        spec.loader.exec_module(tool)

        async def fake_run_ok():
            return {"available": True, "baseline": False,
                    "entries": 3, "new": 1, "sent": 1,
                    "skipped": 0, "failed": 0}

        async def fake_run_down():
            return {"available": False, "baseline": False,
                    "entries": 0, "new": 0, "sent": 0,
                    "skipped": 0, "failed": 0}

        tool._app._bw_watch_run = fake_run_ok
        assert tool.main(["breach_watch_diff.py"]) == 0
        tool._app._bw_watch_run = fake_run_down
        assert tool.main(["breach_watch_diff.py"]) == 1
    finally:
        sys.modules.pop("app", None)
        if prev is not None:
            sys.modules["app"] = prev


# ------------------------------------------------------------ item 16 widget

def test_widget_scoped_headers_and_no_cookie(app_mod, clean_db):
    page = _client(app_mod).get("/widget/kc-weather")
    assert page.status_code == 200
    csp = page.headers.get("content-security-policy", "")
    assert "frame-ancestors *" in csp
    assert "frame-ancestors 'none'" not in csp
    assert "default-src 'none'" in csp
    # No X-Frame-Options at all on this route, and no cookies.
    assert page.headers.get("x-frame-options") is None
    assert page.headers.get("set-cookie") is None
    # The rest of the managed set still rides.
    assert page.headers.get("x-content-type-options") == "nosniff"
    assert page.headers.get("strict-transport-security", ""
                            ).startswith("max-age=31536000")


def test_widget_content_empty_states_and_no_external_assets(
        app_mod, clean_db):
    page = _client(app_mod).get("/widget/kc-weather")
    assert page.status_code == 200
    text = page.text
    assert "KC" in text and "Cyber Weather" in text
    assert "Checked" in text
    assert '<meta http-equiv="refresh" content="900">' in text
    # Honest empty states: no DEFCON computed, no KC alert yet.
    assert "being computed" in text
    assert "No Kansas City scam alerts posted yet" in text
    # No external assets: no scripts, no stylesheets, no src=.
    assert "<script" not in text
    assert "<link" not in text
    assert "src=" not in text
    assert "http://" not in text
    # Deliberate exception to item 19(c): an embed fragment
    # carries NO shared footer / social chrome.
    assert "social-link" not in text
    for href in SOCIAL_HREFS:
        assert href not in text


def test_widget_renders_the_same_public_stores(app_mod, clean_db,
                                               monkeypatch,
                                               tmp_path):
    monkeypatch.setitem(
        app_mod.store, "cyber_defcon",
        {"defcon": 4, "name": "GUARDED",
         "computed_at": "2026-10-31T12:00:00+00:00"})
    news = tmp_path / "news"
    news.mkdir(exist_ok=True)
    (news / "kc-widget-alert.json").write_text(json.dumps({
        "slug": "kc-widget-alert", "date": "2026-10-31",
        "tag": "Threat Watch", "title": "Widget KC alert title",
        "summary": "Widget KC summary.", "body": "Body.",
        "state": "published", "scope": "Kansas City",
        "sourceName": "", "sourceUrl": "",
        "updatedAt": "2026-10-31T12:00:00+00:00"}),
        encoding="utf-8")
    monkeypatch.setattr(app_mod, "_NEWS_DIR", news)
    monkeypatch.setattr(app_mod, "_news_cache",
                        {"key": None, "items": []})
    page = _client(app_mod).get("/widget/kc-weather")
    assert page.status_code == 200
    assert "4 &mdash; GUARDED" in page.text
    assert "Widget KC alert title" in page.text
    assert "Widget KC summary." in page.text
    assert "being computed" not in page.text


@pytest.mark.parametrize("path", ["/", "/services",
                                  "/kc-cyber-weather"])
def test_global_csp_untouched_on_other_routes(app_mod, clean_db,
                                              path):
    page = _client(app_mod).get(path)
    assert page.status_code == 200
    assert page.headers.get(
        "content-security-policy") == GLOBAL_CSP
    assert page.headers.get("x-frame-options") == "DENY"


def test_kc_weather_page_carries_embed_instructions(app_mod,
                                                      clean_db):
    page = _client(app_mod).get("/kc-cyber-weather")
    assert page.status_code == 200
    assert 'id="embed"' in page.text
    assert "Put KC Cyber Weather on your own site" in page.text
    assert ('src="https://sentinelsafeguard.net/widget/kc-weather"'
            in page.text)
    assert "&lt;iframe" in page.text
    assert "sets no cookies" in page.text
