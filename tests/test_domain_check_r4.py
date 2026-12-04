"""Domain Check pins (R4-S2-2026-10-31, ESTATE ADDITIONS ROUND 4
item 2) — Sentinel's public Domain Check page (/domain-check) and
its POST /api/domain-check endpoint:

  * SPF + DMARC presence/policy from DNS TXT (DNS-over-HTTPS);
  * TLS protocol / certificate validity / days to expiry /
    hostname match from a live handshake, folded into the
    documented plain-language grade;
  * breach presence from the site's OWN breach-check store (the
    cached XposedOrNot metadata corpus /breach-check already
    joins against), filtered by the corpus's published domain.

Hermetic: every lookup seam (app._domain_doh_txt,
app._domain_resolve_ips, app._domain_tls_handshake,
app._breach_upstream_breaches, app._turnstile_siteverify) is
monkeypatched — the suite never touches the network.

Anti-abuse pins are the point of this file:
  * Turnstile is verified BEFORE any lookup runs (a rejected or
    missing token leaves every lookup seam uncalled);
  * the strict per-IP rate limit (5 / 10 min) refuses the 6th;
  * the queried domain is NEVER stored — after a canary run it
    appears in NO file under the app dir (data dir and logs
    included) and in no captured log record; the only persisted
    state is the aggregate counter file, which holds a total;
  * the TLS leg refuses to dial when a domain resolves to a
    private/loopback/reserved address (no SSRF oracle);
  * ITEM 19 (owner order 2026-10-31): the rendered page carries
    the shared footer's three social HREFS (Facebook, Instagram,
    GitHub) — hrefs are pinned, never link text.
"""
import importlib.util
import json
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent

HEALTHY = "healthy-domain-check-fixture.com"
CANARY = "canary-domain-check-7f3a.com"
SOCIAL_HREFS = (
    "https://www.facebook.com/profile.php?id=61554735587784",
    "https://www.instagram.com/jesusthehacker/",
    # GITHUB-EXIT-2026-11-15 (owner order 2026-11-15): the
    # GitHub footer icon is gone (account suspended; the estate
    # is leaving GitHub) — the shared footer row is the
    # Facebook + Instagram pair now.
)
LIMITS = ("Public records only — this is not a penetration test "
          "and sees nothing inside your network.")


def _load_app(tmp: Path, name: str, config_text: str):
    for item in ("app.py", "feeds.py"):
        shutil.copy(SRC / item, tmp / item)
    for item in ("templates", "static", "insights", "site"):
        if (SRC / item).is_dir():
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
    tmp = tmp_path_factory.mktemp("sl-domain-check")
    return _load_app(tmp, "sl_app_domain_check",
                     "server:\n  port: 8443\n")


@pytest.fixture(scope="module")
def ts_mod(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-domain-check-ts")
    return _load_app(tmp, "sl_app_domain_check_ts",
                     "turnstile:\n  enabled: true\n"
                     "  secret_key: \"test-secret-not-real\"\n")


def _client(mod, ip):
    return TestClient(mod.app, raise_server_exceptions=False,
                      client=(ip, 50000))


_CORPUS = {"status": "success", "exposedBreaches": [
    {"breachID": "FixtureBreach",
     "breachedDate": "2020-01-02T00:00:00+00:00",
     "domain": HEALTHY, "passwordRisk": "easytocrack",
     "exposedData": ["Email addresses", "Passwords"],
     "exposedRecords": 1234, "exposureDescription": "fixture"},
    {"breachID": "OtherBreach",
     "breachedDate": "2019-03-04T00:00:00+00:00",
     "domain": "someone-else.example.net", "passwordRisk": "unknown",
     "exposedData": [], "exposedRecords": 7,
     "exposureDescription": "fixture"},
]}

_TLS_HEALTHY = {"reachable": True, "protocol": "TLSv1.3",
                "cert_valid": True, "hostname_match": True,
                "days_to_expiry": 200, "expiry": "2027-05-19"}


def _stub_lookups(mod, monkeypatch, dmarc=True, spf=True,
                  ips=("93.184.216.34",), corpus=_CORPUS):
    """Stub every lookup seam; returns the call counters."""
    calls = {"doh": 0, "resolve": 0, "tls": 0, "corpus": 0}
    monkeypatch.setattr(mod, "_breach_corpus_cache",
                        {"at": 0.0, "ok": False, "by_name": {}})

    async def fake_doh(name):
        calls["doh"] += 1
        if name.startswith("_dmarc."):
            return (["v=DMARC1; p=reject; rua=mailto:dmarc@x.invalid"]
                    if dmarc else [])
        return (["v=spf1 include:_spf.fixture.invalid -all",
                 "google-site-verification=fixture"] if spf else [])

    def fake_resolve(domain):
        calls["resolve"] += 1
        return list(ips)

    def fake_tls(domain, ip):
        calls["tls"] += 1
        return dict(_TLS_HEALTHY)

    async def fake_corpus_upstream():
        calls["corpus"] += 1
        return corpus

    monkeypatch.setattr(mod, "_domain_doh_txt", fake_doh)
    monkeypatch.setattr(mod, "_domain_resolve_ips", fake_resolve)
    monkeypatch.setattr(mod, "_domain_tls_handshake", fake_tls)
    monkeypatch.setattr(mod, "_breach_upstream_breaches",
                        fake_corpus_upstream)
    return calls


# ------------------------------------------------------------ unit pins
def test_normalize_accepts_bare_domains(app_mod):
    n = app_mod._domain_normalize
    assert n("Example.COM") == "example.com"
    assert n("  sub.example.co.uk. ") == "sub.example.co.uk"
    assert n("a-b.example-domain.org") == "a-b.example-domain.org"


def test_normalize_rejects_non_domains_and_internal(app_mod):
    n = app_mod._domain_normalize
    for bad in ("https://example.com/path", "http://example.com",
                "example.com/some/page", "example.com:443",
                "example.com?q=1", "user@example.com", "not a domain",
                "localhost", "example.local", "host.internal",
                "foo.test", "foo.example", "192.168.1.1", "10.0.0.5",
                "under_score.com", "-bad.com", "bad-.com", "nodot",
                "", "  ", "exa mple.com", "example.c", None, 42):
        assert n(bad) is None, bad


def test_ip_public_gate(app_mod):
    f = app_mod._domain_ip_is_public
    assert f("93.184.216.34") is True
    assert f("8.8.8.8") is True
    for bad in ("192.168.1.1", "10.0.0.1", "172.16.0.1", "127.0.0.1",
                "::1", "169.254.1.1", "fe80::1", "0.0.0.0",
                "224.0.0.1", "not-an-ip"):
        assert f(bad) is False, bad


def test_tls_grade_mapping(app_mod):
    g = app_mod._domain_tls_grade
    base = {"reachable": True, "cert_valid": True,
            "hostname_match": True, "protocol": "TLSv1.3",
            "days_to_expiry": 200}
    assert g(dict(base)) == "A"
    assert g(dict(base, days_to_expiry=31)) == "A"
    assert g(dict(base, days_to_expiry=30)) == "B"
    assert g(dict(base, days_to_expiry=8)) == "B"
    assert g(dict(base, days_to_expiry=7)) == "C"
    assert g(dict(base, days_to_expiry=0)) == "C"
    assert g(dict(base, protocol="TLSv1.2")) == "A"
    assert g(dict(base, protocol="TLSv1.1")) == "D"
    assert g(dict(base, protocol="TLSv1")) == "D"
    assert g(dict(base, cert_valid=False)) == "F"
    assert g(dict(base, hostname_match=False)) == "F"
    assert g(dict(base, days_to_expiry=-1)) == "F"
    assert g(None) == "Not graded"
    assert g({"reachable": False}) == "Not graded"
    assert g({"reachable": False, "blocked": True}) == "Not graded"


def test_spf_dmarc_parsers(app_mod):
    spf = app_mod._domain_parse_spf(
        ["google-site-verification=x", "v=spf1 include:_spf.x -all"])
    assert spf == {"present": True, "record_count": 1,
                   "all": "fail (hard)"}
    assert app_mod._domain_parse_spf([])["present"] is False
    assert app_mod._domain_parse_spf(
        ["v=spf1 +all"])["all"].startswith("pass")
    dm = app_mod._domain_parse_dmarc(["v=DMARC1; p=quarantine;"])
    assert dm == {"present": True, "policy": "quarantine"}
    assert app_mod._domain_parse_dmarc([])["present"] is False
    assert app_mod._domain_parse_dmarc(
        ["v=spf1 -all"])["present"] is False


# ------------------------------------------------------------ the report
def test_healthy_fixture_full_pass(app_mod, monkeypatch):
    calls = _stub_lookups(app_mod, monkeypatch)
    r = _client(app_mod, "10.7.1.1").post(
        "/api/domain-check", json={"domain": HEALTHY})
    assert r.status_code == 200
    body = r.json()
    assert body["ok"] is True
    assert body["limits"] == LIMITS
    assert body["spf"]["present"] is True
    assert body["spf"]["all"] == "fail (hard)"
    assert body["dmarc"] == {"present": True, "policy": "reject"}
    tls = body["tls"]
    assert tls["grade"] == "A"
    assert tls["protocol"] == "TLSv1.3"
    assert tls["cert_valid"] is True
    assert tls["hostname_match"] is True
    assert tls["days_to_expiry"] == 200
    assert tls["blocked"] is False
    # breach leg: only the corpus entry FOR this domain is reported
    assert body["breach"]["available"] is True
    assert body["breach"]["found"] is True
    cards = body["breach"]["breaches"]
    assert [c["name"] for c in cards] == ["FixtureBreach"]
    assert cards[0]["date"] == "2020-01-02"
    assert cards[0]["exposed_data"] == ["Email addresses", "Passwords"]
    assert isinstance(body["checks_total"], int)
    assert calls["doh"] == 2 and calls["tls"] == 1


def test_missing_dmarc_flagged_plainly(app_mod, monkeypatch):
    _stub_lookups(app_mod, monkeypatch, dmarc=False)
    r = _client(app_mod, "10.7.1.2").post(
        "/api/domain-check", json={"domain": HEALTHY})
    assert r.status_code == 200
    body = r.json()
    assert body["dmarc"] == {"present": False, "policy": ""}
    assert body["spf"]["present"] is True  # the rest still reports


def test_missing_spf_and_clean_breach(app_mod, monkeypatch):
    _stub_lookups(app_mod, monkeypatch, spf=False, corpus={
        "status": "success", "exposedBreaches": []})
    r = _client(app_mod, "10.7.1.3").post(
        "/api/domain-check", json={"domain": HEALTHY})
    assert r.status_code == 200
    body = r.json()
    assert body["spf"]["present"] is False
    assert body["breach"]["found"] is False
    assert body["breach"]["available"] is True


def test_validation_refuses_before_lookups(app_mod, monkeypatch):
    calls = _stub_lookups(app_mod, monkeypatch)
    for i, bad in enumerate(("https://x-fixture.com/a-page",
                             "x-fixture.com/a-page", "not a domain",
                             "host.local", "192.168.0.9")):
        r = _client(app_mod, f"10.7.2.{i + 1}").post(
            "/api/domain-check", json={"domain": bad})
        assert r.status_code == 400, bad
    assert calls == {"doh": 0, "resolve": 0, "tls": 0, "corpus": 0}


def test_tls_leg_refuses_private_resolution(app_mod, monkeypatch):
    calls = _stub_lookups(app_mod, monkeypatch, ips=("192.168.1.10",))
    r = _client(app_mod, "10.7.3.1").post(
        "/api/domain-check", json={"domain": HEALTHY})
    assert r.status_code == 200
    tls = r.json()["tls"]
    assert tls["blocked"] is True
    assert tls["grade"] == "Not graded"
    assert calls["tls"] == 0  # never dialed


def test_tls_leg_refuses_mixed_resolution(app_mod, monkeypatch):
    calls = _stub_lookups(app_mod, monkeypatch,
                          ips=("93.184.216.34", "10.0.0.8"))
    r = _client(app_mod, "10.7.3.2").post(
        "/api/domain-check", json={"domain": HEALTHY})
    assert r.status_code == 200
    assert r.json()["tls"]["blocked"] is True
    assert calls["tls"] == 0


def test_get_is_post_only(app_mod):
    r = _client(app_mod, "10.7.3.9").get("/api/domain-check")
    assert r.status_code == 405


# ------------------------------------------------------------ anti-abuse
def test_rate_limit_trip_refuses(app_mod, monkeypatch):
    _stub_lookups(app_mod, monkeypatch)
    client = _client(app_mod, "10.7.4.1")
    for _ in range(5):
        r = client.post("/api/domain-check", json={"domain": HEALTHY})
        assert r.status_code == 200
    r = client.post("/api/domain-check", json={"domain": HEALTHY})
    assert r.status_code == 429


def test_turnstile_failure_refuses_before_lookups(ts_mod, monkeypatch):
    calls = _stub_lookups(ts_mod, monkeypatch)

    async def reject(secret, token, remoteip):
        return {"success": False, "error-codes": ["invalid-input"]}

    monkeypatch.setattr(ts_mod, "_turnstile_siteverify", reject)
    client = _client(ts_mod, "10.7.5.1")
    # rejected token -> 400, no lookup seam touched
    r = client.post("/api/domain-check",
                    json={"domain": HEALTHY,
                          "cf-turnstile-response": "bad-token"})
    assert r.status_code == 400
    assert "bot check" in r.json()["detail"].lower()
    # missing token -> 400, still nothing looked up
    r = client.post("/api/domain-check", json={"domain": HEALTHY})
    assert r.status_code == 400
    assert calls == {"doh": 0, "resolve": 0, "tls": 0, "corpus": 0}


def test_domain_never_stored(app_mod, monkeypatch, caplog):
    _stub_lookups(app_mod, monkeypatch, corpus={
        "status": "success", "exposedBreaches": []})
    import logging
    with caplog.at_level(logging.DEBUG):
        r = _client(app_mod, "10.7.6.1").post(
            "/api/domain-check", json={"domain": CANARY})
    assert r.status_code == 200
    assert CANARY not in caplog.text
    for handler in app_mod.log.handlers:
        handler.flush()
    root = app_mod.DATA_DIR.parent
    offenders = []
    for path in root.rglob("*"):
        if not path.is_file() or "__pycache__" in path.parts:
            continue
        if CANARY.encode() in path.read_bytes():
            offenders.append(str(path))
    assert offenders == []
    # the ONLY persisted artifact of the run is the aggregate
    # counter: a bare total, no domain anywhere in it
    counter = app_mod.DATA_DIR / "domain_check_counts.json"
    assert counter.is_file()
    data = json.loads(counter.read_text(encoding="utf-8"))
    assert set(data) == {"total"}
    assert isinstance(data["total"], int) and data["total"] >= 1


# ------------------------------------------------------------ the page
def test_page_renders_with_shared_footer_socials(app_mod):
    # ESTATE-SIMPLIFY-2026-11-02: /domain-check was retired into
    # the /tools hub — the retired URL 301s to the in-page
    # section, and the form/widget/limits pins below now run
    # against that section of /tools (sliced hub-section to
    # hub-section); script and footer pins run at hub-page level
    client = _client(app_mod, "10.7.7.1")
    redir = client.get("/domain-check", follow_redirects=False)
    assert redir.status_code == 301
    assert redir.headers["location"] == "/tools#domain-check"
    r = client.get("/tools")
    assert r.status_code == 200
    body = r.text
    start = body.index('id="domain-check"')
    section = body[start:body.index('id="breach-check"', start)]
    # the form, the WORKING widget (the site's existing sitekey,
    # the same literal every other form page carries), its script
    assert 'id="dc-form"' in section
    # F-02 (2026-11-08): the working widget renders only while
    # turnstile_enabled; disabled in this fixture's config, the
    # section carries the form without the widget and the page
    # loads no api.js (enabled shape pinned in the F-02 battery).
    assert 'data-sitekey="0x4AAAAAAFuAUo_GmKdNKvjF"' not in section
    assert "https://challenges.cloudflare.com/turnstile/v0/api.js" not in body
    assert "/static/js/domain-check.js" in body
    # the limits copy, verbatim in substance, and a booking CTA —
    # plus the merged disclaimer wording (a clean result "says
    # nothing about anywhere else"; "guarantee" was removed)
    flat_section = " ".join(section.split())
    assert LIMITS in flat_section
    assert "says nothing about anywhere else" in flat_section
    assert 'href="/book"' in section
    # ITEM 19: all three social destinations appear as HREFS in
    # the rendered page (shared footer) — hrefs pinned, not text
    for href in SOCIAL_HREFS:
        assert f'href="{href}"' in body, href
    # the retired route stays in the visitor-public set (it
    # serves the 301), but a retired URL is no longer a sitemap
    # page — the hub that absorbed it is the sitemap entry
    assert "/domain-check" in app_mod._VISITOR_PUBLIC_PATHS
    assert "/domain-check" not in app_mod._SITEMAP_PATHS
    assert "/tools" in app_mod._SITEMAP_PATHS


def test_linked_from_tools_and_services(app_mod):
    client = _client(app_mod, "10.7.7.2")
    # ESTATE-SIMPLIFY-2026-11-02: on /tools the Domain Check is
    # no longer a link away — it IS a section of the page (its
    # form, pinned in the page test above); from /services the
    # cross-link now points at that hub anchor
    r = client.get("/tools")
    assert r.status_code == 200
    assert 'id="domain-check"' in r.text
    assert 'id="dc-form"' in r.text
    r = client.get("/services")
    assert r.status_code == 200
    assert 'href="/tools#domain-check"' in r.text
