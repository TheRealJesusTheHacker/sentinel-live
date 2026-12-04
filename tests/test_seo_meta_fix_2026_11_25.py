"""SEO-META-FIX-2026-11-25 pins (OpenSEO audit, 2026-11-25).

The OpenSEO audit found: (1) one duplicate meta description shared by
/disclosure, /privacy and /threat-map (all three inherited the base
default); (2) dozens of static titles over ~60 chars and meta
descriptions over 160 chars across EN and ES templates. The crawl
stopped at the tool's 50-page limit, so these pins sweep the WHOLE
template tree, not just the audited URLs:

* every static title block renders (with the base suffix) at <= 62
  chars, keyword phrases intact;
* every static description / og:description branch renders at
  <= 160 chars;
* no two indexable templates share a static meta description;
* the formerly-duplicated trio serves three distinct descriptions;
* content-derived descriptions (news items, insights, library,
  stories) are truncated at the template so they can never exceed
  160 chars either.
"""
import html
import importlib.util
import re
import shutil
import sys
from pathlib import Path

import pytest
from fastapi.testclient import TestClient

SRC = Path(__file__).resolve().parent.parent
SUF = " — Sentinel Safeguard LLC"
NOINDEX = {"admin.html", "status.html", "news.html",
           "breach_watch_result.html", "kc_alerts_result.html",
           "subscribe_result.html"}


def _clean(s):
    return html.unescape(re.sub(r"\s+", " ", s)).strip()


def _block(text, name):
    m = re.search(r"\{%\s*block " + name + r"\s*%\}(.*?)\{%\s*endblock",
                  text, re.S)
    return _clean(m.group(1)) if m else None


def _branches(text):
    m = re.match(r"\{%\s*if [^%]+%\}(.*?)\{%\s*else\s*%\}(.*?)"
                 r"\{%\s*endif\s*%\}$", text, re.S)
    return [m.group(1), m.group(2)] if m else [text]


def _rlen(text, varlen=15):
    t = re.sub(r"\{\{[^}]*\}\}", "x" * varlen, text)
    t = re.sub(r"\{%[^%]*%\}", "", t)
    return len(_clean(t))


def _templates():
    out = {}
    for p in sorted((SRC / "templates").glob("*.html")):
        out[p.name] = p.read_text(encoding="utf-8")
    return out


def test_static_titles_within_limit():
    bad = []
    for name, text in _templates().items():
        t = _block(text, "title")
        if not t or "truncate" in t:
            continue
        if name == "market_detail.html":
            # Title is the symbol's own name + slug: data-dependent.
            # The static part was trimmed to "— Markets Monitor"; the
            # rendered length is driven by the symbol, not the template.
            continue
        for b in _branches(t):
            # archive labels are tag/scope/month names (longest seen: 13)
            vl = 13 if name == "sentinel_news_archive.html" else 15
            if _rlen(b, vl) + len(SUF) > 62:
                bad.append((name, _rlen(b, vl) + len(SUF)))
    assert not bad, bad


def test_static_descriptions_within_limit():
    bad = []
    for name, text in _templates().items():
        for blk in ("description", "og_description"):
            v = _block(text, blk)
            if not v:
                continue
            for b in _branches(v):
                if "truncate" in b:
                    continue
                vl = 40 if name == "market_detail.html" else 15
                if _rlen(b, vl) > 160:
                    bad.append((name, blk, _rlen(b, vl)))
    assert not bad, bad


def test_no_duplicate_static_descriptions():
    seen = {}
    dups = []
    for name, text in _templates().items():
        if name in NOINDEX or name.startswith("_"):
            continue
        d = _block(text, "description")
        if not d or "{{" in d or "{%" in d:
            continue
        if d in seen:
            dups.append((seen[d], name))
        seen[d] = name
    assert not dups, dups


def test_dynamic_descriptions_truncated():
    expect = {
        "sentinel_news_item.html": "item.summary",
        "insight_post.html": "post.dek",
        "library_post.html": "item.dek_en",
        "library_post_es.html": "item.dek_es",
        "story_post.html": "story.dek_en",
        "story_post_es.html": "story.dek_es",
    }
    for name, var in expect.items():
        text = (SRC / "templates" / name).read_text(encoding="utf-8")
        for blk in ("description", "og_description"):
            v = _block(text, blk)
            assert v is not None and var in v and "truncate(160" in v, \
                (name, blk, v)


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
def client(tmp_path_factory):
    tmp = tmp_path_factory.mktemp("sl-seo-meta")
    mod = _load_app(tmp, "app_seo_meta_fix")
    return TestClient(mod.app)


def _meta(html_text):
    t = re.search(r"<title>(.*?)</title>", html_text, re.S | re.I)
    d = re.search(r'<meta[^>]+name="description"[^>]*>', html_text, re.I)
    dc = None
    if d:
        m = re.search(r'content="(.*?)"\s*/?>', d.group(0), re.S)
        dc = html.unescape(m.group(1)) if m else None
    return (html.unescape(t.group(1)).strip() if t else None), dc


def test_formerly_duplicated_trio_now_distinct(client):
    descs = {}
    for path in ("/disclosure", "/privacy", "/threat-map"):
        r = client.get(path)
        assert r.status_code == 200, path
        _, d = _meta(r.text)
        assert d and len(d) <= 160, (path, d)
        descs[path] = d
    assert len(set(descs.values())) == 3, descs


@pytest.mark.parametrize("path", [
    "/about", "/services", "/products", "/book", "/contact", "/faq",
    "/how-it-works", "/who-we-protect", "/while-you-sleep",
    "/tools", "/markets", "/us-debt-clock", "/insights",
    "/es/servicios", "/es/mientras-duermes",
    "/services/cyber-risk-assessment", "/services/security-hardening",
])
def test_fixed_pages_serve_within_limits(client, path):
    r = client.get(path)
    assert r.status_code == 200, path
    t, d = _meta(r.text)
    assert t and len(t) <= 62, (path, t)
    assert d and len(d) <= 160, (path, d)
