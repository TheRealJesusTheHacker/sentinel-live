#!/usr/bin/env python3
"""Sentinel Live Server — Sentinel Safeguard LLC.

Single-file Windows service (built with PyInstaller --onefile --noconsole).
Serves:
  * the public website frontend (from ./site/ when present)
  * 4 live pages: /threat-map  /geopolitical  /flights  /news
  * website backend APIs: contact form, Get Help tickets, newsletter signup
  * admin API + page (localhost-only, or X-Admin-Key)
  * optional Sentinel Academy payments pass-through (config-gated, default off)
All persistent storage is an embedded SQLite file next to the exe.
Logs go to ./logs/server.log (there is no console in the .exe build).
"""
import asyncio
import contextlib
import hashlib
import hmac
import csv
import html
import io
import ipaddress
import json
import logging
import mimetypes

# Academy HLS segments: this box mimetypes maps .ts to a
# Qt linguist type (text/vnd.trolltech.linguist); pin the real
# MPEG-TS type so strict media clients accept the segments.
mimetypes.add_type("video/MP2T", ".ts")
import os
import re
import secrets
import socket
import sqlite3
import ssl
import subprocess
import sys
import tempfile
import threading
import time
from collections import defaultdict
from datetime import datetime, timedelta, timezone

try:
    from zoneinfo import ZoneInfo
except Exception:  # pragma: no cover — zoneinfo is stdlib on py3.9+
    ZoneInfo = None
from logging.handlers import RotatingFileHandler
from pathlib import Path
from urllib.parse import parse_qs, quote, urlparse
from xml.sax.saxutils import escape as _xml_escape

import aiosqlite
import httpx
import yaml
from fastapi import FastAPI, Request, HTTPException
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import (FileResponse, HTMLResponse, JSONResponse,
                               PlainTextResponse, RedirectResponse, Response,
                               StreamingResponse)
from fastapi.staticfiles import StaticFiles
from fastapi.templating import Jinja2Templates

import feeds

# ------------------------------------------------------------------ paths
FROZEN = getattr(sys, "frozen", False)


def app_dir() -> Path:
    """Writable dir: next to the .exe when frozen, else next to source."""
    if FROZEN:
        return Path(sys.executable).resolve().parent
    return Path(__file__).resolve().parent


def res_dir(name: str) -> Path:
    """Bundled read-only resources (templates/static inside the exe)."""
    if FROZEN:
        return Path(sys._MEIPASS) / name  # type: ignore[attr-defined]
    return Path(__file__).resolve().parent / name


APP_DIR = app_dir()
DATA_DIR = APP_DIR / "data"
LOG_DIR = APP_DIR / "logs"
DB_PATH = DATA_DIR / "sentinel-live.db"
CONFIG_PATH = APP_DIR / "config.yaml"
BRIEFING_PATH = DATA_DIR / "briefing.json"
for _d in (DATA_DIR, LOG_DIR):
    _d.mkdir(parents=True, exist_ok=True)

# ------------------------------------------------------------------ config
DEFAULT_CONFIG = {
    "server": {"host": "127.0.0.1", "port": 8443},
    "feeds": {"threat_refresh_minutes": 5, "geo_refresh_minutes": 15,
              "news_refresh_minutes": 30, "request_timeout_seconds": 20,
              # Internet Weather 2026-10-27: IODA + RIPEstat refresh.
              "weather_refresh_minutes": 15},
    "flight_api": {"provider": "aviationstack", "api_key": ""},
    "threat_feeds": {"abuse_ch_auth_key": ""},  # optional free key from https://auth.abuse.ch/
    "tunnel": {"enabled": False,
               "cloudflared_path": "C:\\Program Files\\cloudflared\\cloudflared.exe",
               "args": "tunnel --url http://127.0.0.1:8443"},
    # Optional Cloudflare Turnstile bot check on the public forms
    # (default OFF). When enabled AND a secret key is set, the three
    # public POST handlers (/api/contact, /api/ticket, /api/newsletter)
    # verify the form's cf-turnstile-response token with Cloudflare
    # server-side before anything is stored. Disabled, or enabled with
    # no secret configured, the handlers behave exactly as before.
    "turnstile": {"enabled": False, "secret_key": ""},
    "briefing_token": "",
    # ROUND4-2026-10-31 (item 3): the Founding Clients program cap —
    # the ONE place the size of the founding group lives. None (the
    # shipped state) = no number is published anywhere: the
    # /founding-clients page describes a limited founding group
    # without a figure. The owner sets a positive integer here (or
    # as `founding_cap:` in config.yaml) to publish that exact
    # number; the page renders it from this value only and no copy
    # hardcodes one.
    "founding_cap": None,
    # REMEDIATION 5a (2026-10-26): the admin key is stored ONLY as its
    # SHA-256 hex digest in `admin_key_sha256` — a config read alone no
    # longer yields the key. `admin_key` (plaintext) is a DEPRECATED
    # transition field: it is honored only while no hash is configured,
    # so a box can deploy this code before its config is migrated, and
    # tools/hash_admin_key.py converts + removes it. Once a hash is
    # configured it takes precedence and the plaintext field is ignored
    # for authentication. New configs must use the hash form only.
    "admin_key": "",
    "admin_key_sha256": "",
    # SENTINEL-NEWS-2026-10-26: the News Desk push key, stored the
    # same way as the admin key — ONLY its SHA-256 hex digest in
    # `news_push_key_sha256`. Sentinel Command presents the key in
    # the X-News-Key header when it publishes/unpublishes/deletes a
    # news item at POST /internal/news(-delete); the app hashes the
    # presented value and constant-time compares digests, so a
    # config read alone never yields the key. Empty = the push
    # endpoint is OFF (404 to everything), exactly like a missing
    # internal token file.
    "news_push_key_sha256": "",
    # ARMING-2026-11-15: the Academy owner-reset funnel key, stored
    # the same way — ONLY its SHA-256 hex digest in
    # `academy_optin_key_sha256`. The Academy service presents the
    # key in the X-Academy-Optin-Key header when it forwards an
    # opt-in server-side (POST /api/academy-owner-reset-optin). The
    # funnel's human-facing gates — signed-in, valid-certificate
    # completion gate, consent, honeypot, rate limits on both
    # services — run on the Academy, which runs no Turnstile widget,
    # ever (third-party-free by design); a matching digest therefore
    # satisfies that endpoint's bot-check leg for the authenticated
    # server-to-server call only, and every other caller still faces
    # Turnstile. Empty = the key path is OFF and the endpoint
    # requires a Turnstile token from everyone, exactly as before
    # this key existed.
    "academy_optin_key_sha256": "",
    # SITE-CANARY-2026-11-15: the site contact-form canary's
    # server-to-server key, stored the same way — ONLY its
    # SHA-256 hex digest in `site_form_canary_key_sha256`. The
    # canary (sentinel-site-form-canary.py, on this box) presents
    # the key in the X-Site-Canary-Key header on its synthetic
    # POST /api/contact; a matching digest satisfies ONLY that
    # endpoint's Turnstile leg for the canary's own call, so its
    # end-to-end proof (submission -> storage -> verify ->
    # self-clean) survives Turnstile being armed. Every other
    # caller — and the canary itself with a wrong or absent key —
    # still faces Turnstile, and the key waives nothing else:
    # rate limits, field validation and both storage writes all
    # run exactly as for a human submission. Empty = the key
    # path is OFF and /api/contact requires a Turnstile token
    # from everyone, exactly as before this key existed.
    "site_form_canary_key_sha256": "",
    # Optional Sentinel Academy payments pass-through (default OFF): when enabled,
    # the three public payments routes are proxied to the payments service
    # running on this same machine (see the proxy section below).
    "academy_payments": {"enabled": False,
                           "upstream": "http://127.0.0.1:8787"},
    # SUROWSKI-2026-11-08 (S-1 + Umami analytics, UMAMI-DESIGN): two
    # analytics-owned config blocks, both defaulting to OFF so this
    # code ships inert — the box config opts in explicitly, and the
    # test suite's minimal config.yaml never sees either behavior.
    #   enum_throttle: origin-side burst throttle on 404-class
    #     responses (S-1 — the crew-reachable half of the edge
    #     enumeration finding F-L2-1). Counts ONLY 404 responses per
    #     real client IP; legitimate traffic is never counted.
    #   analytics: self-hosted Umami (loopback-only) — the site
    #     serves a vendored, hash-pinned tracker asset and proxies
    #     POST /api/send to the loopback collector on its own
    #     origin (CSP delta: zero new origins). website_id is the
    #     public Umami website UUID (it ships in the tracker tag;
    #     it is a routing key, not a secret). Empty website_id =
    #     the tracker tag is never rendered.
    "enum_throttle": {"enabled": False, "max_404": 100, "window": 60},
    # NIGHT-WATCH-2026-11-08: the maintenance-mode gate. Same
    # literal-bool discipline as enum_throttle/analytics: ONLY a
    # literal YAML true arms it (a quoted "true" never can), a
    # missing/malformed block = OFF, and the app fails OPEN to the
    # live site — maintenance is a visitor state, entered on
    # purpose, never by accident. eta_text / note / note_es are
    # crew-written free text rendered ONLY on the maintenance page
    # (the copy never invents a return time: the eta line exists
    # only when the crew set it). retry_after_seconds drives the
    # 503 Retry-After header and nothing in the copy.
    "maintenance": {"enabled": False, "retry_after_seconds": 1800,
                    "eta_text": "", "note": "", "note_es": ""},
    "analytics": {"enabled": False, "website_id": "",
                   "upstream": "http://127.0.0.1:3000"},
    # SL6-1: default is NO cross-origin access. The old default of ["*"]
    # combined with the localhost admin bypass let any website the owner
    # visited on the server host read /api/admin/* responses out of the local
    # server (the request genuinely comes from 127.0.0.1, and "*" let the
    # attacker's page read the reply). Same-origin pages served by this
    # server never need CORS; an externally hosted frontend must be
    # listed explicitly in config.yaml (cors_origins).
    "cors_origins": [],
    "rss": {
        "geopolitical": [
            "https://www.aljazeera.com/xml/rss/all.xml",
            "https://feeds.bbci.co.uk/news/world/rss.xml",
            "https://rss.dw.com/xml/rss-en-world",
        ],
        "news_sections": {
            "National": ["https://feeds.npr.org/1001/rss.xml",
                         "https://www.pbs.org/newshour/feeds/rss/headlines"],
            "Missouri": ["https://fox4kc.com/feed/",
                         "https://www.ozarksfirst.com/feed/",
                         "https://www.stltoday.com/search/?l=10&sd=desc&s=start_time&f=rss"],
            "Kansas City": ["https://www.kcur.org/term/news/rss.xml",
                            "https://www.kmbc.com/topstories-rss"],
            "Geopolitical": ["https://www.aljazeera.com/xml/rss/all.xml",
                             "https://feeds.bbci.co.uk/news/world/rss.xml"],
            "Cyber": ["https://krebsonsecurity.com/feed/",
                      "https://www.bleepingcomputer.com/feed/",
                      "https://feeds.feedburner.com/TheHackersNews"],
            "Political": ["https://thehill.com/feed/"],
            "Markets": ["https://www.cnbc.com/id/100003114/device/rss/rss.html",
                        "https://feeds.marketwatch.com/marketwatch/topstories/"],
        },
    },
    "logging": {"file": "logs/server.log", "level": "INFO"},
}


# Warnings collected while merging config (the logger doesn't exist yet
# at this point, so load_config can't log directly).
_config_warnings = []


# The payments pass-through section was renamed in the 2026-11-02
# Sentinel Academy rename pass: academy_payments is the current key.
# The pre-rename key below is still honored as a fallback (load_config
# aliases it before the defaults merge) so an existing live config
# keeps working unchanged.
_LEGACY_PAYMENTS_SECTION = "hackproof_payments"


def load_config() -> dict:
    if not CONFIG_PATH.exists():
        with open(CONFIG_PATH, "w", encoding="utf-8") as f:
            yaml.safe_dump(DEFAULT_CONFIG, f, sort_keys=False,
                           default_flow_style=False, allow_unicode=True)
    try:
        with open(CONFIG_PATH, "r", encoding="utf-8") as f:
            cfg = yaml.safe_load(f) or {}
    except Exception:
        cfg = {}
    if not isinstance(cfg, dict):
        # BH2-1: a config whose top level isn't a mapping (a stray note,
        # a bare list/number) crashed _merge with AttributeError and
        # bricked startup. Ignore the file, keep the defaults.
        _config_warnings.append(
            f"config top level is {type(cfg).__name__}, not a mapping; "
            "ignoring the file and using defaults")
        cfg = {}
    # Rename pass 2026-11-02: if the file carries only the pre-rename
    # payments section, treat it as the current academy_payments
    # section (the current key wins when both are present).
    if not isinstance(cfg.get("academy_payments"), dict) \
            and isinstance(cfg.get(_LEGACY_PAYMENTS_SECTION), dict):
        cfg["academy_payments"] = cfg[_LEGACY_PAYMENTS_SECTION]
    # deep-merge defaults so missing keys never crash the app
    merged = json.loads(json.dumps(DEFAULT_CONFIG))

    def _merge(dst, src, path=""):
        for k, v in src.items():
            cur = dst.get(k)
            here = f"{path}.{k}" if path else str(k)
            if isinstance(v, dict) and isinstance(cur, dict):
                _merge(cur, v, here)
            elif k in dst and isinstance(v, dict) != isinstance(cur, dict):
                # SL2-1: a wrong-typed value must never replace a default
                # subtree (e.g. `server: "oops"` bricking startup) — keep
                # the default and warn instead.
                _config_warnings.append(
                    f"config key '{here}' has wrong type "
                    f"({type(v).__name__}); keeping default")
            else:
                dst[k] = v

    _merge(merged, cfg)
    return merged


config = load_config()

# ------------------------------------------------------------------ logging (file only)
log = logging.getLogger("sentinel-live")
log.setLevel(getattr(logging, str(config["logging"]["level"]).upper(), logging.INFO))
_fh = RotatingFileHandler(LOG_DIR / "server.log", maxBytes=2_000_000,
                          backupCount=5, encoding="utf-8")
_fh.setFormatter(logging.Formatter("%(asctime)s [%(levelname)s] %(name)s: %(message)s"))
log.addHandler(_fh)
log.propagate = False
for _n in ("uvicorn", "uvicorn.error", "uvicorn.access"):
    _l = logging.getLogger(_n)
    _l.handlers = [_fh]
    _l.propagate = False

# flush config-merge warnings now that the logger exists
for _w in _config_warnings:
    log.warning("config: %s", _w)
_config_warnings.clear()


def _payments_cfg_section(cfg):
    """Effective payments section: current key first, legacy fallback."""
    section = cfg.get("academy_payments")
    if not isinstance(section, dict):
        section = cfg.get(_LEGACY_PAYMENTS_SECTION)
    return section


def _validate_config_schema():
    """SL2-1: critical numeric settings with wrong types get their default
    back instead of crashing the server or the refresh loops."""
    srv = config.get("server")
    if isinstance(srv, dict):
        port = srv.get("port")
        if isinstance(port, bool) or not isinstance(port, int):
            log.warning("config: server.port invalid (%r); using default %r",
                        port, DEFAULT_CONFIG["server"]["port"])
            srv["port"] = DEFAULT_CONFIG["server"]["port"]
    fcfg = config.get("feeds")
    if isinstance(fcfg, dict):
        for _key in ("threat_refresh_minutes", "geo_refresh_minutes",
                     "news_refresh_minutes", "request_timeout_seconds",
                     # Internet Weather 2026-10-27: same validation.
                     "weather_refresh_minutes"):
            _v = fcfg.get(_key)
            if isinstance(_v, bool) or not isinstance(_v, int):
                log.warning("config: feeds.%s invalid (%r); using default %r",
                            _key, _v, DEFAULT_CONFIG["feeds"][_key])
                fcfg[_key] = DEFAULT_CONFIG["feeds"][_key]
    hpcfg = _payments_cfg_section(config)
    if isinstance(hpcfg, dict):
        # Only a literal true enables the pass-through — a truthy string
        # from a hand-edited config must not silently open the routes.
        if not isinstance(hpcfg.get("enabled"), bool):
            log.warning("config: academy_payments.enabled invalid (%r); "
                        "using default %r",
                        hpcfg.get("enabled"),
                        DEFAULT_CONFIG["academy_payments"]["enabled"])
            hpcfg["enabled"] = DEFAULT_CONFIG["academy_payments"]["enabled"]
        _up = hpcfg.get("upstream")
        # BH2-10: the pass-through is defined as fronting a service on
        # THIS machine — so the upstream must be a bare loopback origin:
        # http(s)://127.0.0.1 | ::1 | localhost with an optional port,
        # and nothing else. The old check (any string starting with
        # http://) accepted http://169.254.169.254/..., arbitrary remote
        # hosts, userinfo that silently retargets the host
        # (http://127.0.0.1:8787@evil.example), and path prefixes that
        # reshape every proxied route — with request bodies forwarded
        # to unauthenticated public callers, a non-loopback upstream
        # turns this server into an SSRF relay for those routes.
        _up_ok = False
        if isinstance(_up, str):
            try:
                _p = urlparse(_up)
                _up_ok = (
                    _p.scheme in ("http", "https")
                    and (_p.hostname or "") in ("127.0.0.1", "::1",
                                                 "localhost")
                    and _p.username is None and _p.password is None
                    and _p.path in ("", "/")
                    and not _p.query and not _p.fragment
                    and (_p.port is None or 0 < _p.port < 65536))
            except ValueError:
                _up_ok = False
        if not _up_ok:
            log.warning("config: academy_payments.upstream invalid (%r); "
                        "using default %r", _up,
                        DEFAULT_CONFIG["academy_payments"]["upstream"])
            hpcfg["upstream"] = DEFAULT_CONFIG["academy_payments"]["upstream"]
    # S3-1: tunnel.enabled drives three trust decisions with plain
    # truthiness — _real_ip() trusting CF-Connecting-IP, the admin
    # localhost bypass switching off, and the briefing endpoint
    # failing closed without a token. A hand-edited `enabled: "false"`
    # (a quoted string) is truthy, so the server behaved as if the
    # tunnel were ON while the operator believed it OFF: localhost
    # admin locked out, and any direct caller could spoof
    # CF-Connecting-IP to pick their own rate-limit bucket. Same
    # type-confusion family as BH2-12 / the academy_payments.enabled
    # check above: only a literal bool is honored.
    tcfg = config.get("tunnel")
    if isinstance(tcfg, dict):
        if not isinstance(tcfg.get("enabled"), bool):
            log.warning("config: tunnel.enabled invalid (%r); "
                        "using default %r",
                        tcfg.get("enabled"),
                        DEFAULT_CONFIG["tunnel"]["enabled"])
            tcfg["enabled"] = DEFAULT_CONFIG["tunnel"]["enabled"]
    # Turnstile's `enabled` gates the public form handlers, and the
    # same S3-1 type confusion applies in mirror image: a quoted
    # `enabled: "false"` is truthy, so the bot check would turn ON
    # while the operator believed it OFF (every form submission
    # suddenly rejected). Only a literal bool is honored, and the
    # secret key must be a string.
    tscfg = config.get("turnstile")
    if isinstance(tscfg, dict):
        if not isinstance(tscfg.get("enabled"), bool):
            log.warning("config: turnstile.enabled invalid (%r); "
                        "using default %r",
                        tscfg.get("enabled"),
                        DEFAULT_CONFIG["turnstile"]["enabled"])
            tscfg["enabled"] = DEFAULT_CONFIG["turnstile"]["enabled"]
        if not isinstance(tscfg.get("secret_key"), str):
            # Sweep #6 (CodeQL py/clear-text-logging-sensitive-data):
            # never log the value of a secret-bearing key, even a
            # malformed one — log only its type.
            log.warning("config: turnstile.secret_key invalid "
                        "(type %s); using default ''",
                        type(tscfg.get("secret_key")).__name__)
            tscfg["secret_key"] = ""
    # S3-2: the remaining scalar keys are consumed with str-only
    # operations (.strip() on the flight key, header values, token
    # comparisons). A non-string value from a hand-edited config —
    # e.g. `api_key: 12345` — crashed the public /flights page with a
    # 500 on every lookup. Normalize them all to their (empty)
    # defaults, the same fail-safe the keys above get.
    srv2 = config.get("server")
    if isinstance(srv2, dict) and not isinstance(srv2.get("host"), str):
        log.warning("config: server.host invalid (%r); using default %r",
                    srv2.get("host"), DEFAULT_CONFIG["server"]["host"])
        srv2["host"] = DEFAULT_CONFIG["server"]["host"]
    for _sec, _key in (("flight_api", "api_key"),
                       ("threat_feeds", "abuse_ch_auth_key")):
        _sub = config.get(_sec)
        if isinstance(_sub, dict) and not isinstance(_sub.get(_key), str):
            # Same Sweep #6 rule: these are API/auth keys — type only.
            log.warning("config: %s.%s invalid (type %s); "
                        "using default ''",
                        _sec, _key, type(_sub.get(_key)).__name__)
            _sub[_key] = ""
    for _key in ("briefing_token", "admin_key", "admin_key_sha256",
                 "academy_optin_key_sha256",
                 "site_form_canary_key_sha256"):
        if not isinstance(config.get(_key), str):
            # Same Sweep #6 rule: these are tokens — type only.
            log.warning("config: %s invalid (type %s); using default ''",
                        _key, type(config.get(_key)).__name__)
            config[_key] = ""
    # ROUND4-2026-10-31: founding_cap is either None (no number is
    # published) or a positive int. Anything else — a bool, a quoted
    # string, zero, a negative — fails back to None, so the
    # /founding-clients page can never render a number the owner did
    # not set as an integer in config.
    _fc = config.get("founding_cap")
    if _fc is not None and (isinstance(_fc, bool)
                            or not isinstance(_fc, int) or _fc < 1):
        log.warning("config: founding_cap invalid (%r); "
                    "using default None", _fc)
        config["founding_cap"] = None
    # REMEDIATION 5a: the stored admin hash must be exactly one SHA-256
    # hex digest. Anything else (truncated, tampered with non-hex
    # characters, a pasted key instead of its hash) fails CLOSED: the
    # hash is discarded, so no presented key can authenticate against
    # it. Only the shape is logged, never the value.
    _ah = config.get("admin_key_sha256") or ""
    if _ah:
        if re.fullmatch(r"[0-9a-fA-F]{64}", _ah):
            config["admin_key_sha256"] = _ah.lower()
        else:
            log.warning("config: admin_key_sha256 invalid "
                        "(not a 64-char hex SHA-256 digest); "
                        "using default ''")
            config["admin_key_sha256"] = ""
    if config.get("admin_key_sha256") and config.get("admin_key"):
        log.warning("config: both admin_key (plaintext) and "
                    "admin_key_sha256 are set; the hash takes "
                    "precedence — remove the plaintext field "
                    "manually (the migration tool refuses "
                    "ambiguous configs rather than guess)")
    elif config.get("admin_key"):
        log.warning("config: admin_key is stored in plaintext "
                    "(deprecated); run tools/hash_admin_key.py to "
                    "migrate this config to admin_key_sha256")
    # SUROWSKI-2026-11-08 (S-1): enum_throttle.enabled gets the same
    # literal-bool discipline as tunnel/turnstile above — a quoted
    # `enabled: "true"` in a hand-edited config is truthy in Python
    # and would silently arm (or, read the other way, disarm) the
    # throttle. Only a literal bool is honored; anything else falls
    # back to the OFF default. Same for its numeric budget fields.
    etcfg = config.get("enum_throttle")
    if isinstance(etcfg, dict):
        if not isinstance(etcfg.get("enabled"), bool):
            log.warning("config: enum_throttle.enabled invalid (%r); "
                        "using default %r",
                        etcfg.get("enabled"),
                        DEFAULT_CONFIG["enum_throttle"]["enabled"])
            etcfg["enabled"] = DEFAULT_CONFIG["enum_throttle"]["enabled"]
        for _k in ("max_404", "window"):
            _v = etcfg.get(_k)
            if isinstance(_v, bool) or not isinstance(_v, int) or _v < 1:
                log.warning("config: enum_throttle.%s invalid (%r); "
                            "using default %r", _k, _v,
                            DEFAULT_CONFIG["enum_throttle"][_k])
                etcfg[_k] = DEFAULT_CONFIG["enum_throttle"][_k]
    ancfg = config.get("analytics")
    if isinstance(ancfg, dict):
        if not isinstance(ancfg.get("enabled"), bool):
            log.warning("config: analytics.enabled invalid (%r); "
                        "using default %r",
                        ancfg.get("enabled"),
                        DEFAULT_CONFIG["analytics"]["enabled"])
            ancfg["enabled"] = DEFAULT_CONFIG["analytics"]["enabled"]
    # NIGHT-WATCH-2026-11-08: the maintenance gate gets the same
    # literal-bool validation — a quoted "true" can never arm it,
    # and a malformed block fails OPEN (live site), never closed.
    mcfg = config.get("maintenance")
    if not isinstance(mcfg, dict):
        log.warning("config: maintenance invalid (type %s); "
                    "using defaults (OFF)", type(mcfg).__name__)
        config["maintenance"] = dict(DEFAULT_CONFIG["maintenance"])
        mcfg = config["maintenance"]
    if not isinstance(mcfg.get("enabled"), bool):
        log.warning("config: maintenance.enabled invalid (%r); "
                    "using default %r",
                    mcfg.get("enabled"),
                    DEFAULT_CONFIG["maintenance"]["enabled"])
        mcfg["enabled"] = DEFAULT_CONFIG["maintenance"]["enabled"]
    _ra = mcfg.get("retry_after_seconds")
    if isinstance(_ra, bool) or not isinstance(_ra, int) \
            or _ra < 60 or _ra > 86400:
        log.warning("config: maintenance.retry_after_seconds "
                    "invalid (%r); using default %r", _ra,
                    DEFAULT_CONFIG["maintenance"]["retry_after_seconds"])
        mcfg["retry_after_seconds"] = \
            DEFAULT_CONFIG["maintenance"]["retry_after_seconds"]
    for _k in ("eta_text", "note", "note_es"):
        if not isinstance(mcfg.get(_k), str):
            log.warning("config: maintenance.%s invalid (type %s); "
                        "using default ''", _k,
                        type(mcfg.get(_k)).__name__)
            mcfg[_k] = ""
    # BH2-12: CORS lockdown regression guard. Starlette treats the
    # string "*" as a wildcard allowlist (`"*" in allow_origins` is a
    # substring check on a str), so a hand-edited `cors_origins: "*"`
    # — or any non-list value — silently reopened cross-origin access
    # (the SL6-1 incident shape). Only a list of explicit origin
    # strings is honored, and a "*" entry inside a list is dropped:
    # wildcard CORS is never valid for this server (config docs and
    # README both say so) because of the localhost admin bypass.
    _cors = config.get("cors_origins")
    if not isinstance(_cors, list) or \
            any(not isinstance(_o, str) for _o in _cors):
        log.warning("config: cors_origins invalid (%r); using []", _cors)
        config["cors_origins"] = []
    elif "*" in _cors:
        log.warning("config: cors_origins contains '*'; dropping it "
                    "(wildcard CORS is never allowed on this server)")
        config["cors_origins"] = [_o for _o in _cors if _o != "*"]


_validate_config_schema()

class _BodySizeLimitMiddleware:
    """Pure-ASGI request body size cap (SL2-3).

    Reads Content-Length first for an early 413, then caps bytes while
    streaming so a missing/lying header can't OOM the process. Limits the
    body endpoints to 2MB (contact/ticket/newsletter/admin) and the
    briefing ingest (which is written to disk) to 5MB.
    """
    LIMIT_DEFAULT = 2 * 1024 * 1024
    LIMITS = {"/api/briefing": 5 * 1024 * 1024}

    def __init__(self, app):
        self.app = app

    def _limit_for(self, path: str) -> int:
        for prefix, lim in self.LIMITS.items():
            if path == prefix or path.startswith(prefix + "/"):
                return lim
        return self.LIMIT_DEFAULT

    async def _respond_413(self, send):
        body = b'{"detail":"Request body too large."}'
        await send({"type": "http.response.start", "status": 413,
                    "headers": [(b"content-type", b"application/json"),
                                (b"cache-control", b"no-store"),
                                (b"content-length", str(len(body)).encode()),
                                (b"x-content-type-options", b"nosniff"),
                                (b"x-frame-options", b"DENY"),
                                (b"referrer-policy", b"same-origin")]})
        await send({"type": "http.response.body", "body": body,
                    "more_body": False})

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            # SL6-6: nosniff on every response — cheap insurance against
            # MIME-sniffing a stored/uploaded body into active content.
            # BH-2026-10-23 (M-3): the header set grows up. The earlier
            # "no frame policy" call assumed the owner might embed these
            # pages in the main site — nothing embeds them (the public
            # site LINKS to the live views), and the owner's OPSEC
            # order supersedes: deny framing, trim the referrer our
            # visitors leak to map/CDN third parties, pin HSTS, and
            # switch off device APIs no page uses.
            # CSP PASS 2026-10-27: the full Content-Security-Policy
            # that BH-2026-10-23 deferred is now designed and staged.
            # It is only possible because the site was rebuilt for it:
            # every inline script/style was externalized to same-origin
            # files, Leaflet 1.9.4 and both typefaces are self-hosted,
            # and the last style attributes became classes/CSSOM — so
            # the policy needs no 'unsafe-inline' or 'unsafe-eval'
            # anywhere. The only third parties left are Esri map tiles
            # (img-src) and Cloudflare Turnstile (script/frame/connect
            # on the form pages). STAGE 1 shipped it Report-Only
            # (2026-10-27) and a real-browser sweep exercised every
            # page type: the only findings were Leaflet's data: empty-
            # tile placeholder (img-src gains data: — images only,
            # never scripts) and Cloudflare's edge-injected Web
            # Analytics beacon, which is deliberately NOT allowlisted
            # (the privacy page promises no third-party analytics;
            # the beacon stays blocked). STAGE 2 (this commit) flips
            # the header to enforcing.
            _MANAGED_HEADERS = {
                b"x-content-type-options": b"nosniff",
                b"x-frame-options": b"DENY",
                b"content-security-policy":
                    b"default-src 'none'; "
                    b"script-src 'self' https://challenges.cloudflare.com; "
                    b"style-src 'self'; "
                    b"img-src 'self' data: https://server.arcgisonline.com; "
                    b"font-src 'self'; "
                    b"connect-src 'self' https://challenges.cloudflare.com; "
                    b"frame-src https://challenges.cloudflare.com; "
                    b"frame-ancestors 'none'; "
                    b"object-src 'none'; "
                    b"base-uri 'self'; "
                    b"form-action 'self'; "
                    b"worker-src 'self'; "
                    b"manifest-src 'self'; "
                    b"media-src 'self'",
                b"referrer-policy": b"same-origin",
                b"strict-transport-security":
                    b"max-age=31536000; includeSubDomains",
                b"permissions-policy":
                    b"camera=(), microphone=(), geolocation=(), "
                    b"payment=(), usb=()",
            }
            # ====================================================
            # R4-S5-2026-10-31 (item 16): THE PROGRAM'S ONE
            # DELIBERATE CSP EXCEPTION — scoped to exactly one
            # route, /widget/kc-weather, and nowhere else. That
            # route is a public embed fragment whose entire
            # purpose is to be framed by other sites, so for
            # that path ONLY: the CSP is replaced by a minimal
            # widget policy whose frame-ancestors is * (any site
            # may embed it), and X-Frame-Options is omitted
            # (DENY would defeat the embed outright). The widget
            # policy is otherwise STRICTER than the global one:
            # default-src 'none', no scripts at all, no forms,
            # and style-src 'unsafe-inline' exists only because
            # the fragment is deliberately a single self-contained
            # document with an inline <style> block and zero
            # external assets. Every other route keeps the global
            # policy above byte-for-byte — pinned by
            # tests/test_r4_s5_watch_widget_2026_10_31.py.
            # ====================================================
            if scope.get("path") in ("/widget/kc-weather",
                                     "/widget/kc-weather/es"):
                _MANAGED_HEADERS = {
                    k: v for k, v in _MANAGED_HEADERS.items()
                    if k != b"x-frame-options"}
                _MANAGED_HEADERS[b"content-security-policy"] = (
                    b"default-src 'none'; "
                    b"style-src 'unsafe-inline'; "
                    b"frame-ancestors *; "
                    b"base-uri 'none'; "
                    b"form-action 'none'")
            # ====================================================
            # GROWTH-SITE-B-2026-11-07 (Item 5): the THIRD scoped
            # CSP adjustment, for exactly two routes — the
            # Get-the-Widget pages (EN + ES). Their live preview
            # is the real widget in an iframe served from this
            # same origin, so for those paths ONLY frame-src
            # gains 'self'. Nothing else changes: frame-ancestors
            # stays 'none', X-Frame-Options stays DENY, and every
            # other route keeps the global policy byte-for-byte —
            # pinned by tests/test_growth_site_b_2026_11_07.py.
            # ====================================================
            if scope.get("path") in ("/get-the-widget",
                                     "/es/obtener-el-widget"):
                _csp = _MANAGED_HEADERS[
                    b"content-security-policy"].decode("ascii")
                _csp = _csp.replace(
                    "frame-src https://challenges.cloudflare.com;",
                    "frame-src 'self'"
                    " https://challenges.cloudflare.com;")
                _MANAGED_HEADERS = dict(_MANAGED_HEADERS)
                _MANAGED_HEADERS[b"content-security-policy"] = \
                    _csp.encode("ascii")
            # ====================================================
            # GEOCAMS-2026-11-06 (owner order): the SECOND scoped
            # CSP adjustment, for exactly two routes — the
            # Geopolitical Cameras pages (EN + ES). Those pages
            # embed public live cameras through the providers'
            # own players, so for those paths ONLY: frame-src
            # gains the two embed origins the verified feed set
            # uses (YouTube's official player; the feratel webtv
            # player for the Berlin operator cam) and img-src
            # gains i.ytimg.com (YouTube poster stills). No
            # wildcards, no script/style/connect changes — the
            # players bring their own internals inside their
            # frames. Every other route keeps the global policy
            # above byte-for-byte — pinned by
            # tests/test_geocams_2026_11_06.py.
            # ====================================================
            if scope.get("path") in ("/geopolitical-cameras",
                                     "/es/camaras-geopoliticas"):
                _csp = _MANAGED_HEADERS[
                    b"content-security-policy"].decode("ascii")
                _csp = _csp.replace(
                    "frame-src https://challenges.cloudflare.com;",
                    "frame-src https://challenges.cloudflare.com"
                    " https://www.youtube.com"
                    " https://webtv.feratel.com;")
                _csp = _csp.replace(
                    "img-src 'self' data:"
                    " https://server.arcgisonline.com;",
                    "img-src 'self' data:"
                    " https://server.arcgisonline.com"
                    " https://i.ytimg.com;")
                _MANAGED_HEADERS = dict(_MANAGED_HEADERS)
                _MANAGED_HEADERS[b"content-security-policy"] = \
                    _csp.encode("ascii")
            _orig_send = send
            # ====================================================
            # R2-SITE-FIX-2026-11-11 (P-2): versioned static assets
            # cache long. Every CSS/JS reference the templates emit
            # carries a ?v= version query — a content change ships
            # under a NEW URL, so a versioned URL's bytes never
            # change in place and it may be cached for a year as
            # immutable. Unversioned /static/ requests keep
            # Starlette's default max-age=14400 untouched (their
            # bytes CAN change in place). Scope: /static/ 200s
            # with a non-empty v parameter — nothing else.
            # ====================================================
            _versioned_static = False
            if scope.get("path", "").startswith("/static/"):
                _qs = parse_qs(
                    scope.get("query_string", b"").decode(
                        "latin-1"))
                _versioned_static = bool(
                    [v for v in _qs.get("v", []) if v])
            # ITEM-3-UPDATE-SIGNAL-2026-11-21: /api/versions.json is
            # the one deliberate exception to the JSON no-store rule
            # below — a pure function of the published /products
            # data, public by design, and specified to be shared-
            # cached (the route sets public, max-age=900) so a fleet
            # of phones does not poll the origin on every cold
            # start. Every other JSON response keeps no-store.
            _cacheable_feed = scope.get("path", "") == "/api/versions.json"
            # ONION-VOUCH-2026-11-29: the homepage — and only
            # the homepage — carries the Onion-Location header
            # naming the Tor mirror's address (the Tor Project's
            # vouching mechanism: the clearnet front door names
            # its own onion). Scoped exactly like the CSP
            # adjustments above: every other path's header set
            # stays byte-for-byte what it was.
            _is_home = scope.get("path", "") == "/"

            async def send(message):
                if message["type"] == "http.response.start":
                    hdrs = [(k, v) for k, v in message.get("headers", [])
                            if k.lower() not in _MANAGED_HEADERS]
                    hdrs.extend(_MANAGED_HEADERS.items())
                    # ONION-VOUCH-2026-11-29: see _is_home above —
                    # the homepage response names the onion.
                    if _is_home:
                        hdrs.append(
                            (b"onion-location",
                             b"http://v5bfgcjle4jgt7ie6jr7xx6my2igirxs2wq5"
                             b"zxgvsk54b3vavszk7had.onion/"))
                    if _versioned_static and \
                            message.get("status") == 200:
                        hdrs = [(k, v) for k, v in hdrs
                                if k.lower() != b"cache-control"]
                        hdrs.append(
                            (b"cache-control",
                             b"public, max-age=31536000, immutable"))
                    # AUDIT-MAX 2026-10-27 (Lane 1 F3): this app's
                    # JSON is live data — feeds, admin, errors. No
                    # downstream cache should retain a JSON body;
                    # say so explicitly, as mail and Command do.
                    ctype = next((v for k, v in hdrs
                                  if k.lower() == b"content-type"), b"")
                    if ctype.startswith(b"application/json") and \
                            not _cacheable_feed:
                        hdrs = [(k, v) for k, v in hdrs
                                if k.lower() != b"cache-control"]
                        hdrs.append((b"cache-control", b"no-store"))
                    message = dict(message, headers=hdrs)
                await _orig_send(message)

        if scope["type"] != "http" or scope.get("method") not in ("POST", "PATCH", "PUT"):
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        limit = self._limit_for(path)
        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope.get("headers", [])}
        try:
            content_length = int(headers.get("content-length") or 0)
        except (TypeError, ValueError):
            content_length = 0
        if content_length > limit:
            log.warning("body cap 413: path=%s content-length=%d > %d",
                        path, content_length, limit)
            await self._respond_413(send)
            return
        # cap while reading (covers missing/lying Content-Length)
        chunks, total, more_body = [], 0, True
        while more_body:
            message = await receive()
            if message["type"] == "http.disconnect":
                return
            if message["type"] == "http.request":
                chunk = message.get("body", b"")
                total += len(chunk)
                if total > limit:
                    log.warning("body cap 413: path=%s streamed %d > %d",
                                path, total, limit)
                    await self._respond_413(send)
                    return
                chunks.append(chunk)
                more_body = message.get("more_body", False)
        body = b"".join(chunks)

        sent = False

        async def receive_replay():
            nonlocal sent
            if not sent:
                sent = True
                return {"type": "http.request", "body": body,
                        "more_body": False}
            return {"type": "http.disconnect"}

        await self.app(scope, receive_replay, send)


# ------------------------------------------------------------------ visitor log
# PV-2026-10-23: public-visitor logging for the owner's Activity
# console. One row per GET of a public HTML page that answers 200 —
# the raw material for "all visitors and their activity" on the
# public side. Deliberately NOT logged: /api/*, the gated surfaces
# (/admin, /news, /status, /health), /internal/*, static assets,
# non-GET requests, and non-200 responses.
VISITOR_RETENTION_DAYS = 90  # owner-adjustable; pruned daily
_VISITOR_TABLE_SQL = (
    "CREATE TABLE IF NOT EXISTS visitor_log("
    "id INTEGER PRIMARY KEY AUTOINCREMENT,"
    " ts INTEGER NOT NULL, ip TEXT NOT NULL DEFAULT '',"
    " ua TEXT NOT NULL DEFAULT '', path TEXT NOT NULL DEFAULT '',"
    " referrer TEXT NOT NULL DEFAULT '', country TEXT NOT NULL DEFAULT '',"
    " visit_id TEXT NOT NULL DEFAULT '', bot INTEGER NOT NULL DEFAULT 0)")
_VISITOR_PUBLIC_PATHS = {"/", "/operations", "/threat-map", "/geopolitical",
                         # GEOCAMS-2026-11-06: the cameras pages.
                         "/geopolitical-cameras",
                         "/es/camaras-geopoliticas",
                         # LIVE-INTEL-MARKETS-DEBTCLOCK-2026-11-15.
                         "/markets", "/us-debt-clock",
                         "/flights", "/report-issue", "/ticket", "/about",
                         # SHADOWBROKER-ADOPT-2026-12-01 (item 3):
                         # the data-source & attribution page.
                         "/data-sources",
                         # PERSON-PAGE-2026-11-28: the founder's
                         # canonical person page under /about.
                         "/about/skyler-henderson",
                         # ONION-VOUCH-2026-11-29: the /onion page
                         # that vouches for the Tor mirror.
                         "/onion",
                         "/services", "/products",
                         # PRODUCTS-CONSOLIDATION-2026-11-16:
                         # /downloads retired into /products (301).
                         "/services/cybersecurity-kansas-city",
                         "/services/it-support-kansas-city",
                         "/services/network-security-installs-kansas-city",
                         "/who-we-protect", "/how-it-works", "/contact",
                         # COMPLAINTS-2026-11-21: the complaints pages.
                         "/complaints", "/es/quejas",
                         # BOOKING-2026-10-31: the Book an Appointment page.
                         "/book",
                         # EXPANSION-2026-11-03: intake wizard +
                         # Scam of the Week archive.
                         "/start-a-project", "/scam-of-the-week",
                         "/insights", "/privacy",
                         # LAUNCH-CHECKLIST-2026-12-01: Terms of Use.
                         "/terms", "/assessment", "/tools",
                         # GROWTH-2026-11-07 (Lane 3): the What We
                         # Found series indexes, both languages.
                         "/what-we-found", "/es/lo-que-encontramos",
                         "/training/phishing", "/faq", "/disclosure",
                         "/availability", "/sentinel-news",
                         # EXPANSION-2026-11-03 (item 5): the news
                         # archive search page.
                         "/sentinel-news/search",
                         # ELEVATION-F5F6-2026-11-07: the news
                         # tag/scope archive pages + KC Cyber
                         # Week, both languages.
                         "/sentinel-news/tag/threat-watch",
                         "/sentinel-news/tag/patch-alert",
                         "/sentinel-news/tag/announcement",
                         "/sentinel-news/tag/correction",
                         "/sentinel-news/scope/kansas-city",
                         # NEWS-ARCHIVE-2026-11-27: the by-month
                         # archive indexes + the Spanish search.
                         "/sentinel-news/archive",
                         "/es/noticias/archivo",
                         "/es/noticias/buscar",
                         "/kc-cyber-week", "/es/semana-ciberseguridad",
                         # MORE-CONTENT-2026-11-09: the library,
                         # the week archive, and the Threat Pulse.
                         "/library", "/es/biblioteca",
                         "/kc-cyber-week/archive",
                         "/es/semana-ciberseguridad/archivo",
                         "/kc-threat-pulse", "/es/pulso-de-amenazas",
                         # FEATURE-WAVE-2026-11-09 (Items
                         # 2/20/24/25/30): the scam archive, the
                         # overnight page, the password
                         # checkup, the breach explainer, and
                         # the scam checker's Spanish twin.
                         "/scam-archive", "/es/archivo-de-estafas",
                         "/while-you-sleep", "/es/mientras-duermes",
                         "/password-checkup",
                         "/es/revision-de-contrasenas",
                         "/email-in-a-breach",
                         "/es/correo-en-una-filtracion",
                         "/es/es-una-estafa",
                         # New pages 2026-10-27 (owner order).
                         "/kc-scam-alerts", "/internet-weather",
                         # ADDITIONS-2026-10-31 (owner order): the KC
                         # Cyber Weather + Audit Scores pages.
                         "/kc-cyber-weather", "/audit-scores",
                         # DEFCON-RESHAPE-2026-10-27: the two DEFCON pages.
                         "/cyber-defcon", "/geopolitical-defcon",
                         # BREACH-CHECK-2026-10-27: the Breach Check page.
                         "/breach-check",
                         # R4-S2-2026-10-31: the Domain Check page.
                         "/domain-check",
                         # ADDITIONS3-2026-10-31: the Scam Check and
                         # Monthly Security Clinic pages.
                         "/scam-check", "/clinic",
                         # LANE2-2026-10-31: the ten canonical service
                         # pages + service-area hub and city pages.
                         "/services/penetration-testing",
                         "/services/cybersecurity-consulting",
                         "/services/it-services",
                         "/services/computer-network-installation",
                         "/services/security-camera-installation",
                         "/services/access-control-installation",
                         "/services/data-analysis",
                         "/services/digital-forensics",
                         "/services/incident-response",
                         "/services/cybersecurity-education",
                         # ADDITIONS3-2026-10-31: Account Recovery.
                         "/services/account-recovery",
                         # SEO-GAPS-2026-11-25 (owner keyword
                         # targets): the Cyber Risk Assessment and
                         # Security Hardening service pages.
                         "/services/cyber-risk-assessment",
                         "/services/security-hardening",
                         # ADDITIONS4-2026-10-31: the three vertical
                         # landing pages + How We Protect Your Data.
                         "/services/landlords-property-managers",
                         "/services/churches",
                         "/services/small-medical-offices",
                         # ROUND2-2026-10-31: the Spanish core site,
                         # the vertical starter kits.
                         "/es", "/es/servicios", "/es/reservar", "/es/contacto",
                         "/es/servicios/propietarios-y-administradores",
                         "/es/servicios/iglesias",
                         "/es/servicios/consultorios-medicos-pequenos",
                         "/kits/landlords", "/kits/churches",
                         "/kits/medical-offices",
                         "/protect-your-data",
                         # ADDITIONS-R2-2026-10-31 (owner order,
                         # Round 2): Trust Center, Refer a Business,
                         # Uptime History, and the public Changelog.
                         "/trust", "/refer", "/uptime", "/changelog",
                         # SUPPORT-PAGE-2026-11-28: the Support
                         # page and its Spanish twin.
                         "/support", "/es/apoyo",
                         # GROWTH-SITE-B-2026-11-07 (Items 5+7): the
                         # Get-the-Widget pages + the ES referral
                         # twin (public pages; the widget fragment
                         # itself stays OUT — see its handler).
                         "/get-the-widget", "/es/obtener-el-widget",
                         "/es/recomendar",
                         # ROUND4-2026-10-31 (owner order): the
                         # hacked emergency page, Founding Clients,
                         # and Published Starting Prices.
                         "/hacked", "/founding-clients", "/prices",
                         # ESTATE-PROGRAM-2026-11-02: the Spanish
                         # landing, the Academy business page, and
                         # the newsletter confirm landing.
                         "/es", "/academy-for-business",
                         "/newsletter/confirm",
                         "/service-areas",
                         "/service-areas/kansas-city",
                         "/service-areas/liberty",
                         "/service-areas/lees-summit",
                         "/service-areas/overland-park",
                         "/service-areas/smithville",
                         "/service-areas/independence",
                         "/service-areas/blue-springs",
                         "/service-areas/gladstone",
                         "/service-areas/kansas-city-ks",
                         "/service-areas/olathe",
                         "/service-areas/lenexa",
                         "/services/computer-repair-kansas-city"}
_VISITOR_BOT_TOKENS = ("bot", "crawler", "spider", "curl", "wget",
                       "python-requests", "headless", "uptime")
_visitor_prune_state = {"last": 0.0}

try:
    _CHICAGO_TZ = ZoneInfo("America/Chicago") if ZoneInfo else timezone.utc
except Exception:
    _CHICAGO_TZ = timezone.utc


def _visitor_norm_path(raw: str) -> str:
    """Collapse the variants of one page to a single label: the
    homepage answers at / and /index.html, and the static pages at
    /report-issue and /report-issue/ — one row label each."""
    p = raw or "/"
    if p == "/index.html":
        return "/"
    if len(p) > 1 and p.endswith("/"):
        p = p.rstrip("/") or "/"
    return p


def _visitor_is_public(path: str) -> bool:
    """Public-page test for the visitor log: the fixed set above,
    plus Insights post pages — each post is logged under its own
    path so per-post reads show in the console. (The middleware
    only records 200s, so an unknown slug still logs nothing.)"""
    if path in _VISITOR_PUBLIC_PATHS:
        return True
    if re.fullmatch(r"/insights/[a-z0-9][a-z0-9-]*", path):
        return True
    # GROWTH-2026-11-07 (Lane 3): published stories log under
    # their own paths in both languages, same as Insights posts.
    if re.fullmatch(r"/what-we-found/[a-z0-9][a-z0-9-]*", path):
        return True
    if re.fullmatch(r"/es/lo-que-encontramos/[a-z0-9][a-z0-9-]*",
                    path):
        return True
    # MORE-CONTENT-2026-11-09: library explainers log like posts.
    if re.fullmatch(r"/library/[a-z0-9][a-z0-9-]*", path):
        return True
    if re.fullmatch(r"/es/biblioteca/[a-z0-9][a-z0-9-]*", path):
        return True
    # NEWS-ARCHIVE-2026-11-27: month archive pages log under
    # their own paths in both languages.
    if re.fullmatch(r"/sentinel-news/archive/\d{4}-\d{2}", path):
        return True
    if re.fullmatch(r"/es/noticias/archivo/\d{4}-\d{2}", path):
        return True
    # SENTINEL-NEWS-2026-10-26: published news items log under
    # their own paths, same as Insights posts.
    return bool(re.fullmatch(r"/sentinel-news/[a-z0-9][a-z0-9-]*", path))


def _chicago_day_start_epoch(days_ago: int = 0) -> int:
    """Epoch seconds of local midnight (America/Chicago) for today
    or an earlier day — "today" in the console is the owner's day,
    not UTC's. Wall-clock arithmetic keeps this DST-correct."""
    now_local = datetime.now(timezone.utc).astimezone(_CHICAGO_TZ)
    midnight = now_local.replace(hour=0, minute=0, second=0, microsecond=0)
    return int((midnight - timedelta(days=days_ago)).timestamp())


def _visitor_insert_sync(row):
    """One visitor row, written from a daemon thread AFTER the
    response has fully left, so logging can never delay or break
    page serving. Tradeoff, stated plainly: a process crash in the
    milliseconds between serving and the thread's commit can lose
    that one row — acceptable for analytics, and the reason this is
    a fire-and-forget thread instead of a buffered queue with its
    own failure modes. Any error drops the row silently."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=5)
        try:
            conn.execute(_VISITOR_TABLE_SQL)
            conn.execute(
                "INSERT INTO visitor_log(ts,ip,ua,path,referrer,country,"
                "visit_id,bot) VALUES(?,?,?,?,?,?,?,?)", row)
            # Piggyback the retention prune at most once a day.
            now = time.monotonic()
            if now - _visitor_prune_state["last"] >= 86400:
                _visitor_prune_state["last"] = now
                cutoff = int(time.time()) - VISITOR_RETENTION_DAYS * 86400
                cur = conn.execute("DELETE FROM visitor_log WHERE ts < ?",
                                   (cutoff,))
                if cur.rowcount:
                    log.info("visitor log: pruned %d rows older than %d "
                             "days", cur.rowcount, VISITOR_RETENTION_DAYS)
            conn.commit()
        finally:
            conn.close()
    except Exception:
        pass  # a logging failure must never surface to a visitor


def _prune_visitor_log_sync() -> int:
    """Startup prune of rows past the retention window."""
    try:
        conn = sqlite3.connect(DB_PATH, timeout=10)
        try:
            conn.execute(_VISITOR_TABLE_SQL)
            cutoff = int(time.time()) - VISITOR_RETENTION_DAYS * 86400
            cur = conn.execute("DELETE FROM visitor_log WHERE ts < ?",
                               (cutoff,))
            n = cur.rowcount
            conn.commit()
        finally:
            conn.close()
        if n:
            log.info("visitor log: pruned %d rows older than %d days "
                     "at startup", n, VISITOR_RETENTION_DAYS)
        return n
    except Exception:
        return 0


class _VisitorLogMiddleware:
    """Pure-ASGI visitor logger. Lives at the ASGI layer because the
    public pages are split between explicit routes (/, /operations,
    the three live views) and the trailing StaticFiles mount
    (/report-issue, /ticket, /index.html) — this is the one hook that
    sees every public page exactly once, with its final status."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http" or scope.get("method") != "GET":
            await self.app(scope, receive, send)
            return
        path = _visitor_norm_path(scope.get("path", ""))
        if not _visitor_is_public(path):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope.get("headers", [])}
        # Visit grouping: the svid first-party cookie. A valid one
        # (128-bit hex we issued) groups the visit; anything else is
        # replaced — a visitor-supplied value is never trusted into
        # the log as-is.
        visit_id = ""
        for part in headers.get("cookie", "").split(";"):
            name, _, val = part.strip().partition("=")
            if name == "svid":
                visit_id = val.strip()
        if not re.fullmatch(r"[0-9a-f]{32}", visit_id or ""):
            visit_id = secrets.token_hex(16)
        # The client IP exactly as the rest of the app resolves it
        # (_real_ip semantics): CF-Connecting-IP behind the tunnel,
        # the TCP peer otherwise.
        peer = scope.get("client")[0] if scope.get("client") else "?"
        if config.get("tunnel", {}).get("enabled"):
            ip = headers.get("cf-connecting-ip") or peer
        else:
            ip = peer
        ua = headers.get("user-agent", "")
        ua_l = ua.lower()
        row = (int(time.time()), ip[:64], ua[:512], path,
               headers.get("referer", "")[:512],
               headers.get("cf-ipcountry", "")[:8], visit_id,
               1 if any(t in ua_l for t in _VISITOR_BOT_TOKENS) else 0)
        state = {"status": None, "logged": False}

        async def send_wrap(message):
            if message["type"] == "http.response.start":
                state["status"] = message.get("status")
                if message.get("status") == 200:
                    hdrs = list(message.get("headers", []))
                    # 30-minute rolling visit window: the cookie is
                    # re-issued (same value, fresh expiry) on every
                    # logged page, so a visit is a burst of activity
                    # no more than 30 idle minutes apart.
                    hdrs.append(
                        (b"set-cookie",
                         f"svid={visit_id}; Path=/; Max-Age=1800; "
                         "HttpOnly; Secure; SameSite=Lax".encode("latin-1")))
                    message = dict(message, headers=hdrs)
            await send(message)
            if state["status"] == 200 and not state["logged"] and (
                    message["type"] == "http.response.pathsend"
                    or (message["type"] == "http.response.body"
                        and not message.get("more_body"))):
                state["logged"] = True
                threading.Thread(target=_visitor_insert_sync, args=(row,),
                                 daemon=True).start()

        await self.app(scope, receive, send_wrap)


_REQUEST_ID_RE = re.compile(r"[A-Za-z0-9._-]{8,64}")


class _RequestIdMiddleware:
    """MOTION-2026-11-04 (Reel 5, Level 4 — correlation IDs, first
    step on the site stack; design: motion-design-program-2026-11-04/
    CORRELATION-ID-DESIGN.md). Pure ASGI: every HTTP request carries
    one request ID — the caller's X-Request-ID when it matches the
    safe shape, otherwise a freshly minted one. The ID is stamped
    into the ASGI scope, echoed on the response as X-Request-ID, and
    written to the request log with method, path, and status, so one
    ID reconstructs one request. A caller-supplied value is never
    trusted beyond the strict pattern (no log injection by header).
    Logging failures never surface to a visitor."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope.get("headers", [])}
        rid = headers.get("x-request-id", "")
        if not _REQUEST_ID_RE.fullmatch(rid or ""):
            rid = "req_" + secrets.token_hex(12)
        scope = dict(scope)
        scope["request_id"] = rid
        state = {"status": None}

        async def send_wrap(message):
            if message["type"] == "http.response.start":
                state["status"] = message.get("status")
                hdrs = [(k, v) for k, v in message.get("headers", [])
                        if k.lower() != b"x-request-id"]
                hdrs.append((b"x-request-id", rid.encode("latin-1")))
                message = dict(message, headers=hdrs)
            await send(message)
            if message["type"] == "http.response.body" and (
                    not message.get("more_body")):
                try:
                    log.info("request rid=%s %s %s -> %s", rid,
                             scope.get("method", "?"),
                             scope.get("path", "?"), state["status"])
                except Exception:
                    pass

        await self.app(scope, receive, send_wrap)


# ------------------------------------------------------------------ enum
# throttle + analytics proxy (SUROWSKI-2026-11-08)
# S-1 (F-L2-1): origin-side throttle for enumeration bursts. Counts
# ONLY 404-class responses per real client IP (CF-Connecting-IP when
# tunneled, else the TCP peer — the _real_ip rule, read from the raw
# scope so no Request object is needed at this layer); once an IP
# crosses the configured budget inside its window, its requests get
# a plain 429 + Retry-After for the rest of the window. Legitimate
# traffic is never counted (a 200 is not an enumeration signal) and
# /static is exempt (an asset miss is a bug, not a scan). Config-
# gated: shipped OFF in DEFAULT_CONFIG + the repo template; the box
# config enables it explicitly. The edge half (a Cloudflare rule) is
# the owner's dashboard step — see the program report.
_enum_hits = defaultdict(list)


class _EnumThrottleMiddleware:
    """Pure-ASGI 404-burst throttle (S-1). Innermost middleware: it
    sees the origin's final response status for every request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cfg = config.get("enum_throttle") or {}
        if not cfg.get("enabled"):
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path.startswith("/static/"):
            await self.app(scope, receive, send)
            return
        headers = {k.decode("latin-1").lower(): v.decode("latin-1")
                   for k, v in scope.get("headers", [])}
        peer = scope.get("client")[0] if scope.get("client") else "?"
        if config.get("tunnel", {}).get("enabled"):
            ip = headers.get("cf-connecting-ip") or peer
        else:
            ip = peer
        try:
            max_404 = int(cfg.get("max_404") or 100)
            window = int(cfg.get("window") or 60)
        except (TypeError, ValueError):
            max_404, window = 100, 60
        now = time.time()
        if len(_enum_hits) > 4096:
            for _k in [k for k, v in _enum_hits.items()
                       if not v or now - max(v) >= window]:
                _enum_hits.pop(_k, None)
        keep = [t for t in _enum_hits.get(ip, []) if now - t < window]
        _enum_hits[ip] = keep
        if len(keep) >= max_404:
            retry = max(1, int(window - (now - min(keep)))) if keep else window
            body = b'{"detail":"Too Many Requests"}'
            log.warning("enum throttle 429: ip=%s path=%s", ip, path)
            await send({"type": "http.response.start", "status": 429,
                        "headers": [(b"content-type", b"application/json"),
                                    (b"content-length",
                                     str(len(body)).encode()),
                                    (b"retry-after", str(retry).encode()),
                                    (b"cache-control", b"no-store")]})
            await send({"type": "http.response.body", "body": body,
                        "more_body": False})
            return
        state = {"status": None}

        async def send_wrap(message):
            if message["type"] == "http.response.start":
                state["status"] = message.get("status")
            await send(message)
            if state["status"] == 404 and message["type"] == (
                    "http.response.body") and not message.get("more_body"):
                _enum_hits[ip].append(time.time())

        await self.app(scope, receive, send_wrap)


def _analytics_cfg():
    return config.get("analytics") or {}


# ------------------------------------------------------------------ Night
# Watch maintenance gate + light endpoints (NIGHT-WATCH-2026-11-08).
# The gate is a pure-ASGI middleware OUTSIDE the enum throttle (a
# maintenance 503 must never count toward the 404-burst budget) and
# INSIDE the request-id layer (maintenance hits still carry an ID
# and log). Armed only by a literal-true config flag (validated at
# startup, above); any anomaly in the gate itself fails OPEN to the
# live site — maintenance is entered on purpose, never by accident.
_NW_EXEMPT_EXACT = frozenset({
    "/__sentinel_alive", "/__sentinel_status.json",
    "/trust", "/es/confianza", "/health", "/status",
    "/robots.txt", "/llms.txt", "/favicon.ico", "/sitemap.xml",
})
_NW_EXEMPT_PREFIX = ("/static/", "/assets/", "/internal/")


def _nw_is_browser(scope):
    """The error handlers' own rule: a browser navigation accepts
    text/html explicitly. API clients and probes do not."""
    for k, v in scope.get("headers", []):
        if k.lower() == b"accept":
            return b"text/html" in v.lower()
    return False


def _nw_admin_bypass(scope):
    """Crew bypass via the app's EXISTING admin machinery only
    (require_admin semantics, BH-2026-10-23 H-2): loopback peer
    with no tunnel evidence, or a valid X-Admin-Key. No new
    credential, no query-string backdoor, no cookie trick."""
    headers = {k.decode("latin-1").lower(): v.decode("latin-1")
               for k, v in scope.get("headers", [])}
    peer = scope.get("client")[0] if scope.get("client") else ""
    tunneled = bool((config.get("tunnel") or {}).get("enabled")) \
        or headers.get("cf-connecting-ip") is not None
    if not tunneled and peer in ("127.0.0.1", "::1", "localhost"):
        return True
    key = headers.get("x-admin-key", "")
    expected_hash = config.get("admin_key_sha256") or ""
    legacy_key = config.get("admin_key") or ""
    if key and (expected_hash or legacy_key):
        try:
            presented = hashlib.sha256(key.encode("utf-8")).hexdigest()
            if expected_hash:
                return hmac.compare_digest(
                    presented, str(expected_hash).lower())
            legacy_digest = hashlib.sha256(
                str(legacy_key).encode("utf-8")).hexdigest()
            return hmac.compare_digest(presented, legacy_digest)
        except (TypeError, UnicodeError):
            return False
    return False


def _nw_lang_paths(path):
    """(en_path, es_path) for the maintenance page's switcher —
    the same law as _lang_paths, duplicated at this layer because
    the middleware runs outside the router (the full twin table
    lives below; for a paused site the switcher only needs the
    current page's twin or the language home)."""
    if path in _ES_COUNTERPARTS:
        return path, _ES_COUNTERPARTS[path]
    if path in _EN_COUNTERPARTS:
        return _EN_COUNTERPARTS[path], path
    if path.startswith("/es/"):
        return "/", path
    return path, "/es"


def _nw_maintenance_context(path):
    cfg = config.get("maintenance") or {}
    en_path, es_path = _nw_lang_paths(path)
    return {"eta_text": str(cfg.get("eta_text") or "")[:200],
            "note": str(cfg.get("note") or "")[:200],
            "note_es": str(cfg.get("note_es") or "")[:200],
            "en_path": en_path, "es_path": es_path,
            "scene": "maint"}


class _MaintenanceMiddleware:
    """Pure-ASGI maintenance gate (Night Watch). When armed, every
    non-exempt visitor request gets the 503 Night Watch page
    (browsers) or 503 {"detail": "maintenance"} (/api/*); exempt
    paths and crew-bypass requests pass through untouched."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        cfg = config.get("maintenance") or {}
        if cfg.get("enabled") is not True:
            await self.app(scope, receive, send)
            return
        path = scope.get("path", "")
        if path in _NW_EXEMPT_EXACT or \
                path.startswith(_NW_EXEMPT_PREFIX):
            await self.app(scope, receive, send)
            return
        try:
            if _nw_admin_bypass(scope):
                await self.app(scope, receive, send)
                return
        except Exception:
            pass  # a bypass-check fault never arms the gate
        retry = cfg.get("retry_after_seconds")
        if isinstance(retry, bool) or not isinstance(retry, int) \
                or retry < 60 or retry > 86400:
            retry = 1800
        hdrs = [(b"retry-after", str(retry).encode()),
                (b"cache-control", b"no-store"),
                (b"x-robots-tag", b"noindex, nofollow")]
        if path.startswith("/api"):
            body = b'{"detail":"maintenance"}'
            hdrs.append((b"content-type", b"application/json"))
            hdrs.append((b"content-length", str(len(body)).encode()))
            await send({"type": "http.response.start", "status": 503,
                        "headers": hdrs})
            await send({"type": "http.response.body", "body": body,
                        "more_body": False})
            return
        if not _nw_is_browser(scope):
            # Non-browser, non-API callers keep the estate's plain
            # JSON error shape byte-for-byte, with the 503 status.
            body = b'{"detail":"Service Unavailable"}'
            hdrs.append((b"content-type", b"application/json"))
            hdrs.append((b"content-length", str(len(body)).encode()))
            await send({"type": "http.response.start", "status": 503,
                        "headers": hdrs})
            await send({"type": "http.response.body", "body": body,
                        "more_body": False})
            return
        _tpl = ("maintenance_es.html"
                if path == "/es" or path.startswith("/es/")
                else "maintenance.html")
        # Render with a minimal scope-born Request: the family
        # templates use no request data, but Starlette's
        # TemplateResponse wants the scope for its context pass.
        _req_scope = dict(scope)
        _req_scope.setdefault("extensions", {})
        from starlette.requests import Request as _Req
        resp = templates.TemplateResponse(
            _Req(_req_scope), _tpl, _nw_maintenance_context(path),
            status_code=503)
        resp.headers["Retry-After"] = str(retry)
        resp.headers["Cache-Control"] = "no-store"
        resp.headers["X-Robots-Tag"] = "noindex, nofollow"
        await resp(scope, receive, send)


def _sentinel_maintenance_on():
    return (config.get("maintenance") or {}).get("enabled") is True


def _analytics_website_id():
    cfg = _analytics_cfg()
    if not cfg.get("enabled"):
        return ""
    wid = str(cfg.get("website_id") or "").strip()
    return wid if re.fullmatch(r"[0-9a-fA-F-]{36}", wid) else ""


# ------------------------------------------------------------------ app
app = FastAPI(title="Sentinel Safeguard Server", docs_url=None, redoc_url=None,
              openapi_url=None)
app.add_middleware(
    CORSMiddleware,
    allow_origins=config.get("cors_origins") or [],
    allow_methods=["GET", "POST", "PATCH", "OPTIONS"],
    # BH-2026-10-23 (L-3): was ["*"] — the app only ever reads these
    # three headers cross-origin; allow exactly them.
    allow_headers=["Content-Type", "X-Admin-Key", "X-Briefing-Token"],
)
# outermost: reject oversized bodies before anything else touches them
app.add_middleware(_BodySizeLimitMiddleware)
# PV-2026-10-23: visitor logging wraps everything (added last, so it
# runs outermost and sees each response's final status + headers).
app.add_middleware(_VisitorLogMiddleware)
# MOTION-2026-11-04: correlation IDs wrap everything (added last,
# so the ID is minted before any other layer runs and is present
# on every response, errors included).
app.add_middleware(_RequestIdMiddleware)
# SUROWSKI-2026-11-08 (S-1): added FIRST so it runs INNERMOST — it
# must see the origin's own final status (an outer layer would see
# only what inner middleware passed through). Config-gated OFF by
# default; the box config enables it.
app.add_middleware(_EnumThrottleMiddleware)
# NIGHT-WATCH-2026-11-08: the maintenance gate sits OUTSIDE the
# enum throttle (maintenance 503s never count toward the 404-burst
# budget) and INSIDE the request-id layer (added just below, so it
# runs outermost): maintenance hits are still logged with an ID.
app.add_middleware(_MaintenanceMiddleware)


from starlette.routing import Match as _SlashMatch
from starlette.routing import Mount as _SlashMount


def _slash_claimed(path, method):
    """True when a real application route (mounts excluded) FULL-
    matches `path` for `method` — the same route-table walk
    _nw_unmatched_path performs for the ghost-404 test, tightened
    to FULL so a path-only (wrong-method) match never redirects."""
    _scope = {"type": "http", "http_version": "1.1",
              "method": method, "path": path,
              "root_path": "", "scheme": "https",
              "headers": [], "query_string": b"",
              "server": ("localhost", 80), "client": ("localhost", 1)}
    for _route in app.routes:
        if isinstance(_route, _SlashMount):
            continue
        _match, _child = _route.matches(_scope)
        if _match == _SlashMatch.FULL:
            return True
    return False


class _SlashRedirectMiddleware:
    """SLASH-CANON-2026-11-30: every application route is registered
    WITHOUT a trailing slash (/sentinel-news, /support, ...), but a
    visitor who typed or was handed the slashed variant
    (/sentinel-news/) got the 404 page. Root cause: the root
    StaticFiles mount registered at the end of this module claims
    every otherwise-unmatched path, and the router's own slash
    redirect only fires when NO route matches — the mount always
    matches, so the redirect never fired and the static fallback
    404'd. Canonicalize here, the same pure-ASGI way the www host
    is canonicalized below: when a path ends in "/" and the
    slash-stripped path is claimed by a real application route
    (a FULL match for the request method, mounts excluded), answer
    with a permanent redirect to the stripped path + query — 301
    for GET/HEAD, 308 for anything else so a form POST keeps its
    method and body. Paths no route claims keep their existing
    behavior byte-for-byte: the static pages that NEED their slash
    (/report-issue/, /ticket/ — served by the root mount) are
    untouched because their stripped paths match no application
    route, and /api + /internal keep their existing contracts
    (the same carve-out the themed-404 handler draws). Added just
    before the www layer, so it runs just inside it: a www +
    slashed request is host-canonicalized first, then
    slash-canonicalized on the follow-up request."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            path = scope.get("path", "")
            method = scope.get("method", "")
            if (len(path) > 1 and path.endswith("/")
                    and not path.startswith(("/api/", "/internal/"))):
                stripped = path.rstrip("/") or "/"
                if stripped != path and _slash_claimed(stripped, method):
                    raw = scope.get("raw_path") or path.encode("latin-1")
                    if isinstance(raw, str):
                        raw = raw.encode("latin-1")
                    loc = raw.rstrip(b"/") or b"/"
                    qs = scope.get("query_string") or b""
                    if qs:
                        loc += b"?" + qs
                    code = 301 if method in ("GET", "HEAD") else 308
                    await send({"type": "http.response.start",
                                "status": code,
                                "headers": [(b"location", loc),
                                            (b"content-length", b"0"),
                                            (b"cache-control",
                                             b"public, max-age=86400")]})
                    await send({"type": "http.response.body", "body": b""})
                    return
        await self.app(scope, receive, send)


app.add_middleware(_SlashRedirectMiddleware)


class _WwwRedirectMiddleware:
    """SEO-2026-11-25: www.sentinelsafeguard.net served the whole site
    (200) as a duplicate host; Google had to fall back on the canonical
    tag. One canonical host: every www request is a permanent redirect
    to the same path + query on the apex - 301 for GET/HEAD, 308 for
    anything else so a form POST keeps its method and body. Pure ASGI,
    added last so it runs OUTERMOST (before maintenance, throttling or
    logging spend anything on a duplicate-host hit)."""

    def __init__(self, app):
        self.app = app

    async def __call__(self, scope, receive, send):
        if scope["type"] == "http":
            host = ""
            for k, v in scope.get("headers", []):
                if k == b"host":
                    host = v.decode("latin-1").lower()
                    break
            if host.startswith("www."):
                path = scope.get("raw_path") or scope.get("path", "/").encode("latin-1")
                if isinstance(path, str):
                    path = path.encode("latin-1")
                qs = scope.get("query_string") or b""
                loc = b"https://sentinelsafeguard.net" + path + (b"?" + qs if qs else b"")
                code = 301 if scope.get("method") in ("GET", "HEAD") else 308
                await send({"type": "http.response.start", "status": code,
                            "headers": [(b"location", loc), (b"content-length", b"0"),
                                        (b"cache-control", b"public, max-age=86400")]})
                await send({"type": "http.response.body", "body": b""})
                return
        await self.app(scope, receive, send)


app.add_middleware(_WwwRedirectMiddleware)
app.mount("/static", StaticFiles(directory=res_dir("static")), name="static")
templates = Jinja2Templates(directory=str(res_dir("templates")))


# POLISH-LANE-A-2026-10-27: one house date/time format for every
# server-rendered timestamp — America/Chicago, long date, 12-hour
# clock, "CT" suffix (same shape as _avail_fmt_ms_time). Raw ISO
# strings stay in the datetime="" attribute for machines; the
# visible text is never raw ISO again.
def _ct_time(value):
    if not value:
        return ""
    try:
        d = datetime.fromisoformat(str(value).replace("Z", "+00:00"))
        if d.tzinfo is None:
            d = d.replace(tzinfo=timezone.utc)
        d = d.astimezone(_CHICAGO_TZ)
        return "%s %d, %d, %s CT" % (
            d.strftime("%B"), d.day, d.year,
            d.strftime("%I:%M %p").lstrip("0"))
    except Exception:
        return str(value)


templates.env.filters["ct_time"] = _ct_time


# Site polish 2026-10-25: a browser that navigates to a missing page
# gets the site's own themed 404 (in the shared chrome) instead of a
# bare JSON line. The carve-out is deliberately narrow so no API or
# probing behavior can change: ONLY a 404, ONLY on a GET/HEAD, ONLY
# when the client explicitly accepts text/html (browsers navigating;
# API clients and the test suite's default */* are untouched), and
# NEVER on /api/* (JSON contract). /internal/* was originally
# excluded on the same plain-404 reasoning; the NW404-FIX
# sameness clause at the handler below supersedes that — the
# gate's 404 now matches the ghost 404's family page instead of
# its old JSON, because matching is the law, not the shape.
# Every other HTTP error keeps Starlette's default JSON shape,
# headers included.
#
# NW404-FIX-2026-11-15 (WITHOUT-ME-AUDIT-2026-11-15 §3): the
# Accept gate above made the Night Watch 404 invisible to every
# client that does not declare text/html — default curl/urllib,
# link checkers, the audit's own outside probes all received the
# framework's bare {"detail":"Not Found"} on unmatched public
# paths, so the family page read as missing even though it was
# wired. Amendment, kept as narrow as the original carve-out: a
# 404 for a path NO application route claims (the request fell
# through to the static-site fallback and the file simply does
# not exist) now gets the family page regardless of Accept —
# that is a human mistyping or following a stale link, whatever
# client they hold. Route-raised 404s (a real route that looked
# something up and missed) keep the EXACT prior contract: themed
# for browsers, the route's own JSON detail for everyone else.
# /api/* and /internal/* are untouched in both branches.
from starlette.exceptions import HTTPException as _StarletteHTTPException
from starlette.routing import Match as _RouteMatch
from starlette.routing import Mount as _RouteMount


def _nw_unmatched_path(request: Request):
    """True when no application route claims this path — the 404
    came from the static-site fallback (the "/" mount's
    StaticFiles) for a file that does not exist, not from a route
    that raised. Mounts are skipped: the root mount claims every
    prefix by construction, and the /static mount's own misses
    keep their existing asset-path behavior."""
    _scope = {"type": "http", "http_version": "1.1",
              "method": request.method, "path": request.url.path,
              "root_path": "", "scheme": request.url.scheme,
              "headers": [], "query_string": b"",
              "server": ("localhost", 80), "client": ("localhost", 1)}
    for _route in request.app.routes:
        if isinstance(_route, _RouteMount):
            continue
        _match, _child = _route.matches(_scope)
        if _match != _RouteMatch.NONE:
            return False
    return True


@app.exception_handler(_StarletteHTTPException)
async def _http_exception_handler(request: Request, exc):
    # NW404-FIX-2026-11-15, sameness clause: the /internal gate's
    # anti-probing law (SECAUDIT-2026-10-25) is that its 404 is
    # INDISTINGUISHABLE from a ghost path's 404 — same status,
    # same body, every caller class. When ghost paths answered
    # plain JSON to plain callers, a JSON gate 404 satisfied the
    # law; now that ghost paths serve the family page to every
    # GET/HEAD caller, a JSON gate 404 would advertise the gate's
    # existence to anyone who probes one ghost URL first. So
    # /internal 404s render the SAME family page through this
    # same branch (the rendered body carries no path-derived
    # content for untwinned paths, so byte-identity holds — the
    # security battery pins exactly that). The invariant did not
    # change; its shape followed the ghost's. /api/* keeps the
    # JSON contract: its existence is public by design (the
    # site's own pages call it) and its clients are machines.
    if (exc.status_code == 404 and request.method in ("GET", "HEAD")
            and not request.url.path.startswith("/api")
            and ("text/html" in request.headers.get("accept", "").lower()
                 or request.url.path.startswith("/internal")
                 or _nw_unmatched_path(request))):
        # SWEEP2-2026-11-03: /es/* paths get the Spanish error page
        # in the Spanish chrome; every other path keeps the EN page.
        _tpl = ("404_es.html" if request.url.path == "/es"
                or request.url.path.startswith("/es/")
                else "404.html")
        # NAV-HUNT-2026-11-07 A-02: the error handlers pass a bare
        # context, so the chrome's language switcher rendered with
        # empty hrefs — a dead switcher on every 404. Populate the
        # switcher paths exactly as _ctx does for normal pages.
        _en_path, _es_path = _lang_paths(request.url.path)
        # ctx WITHOUT a "request" key: a "request" key in the
        # render context reaches Starlette's TemplateResponse
        # machinery on a path that REJECTS a duplicate (the
        # response constructor merges the context with the
        # request) — observed failing in the battery harness,
        # where the 404 answered plain JSON instead of the
        # family page. The family templates use no request data.
        return templates.TemplateResponse(
            request, _tpl, {"en_path": _en_path, "es_path": _es_path,
                            "retry_path": request.url.path,
                            "scene": "missing"},
            status_code=404,
            headers={"X-Robots-Tag": "noindex, nofollow"})
    return JSONResponse({"detail": exc.detail}, status_code=exc.status_code,
                        headers=getattr(exc, "headers", None))


@app.exception_handler(500)
async def _server_error_handler(request: Request, exc):
    # ESTATE-2026-10-25 (polish): the themed-404 pattern extended to
    # server errors. Same narrow carve-out as the 404 above: only a
    # browser navigation (GET/HEAD accepting text/html, never /api/*
    # or /internal/*) gets the themed page; every other caller keeps
    # the plain JSON shape. The exception itself is logged by the
    # server layer as before — this handler only shapes the reply.
    if (request.method in ("GET", "HEAD")
            and not request.url.path.startswith(("/api", "/internal"))
            and "text/html" in request.headers.get("accept", "").lower()):
        # SWEEP2-2026-11-03: same /es/* selection as the 404 handler.
        _tpl = ("500_es.html" if request.url.path == "/es"
                or request.url.path.startswith("/es/")
                else "500.html")
        # NAV-HUNT-2026-11-07 A-02: same switcher fix as the 404
        # handler above — error pages must not render dead hrefs.
        _en_path, _es_path = _lang_paths(request.url.path)
        # NIGHT-WATCH-2026-11-08: the support reference. Design B.4
        # specifies "Reference: {request_id}" — the id is in scope
        # ONLY when the RequestId middleware ran for this request,
        # which is exactly the availability clause the design
        # carries ("only when a request id is available"). For an
        # UNHANDLED exception the outer ServerErrorMiddleware
        # answers before the RequestId layer can mint one — the
        # id is genuinely unavailable on that path (verified in
        # the battery: an unhandled boom carries no X-Request-ID
        # header either, while a well-formed caller-supplied id IS
        # honored per the correlation contract). The line is
        # therefore built here as one pre-rendered string ONLY
        # when a validated id exists in scope — hostile ids never
        # reach the page (the _REQUEST_ID_RE gate, same as the
        # middleware's own trust rule).
        _rid = request.scope.get("request_id") or ""
        if _REQUEST_ID_RE.fullmatch(_rid or ""):
            _refline = ("Referencia: " if _tpl.endswith("_es.html")
                        else "Reference: ") + _rid
        else:
            _refline = ""
        return templates.TemplateResponse(
            request, _tpl, {"en_path": _en_path, "es_path": _es_path,
                            "retry_path": request.url.path,
                            "refline": _refline, "scene": "fault"},
            status_code=500, headers={"X-Robots-Tag": "noindex, nofollow"})
    return JSONResponse({"detail": "Internal Server Error"},
                        status_code=500)

# in-memory live-data store (SQLite holds the persistent stuff)
STARTED_AT = None
store = {
    "threat": {"updated": None, "status": "starting", "attacks_today": 0,
               "sources_today": 0, "families": [], "countries": [],
               "attack_types": [], "markers": [], "arcs": [], "feed": [],
               "error": None},
    "geo": {"updated": None, "status": "starting", "items": [], "hotspots": [], "error": None},
    "news": {"updated": None, "status": "starting", "sections": {}, "error": None},
    "briefing": None,
    # Internet Weather 2026-10-27: IODA + RIPEstat store.
    "weather": {"updated": None, "status": "starting",
                "window_hours": 24,
                "sources": {"ioda": "starting", "ripestat": "starting"},
                "totals": {"countries_affected": 0, "outage_events": 0,
                           "alerts_24h": 0},
                "countries": [], "events": [], "error": None},
    # Sentinel Cyber DEFCON 2026-10-27 (DEFCON-RESHAPE-2026-10-27):
    # CISA KEV counts + the computed levels (dicts) or None until
    # the first computes land.
    "kev": {"updated": None, "status": "starting", "total": 0,
            "added_7d": 0, "added_today": 0, "added_dates": []},
    "cyber_defcon": None,
    "geo_defcon": None,
}

# ------------------------------------------------------------------ sqlite
SCHEMA = """
CREATE TABLE IF NOT EXISTS contacts(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL,
  subject TEXT DEFAULT '', message TEXT NOT NULL, ip TEXT DEFAULT '',
  service TEXT DEFAULT '', pref_date TEXT DEFAULT '',
  pref_window TEXT DEFAULT '', category TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS tickets(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL,
  phone TEXT DEFAULT '', category TEXT DEFAULT '', priority TEXT DEFAULT 'Normal',
  subject TEXT NOT NULL, message TEXT NOT NULL,
  status TEXT DEFAULT 'new', admin_notes TEXT DEFAULT '', ip TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS complaints(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL, name TEXT NOT NULL, email TEXT NOT NULL,
  phone TEXT DEFAULT '', topic TEXT NOT NULL DEFAULT '',
  service_date TEXT DEFAULT '', details TEXT NOT NULL,
  resolution TEXT DEFAULT '',
  status TEXT DEFAULT 'new', admin_notes TEXT DEFAULT '', ip TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS download_submissions(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL, submitter_id INTEGER NOT NULL,
  submitter_name TEXT NOT NULL DEFAULT '',
  product_slug TEXT NOT NULL, product_name TEXT NOT NULL DEFAULT '',
  edition_label TEXT NOT NULL, edition_kind TEXT NOT NULL DEFAULT '',
  is_new_edition INTEGER NOT NULL DEFAULT 0,
  version TEXT NOT NULL, version_code INTEGER,
  notes TEXT NOT NULL DEFAULT '', filename TEXT NOT NULL,
  size INTEGER NOT NULL DEFAULT 0, sha256 TEXT NOT NULL DEFAULT '',
  status TEXT NOT NULL DEFAULT 'draft',
  direct INTEGER NOT NULL DEFAULT 0,
  decided_by_id INTEGER, decided_by_name TEXT NOT NULL DEFAULT '',
  decided_at TEXT NOT NULL DEFAULT '', reject_reason TEXT NOT NULL DEFAULT '',
  manifest_name TEXT NOT NULL DEFAULT '', ip TEXT NOT NULL DEFAULT '');
CREATE INDEX IF NOT EXISTS idx_dlsub_status ON download_submissions(status);
CREATE TABLE IF NOT EXISTS download_submission_audit(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  submission_id INTEGER NOT NULL, at TEXT NOT NULL,
  actor_id INTEGER, actor_name TEXT NOT NULL DEFAULT '',
  action TEXT NOT NULL, detail TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS newsletter(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  created_at TEXT NOT NULL, email TEXT NOT NULL UNIQUE,
  name TEXT DEFAULT '', ip TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS kc_subscribers(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  confirm_token_hash TEXT DEFAULT '',
  unsub_token TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL, confirmed_at TEXT DEFAULT '',
  ip TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS kc_alert_sends(
  slug TEXT NOT NULL, subscriber_id INTEGER NOT NULL,
  sent_at TEXT NOT NULL,
  PRIMARY KEY (slug, subscriber_id));
CREATE TABLE IF NOT EXISTS breach_watches(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  email TEXT NOT NULL UNIQUE COLLATE NOCASE,
  domain TEXT NOT NULL DEFAULT '',
  confirm_token_hash TEXT DEFAULT '',
  unsub_token TEXT DEFAULT '',
  status TEXT NOT NULL DEFAULT 'pending',
  created_at TEXT NOT NULL, confirmed_at TEXT DEFAULT '',
  ip TEXT DEFAULT '');
CREATE TABLE IF NOT EXISTS breach_watch_seen(
  entry_key TEXT PRIMARY KEY,
  first_seen_at TEXT NOT NULL DEFAULT '');
CREATE TABLE IF NOT EXISTS breach_watch_sends(
  entry_key TEXT NOT NULL, watch_id INTEGER NOT NULL,
  sent_at TEXT NOT NULL,
  PRIMARY KEY (entry_key, watch_id));
CREATE TABLE IF NOT EXISTS visitor_log(
  id INTEGER PRIMARY KEY AUTOINCREMENT,
  ts INTEGER NOT NULL, ip TEXT NOT NULL DEFAULT '',
  ua TEXT NOT NULL DEFAULT '', path TEXT NOT NULL DEFAULT '',
  referrer TEXT NOT NULL DEFAULT '', country TEXT NOT NULL DEFAULT '',
  visit_id TEXT NOT NULL DEFAULT '', bot INTEGER NOT NULL DEFAULT 0);
CREATE INDEX IF NOT EXISTS idx_visitor_log_ts ON visitor_log(ts);
"""


async def _db():
    # SL5-1: do NOT await the connect here. aiosqlite's __await__ starts
    # the connection's worker thread, and every caller uses
    # `async with await _db()` — the context manager awaits the
    # connection again, and a thread can only be started once, so the
    # old shape died at startup with "threads can only be started once".
    # Returning the unstarted connection lets __aenter__ start it once.
    # WAL mode is asserted in init_db (it persists on the database file).
    return aiosqlite.connect(DB_PATH, timeout=30)


async def init_db():
    try:
        async with await _db() as db:
            await db.executescript(SCHEMA)
            # ESTATE-2026-10-25 (contact booking upgrade): the three
            # booking fields are additive columns on contacts. Fresh
            # databases get them from SCHEMA above; existing ones get
            # them here. SQLite has no ADD COLUMN IF NOT EXISTS, so a
            # duplicate-column error simply means "already migrated".
            # R4-13 (2026-10-31): "category" joins the same
            # additive-column migration (the contact form's
            # minimal category concept — see CONTACT_CATEGORIES).
            for _col in ("service", "pref_date", "pref_window",
                         "category"):
                try:
                    await db.execute(
                        f"ALTER TABLE contacts ADD COLUMN {_col} "
                        "TEXT DEFAULT ''")
                except Exception:
                    pass
            await db.execute("PRAGMA journal_mode=WAL")  # SL5-1: see _db()
            await db.commit()
    except sqlite3.DatabaseError:
        # SL4-1: a corrupt database must never brick startup — quarantine
        # the file aside and re-initialize fresh so the server can boot.
        # The re-init uses stdlib sqlite3 directly to keep the recovery
        # path independent of the async wrapper.
        ts = datetime.now(timezone.utc).strftime("%Y%m%d-%H%M%S")
        bad = DB_PATH.with_name(f"sentinel-live.db.corrupt-{ts}")
        try:
            if DB_PATH.exists():
                DB_PATH.rename(bad)
        except Exception:
            pass  # keep going either way — the log line says where it went
        log.critical("SQLite database corrupt — quarantined to %s; "
                     "re-initializing fresh", bad)
        conn = sqlite3.connect(DB_PATH)
        try:
            conn.executescript(SCHEMA)
            conn.commit()
        finally:
            conn.close()
    log.info("SQLite ready at %s", DB_PATH)


def _utcnow():
    return datetime.now(timezone.utc).isoformat(timespec="seconds")


# ------------------------------------------------------------------ guards
_hits = defaultdict(list)
_admin_fails = defaultdict(list)


def _real_ip(request: Request):
    # Behind the Cloudflare Tunnel every connection looks like localhost —
    # use the real client IP Cloudflare reports instead.
    # SL2-2: when tunneled, trust ONLY CF-Connecting-IP. X-Forwarded-For is
    # attacker-controlled and must never be a fallback (rate-limit bypass);
    # without the Cloudflare header, use the TCP peer.
    if config.get("tunnel", {}).get("enabled"):
        return (request.headers.get("CF-Connecting-IP")
                or (request.client.host if request.client else "?"))
    return request.client.host if request.client else "?"


def rate_limit(request: Request, max_hits: int = 20, window: int = 600,
               bucket: str = ""):
    ip = _real_ip(request)
    # SWEEP2-C1 (2026-11-15): a caller may claim a NAMED bucket so its
    # per-IP allowance is its own — /api/intake does, so form spam on
    # other endpoints can neither lock out the intake nor be laundered
    # through it. The default ("" bucket) is the shared form bucket,
    # byte-for-byte the historical behavior for every other caller.
    key = f"{bucket}|{ip}" if bucket else ip
    now = time.time()
    # SL5-7: prune IPs whose hits have all expired, so this table can't
    # grow by one permanent entry per unique visitor on a long-lived
    # server. Only swept once the table is actually large.
    if len(_hits) > 4096:
        for _k in [k for k, v in _hits.items()
                   if not v or now - max(v) >= window]:
            _hits.pop(_k, None)
    keep = [t for t in _hits[key] if now - t < window]
    if len(keep) >= max_hits:
        # SL4-2: log rejections with real IP + path
        log.warning("rate-limit 429: ip=%s path=%s bucket=%s",
                    ip, request.url.path, bucket or "shared")
        raise HTTPException(429, "Too many requests — please slow down and retry.")
    keep.append(now)
    _hits[key] = keep


def _is_tunneled(request: Request) -> bool:
    # BH-2026-10-23 (H-2): the tunnel.enabled config bool used to be the
    # ONLY evidence the localhost bypass consulted — one stale bool
    # between "local exe" and "proxied production" would have silently
    # disabled admin auth for every proxied visitor. Treat the presence
    # of Cloudflare's CF-Connecting-IP header as tunnel evidence too:
    # cloudflared always sets it; a direct loopback request never
    # carries it. Fail closed on evidence, not on config alone.
    if bool(config.get("tunnel", {}).get("enabled")):
        return True
    return request.headers.get("CF-Connecting-IP") is not None


def require_admin(request: Request):
    # When the Cloudflare Tunnel is on, all public traffic arrives as
    # localhost — so the localhost bypass must NOT apply then.
    tunneled = _is_tunneled(request)
    host = request.client.host if request.client else ""
    if not tunneled and host in ("127.0.0.1", "::1", "localhost"):
        return True
    key = request.headers.get("X-Admin-Key", "")
    expected_hash = config.get("admin_key_sha256") or ""
    legacy_key = config.get("admin_key") or ""
    ok = False
    if key and (expected_hash or legacy_key):
        # REMEDIATION 5a: never compare the presented key against a
        # stored plaintext value. Hash the presented key and compare
        # HEX DIGESTS with hmac.compare_digest (constant-time). In
        # hash mode the stored value is already the digest; in the
        # deprecated transition mode the legacy plaintext is hashed
        # in memory only, so both paths compare digest-to-digest.
        # Hashing first also removes the SL6-2 hazard by construction:
        # a non-ASCII header value encodes and hashes instead of
        # raising TypeError out of compare_digest — it simply does
        # not match (same 403 as before, never a 500).
        try:
            presented = hashlib.sha256(key.encode("utf-8")).hexdigest()
            if expected_hash:
                ok = hmac.compare_digest(presented,
                                         str(expected_hash).lower())
            else:
                legacy_digest = hashlib.sha256(
                    str(legacy_key).encode("utf-8")).hexdigest()
                ok = hmac.compare_digest(presented, legacy_digest)
        except (TypeError, UnicodeError):
            ok = False
    if ok:
        return True
    # SL6-3: throttle FAILED admin attempts per IP. Successful admin
    # use is never counted (the console legitimately makes many calls);
    # guessing the key is capped at 20 failures per 10 minutes per IP.
    ip = _real_ip(request)
    now = time.time()
    # BH2-15: same unbounded-growth prune as _hits (SL5-7) — this table
    # otherwise keeps one entry per IP that ever failed an admin check.
    if len(_admin_fails) > 4096:
        for _k in [k for k, v in _admin_fails.items()
                   if not v or now - max(v) >= 600]:
            _admin_fails.pop(_k, None)
    fails = [t for t in _admin_fails[ip] if now - t < 600]
    fails.append(now)
    _admin_fails[ip] = fails
    if len(fails) > 20:
        log.warning("admin 429 throttled: ip=%s path=%s", ip, request.url.path)
        raise HTTPException(429, "Too many failed admin attempts.")
    # SL4-2: log denied admin attempts with real IP + path
    log.warning("admin 403 denied: ip=%s path=%s", _real_ip(request),
                request.url.path)
    raise HTTPException(403, "Admin access denied.")


# ------------------------------------------------------------------ background refresh
async def _refresh_loop(name, minutes, coro, *args):
    await asyncio.sleep(7)  # stagger startup
    t = max(1, int(minutes))
    while True:
        try:
            store[name] = await coro(*args)
            log.info("refreshed %s (%s)", name, store[name].get("status"))
        except Exception as e:  # never kill the loop
            log.exception("refresh %s failed", name)
            store[name]["status"] = "error"
            # BH-2026-10-23 (M-4): the store dict is served verbatim by
            # the public data APIs — exception DETAIL (upstream URLs,
            # provider messages) is recon an attacker gets for free.
            # Class name only in public; the full exception is in the
            # log.exception line above.
            store[name]["error"] = type(e).__name__
        await asyncio.sleep(t * 60)


def _sanitize_briefing_urls(data):
    """The ingest-time _safe_url pass (BH2-2 semantics), shared.
    BH-2026-10-23 (L-4): _load_briefing used to serve a briefing file
    exactly as found on disk — a briefing written by any path other
    than the ingest endpoint skipped the scheme sanitiser entirely."""
    try:
        from feeds import _safe_url
        sections = data.get("sections") if isinstance(data, dict) else None
        if not isinstance(sections, dict):
            return
        for sec_items in sections.values():
            if isinstance(sec_items, list):
                for it in sec_items:
                    if not isinstance(it, dict) or "url" not in it:
                        continue
                    if isinstance(it["url"], str):
                        it["url"] = _safe_url(it["url"])
                    elif it["url"]:
                        it["url"] = ""
    except Exception:
        pass


def _load_briefing():
    try:
        if BRIEFING_PATH.exists():
            data = json.loads(BRIEFING_PATH.read_text(encoding="utf-8"))
            # SL6-4: only a JSON object is a briefing. A hand-edited or
            # truncated file holding a list/scalar used to be stored
            # as-is and then 500'd /news (no .sections on a list).
            # Ingest already enforces this shape; enforce it on load.
            if not isinstance(data, dict):
                log.warning("briefing file is %s, not an object; ignoring it",
                            type(data).__name__)
                return
            _sanitize_briefing_urls(data)
            store["briefing"] = data
            log.info("loaded briefing for %s", store["briefing"].get("date"))
    except Exception as e:
        log.warning("briefing load failed: %s", e)


@app.on_event("startup")
async def _startup():
    global STARTED_AT
    STARTED_AT = datetime.now(timezone.utc)
    await init_db()
    # PV-2026-10-23: visitor-log retention prune (also piggybacked
    # on writes, at most once a day — see _visitor_insert_sync).
    await asyncio.to_thread(_prune_visitor_log_sync)
    _load_briefing()
    fcfg, to = config["feeds"], config["feeds"]["request_timeout_seconds"]
    asyncio.create_task(_refresh_loop("threat", fcfg["threat_refresh_minutes"],
                                      feeds.fetch_threat, to,
                                      config["threat_feeds"]["abuse_ch_auth_key"]))
    asyncio.create_task(_refresh_loop("geo", fcfg["geo_refresh_minutes"],
                                      feeds.fetch_geopolitical,
                                      config["rss"]["geopolitical"], to))
    asyncio.create_task(_refresh_loop("news", fcfg["news_refresh_minutes"],
                                      feeds.fetch_news_sections,
                                      config["rss"]["news_sections"], to))
    # Internet Weather + KEV + DEFCON engines 2026-10-27
    # (DEFCON-RESHAPE-2026-10-27).
    asyncio.create_task(_refresh_loop("weather",
                                      fcfg["weather_refresh_minutes"],
                                      feeds.fetch_internet_weather, to))
    asyncio.create_task(_refresh_loop("kev", 60, feeds.fetch_kev, to))
    asyncio.create_task(_cyber_defcon_loop())
    asyncio.create_task(_geo_defcon_loop())
    # BH-2026-10-23 (L-1): turnstile enabled with no secret configured
    # silently no-ops the form bot check — say so loudly at startup
    # instead of letting the site look protected when it is not.
    _tscfg = config.get("turnstile") or {}
    if _tscfg.get("enabled") and not (_tscfg.get("secret_key") or "").strip():
        log.warning("turnstile is ENABLED but no secret_key is set — "
                    "public form bot checks are NOT being enforced")
    # NEWS-PUSH-REPAIR-2026-11-01: an unconfigured news push digest
    # silently turns the News Desk publish push OFF — the gate 404s
    # every push by design, so a config that loses the digest (the
    # 2026-10-31 Round 4 deploy overwrote the box config with the
    # secrets-free repo template) strands desk items as drafts with
    # no visible error anywhere. Same for the admin key hash. Say
    # both loudly at startup, like the turnstile warning above.
    if not str(config.get("news_push_key_sha256") or "").strip():
        log.warning("news_push_key_sha256 is NOT configured — the "
                    "News Desk publish push is OFF (POST "
                    "/internal/news will 404 to every caller)")
    if not str(config.get("admin_key_sha256") or "").strip():
        log.warning("admin_key_sha256 is NOT configured — the "
                    "admin gate has no key to accept")
    # ARMING-2026-11-15: with Turnstile armed, the Academy
    # owner-reset funnel (Feature Wave Item 13) can pass its
    # endpoint's bot-check leg only with its server-to-server key —
    # an unconfigured digest strands every funnel submission on the
    # Academy's failure copy. Say so loudly at startup, like the
    # warnings above.
    if _tscfg.get("enabled") and not str(
            config.get("academy_optin_key_sha256") or "").strip():
        log.warning("academy_optin_key_sha256 is NOT configured — "
                    "the Academy owner-reset funnel cannot pass "
                    "the armed Turnstile check and will land on "
                    "its failure copy")
    # SITE-CANARY-2026-11-15: same shape for the site contact-form
    # canary — with Turnstile armed, its synthetic submission can
    # pass the bot-check leg only with its server-to-server key;
    # an unconfigured digest leaves the canary failing loudly on
    # every run, indistinguishable from a real form outage.
    if _tscfg.get("enabled") and not str(
            config.get("site_form_canary_key_sha256") or "").strip():
        log.warning("site_form_canary_key_sha256 is NOT configured — "
                    "the site contact-form canary cannot pass "
                    "the armed Turnstile check and will fail "
                    "loudly on every run")
    log.info("Sentinel Live Server started (frozen=%s)", FROZEN)


# ------------------------------------------------------------------ insights
# Insights (owner order 2026-10-25): the site's public notebook.
# Posts are DATA, not hand-built pages: one Markdown file per post
# in the insights/ directory — YAML front matter (slug, date,
# title, dek, optional weight) over a body in a small Markdown
# subset (## / ### headings, "- " list items, **bold**, links).
# The index generates from the files, newest first; a post page
# renders from its file. Publishing is "add one file and deploy" —
# no template surgery — and nothing auto-publishes: a file only
# exists once the owner has approved the post in the content
# cadence. Sources are the daily briefings (distilled,
# outsider-safe) and the owner's story posts (2x/day cadence);
# the gated /news briefing is a different, private layer and is
# never linked or referenced from here.
_INSIGHTS_DIR = res_dir("insights")
_insights_cache = {"key": None, "posts": []}


def _insight_inline(text: str) -> str:
    """Inline subset on ALREADY-escaped text: links, then bold.
    A link renders only for a site-relative or https target, so a
    post file can never smuggle a javascript: href into the page."""
    text = re.sub(r"\[([^\]]+)\]\((https://[^)\s]+|/[^)\s]*)\)",
                  r'<a href="\2">\1</a>', text)
    return re.sub(r"\*\*([^*]+)\*\*", r"<strong>\1</strong>", text)


def _insight_body_html(body: str) -> str:
    """Render the body subset to HTML. Every line is HTML-escaped
    first, so the only markup in the output is the markup this
    function itself emits."""
    out, para, items = [], [], []

    def flush_para():
        if para:
            out.append("<p>" + _insight_inline(" ".join(para)) + "</p>")
            para.clear()

    def flush_items():
        if items:
            out.append("<ul>" + "".join(
                "<li>" + _insight_inline(i) + "</li>"
                for i in items) + "</ul>")
            items.clear()

    for raw in body.splitlines():
        line = raw.strip()
        if not line:
            flush_para()
            flush_items()
            continue
        esc = html.escape(line)
        if esc.startswith("### "):
            flush_para()
            flush_items()
            out.append("<h3>" + _insight_inline(esc[4:]) + "</h3>")
        elif esc.startswith("## "):
            flush_para()
            flush_items()
            out.append("<h2>" + _insight_inline(esc[3:]) + "</h2>")
        elif esc.startswith("- "):
            flush_para()
            items.append(esc[2:])
        else:
            flush_items()
            para.append(esc)
    flush_para()
    flush_items()
    return "\n".join(out)


def _load_insights():
    """Parse every insights/*.md into a post dict, newest first
    (same-day posts order by weight, higher first, then slug).
    Cached on the (name, mtime) fingerprint of the directory —
    deploys restart the process, and the cache keeps repeat reads
    free. A malformed file is logged and skipped: one bad post
    can never take the notebook down."""
    if not _INSIGHTS_DIR.is_dir():
        return []
    files = sorted(_INSIGHTS_DIR.glob("*.md"))
    key = tuple((p.name, p.stat().st_mtime_ns) for p in files)
    if _insights_cache["key"] == key:
        return _insights_cache["posts"]
    posts = []
    for p in files:
        try:
            text = p.read_text(encoding="utf-8")
            if not text.startswith("---"):
                raise ValueError("missing front matter")
            _, fm, body = text.split("---", 2)
            meta = yaml.safe_load(fm) or {}
            slug = str(meta["slug"]).strip()
            if not re.fullmatch(r"[a-z0-9][a-z0-9-]*", slug):
                raise ValueError("bad slug: %r" % slug)
            date = str(meta["date"])
            day = datetime.strptime(date, "%Y-%m-%d").date()
            posts.append({
                "slug": slug,
                "date": date,
                "date_long": "%s %d, %d" % (
                    day.strftime("%B"), day.day, day.year),
                "title": str(meta["title"]).strip(),
                "dek": str(meta["dek"]).strip(),
                # R4-13 (2026-10-31): an optional series marker.
                # Existing posts carry none (""); the Ask a Hacker
                # desk tool stamps "ask-a-hacker", and only posts
                # carrying it are listed on /ask-a-hacker.
                "category": str(meta.get("category") or "").strip(),
                "weight": int(meta.get("weight") or 0),
                "html": _insight_body_html(body),
                "url": "/insights/" + slug,
            })
        except Exception:
            log.warning("insights: skipping malformed post file %s",
                        p.name)
    posts.sort(key=lambda x: (x["date"], x["weight"], x["slug"]),
               reverse=True)
    _insights_cache["key"] = key
    _insights_cache["posts"] = posts
    return posts


# ------------------------------------------------------------------ stories
# GROWTH-2026-11-07 (Lane 3): "What We Found" — the work-story
# series on Insights. Stories are DATA, one Markdown file per
# story in the stories/ directory, following the Insights pattern
# (YAML front matter over a body in the same Markdown subset,
# rendered by _insight_body_html) with two differences borrowed
# from Sentinel News: an explicit state field (draft | published —
# absent means draft, and ONLY published stories are ever returned,
# so a draft cannot render, list, or sitemap) and ONE record
# carrying both languages (EN + ES front-matter fields and two
# marked body sections), so a story and its translation can never
# drift apart or publish separately. The authoring schema is
# stories/README.md. A malformed file is logged and skipped: one
# bad story can never take the series down.
_STORIES_DIR = res_dir("stories")
_stories_cache = {"key": None, "stories": []}
_STORY_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
_ES_MONTHS = ("enero", "febrero", "marzo", "abril", "mayo",
              "junio", "julio", "agosto", "septiembre", "octubre",
              "noviembre", "diciembre")


def _story_date_long_es(day):
    return "%d de %s de %d" % (day.day, _ES_MONTHS[day.month - 1],
                               day.year)


def _story_sections(body):
    """Split a story body on its <!-- en --> / <!-- es --> markers
    into {"en": text, "es": text}, or None when the shape is off
    (a marker missing or duplicated, ES before EN, or prose before
    the first marker)."""
    sections = {}
    current = None
    for raw in body.splitlines():
        line = raw.strip()
        if line in ("<!-- en -->", "<!-- es -->"):
            key = line[5:7]
            if key in sections or (key == "en" and "es" in sections):
                return None
            sections[key] = []
            current = sections[key]
            continue
        if current is None:
            if line:
                return None
            continue
        current.append(raw)
    if set(sections) != {"en", "es"}:
        return None
    return {k: "\n".join(v).strip() for k, v in sections.items()}


def _load_stories():
    """Every PUBLISHED story, newest first (same-day stories by
    weight, higher first, then slug) — the _load_news state
    discipline over _load_insights-shaped files. Cached on the
    directory's (name, mtime) fingerprint. Drafts are validated
    the same way but never returned, so nothing public can reach
    them. stories/README.md documents the schema and is the one
    .md file in the directory that is not a story."""
    if not _STORIES_DIR.is_dir():
        return []
    files = sorted(p for p in _STORIES_DIR.glob("*.md")
                   if p.name != "README.md")
    key = tuple((p.name, p.stat().st_mtime_ns) for p in files)
    if _stories_cache["key"] == key:
        return _stories_cache["stories"]
    services = {name for name, _path, _fig in PRICES_SERVICES}
    stories = []
    for p in files:
        try:
            text = p.read_text(encoding="utf-8")
            if not text.startswith("---"):
                raise ValueError("missing front matter")
            _, fm, body = text.split("---", 2)
            meta = yaml.safe_load(fm) or {}
            slug = str(meta["slug"]).strip()
            if not _STORY_SLUG_RE.fullmatch(slug) or len(slug) > 80:
                raise ValueError("bad slug: %r" % slug)
            if p.stem != slug:
                raise ValueError("slug != filename: %r" % slug)
            date = str(meta["date"])
            day = datetime.strptime(date, "%Y-%m-%d").date()
            state = str(meta.get("state") or "draft").strip()
            if state not in ("draft", "published"):
                raise ValueError("bad state: %r" % state)
            service = str(meta["service"]).strip()
            if service not in services:
                raise ValueError("off-book service: %r" % service)
            fields = {}
            for k in ("title_en", "title_es", "dek_en", "dek_es"):
                fields[k] = str(meta[k]).strip()
                if not fields[k]:
                    raise ValueError("empty %s" % k)
            cost_en = str(meta.get("cost_en") or "").strip()
            cost_es = str(meta.get("cost_es") or "").strip()
            if bool(cost_en) != bool(cost_es):
                raise ValueError("cost line must be EN+ES or neither")
            sections = _story_sections(body)
            if sections is None or not sections["en"] \
                    or not sections["es"]:
                raise ValueError("body needs <!-- en --> + <!-- es -->")
            if state != "published":
                continue
            stories.append({
                "slug": slug, "date": date,
                "date_long": "%s %d, %d" % (
                    day.strftime("%B"), day.day, day.year),
                "date_long_es": _story_date_long_es(day),
                "service": service,
                "title_en": fields["title_en"],
                "title_es": fields["title_es"],
                "dek_en": fields["dek_en"],
                "dek_es": fields["dek_es"],
                "cost_en": cost_en, "cost_es": cost_es,
                "weight": int(meta.get("weight") or 0),
                "html_en": _insight_body_html(sections["en"]),
                "html_es": _insight_body_html(sections["es"]),
                "url": "/what-we-found/" + slug,
                "url_es": "/es/lo-que-encontramos/" + slug,
            })
        except Exception:
            log.warning("stories: skipping malformed story file %s",
                        p.name)
    stories.sort(key=lambda x: (x["date"], x["weight"], x["slug"]),
                 reverse=True)
    _stories_cache["key"] = key
    _stories_cache["stories"] = stories
    return stories


# ------------------------------------------------------------------ library
# MORE-CONTENT-2026-11-09 (item A3): the Plain-Language Security
# Library — evergreen explainers as DATA, one Markdown record per
# explainer in library/ (the stories/ pattern: YAML front matter
# over two marked body sections, rendered by _insight_body_html).
# A malformed record is logged and skipped. Cross-links to What
# We Found stories are resolved LIVE from _load_stories() in the
# routes below — never hard-coded — so a story that publishes
# later appears on its explainer with no edit here.
_LIBRARY_DIR = res_dir("library")
_library_cache = {"key": None, "items": []}


def _load_library():
    """Every library explainer, index order (weight desc, then
    slug). Cached on the directory's (name, mtime) fingerprint,
    the _load_stories pattern. Never raises."""
    if not _LIBRARY_DIR.is_dir():
        return []
    files = sorted(p for p in _LIBRARY_DIR.glob("*.md")
                   if p.name != "README.md")
    key = tuple((p.name, p.stat().st_mtime_ns) for p in files)
    if _library_cache["key"] == key:
        return _library_cache["items"]
    services = {name: path for name, path, _f in PRICES_SERVICES}
    items = []
    for p in files:
        try:
            text = p.read_text(encoding="utf-8")
            if not text.startswith("---"):
                raise ValueError("missing front matter")
            _, fm, body = text.split("---", 2)
            meta = yaml.safe_load(fm) or {}
            slug = str(meta["slug"]).strip()
            if not _STORY_SLUG_RE.fullmatch(slug) or len(slug) > 80:
                raise ValueError("bad slug: %r" % slug)
            if p.stem != slug:
                raise ValueError("slug != filename: %r" % slug)
            service = str(meta["service"]).strip()
            if service not in services:
                raise ValueError("off-book service: %r" % service)
            service_path = str(meta["service_path"]).strip()
            if service_path != services[service]:
                raise ValueError("service_path mismatch: %r"
                                 % service_path)
            fields = {}
            for k in ("title_en", "title_es", "dek_en", "dek_es"):
                fields[k] = str(meta[k]).strip()
                if not fields[k]:
                    raise ValueError("empty %s" % k)
            sections = _story_sections(body)
            if sections is None or not sections["en"] \
                    or not sections["es"]:
                raise ValueError("body needs <!-- en --> + <!-- es -->")
            items.append({
                "slug": slug, "service": service,
                "service_path": service_path,
                "title_en": fields["title_en"],
                "title_es": fields["title_es"],
                "dek_en": fields["dek_en"], "dek_es": fields["dek_es"],
                "weight": int(meta.get("weight") or 0),
                "html_en": _insight_body_html(sections["en"]),
                "html_es": _insight_body_html(sections["es"]),
                "url": "/library/" + slug,
                "url_es": "/es/biblioteca/" + slug,
            })
        except Exception:
            log.warning("library: skipping malformed record file %s",
                        p.name)
    items.sort(key=lambda x: (x["weight"], x["slug"]), reverse=True)
    _library_cache["key"] = key
    _library_cache["items"] = items
    return items


# ------------------------------------------------------------------ sentinel news
# SENTINEL-NEWS-2026-10-26 (owner order 2026-10-26 07:26): Sentinel
# News — the site's news page, fed from the News Desk in Sentinel
# Command. Items are DATA, not repo files and not pages: one JSON
# file per item under data/news/ on the box (SENTINEL_LIVE_NEWS_DIR
# overrides for tests/rehearsal), written ONLY by the key-gated
# loopback push endpoint below when the desk publishes. The repo
# stays a clean pull-only clone; data/news/ rides the nightly
# backup with the rest of data/. An item carries a state —
# "draft" or "published" — and ONLY published items render, feed,
# or sitemap here. Bodies are Markdown in the Insights subset and
# render through _insight_body_html, so the escaping standard is
# identical: every line is HTML-escaped first and the only markup
# emitted is the renderer's own.
_NEWS_DIR = Path(os.environ.get("SENTINEL_LIVE_NEWS_DIR")
                 or DATA_DIR / "news")
# R2-11 (AUTOMATION-CENSUS-2026-11-20 §3.7): the 12-month archive.
# Items older than 12 months are moved by tools/news_archive.py
# into ONE gzipped JSON file beside the live store. Nothing is
# deleted — the news is the public record — and the archive is
# not a cold store: _load_news() merges it, so archived items
# still render at their permalinks, still answer desk search,
# and still count in the facet/archive surfaces. The live store
# stays bounded; the record stays whole.
_NEWS_ARCHIVE_NAME = "archive.json.gz"
_NEWS_TAGS = ("Announcement", "Threat Watch", "Patch Alert",
              "From the House",
              # EXPANSION-2026-11-03 (item 5): "Correction" joins the
              # whitelist so a desk correction item can publish and
              # be browsed under its own tag — before this, the
              # strict parser would have skipped such a file whole.
              "Correction")
_NEWS_SLUG_RE = re.compile(r"[a-z0-9][a-z0-9-]*")
_news_cache = {"key": None, "items": []}


def _news_parse_item(raw):
    """One news file's JSON -> a render dict, or None when the
    shape is off. Strict on every field the renderer trusts:
    a sloppy file is skipped (and logged by the caller), never
    half-rendered."""
    if not isinstance(raw, dict):
        return None
    slug = str(raw.get("slug") or "").strip()
    if not _NEWS_SLUG_RE.fullmatch(slug) or len(slug) > 80:
        return None
    date = str(raw.get("date") or "")
    try:
        day = datetime.strptime(date, "%Y-%m-%d").date()
    except (TypeError, ValueError):
        return None
    tag = str(raw.get("tag") or "").strip()
    if tag not in _NEWS_TAGS:
        return None
    title = str(raw.get("title") or "").strip()
    summary = str(raw.get("summary") or "").strip()
    body = str(raw.get("body") or "")
    if not title or not summary:
        return None
    source_url = str(raw.get("sourceUrl") or "").strip()
    if source_url and not source_url.startswith("https://"):
        source_url = ""
    return {
        "slug": slug, "date": date,
        "date_long": "%s %d, %d" % (day.strftime("%B"), day.day,
                                    day.year),
        "tag": tag, "title": title, "summary": summary,
        "html": _insight_body_html(body),
        # EXPANSION-2026-11-03 (item 5): plain-text body for the
        # archive search index — same Markdown-to-text discipline
        # as the KC alert email (_kc_plain_body).
        "body_text": _kc_plain_body(body),
        # KC Scam Alerts 2026-10-27: geographic scope of the item.
        "scope": str(raw.get("scope") or "").strip(),
        "source_name": str(raw.get("sourceName") or "").strip(),
        "source_url": source_url,
        "state": str(raw.get("state") or ""),
        "updated_at": str(raw.get("updatedAt") or ""),
        "url": "/sentinel-news/" + slug,
    }


def _load_news_archive():
    """Every PUBLISHED item in the R2-11 archive file, parsed by
    the same strict _news_parse_item the live store uses — an
    archived item is indistinguishable from a live one to every
    reader. A missing archive is the normal pre-2027 state (the
    desk's first items turn 12 months old in October 2027); a
    malformed archive is logged and reads as empty rather than
    taking the page down, and the live store is unaffected."""
    path = _NEWS_DIR / _NEWS_ARCHIVE_NAME
    try:
        import gzip
        with gzip.open(path, "rt", encoding="utf-8") as fh:
            raw_items = json.load(fh)
    except FileNotFoundError:
        return []
    except Exception:
        log.warning("news: skipping unreadable archive file %s",
                    path.name)
        return []
    if not isinstance(raw_items, list):
        log.warning("news: archive file %s is not a list", path.name)
        return []
    out = []
    for raw in raw_items:
        item = _news_parse_item(raw)
        if item is None:
            log.warning("news: skipping malformed archived item")
            continue
        if item["state"] != "published":
            continue
        out.append(item)
    return out


def _load_news():
    """Every PUBLISHED news item, newest first (same-day items by
    most recently pushed, then slug) — the live store MERGED with
    the R2-11 archive, so an archived item still renders, still
    answers search, and still counts everywhere this store is
    read. A slug present in both reads from the LIVE file (the
    desk's newest word on that item). Cached on the directory's
    (name, mtime) fingerprint plus the archive's, the Insights
    pattern; a malformed file is logged and skipped — one bad
    item can never take the page down, and a draft can never
    leak onto it."""
    if not _NEWS_DIR.is_dir():
        return []
    files = sorted(_NEWS_DIR.glob("*.json"))
    archive_path = _NEWS_DIR / _NEWS_ARCHIVE_NAME
    try:
        archive_fp = (archive_path.stat().st_mtime_ns,
                      archive_path.stat().st_size)
    except OSError:
        archive_fp = None
    key = (tuple((p.name, p.stat().st_mtime_ns) for p in files),
           archive_fp)
    if _news_cache["key"] == key:
        return _news_cache["items"]
    items = []
    seen = set()
    for p in files:
        try:
            item = _news_parse_item(
                json.loads(p.read_text(encoding="utf-8")))
        except Exception:
            item = None
        if item is None:
            log.warning("news: skipping malformed item file %s",
                        p.name)
            continue
        if item["state"] != "published":
            continue
        items.append(item)
        seen.add(item["slug"])
    for item in _load_news_archive():
        if item["slug"] not in seen:
            items.append(item)
    items.sort(key=lambda x: (x["date"], x["updated_at"], x["slug"]),
               reverse=True)
    _news_cache["key"] = key
    _news_cache["items"] = items
    return items


# ------------------------------------------- news archive search (item 5)
# EXPANSION-2026-11-03 (item 5, owner order): full-text search +
# tag/scope browsing across the published Sentinel News archive.
# Server-side over the SAME _load_news() store the index and
# permalinks render — drafts never reach _load_news, so they can
# never appear in results, and every result links to the item's
# existing permalink. Facets are closed sets: an off-list tag or
# scope value is treated as "no filter", never as data.
_NEWS_SCOPES = ("World", "National", "Kansas City")
_NEWS_SEARCH_MAX_TERMS = 12
_NEWS_SEARCH_MAX_LEN = 200


def _news_search(query="", tag="", scope=""):
    """Published items matching every search term (title, summary,
    body text, source name — case-insensitive substring, AND
    semantics) plus the optional exact tag/scope facets, in the
    store's own newest-first order."""
    q = str(query or "").strip().lower()
    terms = q.split()[:_NEWS_SEARCH_MAX_TERMS]
    tag = str(tag or "").strip()
    if tag not in _NEWS_TAGS:
        tag = ""
    scope = str(scope or "").strip()
    if scope not in _NEWS_SCOPES:
        scope = ""
    out = []
    for item in _load_news():
        if tag and item.get("tag") != tag:
            continue
        if scope and item.get("scope") != scope:
            continue
        if terms:
            hay = " ".join([str(item.get("title") or ""),
                            str(item.get("summary") or ""),
                            str(item.get("body_text") or ""),
                            str(item.get("source_name") or "")]).lower()
            if not all(t in hay for t in terms):
                continue
        out.append(item)
    return out


def _news_facet_counts():
    """(tag_counts, scope_counts) over the published store, in
    canonical facet order — the browse strip's real numbers."""
    tags = {t: 0 for t in _NEWS_TAGS}
    scopes = {s: 0 for s in _NEWS_SCOPES}
    for item in _load_news():
        if item.get("tag") in tags:
            tags[item["tag"]] += 1
        if item.get("scope") in scopes:
            scopes[item["scope"]] += 1
    return tags, scopes


# --------------------------------- news tag/scope archives (F5)
# ELEVATION-F5-2026-11-07: per-set archive pages + per-set RSS
# feeds, EXTENDING the item-5 archive machinery above (same
# _load_news store, same facet vocabulary) — never a parallel
# system. The set is the brief's four: two desk tags, the
# Corrections desk tag (label plural, tag value singular — the
# _NEWS_TAGS vocabulary), and Kansas City, which is a SCOPE,
# not a tag, and is routed as one. Every set renders PUBLISHED
# items only because _load_news is the only source; drafts can
# never reach an archive or a feed. URL shapes (recorded in
# the lane record):
#   /sentinel-news/tag/threat-watch        + .../feed.xml
#   /sentinel-news/tag/patch-alert         + .../feed.xml
#   /sentinel-news/tag/announcement        + .../feed.xml
#   /sentinel-news/tag/correction          + .../feed.xml
#   /sentinel-news/scope/kansas-city       + .../feed.xml
_NEWS_ARCHIVE_PAGE_SIZE = 20
_NEWS_TAG_ARCHIVES = {
    "threat-watch": {"value": "Threat Watch", "label": "Threat Watch",
                     "blurb": "Threat watches from Sentinel News — "
                              "what is going around, as published."},
    "patch-alert": {"value": "Patch Alert", "label": "Patch Alert",
                    "blurb": "Patch alerts from Sentinel News — "
                             "fixes that could not wait, as published."},
    "announcement": {"value": "Announcement", "label": "Announcement",
                     "blurb": "Announcements from Sentinel News — "
                              "company news from Sentinel Safeguard, "
                              "as published."},
    "correction": {"value": "Correction", "label": "Corrections",
                   "blurb": "Corrections from Sentinel News — where "
                            "an earlier item got something wrong, the "
                            "correction stands here in the open."},
}
_NEWS_SCOPE_ARCHIVES = {
    "kansas-city": {"value": "Kansas City", "label": "Kansas City",
                    "blurb": "Sentinel News items scoped to the "
                             "Kansas City metro, as published."},
}


def _news_archive_items(kind, slug):
    """The published items of one archive set, in the store's
    newest-first order — or None when (kind, slug) names no
    archive (the routes answer a plain 404)."""
    if kind == "tag":
        spec = _NEWS_TAG_ARCHIVES.get(slug)
        if spec is None:
            return None
        return [i for i in _load_news() if i.get("tag") == spec["value"]]
    if kind == "scope":
        spec = _NEWS_SCOPE_ARCHIVES.get(slug)
        if spec is None:
            return None
        return [i for i in _load_news()
                if i.get("scope") == spec["value"]]
    return None


def _news_archive_spec(kind, slug):
    if kind == "tag":
        return _NEWS_TAG_ARCHIVES.get(slug)
    if kind == "scope":
        return _NEWS_SCOPE_ARCHIVES.get(slug)
    return None


# R2-SITE-FIX-2026-11-11 (P-1): the news index page size and the
# RSS item cap. Both surfaces were unbounded (the index rendered
# every published item — 443 items / ~370 KB raw at audit — and
# the main feed carried all 443), growing forever with the store.
_NEWS_INDEX_PAGE_SIZE = 50
_NEWS_FEED_SIZE = 50


def _news_paginate(items, raw_page, page_size=None):
    """(page_items, page, pages, total) at the archive page
    size (or `page_size` when a caller names its own — the news
    index passes _NEWS_INDEX_PAGE_SIZE). An unparseable or
    out-of-range page clamps into the real range — an archive
    never 404s over pagination, and an empty set is one empty
    page (the honest empty state)."""
    size = page_size or _NEWS_ARCHIVE_PAGE_SIZE
    total = len(items)
    pages = max(1, -(-total // size))
    try:
        page = int(str(raw_page or "1").strip())
    except (TypeError, ValueError):
        page = 1
    page = min(max(page, 1), pages)
    start = (page - 1) * size
    return items[start:start + size], page, pages, total


def _news_feed_xml(items, channel_title, channel_path, description):
    """One RSS 2.0 document over `items` (already the published
    set, newest first) with exactly the main feed's item fields
    (title/link/guid/pubDate/category/description).
    R2-SITE-FIX-2026-11-11 (P-1): capped at the newest
    _NEWS_FEED_SIZE items — full text lives on the permalinks."""
    items = items[:_NEWS_FEED_SIZE]
    from email.utils import format_datetime as _fmt_dt
    built_items = []
    for item in items:
        day = datetime.strptime(item["date"], "%Y-%m-%d").replace(
            tzinfo=timezone.utc)
        built_items.append(
            "<item><title>%s</title><link>%s%s</link>"
            "<guid isPermaLink=\"true\">%s%s</guid>"
            "<pubDate>%s</pubDate><category>%s</category>"
            "<description>%s</description></item>"
            % (_xml_escape(item["title"]), _SITE_BASE, item["url"],
               _SITE_BASE, item["url"], _fmt_dt(day),
               _xml_escape(item["tag"]),
               _xml_escape(item["summary"])))
    if items:
        latest = datetime.strptime(items[0]["date"],
                                   "%Y-%m-%d").replace(
            tzinfo=timezone.utc)
        built = "<lastBuildDate>%s</lastBuildDate>" % _fmt_dt(latest)
    else:
        built = ""
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<rss version="2.0"><channel>'
            "<title>%s</title>"
            "<link>%s%s</link>"
            "<description>%s</description>"
            "<language>en-us</language>%s%s</channel></rss>"
            % (_xml_escape(channel_title), _SITE_BASE, channel_path,
               _xml_escape(description), built, "".join(built_items)))


def _news_archive_chips():
    """The index's archive chip row: every F5 set with its true
    published count and its feed URL, in the brief's order."""
    tag_counts, scope_counts = _news_facet_counts()
    chips = []
    for slug, spec in _NEWS_TAG_ARCHIVES.items():
        chips.append({
            "label": spec["label"],
            "count": tag_counts.get(spec["value"], 0),
            "url": "/sentinel-news/tag/" + slug,
            "feed_url": "/sentinel-news/tag/" + slug + "/feed.xml"})
    for slug, spec in _NEWS_SCOPE_ARCHIVES.items():
        chips.append({
            "label": spec["label"],
            "count": scope_counts.get(spec["value"], 0),
            "url": "/sentinel-news/scope/" + slug,
            "feed_url": "/sentinel-news/scope/" + slug + "/feed.xml"})
    return chips


# --------------------------------- news month archive (2026-11-27)
# NEWS-ARCHIVE-2026-11-27 (owner overnight order): the by-month
# archive — the one browse axis the item-5 search and the F5
# tag/scope sets did not cover. It EXTENDS that machinery (never
# a parallel store): _load_news is the only source, so drafts
# can never appear; _news_search applies the closed-set
# tag/scope facets; _news_paginate carries the tail. URL shapes:
#   /sentinel-news/archive            month index (EN)
#   /sentinel-news/archive/{yyyy-mm}  one month, paginated,
#                                     ?tag= / ?scope= facets
#   /es/noticias/archivo              month index (ES)
#   /es/noticias/archivo/{yyyy-mm}    one month (ES)
#   /es/noticias/buscar               the search page (ES)
# The Spanish pages follow the scam-archive posture exactly:
# Spanish shelves, the items stay English (they are published
# in English) and the page says so — no fabricated twins.
_NEWS_MONTH_RE = re.compile(r"\d{4}-(0[1-9]|1[0-2])")
_NEWS_MONTH_NAMES = (
    "January", "February", "March", "April", "May", "June",
    "July", "August", "September", "October", "November",
    "December")
_NEWS_MONTH_NAMES_ES = (
    "enero", "febrero", "marzo", "abril", "mayo", "junio",
    "julio", "agosto", "septiembre", "octubre", "noviembre",
    "diciembre")


def _news_month_label(ym, lang="en"):
    year, month = int(ym[:4]), int(ym[5:7])
    if lang == "es":
        return "%s de %d" % (_NEWS_MONTH_NAMES_ES[month - 1], year)
    return "%s %d" % (_NEWS_MONTH_NAMES[month - 1], year)


def _news_months():
    """Every month holding at least one published item, newest
    first, with its true published count — the archive index's
    shelves, derived at request time from the same store."""
    counts = {}
    for item in _load_news():
        ym = item["date"][:7]
        counts[ym] = counts.get(ym, 0) + 1
    out = []
    for ym in sorted(counts, reverse=True):
        out.append({
            "ym": ym, "count": counts[ym],
            "label": _news_month_label(ym),
            "label_es": _news_month_label(ym, "es"),
            "url": "/sentinel-news/archive/" + ym,
            "url_es": "/es/noticias/archivo/" + ym})
    return out


def _news_month_items(ym, tag="", scope=""):
    """One month's published items, newest first, with the
    search's closed-set tag/scope facets applied — or None when
    `ym` is not a real YYYY-MM month (the routes answer 404)."""
    if not _NEWS_MONTH_RE.fullmatch(str(ym or "")):
        return None
    return [i for i in _news_search("", tag, scope)
            if i["date"][:7] == ym]


def _news_month_view(request: Request, ym: str, lang: str):
    """The shared month-page context for both language routes:
    the month's items, its within-month facet counts (counted
    BEFORE faceting — the search page's honest-numbers
    discipline), and pagination that preserves the facets."""
    tag = str(request.query_params.get("tag") or "")
    if tag not in _NEWS_TAGS:
        tag = ""
    scope = str(request.query_params.get("scope") or "")
    if scope not in _NEWS_SCOPES:
        scope = ""
    all_items = _news_month_items(ym)
    if all_items is None:
        raise HTTPException(404, "Not found.")
    tag_counts = {t: 0 for t in _NEWS_TAGS}
    scope_counts = {s: 0 for s in _NEWS_SCOPES}
    for i in all_items:
        if i.get("tag") in tag_counts:
            tag_counts[i["tag"]] += 1
        if i.get("scope") in scope_counts:
            scope_counts[i["scope"]] += 1
    base_url = ("/es/noticias/archivo/" if lang == "es"
                else "/sentinel-news/archive/") + ym

    def _facet_url(new_tag, new_scope, page=None):
        params = []
        if new_tag:
            params.append("tag=" + quote(new_tag))
        if new_scope:
            params.append("scope=" + quote(new_scope))
        if page:
            params.append("page=%d" % page)
        return base_url + ("?" + "&".join(params) if params else "")

    def _facets(values, counts, is_tag):
        out = []
        for v in values:
            out.append({
                "name": v, "count": counts[v],
                "active": (tag == v) if is_tag else (scope == v),
                "url": _facet_url(v if is_tag else tag,
                                  scope if is_tag else v)})
        return out

    items = _news_month_items(ym, tag, scope)
    page_items, page, pages, total = _news_paginate(
        items, request.query_params.get("page"))
    return {
        "ym": ym,
        "month_label": _news_month_label(
            ym, "es" if lang == "es" else "en"),
        "month_url": base_url,
        "items": page_items, "total": total,
        "total_month": len(all_items),
        "page": page, "pages": pages,
        "has_prev": page > 1, "has_next": page < pages,
        "prev_url": _facet_url(tag, scope, page - 1),
        "next_url": _facet_url(tag, scope, page + 1),
        "tag": tag, "scope": scope,
        "tag_facets": _facets(_NEWS_TAGS, tag_counts, True),
        "scope_facets": _facets(_NEWS_SCOPES, scope_counts, False)}


# ------------------------------------------------------- news push gate
def _news_push_gate(request: Request):
    """The /internal/news* gate — the ticket-bridge discipline
    with the key discipline of REMEDIATION 5a: (a) the TCP peer
    must be loopback, (b) CF-Connecting-IP must be absent (tunnel
    traffic always carries it; a genuine box-local call never
    does), (c) the X-News-Key header's SHA-256 must match the
    digest configured in news_push_key_sha256, constant-time
    compared. EVERY failure is the same plain 404 whose detail
    byte-matches the framework's own, so the endpoint cannot be
    probed apart from a nonexistent path. An unconfigured digest
    means the feature is OFF — 404 to everything."""
    def _nope():
        raise HTTPException(404, "Not Found")
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        _nope()
    if request.headers.get("CF-Connecting-IP") is not None:
        _nope()
    expected = str(config.get("news_push_key_sha256") or "").strip().lower()
    if not expected:
        _nope()
    got = request.headers.get("X-News-Key", "")
    digest = hashlib.sha256(got.encode("utf-8")).hexdigest()
    if not hmac.compare_digest(digest, expected):
        _nope()


async def _news_push_payload(request: Request):
    """Body parsed only AFTER the gate (the SWEEP5 rule: a
    malformed request from outside must meet the same 404 as
    every other gate failure, never a distinguishing 4xx)."""
    try:
        raw = json.loads((await request.body()).decode("utf-8"))
    except Exception:
        raise HTTPException(400, "A JSON item is required.")
    if not isinstance(raw, dict):
        raise HTTPException(400, "A JSON item is required.")
    slug = str(raw.get("slug") or "").strip()
    if not _NEWS_SLUG_RE.fullmatch(slug) or len(slug) > 80:
        raise HTTPException(400, "A valid slug is required.")
    item = {"slug": slug}
    if "date" in raw:
        date = str(raw.get("date") or "")
        try:
            datetime.strptime(date, "%Y-%m-%d")
        except (TypeError, ValueError):
            raise HTTPException(400, "date must be YYYY-MM-DD.")
        item["date"] = date
    # Only keys the caller actually sent ride the item — the
    # upsert merges over the stored file, and an absent key must
    # mean "unchanged", never "blanked".
    for key, cap in (("tag", 40), ("title", 200), ("summary", 400),
                     ("sourceName", 120), ("sourceUrl", 500)):
        if key not in raw:
            continue
        v = str(raw.get(key) or "").strip()
        if len(v) > cap:
            raise HTTPException(400, "%s is too long." % key)
        item[key] = v
    if "body" in raw:
        body = raw.get("body")
        item["body"] = body if isinstance(body, str) else ""
        if len(item["body"]) > 60000:
            raise HTTPException(400, "body is too long.")
    # KC Scam Alerts 2026-10-27: scope, when sent, must be one of
    # the three geographic scopes.
    if "scope" in raw:
        scope = str(raw.get("scope") or "").strip()
        if scope not in ("World", "National", "Kansas City"):
            raise HTTPException(
                400, "scope must be World, National, or Kansas City.")
        item["scope"] = scope
    state = str(raw.get("state") or "").strip()
    if state not in ("draft", "published"):
        raise HTTPException(400, "state must be draft or published.")
    item["state"] = state
    return item


def _news_item_path(slug):
    """The one place a slug becomes a filesystem path. Callers
    already gate the slug charset ([a-z0-9-], fullmatch, <=80 —
    no separators, no dots); this adds a containment proof on
    top: the resolved target must sit directly inside the news
    store, so no slug, however produced, can address a file
    outside it. (AUDIT-MAX 2026-10-27, CodeQL py/path-injection
    alert #3 — defense-in-depth over the charset gate.)

    AUDIT-2026-10-31 (CodeQL alerts #4/#5, same rule, new sinks —
    the write in _news_write_item and the unlink in
    internal_news_delete): the charset gate is now enforced
    HERE, inside the sink-adjacent function itself, not only by
    callers — this function refuses any slug that is not exactly
    [a-z0-9][a-z0-9-]* (<=80 chars) before a path is built, so no
    present or future caller can route a separator, a dot, or a
    traversal sequence into a filesystem path through this seam."""
    if not isinstance(slug, str) or not _NEWS_SLUG_RE.fullmatch(slug) \
            or len(slug) > 80:
        raise HTTPException(400, "A valid slug is required.")
    base = _NEWS_DIR.resolve()
    target = (base / (slug + ".json")).resolve()
    if target.parent != base:
        raise HTTPException(400, "A valid slug is required.")
    return target


def _news_write_item(item):
    """Atomic write: temp file in the same directory, then
    os.replace — a reader mid-publish sees the old file or the
    new one, never a torn write."""
    _NEWS_DIR.mkdir(parents=True, exist_ok=True)
    item = dict(item)
    # Millisecond resolution: the index orders by (date,
    # updatedAt), and two publishes in the same second must
    # still order by publish order, not by slug accident.
    item["updatedAt"] = datetime.now(timezone.utc).isoformat(
        timespec="milliseconds")
    target = _news_item_path(item["slug"])
    tmp = target.with_name(target.name + ".tmp")
    tmp.write_text(json.dumps(item, indent=1, sort_keys=True),
                   encoding="utf-8")
    os.replace(tmp, target)
    return item


@app.post("/internal/news")
async def internal_news_upsert(request: Request):
    # SENTINEL-NEWS-2026-10-26: the News Desk publish path. The
    # desk calls this when an item is saved, published, or
    # unpublished; the file it writes IS the item's live state.
    # Upsert semantics: a save for a slug the directory already
    # holds keeps the fields the desk did not send (a state-only
    # publish never wipes a body written by an earlier save).
    _news_push_gate(request)
    item = await _news_push_payload(request)
    existing = None
    path = _news_item_path(item["slug"])
    if path.is_file():
        try:
            existing = json.loads(path.read_text(encoding="utf-8"))
        except Exception:
            existing = None
    if isinstance(existing, dict):
        merged = dict(existing)
        merged.update(item)
        item = merged
    # Validation runs on the MERGED item: a state-only push (the
    # desk's publish/unpublish) sends slug + state, and the fields
    # it omits are the ones already on file.
    if "date" not in item:
        raise HTTPException(400, "date is required.")
    if item.get("tag") not in _NEWS_TAGS:
        raise HTTPException(400, "tag is not a Sentinel News tag.")
    # KC Scam Alerts 2026-10-27: a stored scope must stay valid.
    if item.get("scope") and item.get("scope") not in (
            "World", "National", "Kansas City"):
        raise HTTPException(
            400, "scope must be World, National, or Kansas City.")
    if not item.get("title") or not item.get("summary"):
        raise HTTPException(400, "title and summary are required.")
    src = str(item.get("sourceUrl") or "")
    if src and not src.startswith("https://"):
        raise HTTPException(400, "sourceUrl must be https.")
    _was_published = isinstance(existing, dict) and \
        str(existing.get("state") or "") == "published"
    _news_write_item(item)
    # KC-SUBSCRIPTIONS-2026-10-31: on the transition into
    # published, a Kansas City Threat Watch alert goes out to
    # confirmed subscribers (see _kc_maybe_dispatch).
    await _kc_maybe_dispatch(item, _was_published)
    return {"ok": True, "slug": item["slug"], "state": item["state"]}


@app.post("/internal/news-delete")
async def internal_news_delete(request: Request):
    # Same gate; removes the item file outright (the desk's
    # delete). An absent slug is a successful no-op — the desk's
    # state and the directory converge either way.
    _news_push_gate(request)
    try:
        raw = json.loads((await request.body()).decode("utf-8"))
    except Exception:
        raise HTTPException(400, "A JSON body is required.")
    slug = str((raw or {}).get("slug") or "").strip()
    if not _NEWS_SLUG_RE.fullmatch(slug) or len(slug) > 80:
        raise HTTPException(400, "A valid slug is required.")
    try:
        _news_item_path(slug).unlink()
        deleted = True
    except FileNotFoundError:
        deleted = False
    return {"ok": True, "slug": slug, "deleted": deleted}



# ------------------------------------------------------- cyber defcon
# Sentinel Cyber DEFCON 2026-10-27 (DEFCON-RESHAPE-2026-10-27,
# owner order): the former "Sentinel Threat Level", reshaped to
# the 5->1 DEFCON convention. The MATH IS IDENTICAL — same three
# public inputs, same point bands, same score 0-7:
#   KEV points:  CISA KEV additions in the trailing 7 days —
#                >=18 -> 3, 10-17 -> 2, 4-9 -> 1, else 0.
#   News points: Sentinel News Threat Watch + Patch Alert items in
#                the trailing 7 days — >=45 -> 2, 25-44 -> 1, else 0.
#   Feed points: DShield attacking sources today —
#                >=260000 -> 2, >=180000 -> 1, else 0.
# Only the scale direction changed: score 0-1 -> DEFCON 5,
# 2-3 -> 4, 4-5 -> 3, 6 -> 2, 7 -> 1.
_CYBER_DEFCON_NAMES = {5: "ROUTINE", 4: "GUARDED", 3: "ELEVATED",
                       2: "HIGH", 1: "SEVERE"}
# The geopolitical estimate uses the same DEFCON names.
_GEO_DEFCON_NAMES = dict(_CYBER_DEFCON_NAMES)
# GROWTH-2026-11-07 (Lane SITE-A, Item S4-ii): the five DEFCON
# level names in Spanish, for the surfaces ES readers see (the
# badge band in base_es.html). The stored data keeps the
# canonical English names; these are a display translation,
# keyed by level, exactly parallel to the English set.
_CYBER_DEFCON_NAMES_ES = {5: "RUTINA", 4: "VIGILANCIA",
                          3: "ELEVADO", 2: "ALTO", 1: "GRAVE"}
_GEO_DEFCON_NAMES_ES = dict(_CYBER_DEFCON_NAMES_ES)


def _defcon_es(current, names_es):
    """A display copy of a DEFCON current-reading dict with its
    name translated to Spanish, or None when there is no
    reading. The level number is never translated."""
    if not isinstance(current, dict):
        return None
    try:
        level = int(current.get("defcon") or 0)
    except (TypeError, ValueError):
        return None
    name = names_es.get(level)
    if name is None:
        return None
    out = dict(current)
    out["name"] = name
    return out


def _cyber_defcon_path():
    """The persistence file, resolved from DATA_DIR at call time
    so tests can point DATA_DIR at a scratch directory."""
    return DATA_DIR / "cyber_defcon.json"


def _cyber_defcon_score(kev7, tw7, pa7, sources_today):
    """Pure scoring — the formula above, nothing else. Returns
    (score, parts) where parts carries each input's points."""
    try:
        kev7 = int(kev7 or 0)
    except (TypeError, ValueError):
        kev7 = 0
    try:
        news_total = int(tw7 or 0) + int(pa7 or 0)
    except (TypeError, ValueError):
        news_total = 0
    try:
        sources_today = int(sources_today or 0)
    except (TypeError, ValueError):
        sources_today = 0
    kev_points = 3 if kev7 >= 18 else 2 if kev7 >= 10 else \
        1 if kev7 >= 4 else 0
    news_points = 2 if news_total >= 45 else 1 if news_total >= 25 else 0
    feed_points = 2 if sources_today >= 260000 else \
        1 if sources_today >= 180000 else 0
    parts = {"kev_points": kev_points, "news_points": news_points,
             "feed_points": feed_points}
    return kev_points + news_points + feed_points, parts


# Back-compat alias: the scoring bands are unchanged by the reshape.
_threat_level_score = _cyber_defcon_score


def _cyber_defcon_for_score(score):
    """Score -> DEFCON (inverted direction vs the old level)."""
    if score <= 1:
        return 5
    if score <= 3:
        return 4
    if score <= 5:
        return 3
    if score == 6:
        return 2
    return 1


def _convert_legacy_threat_level(data):
    """HISTORY MIGRATION (DEFCON-RESHAPE-2026-10-27): convert a
    legacy threat_level.json payload ({current, history} with
    level 1-5) to the cyber_defcon shape (defcon = 6 - level,
    keeping score/inputs/dates). Returns the converted dict."""
    def conv_current(old):
        if not isinstance(old, dict):
            return None
        try:
            level = int(old.get("level") or 0)
        except (TypeError, ValueError):
            return None
        if level < 1 or level > 5:
            return None
        defcon = 6 - level
        return {"defcon": defcon, "name": _CYBER_DEFCON_NAMES[defcon],
                "score": old.get("score"),
                "parts": old.get("parts") if isinstance(
                    old.get("parts"), dict) else {},
                "inputs": old.get("inputs") if isinstance(
                    old.get("inputs"), dict) else {},
                "computed_at": old.get("computed_at")}
    history = []
    raw_hist = data.get("history") if isinstance(data, dict) else None
    for entry in (raw_hist if isinstance(raw_hist, list) else []):
        if not isinstance(entry, dict):
            continue
        try:
            level = int(entry.get("level") or 0)
        except (TypeError, ValueError):
            continue
        if level < 1 or level > 5 or not entry.get("date"):
            continue
        history.append({"date": entry.get("date"),
                        "defcon": 6 - level,
                        "score": entry.get("score"),
                        "inputs": entry.get("inputs") if isinstance(
                            entry.get("inputs"), dict) else {}})
    current = conv_current(data.get("current")) if isinstance(
        data, dict) else None
    return {"current": current, "history": history}


def _load_cyber_defcon_file(path=None):
    """The persisted {current, history} dict, or an empty shape.
    Never raises — a missing or malformed file is 'no level yet'.
    If cyber_defcon.json is absent but a legacy threat_level.json
    sits beside it, the legacy state is converted and persisted
    as the new file's seed (the old file is left untouched)."""
    path = Path(path) if path else _cyber_defcon_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            current = data.get("current")
            history = data.get("history")
            return {"current": current if isinstance(current, dict)
                    else None,
                    "history": history if isinstance(history, list)
                    else []}
    except Exception:
        pass
    # Migration seed: only when the cyber file itself is absent.
    if not path.exists():
        legacy = path.with_name("threat_level.json")
        try:
            if legacy.is_file():
                data = json.loads(legacy.read_text(encoding="utf-8"))
                if isinstance(data, dict):
                    converted = _convert_legacy_threat_level(data)
                    try:
                        path.parent.mkdir(parents=True, exist_ok=True)
                        tmp = path.with_name(path.name + ".tmp")
                        tmp.write_text(json.dumps(
                            converted, indent=1, sort_keys=True),
                            encoding="utf-8")
                        os.replace(tmp, path)
                    except Exception:
                        pass  # the in-memory conversion still holds
                    return converted
        except Exception:
            pass
    return {"current": None, "history": []}


# SWEEP4-FIX-B (F-M1): DEFCON staleness contract. Both DEFCON
# loops recompute every 15 minutes; a level whose computed_at is
# older than 45 minutes (three missed cycles — the same 45-min
# contract Command's estate-health panel uses,
# ESTATE_HEALTH_STALE_SECONDS) is stale and must be flagged as
# out of date wherever it renders, never presented as current.
_DEFCON_STALE_SECONDS = 45 * 60


def _defcon_stale(cur, now=None):
    """True when a DEFCON current-level dict is stale: its
    computed_at is more than _DEFCON_STALE_SECONDS old. A level
    with no parseable computed_at cannot be shown to be fresh,
    so it is stale too (fail closed). Never raises."""
    if not isinstance(cur, dict):
        return False
    raw = cur.get("computed_at")
    if not raw:
        return True
    try:
        computed = datetime.fromisoformat(
            str(raw).replace("Z", "+00:00"))
        if computed.tzinfo is None:
            computed = computed.replace(tzinfo=timezone.utc)
    except Exception:
        return True
    if now is None:
        now = datetime.now(timezone.utc)
    elif now.tzinfo is None:
        now = now.replace(tzinfo=timezone.utc)
    return (now - computed).total_seconds() > _DEFCON_STALE_SECONDS


def _get_cyber_defcon():
    """Cheap, never-raising getter for templates: the in-memory
    current level, else the file-loaded current, else None."""
    try:
        cur = store.get("cyber_defcon")
        if isinstance(cur, dict) and cur.get("defcon"):
            return cur
        return _load_cyber_defcon_file()["current"]
    except Exception:
        return None


def _get_cyber_history():
    try:
        return _load_cyber_defcon_file()["history"]
    except Exception:
        return []


def _chicago_today():
    return datetime.now(timezone.utc).astimezone(_CHICAGO_TZ).date()


def _compute_cyber_defcon(path=None):
    """Compute the current Cyber DEFCON from the live stores,
    persist it (atomic tmp+rename, today's snapshot upserted into
    a history trimmed to the last 30 days), and set
    store["cyber_defcon"]. When KEV has not landed (status not
    ok) an existing current level is kept unchanged; with none,
    returns None — the badge shows 'being computed' honestly
    until the first compute."""
    path = Path(path) if path else _cyber_defcon_path()
    existing = _load_cyber_defcon_file(path)
    previous = store.get("cyber_defcon")
    if not (isinstance(previous, dict) and previous.get("defcon")):
        previous = existing["current"]
    kev = store.get("kev") or {}
    if not isinstance(kev, dict) or kev.get("status") != "ok":
        if previous:
            store["cyber_defcon"] = previous
            return previous
        return None
    today = _chicago_today()
    start_ord = today.toordinal() - 6
    tw7 = pa7 = 0
    for item in _load_news():
        try:
            day = datetime.strptime(
                str(item.get("date") or ""), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        if not (start_ord <= day.toordinal() <= today.toordinal()):
            continue
        if item.get("tag") == "Threat Watch":
            tw7 += 1
        elif item.get("tag") == "Patch Alert":
            pa7 += 1
    try:
        sources_today = int(
            (store.get("threat") or {}).get("sources_today") or 0)
    except (TypeError, ValueError):
        sources_today = 0
    try:
        kev7 = int(kev.get("added_7d") or 0)
    except (TypeError, ValueError):
        kev7 = 0
    score, parts = _cyber_defcon_score(kev7, tw7, pa7, sources_today)
    defcon = _cyber_defcon_for_score(score)
    inputs = {"kev_added_7d": kev7, "news_threat_watch_7d": tw7,
              "news_patch_alert_7d": pa7,
              "dshield_sources_today": sources_today}
    current = {"defcon": defcon, "name": _CYBER_DEFCON_NAMES[defcon],
               "score": score, "parts": parts, "inputs": inputs,
               "computed_at": _utcnow()}
    date_str = today.isoformat()
    cutoff_ord = today.toordinal() - 29
    history = []
    for entry in existing["history"]:
        if not isinstance(entry, dict):
            continue
        try:
            d_ord = datetime.strptime(
                str(entry.get("date") or ""), "%Y-%m-%d").date().toordinal()
        except (TypeError, ValueError):
            continue
        if d_ord >= cutoff_ord and entry.get("date") != date_str:
            history.append(entry)
    history.append({"date": date_str, "defcon": defcon, "score": score,
                    "inputs": inputs})
    history.sort(key=lambda e: str(e.get("date") or ""))
    history = history[-30:]
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps({"current": current,
                                   "history": history},
                                  indent=1, sort_keys=True),
                       encoding="utf-8")
        os.replace(tmp, path)
    except Exception as e:
        log.warning("cyber defcon persist failed: %s",
                    type(e).__name__)
    store["cyber_defcon"] = current
    # EXPANSION-2026-11-03 (item 6): retain the day's reading in
    # the append-only KC Cyber Weather archive (never trimmed).
    _kc_weather_archive_record("cyber", date_str, defcon)
    return current


async def _cyber_defcon_loop():
    """Cyber DEFCON compute every 15 minutes (DEFCON-CADENCE-
    2026-10-30, owner order: hourly until 2026-10-30, now every
    15 minutes; the formula is unchanged — schedule only). The
    first run waits ~25s so the KEV/threat feeds have a chance
    to land. _compute_cyber_defcon keeps the previous level when
    KEV is unavailable, so an early run with no KEV yet costs
    nothing."""
    await asyncio.sleep(25)
    while True:
        try:
            _compute_cyber_defcon()
        except Exception:
            log.exception("cyber defcon compute failed")
        await asyncio.sleep(15 * 60)


# ------------------------------------------- geopolitical defcon
# Geopolitical DEFCON estimate 2026-10-27 (DEFCON-RESHAPE-
# 2026-10-27, owner order): an OPEN-SOURCE ESTIMATE of the
# United States geopolitical DEFCON level — the actual level is
# classified. Five signal families feed a pressure score; a
# candidate level is only ever produced by multi-signal
# triangulation (no single feed can move this level alone), and
# inertia (consecutive-evaluation confirmation) keeps the level
# from jittering on one-off spikes.
WAR_CLASS = ("war", "airstrike", "air strike", "missile strike",
             "offensive", "invasion", "ceasefire", "front line",
             "frontline", "shelling", "bombardment", "drone strike",
             "military operation", "armed conflict", "warzone",
             "war zone",
             # DEFCON-CALIBRATION-2026-10-27: the first live
             # evaluation undercounted this era's headline vocabulary
             # (a US "strike on" a vessel, a named "conflict", a
             # "bombing" campaign read as zero). Era-realistic terms
             # added; every backtest anchor re-verified after.
             "strike on", "strikes on", "struck", "conflict",
             "bombing", "missile", "drone attack", "warfare",
             "hostilities")
POSTURE_CLASS = ("u.s. strike", "us strike", "u.s. troops",
                 "us troops", "u.s. military", "us military",
                 "pentagon", "nato", "carrier strike",
                 "carrier group", "troop deployment",
                 "deployment of u.s", "deployment of us",
                 "u.s. base", "us base", "u.s. forces", "us forces",
                 "american forces", "u.s. warship", "us warship",
                 "military aid", "weapons package")
NUCLEAR_CLASS = ("nuclear", "warhead", "icbm", "atomic weapon",
                 "ballistic missile", "nuclear threat",
                 "nuclear deterrent", "strategic forces")
CONFRONTATION_CLASS = ("naval blockade", "blockade of",
                       "quarantine", "shot down a u.s",
                       "shot down a us", "shot down an american",
                       "airborne alert", "strategic bombers",
                       "nuclear forces on alert",
                       "forces on high alert", "direct clash",
                       "clash between u.s. and",
                       "clash between us and", "exchange of fire")
IMMINENT_CLASS = ("nuclear strike launched",
                  "nuclear attack underway", "nuclear detonation",
                  "nuclear exchange", "missiles launched at",
                  "first nuclear strike", "nuclear weapon used",
                  "nuclear weapons used")

_DOOMSDAY_CLOCK_URL = "https://thebulletin.org/doomsday-clock/"
# Cold seed for the Doomsday Clock: 85 seconds — fetched live
# from the Bulletin on 2026-10-27 during design of this engine.
_DOOMSDAY_COLD_SEED = 85
_GDELT_URL = ("https://api.gdeltproject.org/api/v2/doc/doc?"
              "query=%28war%20OR%20missile%20OR%20airstrike%20OR"
              "%20offensive%29&mode=timelinevolinfo&timespan=7d"
              "&format=json")


def _geo_defcon_path():
    return DATA_DIR / "geo_defcon.json"


def _count_class(texts, keywords):
    """Distinct items with at least one keyword hit (lowercase
    substring scan)."""
    n = 0
    for text in texts:
        low = str(text or "").lower()
        if any(kw in low for kw in keywords):
            n += 1
    return n


def _has_class(texts, keywords):
    return any(any(kw in str(t or "").lower() for kw in keywords)
               for t in texts)


def _band_a(count):
    return 3 if count >= 5 else 2 if count >= 3 else \
        1 if count >= 1 else 0


def _band_b(count):
    return 3 if count >= 6 else 2 if count >= 3 else \
        1 if count >= 1 else 0


def _band_c(count):
    return 3 if count >= 4 else 2 if count >= 2 else \
        1 if count >= 1 else 0


def _doomsday_score(seconds):
    """Doomsday Clock band: <=90s -> 2, 91-120s -> 1, >120s -> 0.
    Family D counts as an ELEVATED family iff its score == 2:
    at its closest-ever settings the Bulletin board is itself an
    elevated civil-advisory signal."""
    if seconds is None:
        return 0
    return 2 if seconds <= 90 else 1 if seconds <= 120 else 0


def _parse_doomsday_clock(text):
    """First 'NN seconds to midnight' match in Bulletin page
    text, or None."""
    if not text:
        return None
    m = re.search(r"(\d+)\s*seconds to midnight", str(text))
    if not m:
        return None
    try:
        return int(m.group(1))
    except (TypeError, ValueError):
        return None


def _gdelt_score_from_ratio(ratio):
    if ratio is None:
        return None
    return 2 if ratio >= 1.5 else 1 if ratio >= 1.2 else 0


def _gdelt_parse(payload):
    """GDELT timelinevolinfo payload -> (score, ratio). Any
    malformed shape is (None, None): E is opportunistic only."""
    try:
        points = payload.get("timeline") if isinstance(
            payload, dict) else None
        values = []
        for point in (points or []):
            if isinstance(point, dict):
                values.append(float(point.get("value") or 0))
        if not values:
            return None, None
        mean = sum(values) / len(values)
        if mean <= 0:
            return None, None
        ratio = values[-1] / mean
        return _gdelt_score_from_ratio(ratio), ratio
    except (TypeError, ValueError):
        return None, None


def _geo_pressure(families):
    total = 0
    for key in ("A", "B", "C", "D"):
        try:
            total += int(families.get(key) or 0)
        except (TypeError, ValueError):
            pass
    # E is opportunistic: a single-source volume metric informs
    # pressure but can never concur in a triangulation, so it is
    # excluded from the elevated set (see _geo_elevated) even
    # though its points count toward pressure when available.
    try:
        total += int(families.get("E") or 0)
    except (TypeError, ValueError):
        pass
    return total


def _geo_elevated(families):
    out = []
    for key in ("A", "B", "C"):
        try:
            if int(families.get(key) or 0) >= 2:
                out.append(key)
        except (TypeError, ValueError):
            pass
    try:
        if int(families.get("D") or 0) == 2:
            out.append("D")
    except (TypeError, ValueError):
        pass
    return out


def _geo_candidate(families, confrontation=False, imminent=False):
    """Pure candidate rule — tests drive this with synthetic
    family scores + flags. families: {A,B,C,D,E} scores (E may
    be None). Triangulation: the severe levels require BOTH high
    pressure AND at least three elevated families AND a flag;
    DEFCON 3 requires pressure >= 4 AND at least two elevated
    families, so no single family can move the level alone.
    DEFCON-CALIBRATION-2026-10-27: the bar was >= 5 at first
    ship; the first LIVE evaluation (real corpus: A2 B0 C0 D2,
    pressure 4, families {A, D} concurring) landed 4, while the
    owner's calibration anchor for exactly this era profile is 3
    (major ongoing war, nuclear-armed power, closest-ever Clock).
    The >= 5 bar double-charged the anchor family: D's 2 points
    are already the price of elevation. Bar set to >= 4; ALL
    backtest anchors re-verified against the new bar in tests
    (1962->2, 1973->3, 9/11->3, today->3, peacetime->5,
    single-family A3 still caps at 4)."""
    pressure = _geo_pressure(families)
    elevated = _geo_elevated(families)
    if imminent and pressure >= 9 and len(elevated) >= 3:
        return 1
    if confrontation and pressure >= 7 and len(elevated) >= 3:
        return 2
    if pressure >= 4 and len(elevated) >= 2:
        return 3
    if pressure >= 3:
        return 4
    return 5


def _geo_required_confirmations(candidate):
    """Inertia: moves to DEFCON 2 or 1 need 3 consecutive
    evaluations; any other move needs 2."""
    return 3 if candidate <= 2 else 2


def _load_geo_defcon_file(path=None):
    """The persisted geo state {current, pending, history,
    changes, clock_seconds}, or an empty shape. Never raises."""
    path = Path(path) if path else _geo_defcon_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict):
            def _dict_or_none(v):
                return v if isinstance(v, dict) else None
            def _list_or_empty(v):
                return v if isinstance(v, list) else []
            clock = data.get("clock_seconds")
            try:
                clock = int(clock) if clock is not None else None
            except (TypeError, ValueError):
                clock = None
            return {"current": _dict_or_none(data.get("current")),
                    "pending": _dict_or_none(data.get("pending")),
                    "history": _list_or_empty(data.get("history")),
                    "changes": _list_or_empty(data.get("changes")),
                    "clock_seconds": clock}
    except Exception:
        pass
    return {"current": None, "pending": None, "history": [],
            "changes": [], "clock_seconds": None}


def _get_geo_defcon():
    try:
        cur = store.get("geo_defcon")
        if isinstance(cur, dict) and cur.get("defcon"):
            return cur
        return _load_geo_defcon_file()["current"]
    except Exception:
        return None


def _get_geo_history():
    try:
        return _load_geo_defcon_file()["history"]
    except Exception:
        return []


# --------------------------------- KC Cyber Weather history archive (item 6)
# EXPANSION-2026-11-03 (item 6, owner order): the KC Cyber Weather
# readings (the dual DEFCON daily snapshots) were retained only as
# a rolling 30-day window inside cyber_defcon.json/geo_defcon.json
# — older readings were silently dropped. This archive is the
# permanent record: an append-only JSONL store at
# DATA_DIR/kc_weather_history.jsonl, one line per (date, engine)
# reading, written by both DEFCON compute loops on every compute
# (a later line for the same date+engine supersedes an earlier
# one — the day's final reading is the day's record — but lines
# are never edited or deleted). Backfill is honest: the reader
# seeds any (date, engine) the rolling histories still hold that
# the archive lacks, and NOTHING older is invented — the series
# starts on the first date a genuine reading exists (2026-10-27,
# the DEFCON reshape day) and the page labels that start date.
_KC_WEATHER_ARCHIVE_NAME = "kc_weather_history.jsonl"
_KC_WEATHER_ENGINES = ("cyber", "geo")


def _kc_weather_archive_path():
    """Resolved from DATA_DIR at call time, like _cyber_defcon_path,
    so tests can point DATA_DIR at a scratch directory."""
    return DATA_DIR / _KC_WEATHER_ARCHIVE_NAME


_kc_weather_archive_cache = {"key": None, "entries": None}


def _kc_weather_archive_read(path=None):
    """All archive entries as {(engine, date): entry}, later lines
    winning. Never raises — a missing/malformed store is empty.
    PERF-SWEEP-2026-11-13 (S-1): cached on the archive's
    (path, mtime, size) fingerprint, the _availability_summary
    pattern — the file is append-only, so an unchanged fingerprint
    means unchanged entries, and the public history pages stop
    re-parsing the whole archive on every hit. Any append (a new
    reading, a backfill seed) moves mtime/size and invalidates
    immediately. Callers must not mutate the returned dict."""
    path = Path(path) if path else _kc_weather_archive_path()
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size)
    except Exception:
        key = None
    if key is not None and _kc_weather_archive_cache["key"] == key:
        return _kc_weather_archive_cache["entries"]
    out = _kc_weather_archive_read_compute(path)
    if key is not None:
        _kc_weather_archive_cache["key"] = key
        _kc_weather_archive_cache["entries"] = out
    return out


def _kc_weather_archive_read_compute(path):
    out = {}
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return out
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
            engine = str(e.get("engine") or "")
            date = str(e.get("date") or "")
            defcon = int(e.get("defcon"))
        except Exception:
            continue
        if engine not in _KC_WEATHER_ENGINES:
            continue
        if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
            continue
        if defcon < 1 or defcon > 5:
            continue
        out[(engine, date)] = {"engine": engine, "date": date,
                               "defcon": defcon,
                               "name": _CYBER_DEFCON_NAMES[defcon]}
    return out


def _kc_weather_archive_record(engine, date_str, defcon, path=None):
    """Append one reading line (append-only; never rewrites).
    Called by both DEFCON computes with the day's snapshot.
    Never raises — archiving must not break a compute."""
    try:
        defcon = int(defcon)
    except (TypeError, ValueError):
        return
    if engine not in _KC_WEATHER_ENGINES or defcon < 1 or defcon > 5:
        return
    if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", str(date_str or "")):
        return
    path = Path(path) if path else _kc_weather_archive_path()
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        line = json.dumps({"engine": engine, "date": str(date_str),
                           "defcon": defcon,
                           "recorded_at": _utcnow()},
                          sort_keys=True)
        with open(path, "a", encoding="utf-8") as f:
            f.write(line + "\n")
    except Exception as e:
        log.warning("kc weather archive append failed: %s",
                    type(e).__name__)


def _kc_weather_history(path=None):
    """The merged daily series for the history chart: one row per
    date with both engines' readings (either may be absent on a
    given date), oldest first, plus the true first-reading date.
    Seeds the archive from the rolling DEFCON histories for any
    (date, engine) not yet archived — the only backfill, taken
    from data that genuinely exists. Never raises."""
    path = Path(path) if path else _kc_weather_archive_path()
    try:
        entries = _kc_weather_archive_read(path)
        # Honest backfill from the rolling histories still on disk.
        seed = []
        for engine, hist in (("cyber", _get_cyber_history()),
                             ("geo", _get_geo_history())):
            for entry in (hist if isinstance(hist, list) else []):
                if not isinstance(entry, dict):
                    continue
                date = str(entry.get("date") or "")
                if (engine, date) in entries:
                    continue
                try:
                    defcon = int(entry.get("defcon"))
                except (TypeError, ValueError):
                    continue
                if not re.fullmatch(r"\d{4}-\d{2}-\d{2}", date):
                    continue
                if defcon < 1 or defcon > 5:
                    continue
                seed.append({"engine": engine, "date": date,
                             "defcon": defcon,
                             "name": _CYBER_DEFCON_NAMES[defcon]})
        for entry in seed:
            _kc_weather_archive_record(entry["engine"], entry["date"],
                                       entry["defcon"], path)
            entries[(entry["engine"], entry["date"])] = entry
        by_date = {}
        for (engine, date), entry in entries.items():
            row = by_date.setdefault(date, {"date": date})
            row[engine] = entry["defcon"]
            row[engine + "_name"] = entry["name"]
        rows = [by_date[d] for d in sorted(by_date)]
        for row in rows:
            try:
                day = datetime.strptime(row["date"], "%Y-%m-%d").date()
                row["date_long"] = "%s %d, %d" % (
                    day.strftime("%B"), day.day, day.year)
            except (TypeError, ValueError):
                row["date_long"] = row["date"]
        return {"rows": rows,
                "since": rows[0]["date"] if rows else None,
                "since_long": rows[0]["date_long"] if rows else None}
    except Exception:
        return {"rows": [], "since": None, "since_long": None}


def _kc_weather_chart_svg(rows, width=720, height=230):
    """Server-rendered SVG line chart of the archived readings —
    hand-rolled (the site's discipline: no third-party JS chart
    libraries, strict CSP, no inline scripts). Only integers and
    app constants reach the markup: dates are validated
    YYYY-MM-DD by the archive reader and levels are ints 1..5.
    DEFCON 1 (most severe) plots at the TOP so a rising line is a
    worsening picture. Returns "" when there is nothing to chart."""
    rows = [r for r in (rows or [])
            if isinstance(r, dict) and r.get("date")]
    if not rows:
        return ""
    pad_l, pad_r, pad_t, pad_b = 34, 12, 14, 26
    plot_w = width - pad_l - pad_r
    plot_h = height - pad_t - pad_b

    def x(i):
        if len(rows) == 1:
            return pad_l + plot_w / 2.0
        return pad_l + plot_w * i / float(len(rows) - 1)

    def y(defcon):
        # defcon 5 (ROUTINE) at the bottom, 1 (SEVERE) at the top.
        return pad_t + plot_h * (defcon - 1) / 4.0

    parts = ['<svg viewBox="0 0 %d %d" role="img" '
             'aria-label="KC Cyber Weather readings over time" '
             'style="max-width:100%%;height:auto;display:block">'
             % (width, height)]
    # Gridlines + level labels (5..1 top-to-bottom is 1..5 severe-first:
    # y() already maps 1 to the top).
    for lvl in range(1, 6):
        gy = y(lvl)
        parts.append(
            '<line x1="%d" y1="%.1f" x2="%d" y2="%.1f" '
            'stroke="rgba(0,230,118,.16)" stroke-width="1"/>'
            % (pad_l, gy, width - pad_r, gy))
        parts.append(
            '<text x="%d" y="%.1f" fill="#9db8a4" font-size="11" '
            'text-anchor="end">%d</text>' % (pad_l - 6, gy + 4, lvl))
    # Date labels: first, middle, last (validated date strings).
    label_idx = sorted(set([0, len(rows) // 2, len(rows) - 1]))
    for i in label_idx:
        parts.append(
            '<text x="%.1f" y="%d" fill="#9db8a4" font-size="11" '
            'text-anchor="middle">%s</text>'
            % (x(i), height - 6, rows[i]["date"][5:]))
    for engine, color in (("cyber", "#00e676"), ("geo", "#f2f7f2")):
        pts = [(x(i), y(r[engine])) for i, r in enumerate(rows)
               if isinstance(r.get(engine), int)]
        if len(pts) >= 2:
            parts.append(
                '<polyline fill="none" stroke="%s" stroke-width="2" '
                'points="%s"/>' % (color, " ".join(
                    "%.1f,%.1f" % p for p in pts)))
        for px, py in pts:
            parts.append(
                '<circle cx="%.1f" cy="%.1f" r="3.5" fill="%s"/>'
                % (px, py, color))
    parts.append("</svg>")
    return "".join(parts)


def _get_geo_changes():
    try:
        return _load_geo_defcon_file()["changes"]
    except Exception:
        return []


def _get_geo_pending():
    try:
        return _load_geo_defcon_file()["pending"]
    except Exception:
        return None


def _geo_corpora():
    """(geo_titles, news_texts) for one evaluation. Geo items are
    store["geo"]["items"] titles; the news corpus is published
    Sentinel News items dated in the trailing 7 days, as
    title + summary text (one item = one counting unit)."""
    geo_titles = []
    geo = store.get("geo") or {}
    if isinstance(geo, dict):
        for item in (geo.get("items") or []):
            if isinstance(item, dict):
                geo_titles.append(str(item.get("title") or ""))
    today = _chicago_today()
    start_ord = today.toordinal() - 6
    news_texts = []
    for item in _load_news():
        try:
            day = datetime.strptime(
                str(item.get("date") or ""), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        if not (start_ord <= day.toordinal() <= today.toordinal()):
            continue
        news_texts.append(str(item.get("title") or "") + " " +
                          str(item.get("summary") or ""))
    return geo_titles, news_texts


def _compute_geo_defcon(path=None, clock_seconds=None,
                        clock_source=None, gdelt_score=None,
                        gdelt_ratio=None, gdelt_status=None):
    """One geopolitical evaluation (sync core; the live wrapper
    fetches the clock + GDELT first and passes them in).

    clock_seconds=None means 'no live clock this run': the last
    good persisted seconds are used, or the cold seed when no
    state file exists yet — the source is then 'last-known'.
    gdelt_status defaults to 'unavailable' with score None: E
    contributes 0 and never counts as an elevated family.

    Empty corpora: with no current, returns None (pending — no
    invented level); with a current, keeps it and its timestamp.
    """
    path = Path(path) if path else _geo_defcon_path()
    state = _load_geo_defcon_file(path)
    previous = store.get("geo_defcon")
    if not (isinstance(previous, dict) and previous.get("defcon")):
        previous = state["current"]
    geo_titles, news_texts = _geo_corpora()
    if not geo_titles and not news_texts:
        if previous:
            store["geo_defcon"] = previous
            return previous
        return None
    # Clock: live value persists as the new last-good.
    if clock_seconds is not None:
        try:
            clock_seconds = int(clock_seconds)
        except (TypeError, ValueError):
            clock_seconds = None
    if clock_seconds is not None:
        clock_source = clock_source or "live"
        last_clock = clock_seconds
    else:
        last_clock = state["clock_seconds"]
        if last_clock is None:
            last_clock = _DOOMSDAY_COLD_SEED
        clock_seconds = last_clock
        clock_source = "last-known"
    if gdelt_status is None:
        gdelt_status = "ok" if gdelt_score is not None \
            else "unavailable"
    if gdelt_status != "ok":
        gdelt_score = None
        gdelt_ratio = None
    combined = list(geo_titles) + list(news_texts)
    counts = {"A": _count_class(geo_titles, WAR_CLASS),
              "B": _count_class(combined, POSTURE_CLASS),
              "C": _count_class(combined, NUCLEAR_CLASS)}
    families = {"A": _band_a(counts["A"]),
                "B": _band_b(counts["B"]),
                "C": _band_c(counts["C"]),
                "D": _doomsday_score(clock_seconds),
                "E": gdelt_score}
    flags = {"confrontation": _has_class(combined,
                                         CONFRONTATION_CLASS),
             "imminent": _has_class(combined, IMMINENT_CLASS)}
    pressure = _geo_pressure(families)
    elevated = _geo_elevated(families)
    candidate = _geo_candidate(families, flags["confrontation"],
                               flags["imminent"])
    inputs = {"geo_items": len(geo_titles),
              "news_items_7d": len(news_texts),
              "counts": counts,
              "clock_seconds": clock_seconds,
              "clock_source": clock_source,
              "gdelt": gdelt_status,
              "gdelt_ratio": gdelt_ratio,
              "gdelt_score": gdelt_score}
    now_str = _utcnow()
    changes = list(state["changes"])
    pending = state["pending"]
    applied = False
    if previous is None:
        # First-ever compute applies immediately — no dwell.
        current_defcon = candidate
        pending = None
        applied = True
    elif candidate == previous.get("defcon"):
        current_defcon = candidate
        pending = None
    else:
        if isinstance(pending, dict) and \
                pending.get("defcon") == candidate:
            try:
                count = int(pending.get("count") or 0) + 1
            except (TypeError, ValueError):
                count = 1
        else:
            count = 1
        pending = {"defcon": candidate, "count": count}
        if count >= _geo_required_confirmations(candidate):
            changes.append({
                "ts": now_str, "from": previous.get("defcon"),
                "to": candidate, "pressure": pressure,
                "families": families, "elevated": elevated,
                "flags": flags, "inputs": inputs})
            current_defcon = candidate
            pending = None
            applied = True
        else:
            current_defcon = previous.get("defcon")
    if previous is not None and not applied and \
            current_defcon == previous.get("defcon") and \
            pending is not None:
        # A pending move does not move the level: the standing
        # current (and its supporting inputs) stays exactly as
        # last applied/computed until the move confirms.
        current = previous
    else:
        current = {"defcon": current_defcon,
                   "name": _GEO_DEFCON_NAMES[current_defcon],
                   "pressure": pressure, "families": families,
                   "elevated": elevated, "flags": flags,
                   "inputs": inputs,
                   "clock_seconds": clock_seconds,
                   "clock_source": clock_source,
                   "gdelt": gdelt_status,
                   "computed_at": now_str}
    today = _chicago_today()
    date_str = today.isoformat()
    cutoff_ord = today.toordinal() - 29
    history = []
    for entry in state["history"]:
        if not isinstance(entry, dict):
            continue
        try:
            d_ord = datetime.strptime(
                str(entry.get("date") or ""), "%Y-%m-%d").date().toordinal()
        except (TypeError, ValueError):
            continue
        if d_ord >= cutoff_ord and entry.get("date") != date_str:
            history.append(entry)
    history.append({"date": date_str, "defcon": current["defcon"],
                    "pressure": current.get("pressure"),
                    "inputs": current.get("inputs") or {}})
    history.sort(key=lambda e: str(e.get("date") or ""))
    history = history[-30:]
    new_state = {"current": current, "pending": pending,
                 "history": history, "changes": changes,
                 "clock_seconds": last_clock}
    try:
        path.parent.mkdir(parents=True, exist_ok=True)
        tmp = path.with_name(path.name + ".tmp")
        tmp.write_text(json.dumps(new_state, indent=1,
                                  sort_keys=True),
                       encoding="utf-8")
        os.replace(tmp, path)
    except Exception as e:
        log.warning("geo defcon persist failed: %s",
                    type(e).__name__)
    store["geo_defcon"] = current
    # EXPANSION-2026-11-03 (item 6): retain the day's reading in
    # the append-only KC Cyber Weather archive (never trimmed).
    _kc_weather_archive_record("geo", date_str, current["defcon"])
    return current


async def _fetch_doomsday_seconds():
    """Live Doomsday Clock seconds, or None on any failure (the
    caller falls back to the last-known persisted value)."""
    try:
        timeout = config["feeds"]["request_timeout_seconds"]
    except Exception:
        timeout = 20
    try:
        async with httpx.AsyncClient(timeout=min(timeout, 15)) \
                as client:
            resp = await client.get(_DOOMSDAY_CLOCK_URL)
            resp.raise_for_status()
            return _parse_doomsday_clock(resp.text)
    except Exception:
        return None


async def _fetch_gdelt():
    """One GDELT timeline call -> (score, ratio, status). ANY
    failure is 'unavailable': E is opportunistic, and this
    estate's IP currently sits in GDELT's rate-limit pool, so
    unavailability is the expected steady state, not an error
    worth surfacing as one."""
    try:
        timeout = config["feeds"]["request_timeout_seconds"]
    except Exception:
        timeout = 20
    try:
        async with httpx.AsyncClient(timeout=min(timeout, 15)) \
                as client:
            resp = await client.get(_GDELT_URL)
            resp.raise_for_status()
            score, ratio = _gdelt_parse(resp.json())
            if score is None:
                return None, None, "unavailable"
            return score, ratio, "ok"
    except Exception:
        return None, None, "unavailable"


async def _compute_geo_defcon_live():
    clock = await _fetch_doomsday_seconds()
    g_score, g_ratio, g_status = await _fetch_gdelt()
    if clock is not None:
        return _compute_geo_defcon(
            clock_seconds=clock, clock_source="live",
            gdelt_score=g_score, gdelt_ratio=g_ratio,
            gdelt_status=g_status)
    return _compute_geo_defcon(
        gdelt_score=g_score, gdelt_ratio=g_ratio,
        gdelt_status=g_status)


async def _geo_defcon_loop():
    """Geopolitical evaluation every 15 minutes (DEFCON-
    CADENCE-2026-10-30, owner order: hourly until 2026-10-30,
    now every 15 minutes; the candidate rules, triangulation,
    and consecutive-evaluation confirmation counts are
    unchanged — schedule only). The first run waits ~35s
    (staggered after the Cyber DEFCON loop's ~25s) so the geo
    feed has a chance to land."""
    await asyncio.sleep(35)
    while True:
        try:
            await _compute_geo_defcon_live()
        except Exception:
            log.exception("geo defcon compute failed")
        await asyncio.sleep(15 * 60)


# ------------------------------------------------------- kc scam alerts
def _kc_scam_alerts():
    """KC Scam Alerts 2026-10-27: published Sentinel News items
    scoped to Kansas City with the Threat Watch tag — nothing
    else. Drafts never reach _load_news, so they can never leak
    here; a KC Patch Alert and a National Threat Watch are both
    deliberately excluded."""
    return [i for i in _load_news()
            if i.get("scope") == "Kansas City"
            and i.get("tag") == "Threat Watch"]


SCAM_OF_WEEK_PREFIX = "Scam of the Week:"


def _scam_of_week_archive():
    """EXPANSION-2026-11-03 (item 4): the Scam of the Week archive
    — published Sentinel News items whose headline carries the
    series prefix the weekly tool files under (see
    scam_of_the_week.py: headline "Scam of the Week: …", desk tag
    Threat Watch). The tool files DRAFTS only; the owner publishes
    from the News Desk himself. _load_news returns published items
    only, so a draft can never appear here, and an item the owner
    has not published is simply absent — the archive's empty state
    is the honest state until the first column is published."""
    return [i for i in _load_news()
            if str(i.get("title") or "").startswith(SCAM_OF_WEEK_PREFIX)]


# FEATURE-WAVE-2026-11-09 (Item 20): the scam archive index —
# every published Scam of the Week column classified into a
# six-type taxonomy DERIVED FROM THE COLUMN'S OWN CONTENT
# (title weighted over summary over body text; keyword rules
# below, in code, deterministic). A column that fits no type
# is "other" — the fit is never forced. The source is
# _scam_of_week_archive(), which reads _load_news() —
# published items only — so a draft (the W45 draft included)
# can never reach the index: derivation from the published
# store is the whole upkeep, there is no manual list.
_SCAM_TYPES = [
    {"slug": "tech-support", "name": "Tech support",
     "name_lc": "tech support",
     "blurb": "A warning, a voice that sounds official, and "
              "one request they all end with: let us connect "
              "to your computer.",
     "es_name": "Soporte técnico", "es_name_lc": "soporte técnico",
     "es_blurb": "Una advertencia, una voz que suena oficial, "
                 "y una petición en la que todas terminan: "
                 "déjanos conectarnos a tu computadora."},
    {"slug": "gift-card", "name": "Gift card",
     "name_lc": "gift card",
     "blurb": "The payment ask that gives the whole thing "
              "away: buy gift cards and read out the codes.",
     "es_name": "Tarjetas de regalo",
     "es_name_lc": "tarjetas de regalo",
     "es_blurb": "La petición de pago que lo delata todo: "
                 "comprar tarjetas de regalo y dictar los "
                 "códigos."},
    {"slug": "invoice-ach", "name": "Invoice & ACH",
     "name_lc": "invoice and ACH",
     "blurb": "Fake invoices, changed bank details, and "
              "payment instructions that route money to the "
              "wrong account.",
     "es_name": "Facturas y ACH",
     "es_name_lc": "facturas y ACH",
     "es_blurb": "Facturas falsas, datos bancarios cambiados "
                 "e instrucciones de pago que envían el dinero "
                 "a la cuenta equivocada."},
    {"slug": "phishing", "name": "Phishing",
     "name_lc": "phishing",
     "blurb": "Messages built to look like a real sender, "
              "carrying a link or a page that harvests "
              "sign-ins.",
     "es_name": "Phishing", "es_name_lc": "phishing",
     "es_blurb": "Mensajes construidos para parecer un "
                 "remitente real, con un enlace o una página "
                 "que cosecha inicios de sesión."},
    {"slug": "crypto", "name": "Crypto", "name_lc": "crypto",
     "blurb": "Wallets, seed phrases, and investment stories "
              "that end with money moved beyond recall.",
     "es_name": "Cripto", "es_name_lc": "cripto",
     "es_blurb": "Billeteras, frases semilla e historias de "
                 "inversión que terminan con dinero movido "
                 "sin vuelta atrás."},
    {"slug": "other", "name": "Other", "name_lc": "other",
     "blurb": "Published columns whose pattern does not sit "
              "on any other shelf — the index never forces "
              "a fit.",
     "es_name": "Otros", "es_name_lc": "otros",
     "es_blurb": "Columnas publicadas cuyo patrón no encaja "
                 "en ningún otro estante — el índice nunca "
                 "fuerza un encaje."},
]

# Keyword rules per type, checked in the column's own words.
# Tie-break order is the tuple order (the most specific
# payment ask first); a type scores only on distinct keywords
# present, weighted title 3 / summary 2 / body 1.
_SCAM_TYPE_RULES = (
    ("gift-card", ("gift card", "gift-card")),
    ("tech-support", ("tech support", "remote access",
                      "anydesk", "teamviewer", "pop-up", "popup",
                      "virus warning", "computer is infected",
                      "microsoft support", "apple support")),
    ("invoice-ach", ("invoice", "ach", "wire transfer",
                     "wire fraud", "bank details",
                     "bank account", "payment instructions",
                     "direct deposit", "vendor email")),
    ("crypto", ("crypto", "bitcoin", "seed phrase", "wallet")),
    ("phishing", ("phish", "credential", "spoofed",
                  "look-alike", "lookalike", "fake login",
                  "sign-in page", "password reset",
                  "email account")),
)


def _scam_kw_re(kw):
    return re.compile(r"(?<![a-z0-9])" + re.escape(kw) +
                      r"(?![a-z0-9])")


def _scam_type_of(item):
    """The taxonomy slug for one published column, derived
    from its own title/summary/body. Deterministic: the same
    column always lands on the same shelf."""
    fields = ((str(item.get("title") or "").lower(), 3),
              (str(item.get("summary") or "").lower(), 2),
              (str(item.get("body_text") or "").lower(), 1))
    best_slug, best_score = "other", 0
    for slug, keywords in _SCAM_TYPE_RULES:
        score = 0
        for kw in keywords:
            pat = _scam_kw_re(kw)
            for text, weight in fields:
                if pat.search(text):
                    score += weight
        if score > best_score:
            best_slug, best_score = slug, score
    return best_slug


def _scam_archive_view(lang="en"):
    """(type_views, total) for the archive index + type
    pages: the six types in taxonomy order, each carrying its
    published columns newest-first (the store's own order).
    Language honesty: the columns are English — the view only
    localizes the shelf names, never the columns."""
    by_slug = {t["slug"]: [] for t in _SCAM_TYPES}
    total = 0
    for item in _scam_of_week_archive():
        by_slug[_scam_type_of(item)].append(item)
        total += 1
    views = []
    for t in _SCAM_TYPES:
        items = by_slug[t["slug"]]
        if lang == "es":
            views.append({"slug": t["slug"], "name": t["es_name"],
                          "name_lc": t["es_name_lc"],
                          "blurb": t["es_blurb"],
                          "count": len(items), "items": items})
        else:
            views.append({"slug": t["slug"], "name": t["name"],
                          "name_lc": t["name_lc"],
                          "blurb": t["blurb"],
                          "count": len(items), "items": items})
    return views, total


def _kc_news_headlines(exclude_slugs=(), limit=5):
    """ADDITIONS-2026-10-31: other published Sentinel News items
    scoped to Kansas City — the store's own scope field is the
    only honest KC marker, so it is the only one used. Items
    already shown (the scam alerts) are excluded by slug."""
    skip = set(exclude_slugs or ())
    out = []
    for item in _load_news():
        if item.get("scope") != "Kansas City":
            continue
        if item.get("slug") in skip:
            continue
        out.append(item)
        if len(out) >= limit:
            break
    return out


# ADDITIONS-2026-10-31: the KC Cyber Weather "fix of the week" —
# generic, true protective steps, rotated deterministically by
# Chicago ISO week. No data is claimed for any of them; each is
# plain standing advice a reader can act on in minutes.
_KC_FIXES_OF_THE_WEEK = (
    {"title": "Turn on multi-factor authentication (MFA) everywhere it is offered",
     "body": "Start with email, banking, and any account that can "
             "reset other passwords. Prefer an authenticator app or a "
             "passkey over text-message codes where you have the "
             "choice. A stolen password on its own should never be "
             "enough to get in — MFA is what makes that true."},
    {"title": "Update everything, then turn on automatic updates",
     "body": "Run the pending updates on your phone, computer, "
             "browser, and router, and switch automatic updates on so "
             "next month's fixes land without you remembering. Most "
             "real-world break-ins use holes that already had a fix "
             "available."},
    {"title": "Make every password unique — a password manager does the remembering",
     "body": "If one site's leaked password opens your email or bank, "
             "that is a password-reuse problem. A password manager "
             "generates and stores a different long password for every "
             "account, so one leak stays one leak."},
    {"title": "Back up what you cannot afford to lose — and check the backup opens",
     "body": "Keep a copy of the files that matter somewhere separate "
             "from the computer they live on, then open one backed-up "
             "file to prove the copy works. A backup you have never "
             "tested is a hope, not a backup."},
    {"title": "Slow down on urgent money messages — verify on a number you already trust",
     "body": "A text, email, or call demanding urgent payment, gift "
             "cards, or secrecy is the shape of nearly every scam on "
             "the alerts page. Stop, find the real number yourself — "
             "on a statement, a card, or an official site — and call "
             "that. A real business will wait; a scam cannot afford to."},
)


def _kc_fix_of_the_week(today=None):
    """This week's fix: the Chicago ISO week number picks the step,
    so the page rotates weekly and every reader in the same week
    sees the same step. Pure and date-injectable for tests."""
    day = today or _chicago_today()
    week = day.isocalendar()[1]
    return _KC_FIXES_OF_THE_WEEK[week % len(_KC_FIXES_OF_THE_WEEK)]


# ------------------------------------------------ kc cyber week (F6)
# ELEVATION-F6-2026-11-07: KC Cyber Week — the week's Kansas City
# picture on one public page, rendered live at request time from
# PUBLISHED data only: (a) the Kansas City-scoped Sentinel News
# items whose dates fall in the window, headlines and summaries
# exactly as published, and (b) the KC Cyber Weather history
# rows for the same window, levels exactly as recorded in the
# append-only archive (no recomputation, no new claims — the
# only numbers the page adds are true counts of what it lists).
# "The week" is defined plainly, on the page itself: the rolling
# 7 days ending today (America/Chicago) — today and the six days
# before it, the same trailing-7 convention the DEFCON inputs
# use. There is no draft state and no send: this is a live view,
# not newsletter machinery.
def _kc_week_window(today=None):
    """(start, end) dates of the rolling 7-day window."""
    end = today or _chicago_today()
    return end - timedelta(days=6), end


def _kc_week_items(today=None):
    """Published Kansas City-scoped news items dated inside the
    window, in the store's newest-first order."""
    start, end = _kc_week_window(today)
    out = []
    for item in _load_news():
        if item.get("scope") != "Kansas City":
            continue
        try:
            day = datetime.strptime(
                str(item.get("date") or ""), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        if start <= day <= end:
            out.append(item)
    return out


def _kc_week_weather(today=None):
    """The recorded KC Cyber Weather history rows dated inside
    the window (oldest first, as _kc_weather_history returns
    them) — the recorded levels, unaltered."""
    start, end = _kc_week_window(today)
    hist = _kc_weather_history()
    rows = []
    for row in hist.get("rows") or []:
        try:
            day = datetime.strptime(
                str(row.get("date") or ""), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        if start <= day <= end:
            rows.append(row)
    return {"rows": rows,
            "since": hist.get("since"),
            "since_long": hist.get("since_long")}


def _kc_week_view(today=None):
    """Everything both language pages render, computed once:
    the window (in both languages' long forms), the items (with
    a Spanish long date added to COPIES — the cached store
    dicts are never mutated), the weather rows (likewise), and
    the week's chart over exactly the listed rows."""
    start, end = _kc_week_window(today)
    items = []
    for item in _kc_week_items(today):
        copy = dict(item)
        try:
            day = datetime.strptime(copy["date"], "%Y-%m-%d").date()
            copy["date_long_es"] = _story_date_long_es(day)
        except (TypeError, ValueError):
            copy["date_long_es"] = copy.get("date_long", "")
        items.append(copy)
    weather = _kc_week_weather(today)
    rows = []
    for row in weather["rows"]:
        copy = dict(row)
        try:
            day = datetime.strptime(copy["date"], "%Y-%m-%d").date()
            copy["date_long_es"] = _story_date_long_es(day)
        except (TypeError, ValueError):
            copy["date_long_es"] = copy.get("date_long", "")
        rows.append(copy)
    weather = dict(weather, rows=rows)
    return {
        "start": start, "end": end,
        "start_long": "%s %d, %d" % (start.strftime("%B"), start.day,
                                     start.year),
        "end_long": "%s %d, %d" % (end.strftime("%B"), end.day,
                                   end.year),
        "start_long_es": _story_date_long_es(start),
        "end_long_es": _story_date_long_es(end),
        "items": items, "weather": weather,
        "weather_chart": _kc_weather_chart_svg(rows),
        "week_pdf": _kc_week_pdf(),
    }


# FEATURE-WAVE-2026-11-09 (item 17): the KC Week one-pager PDF —
# a weekly on-box job (tools/kcweek/, timer sentinel-kcweek-pdf,
# Mondays 06:15 CT) renders the PRIOR completed Mon-Sun week's
# published Kansas City items into one page under
# static/downloads/kc-week/kc-week-<monday>.pdf. A zero-item
# week produces NO file (the job logs the skip), so the mere
# presence of a file is the honest signal. This helper only
# NAMES the most recent file on disk; it never generates,
# counts, or rewrites anything, and it never raises.
_KCWEEK_PDF_RE = re.compile(r"kc-week-(\d{4}-\d{2}-\d{2})\.pdf")


def _kc_week_pdf():
    """The most recent one-pager on disk as {url, monday_long,
    sunday_long, monday_long_es, sunday_long_es}, or None."""
    try:
        folder = res_dir("static") / "downloads" / "kc-week"
        if not folder.is_dir():
            return None
        best = None
        for path in folder.glob("kc-week-*.pdf"):
            match = _KCWEEK_PDF_RE.fullmatch(path.name)
            if not match:
                continue
            try:
                monday = datetime.strptime(
                    match.group(1), "%Y-%m-%d").date()
            except ValueError:
                continue
            if best is None or monday > best[0]:
                best = (monday, path.name)
        if best is None:
            return None
        monday, name = best
        sunday = monday + timedelta(days=6)
        return {
            "url": "/static/downloads/kc-week/" + name,
            "monday_long": "%s %d, %d" % (monday.strftime("%B"),
                                          monday.day, monday.year),
            "sunday_long": "%s %d, %d" % (sunday.strftime("%B"),
                                          sunday.day, sunday.year),
            "monday_long_es": _story_date_long_es(monday),
            "sunday_long_es": _story_date_long_es(sunday),
        }
    except Exception:
        return None


# MORE-CONTENT-2026-11-09 (item A4): the KC Cyber Week archive —
# every past week from the SAME stores the live week page reads
# (published Kansas City news + the recorded weather history),
# grouped into Monday-Sunday weeks at request time. Fully
# automatic: a week appears, fills, and rolls into history with
# no filing step, because nothing here is stored separately.
def _kc_archive_view(today=None):
    end_today = today or _chicago_today()
    items_all = []
    for item in _load_news():
        if item.get("scope") != "Kansas City":
            continue
        try:
            day = datetime.strptime(
                str(item.get("date") or ""), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        copy = dict(item)
        copy["_day"] = day
        copy["date_long_es"] = _story_date_long_es(day)
        items_all.append(copy)
    hist = _kc_weather_history()
    rows_all = []
    for row in hist.get("rows") or []:
        try:
            day = datetime.strptime(
                str(row.get("date") or ""), "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        copy = dict(row)
        copy["_day"] = day
        copy["date_long_es"] = _story_date_long_es(day)
        rows_all.append(copy)
    days = [c["_day"] for c in items_all] + [c["_day"] for c in rows_all]
    if not days:
        return []
    first = min(days + [end_today])
    cur_monday = end_today - timedelta(days=end_today.weekday())
    first_monday = first - timedelta(days=first.weekday())
    weeks = []
    monday = cur_monday
    while monday >= first_monday:
        sunday = monday + timedelta(days=6)
        # Strip the helper key into FRESH output dicts: the
        # source copies are re-scanned for every older week, so
        # popping the key off them (the first build did) broke
        # every week after the first non-empty one.
        w_items = [{k: v for k, v in c.items() if k != "_day"}
                   for c in items_all if monday <= c["_day"] <= sunday]
        w_rows = [{k: v for k, v in c.items() if k != "_day"}
                  for c in rows_all if monday <= c["_day"] <= sunday]
        weeks.append({
            "start": monday, "end": sunday,
            "start_iso": monday.isoformat(),
            "end_iso": sunday.isoformat(),
            "start_long": "%s %d, %d" % (monday.strftime("%B"),
                                         monday.day, monday.year),
            "end_long": "%s %d, %d" % (sunday.strftime("%B"),
                                       sunday.day, sunday.year),
            "start_long_es": _story_date_long_es(monday),
            "end_long_es": _story_date_long_es(sunday),
            "is_current": monday == cur_monday,
            "stories": w_items,
            "weather": {"rows": w_rows},
        })
        monday -= timedelta(days=7)
    return weeks


# ------------------------------------------- ROUND 4: flyer + partners
# ROUND4-2026-10-31 (Estate Additions Round 4, Lane S3):
#
#   * Item 5 — the KC Scam Alert flyer (/kc-scam-alerts/flyer):
#     a one-page printable poster built from the CURRENT Chicago
#     month's real KC Scam Alerts (the same _kc_scam_alerts store
#     the alerts page reads). An empty month is an honest edition
#     ("No scams reported to us this month — stay alert") with the
#     standing safety tips, never a padded one. The QR code is
#     generated right here: the app's dependency set carries no QR
#     library and the flyer must render offline, so a minimal
#     stdlib QR encoder (byte mode, EC level M, versions 1-10,
#     ISO/IEC 18004 construction) is vendored in this section.
#     It was verified module-for-module against the reference
#     `qrcode` Python library during development (all eight masks,
#     several payloads); that library is NOT a runtime dependency.
#   * Item 6 — the KC Partner Directory (/partners): entries are
#     admitted ONLY on an actual recorded relationship in the
#     estate's records (memory/people + deploy records). Pitches,
#     unanswered outreach, and closed threads do not qualify. The
#     qualifying set at build time is EMPTY — see
#     _PARTNER_DIRECTORY below and the lane evidence file — so the
#     page renders its honest intro with no listings rather than
#     padding the directory with prospects.

# (ec codewords per block, [(blocks, data codewords per block), ...])
_QR_M_TABLE = (
    (10, ((1, 16),)),
    (16, ((1, 28),)),
    (26, ((1, 44),)),
    (18, ((2, 32),)),
    (24, ((2, 43),)),
    (16, ((4, 27),)),
    (18, ((4, 31),)),
    (22, ((2, 38), (2, 39))),
    (22, ((3, 36), (2, 37))),
    (26, ((4, 43), (1, 44))),
)
_QR_TOTAL_CW = (26, 44, 70, 100, 134, 172, 196, 242, 292, 346)
_QR_ALIGN = {
    1: (), 2: (6, 18), 3: (6, 22), 4: (6, 26), 5: (6, 30),
    6: (6, 34), 7: (6, 22, 38), 8: (6, 24, 42), 9: (6, 26, 46),
    10: (6, 28, 50),
}

_GF_EXP = [0] * 512
_GF_LOG = [0] * 256
_v = 1
for _i in range(255):
    _GF_EXP[_i] = _v
    _GF_LOG[_v] = _i
    _v <<= 1
    if _v & 0x100:
        _v ^= 0x11D
for _i in range(255, 512):
    _GF_EXP[_i] = _GF_EXP[_i - 255]


def _gf_mul(x, y):
    if x == 0 or y == 0:
        return 0
    return _GF_EXP[_GF_LOG[x] + _GF_LOG[y]]


def _rs_divisor(degree):
    result = [0] * (degree - 1) + [1]
    root = 1
    for _ in range(degree):
        for j in range(len(result)):
            result[j] = _gf_mul(result[j], root)
            if j + 1 < len(result):
                result[j] ^= result[j + 1]
        root = _gf_mul(root, 0x02)
    return result


def _rs_remainder(data, divisor):
    result = [0] * len(divisor)
    for b in data:
        factor = b ^ result.pop(0)
        result.append(0)
        for i in range(len(divisor)):
            result[i] ^= _gf_mul(divisor[i], factor)
    return result


class _BitBuffer:
    def __init__(self):
        self.bits = []

    def append(self, val, length):
        for i in range(length - 1, -1, -1):
            self.bits.append((val >> i) & 1)

    def __len__(self):
        return len(self.bits)


def _qr_data_codewords(payload, version):
    ec_per_block, groups = _QR_M_TABLE[version - 1]
    data_total = sum(n * d for n, d in groups)
    capacity_bits = data_total * 8
    bb = _BitBuffer()
    bb.append(0x4, 4)  # byte mode
    bb.append(len(payload), 8 if version <= 9 else 16)
    for b in payload:
        bb.append(b, 8)
    terminator = min(capacity_bits - len(bb), 4)
    bb.append(0, terminator)
    bb.append(0, (-len(bb)) % 8)
    pad = (0xEC, 0x11)
    i = 0
    while len(bb) < capacity_bits:
        bb.append(pad[i % 2], 8)
        i += 1
    out = []
    for i in range(0, len(bb.bits), 8):
        byte = 0
        for bit in bb.bits[i:i + 8]:
            byte = (byte << 1) | bit
        out.append(byte)
    return out, ec_per_block, groups


def _qr_interleave(data, version):
    ec_per_block, groups = _QR_M_TABLE[version - 1]
    divisor = _rs_divisor(ec_per_block)
    blocks = []
    eccs = []
    k = 0
    for count, dcw in groups:
        for _ in range(count):
            block = data[k:k + dcw]
            k += dcw
            blocks.append(block)
            eccs.append(_rs_remainder(block, divisor))
    result = []
    for i in range(max(len(b) for b in blocks)):
        for b in blocks:
            if i < len(b):
                result.append(b[i])
    for i in range(ec_per_block):
        for e in eccs:
            result.append(e[i])
    # remainder bits
    remainder = {1: 0, 2: 7, 3: 7, 4: 7, 5: 7, 6: 7, 7: 0,
                 8: 0, 9: 0, 10: 0}[version]
    bits = []
    for b in result:
        for i in range(7, -1, -1):
            bits.append((b >> i) & 1)
    bits.extend([0] * remainder)
    return bits


def _qr_matrix(payload, version, mask):
    size = version * 4 + 17
    modules = [[None] * size for _ in range(size)]

    def set_fn(x, y, dark):
        if 0 <= x < size and 0 <= y < size:
            modules[y][x] = bool(dark)

    # timing
    for i in range(size):
        set_fn(i, 6, i % 2 == 0)
        set_fn(6, i, i % 2 == 0)
    # finders + separators
    for dx, dy in ((0, 0), (size - 7, 0), (0, size - 7)):
        for dy2 in range(-1, 8):
            for dx2 in range(-1, 8):
                xx, yy = dx + dx2, dy + dy2
                if 0 <= xx < size and 0 <= yy < size:
                    dist = max(abs(dx2 - 3), abs(dy2 - 3))
                    modules[yy][xx] = (dist != 2 and dist != 4)
    # alignment patterns
    coords = _QR_ALIGN[version]
    combos = [(x, y) for x in coords for y in coords]
    for x, y in combos:
        if (x == coords[0] and y == coords[0]) or \
                (x == coords[-1] and y == coords[0]) or \
                (x == coords[0] and y == coords[-1]):
            continue  # overlaps a finder pattern
        for dy2 in range(-2, 3):
            for dx2 in range(-2, 3):
                modules[y + dy2][x + dx2] = (
                    max(abs(dx2), abs(dy2)) != 1)
    # dark module + format reservations
    set_fn(8, size - 8, True)
    # reserve format areas (mark as function, value filled later)
    def reserve(x, y):
        if 0 <= x < size and 0 <= y < size and modules[y][x] is None:
            modules[y][x] = False
    for i in range(9):
        reserve(8, i)
        reserve(i, 8)
    for i in range(8):
        reserve(8, size - 1 - i)
        reserve(size - 1 - i, 8)
    modules[size - 8][8] = True
    # version info areas
    if version >= 7:
        rem = version
        for _ in range(12):
            rem = (rem << 1) ^ ((rem >> 11) * 0x1F25)
        bits = (version << 12) | rem
        for i in range(18):
            bit = ((bits >> i) & 1) != 0
            modules[i // 3][size - 11 + i % 3] = bit
            modules[size - 11 + i % 3][i // 3] = bit

    data_bits = _qr_interleave(
        _qr_data_codewords(payload, version)[0], version)
    # place data, zigzag from bottom right, skipping column 6
    i = 0
    col = size - 1
    upward = True
    while col >= 1:
        if col == 6:
            col = 5
        rows = range(size - 1, -1, -1) if upward else range(size)
        for y in rows:
            for dx in (0, 1):
                x = col - dx
                if modules[y][x] is None:
                    bit = data_bits[i] if i < len(data_bits) else 0
                    i += 1
                    if _qr_mask(mask, x, y):
                        bit ^= 1
                    modules[y][x] = bool(bit)
        col -= 2
        upward = not upward
    # format information (level M = 00)
    data_fmt = (0b00 << 3) | mask
    rem = data_fmt
    for _ in range(10):
        rem = (rem << 1) ^ ((rem >> 9) * 0x537)
    fmt = ((data_fmt << 10) | rem) ^ 0x5412
    for i in range(6):
        modules[i][8] = ((fmt >> i) & 1) != 0
    modules[7][8] = ((fmt >> 6) & 1) != 0
    modules[8][8] = ((fmt >> 7) & 1) != 0
    modules[8][7] = ((fmt >> 8) & 1) != 0
    for i in range(9, 15):
        modules[8][14 - i] = ((fmt >> i) & 1) != 0
    for i in range(8):
        modules[8][size - 1 - i] = ((fmt >> i) & 1) != 0
    for i in range(8, 15):
        modules[size - 15 + i][8] = ((fmt >> i) & 1) != 0
    modules[size - 8][8] = True
    return modules


def _qr_mask(mask, x, y):
    if mask == 0:
        return (x + y) % 2 == 0
    if mask == 1:
        return y % 2 == 0
    if mask == 2:
        return x % 3 == 0
    if mask == 3:
        return (x + y) % 3 == 0
    if mask == 4:
        return (x // 3 + y // 2) % 2 == 0
    if mask == 5:
        return (x * y) % 2 + (x * y) % 3 == 0
    if mask == 6:
        return ((x * y) % 2 + (x * y) % 3) % 2 == 0
    return ((x + y) % 2 + (x * y) % 3) % 2 == 0


def _qr_penalty(m):
    size = len(m)
    score = 0
    # rule 1: runs
    for horiz in (True, False):
        for i in range(size):
            line = [m[i][j] if horiz else m[j][i] for j in range(size)]
            run_color, run_len = line[0], 1
            for j in range(1, size):
                if line[j] == run_color:
                    run_len += 1
                else:
                    if run_len >= 5:
                        score += run_len - 2
                    run_color, run_len = line[j], 1
            if run_len >= 5:
                score += run_len - 2
    # rule 2: 2x2 blocks
    for y in range(size - 1):
        for x in range(size - 1):
            c = m[y][x]
            if m[y][x + 1] == c and m[y + 1][x] == c \
                    and m[y + 1][x + 1] == c:
                score += 3
    # rule 3: finder-like patterns
    pat1 = (True, False, True, True, True, False, True,
            False, False, False, False)
    pat2 = (False, False, False, False, True, False, True,
            True, True, False, True)
    for horiz in (True, False):
        for i in range(size):
            line = [m[i][j] if horiz else m[j][i] for j in range(size)]
            for j in range(size - 10):
                seg = tuple(line[j:j + 11])
                if seg == pat1 or seg == pat2:
                    score += 40
    # rule 4: dark ratio
    dark = sum(sum(1 for c in row if c) for row in m)
    total = size * size
    k = abs(dark * 20 - total * 10) // total
    score += k * 10
    return score


def _qr_matrix_build(text):
    """Module grid (list of rows of bools) for `text`, smallest
    fitting version 1-10 at level M, best-penalty mask."""
    payload = text.encode("utf-8")
    version = None
    for v in range(1, 11):
        _, groups = _QR_M_TABLE[v - 1]
        data_total = sum(n * d for n, d in groups)
        ccbits = 8 if v <= 9 else 16
        if 4 + ccbits + 8 * len(payload) <= data_total * 8:
            version = v
            break
    if version is None:
        raise ValueError("text too long for QR version 10-M")
    best, best_score = None, None
    for mask in range(8):
        m = _qr_matrix(payload, version, mask)
        s = _qr_penalty(m)
        if best_score is None or s < best_score:
            best, best_score = m, s
    return best


def _qr_svg(text, quiet=4):
    """Inline SVG string (black modules on white, quiet zone
    included). No style attributes — presentation via attributes
    only, so the site's strict CSP is untouched."""
    m = _qr_matrix_build(text)
    size = len(m)
    n = size + quiet * 2
    parts = []
    for y in range(size):
        for x in range(size):
            if m[y][x]:
                parts.append("M%d %dh1v1h-1z" % (x + quiet, y + quiet))
    return (
        '<svg class="flyer-qr" xmlns="http://www.w3.org/2000/svg" '
        'viewBox="0 0 %d %d" role="img" '
        'aria-label="QR code linking to %s">'
        '<rect width="%d" height="%d" fill="#ffffff"/>'
        '<path d="%s" fill="#000000"/></svg>'
        % (n, n, text, n, n, "".join(parts)))


_FLYER_URL = "https://sentinelsafeguard.net/kc-scam-alerts"

# Standing "what to do" guidance printed under every alert on the
# flyer. Generic and always true — it is standing advice, not a
# claim about any specific alert.
_FLYER_WHAT_TO_DO = (
    "Stop. Do not pay, click, or call back. Look up the real "
    "phone number yourself — on a bank statement, the back of "
    "your card, or the official website — and call that number. "
    "A real business will wait; a scam cannot afford to.")

# Standing safety tips for the empty-month edition: generic,
# true protective steps (the same family as the KC Cyber
# Weather fix of the week). No month-specific claim is made.
_FLYER_SAFETY_TIPS = (
    ("Hang up and verify",
     "Any call, text, or email demanding urgent payment or "
     "secrecy is the shape of a scam. End the contact and verify "
     "on a number you already trust."),
    ("Gift cards are never a payment method",
     "No real business, agency, or officer takes payment in gift "
     "cards, wire transfers, or cryptocurrency at a kiosk. A "
     "demand like that is the scam, every time."),
    ("Turn on multi-factor authentication",
     "Email and banking first. A stolen password on its own "
     "should never be enough to get in."),
    ("Use a different password for every account",
     "A password manager does the remembering, so one site's "
     "leak stays one leak."),
    ("Keep everything updated",
     "Turn on automatic updates on phones, computers, and "
     "routers. Most real-world break-ins use holes that already "
     "had a fix available."),
)


def _flyer_month(today=None):
    """(alerts, month label) for the flyer: the current Chicago
    month's KC Scam Alerts, newest first (the store's own order).
    An item belongs to the month of its published date — the same
    date field _kc_scam_alerts and the news store already trust."""
    day = today or _chicago_today()
    prefix = "%04d-%02d" % (day.year, day.month)
    alerts = [i for i in _kc_scam_alerts()
              if str(i.get("date") or "").startswith(prefix)]
    label = "%s %d" % (day.strftime("%B"), day.year)
    return alerts, label


# Item 6 basis rule (STRICT): a directory entry requires an
# actual recorded relationship in the estate's records — a
# working relationship both sides have acted on. The Round 4
# research (memory/people pages + sentinel-live-deploy records;
# full basis table in the lane evidence file) found ZERO
# qualifying businesses: every business-shaped candidate on
# record is a prospect at the pitch stage (unanswered outreach,
# an unsent pitch draft, vetting never completed, or a thread
# closed by silence), and Sentinel has never had a paid client.
# Listing any of them as a recommended local business would
# claim a relationship the records do not support, so the
# directory ships honestly empty. Entries are added here — as
# {"name", "what", "area", "url"} dicts with the record citation
# in the evidence file — only when a real relationship exists;
# "url" stays "" unless a URL exists in the records.
_PARTNER_DIRECTORY = ()



# ------------------------------------------------- ROUND 3 automation
# ROUND3-2026-10-31 (Estate Additions Round 3, Lane B): four
# automation surfaces share this section. All of them are READERS
# of files the box-side Round-3 jobs maintain; the app itself
# writes none of them, and every loader here is fail-closed: a
# missing, malformed, or stale file renders NOTHING (the surface
# is omitted), never a guess.
#
#   * Morning Brief (item 4): data/morning_brief.json, written
#     daily ~05:40 CT by tools/r3/morning_brief.py.
#   * Seasonal scam modes (item 6): the dated rules table below,
#     computed server-side in America/Chicago.
#   * DEFCON change notices (item 8): data/defcon_notice.json,
#     written by tools/r3/defcon_watch.py; the banner renders ONLY
#     fields this loader rebuilds from whitelisted parts.
#   * Clinic countdown (item 10): clinic_config.json next to this
#     file is the SINGLE source of the clinic date
#     ({"clinic_date": null} as shipped = no date anywhere).


def _r3_parse_ts(value):
    """ISO timestamp -> aware datetime, or None."""
    try:
        dt = datetime.fromisoformat(str(value or "").replace("Z", "+00:00"))
    except (TypeError, ValueError):
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return dt


def _r3_ct_label(dt):
    """'October 31, 2026, 6:42 AM CT' from an aware datetime —
    rebuilt here from the timestamp itself, never taken from a
    file's pre-formatted string."""
    ct = dt.astimezone(_CHICAGO_TZ)
    hour = ct.hour % 12 or 12
    ampm = "AM" if ct.hour < 12 else "PM"
    return "%s %d, %d, %d:%02d %s CT" % (
        ct.strftime("%B"), ct.day, ct.year, hour, ct.minute, ampm)


# --- item 4: morning brief -------------------------------------------

def _morning_brief_path():
    return DATA_DIR / "morning_brief.json"


def _load_morning_brief(now=None):
    """Today's morning brief, or None to render no card.

    Fail-closed on every axis: the file must parse, its date must
    be TODAY in America/Chicago (a stale date is never shown as
    today's), and its generated_at must be at most 26 hours old.
    Items are rebuilt field-by-field; only site-relative
    /sentinel-news/ URLs survive."""
    try:
        now = now or datetime.now(timezone.utc)
        data = json.loads(_morning_brief_path().read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        today = now.astimezone(_CHICAGO_TZ).date()
        if str(data.get("date") or "") != today.isoformat():
            return None
        gen = _r3_parse_ts(data.get("generated_at"))
        if gen is None:
            return None
        age = (now - gen).total_seconds()
        if age < -300 or age > 26 * 3600:
            return None

        def _items(key):
            out = []
            raw = data.get(key)
            for it in (raw if isinstance(raw, list) else []):
                if not isinstance(it, dict):
                    continue
                url = str(it.get("url") or "")
                if not url.startswith("/sentinel-news/"):
                    continue
                title = str(it.get("title") or "").strip()
                summary = str(it.get("summary") or "").strip()
                if not title or not summary:
                    continue
                out.append({"title": title, "summary": summary,
                            "url": url,
                            "date": str(it.get("date") or "")})
            return out

        changes = []
        raw_changes = data.get("defcon_changes")
        for ch in (raw_changes if isinstance(raw_changes, list) else []):
            if not isinstance(ch, dict):
                continue
            engine = str(ch.get("engine") or "")
            if engine not in ("cyber", "geo"):
                continue
            try:
                fd, td = int(ch["from_defcon"]), int(ch["to_defcon"])
            except (KeyError, TypeError, ValueError):
                continue
            if _CYBER_DEFCON_NAMES.get(fd) != ch.get("from_name"):
                continue
            if _CYBER_DEFCON_NAMES.get(td) != ch.get("to_name"):
                continue
            ts = _r3_parse_ts(ch.get("changed_at"))
            changes.append({
                "engine_label": ("Cyber DEFCON" if engine == "cyber"
                                 else "Geopolitical DEFCON (estimate)"),
                "from_defcon": fd, "from_name": ch["from_name"],
                "to_defcon": td, "to_name": ch["to_name"],
                "when_ct": _r3_ct_label(ts) if ts else ""})
        return {"date_long": "%s %d, %d" % (today.strftime("%B"),
                                            today.day, today.year),
                "quiet": bool(data.get("quiet")),
                "broke": _items("broke"), "patched": _items("patched"),
                "kc": _items("kc"), "defcon_changes": changes}
    except Exception:
        return None


# --- item 8: DEFCON change banner -------------------------------------

def _defcon_notice_path():
    return DATA_DIR / "defcon_notice.json"


def _load_defcon_notice(now=None):
    """Active DEFCON change notices for the base.html banner, or
    [] to render no banner. A notice renders only while it is
    inside its 72-hour window (the detector stamps expires_at;
    this loader enforces it again), and every rendered string is
    rebuilt from whitelisted parts — engine label from the engine
    key, names from the canonical DEFCON table, the timestamp
    reformatted from the parsed changed_at. Raw file content is
    never rendered."""
    try:
        now = now or datetime.now(timezone.utc)
        data = json.loads(_defcon_notice_path().read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return []
        out = []
        raw = data.get("notices")
        for n in (raw if isinstance(raw, list) else []):
            if not isinstance(n, dict):
                continue
            engine = str(n.get("engine") or "")
            if engine not in ("cyber", "geo"):
                continue
            try:
                fd, td = int(n["from_defcon"]), int(n["to_defcon"])
            except (KeyError, TypeError, ValueError):
                continue
            if _CYBER_DEFCON_NAMES.get(fd) != n.get("from_name"):
                continue
            if _CYBER_DEFCON_NAMES.get(td) != n.get("to_name"):
                continue
            changed = _r3_parse_ts(n.get("changed_at"))
            expires = _r3_parse_ts(n.get("expires_at"))
            if changed is None or expires is None:
                continue
            if now >= expires or (now - changed) > timedelta(hours=72):
                continue
            if changed > now + timedelta(minutes=5):
                continue
            out.append({
                "engine_label": ("Cyber DEFCON" if engine == "cyber"
                                 else "Geopolitical DEFCON (estimate)"),
                "from_defcon": fd, "from_name": _CYBER_DEFCON_NAMES[fd],
                "to_defcon": td, "to_name": _CYBER_DEFCON_NAMES[td],
                "when_ct": _r3_ct_label(changed)})
        return out
    except Exception:
        return []


# --- item 6: seasonal scam modes --------------------------------------
# The dated rules table. Windows (America/Chicago calendar days,
# inclusive both ends):
#   tax season            Jan 15 - Apr 15   IRS / tax-preparer scams
#   moving season         May  1 - Aug 31   rental / utility scams
#   back-to-school        Aug  1 - Aug 31   school / student scams
#   Medicare enrollment   Oct 15 - Dec  7   Medicare card scams
#   holiday / package     Nov 20 - Dec 26   delivery / gift-card scams
# PRECEDENCE: first match in THIS tuple wins, and the tuple is
# ordered most-specific first (shortest window first among the
# overlapping families): back-to-school (31d) beats moving season
# in August; holiday/package (37d) beats Medicare enrollment in
# the Nov 20 - Dec 7 overlap. Between windows the mode is the
# default "always-on" feature below. The band is labeled with its
# reason in EVERY state, and the underlying alerts never change —
# only this feature band rotates.
_SEASONAL_SCAM_MODES = (
    {"key": "back-to-school", "name": "Back-to-school season",
     "start": (8, 1), "end": (8, 31),
     "reason": "Back-to-school season: watch for fake school-supply, "
               "laptop-deal, and student-account messages asking for "
               "payment or a sign-in.",
     "keywords": ("school", "student", "tuition", "laptop")},
    {"key": "holiday", "name": "Holiday and package season",
     "start": (11, 20), "end": (12, 26),
     "reason": "Holiday and package season: delivery texts and "
               "gift-card demands spike — a real carrier never asks "
               "for gift cards or a card number by text.",
     "keywords": ("delivery", "package", "gift card", "shipping",
                  "parcel")},
    {"key": "medicare", "name": "Medicare open enrollment",
     "start": (10, 15), "end": (12, 7),
     "reason": "Medicare open enrollment: Medicare never calls to "
               "sell you a new card, verify your number, or threaten "
               "your coverage.",
     "keywords": ("medicare", "health card", "open enrollment")},
    {"key": "tax", "name": "Tax season",
     "start": (1, 15), "end": (4, 15),
     "reason": "Tax season: the IRS never calls or texts about a "
               "balance — it writes first, on paper.",
     "keywords": ("irs", "tax", "refund")},
    {"key": "moving", "name": "Moving season",
     "start": (5, 1), "end": (8, 31),
     "reason": "Moving season: rental listings and utility shutoff "
               "calls target people mid-move — verify on a number "
               "you already trust before any deposit moves.",
     "keywords": ("rental", "landlord", "utility", "deposit",
                  "mover")},
)
_SEASONAL_DEFAULT = {
    "key": "always-on", "name": "Always-on watch",
    "reason": "The standing Kansas City scams — gift-card demands, "
              "utility shutoff calls, and urgent money texts — run "
              "all year, in every season.",
    "keywords": ()}


def _seasonal_scam_mode(today=None, alerts=None):
    """The seasonal feature for a Chicago date. Pure and
    date-injectable for tests. Links point ONLY at pages and
    alerts that exist: matching published KC alerts from the
    store, the scam checker, and Sentinel Academy."""
    day = today or _chicago_today()
    md = (day.month, day.day)
    mode = _SEASONAL_DEFAULT
    for cand in _SEASONAL_SCAM_MODES:
        if cand["start"] <= md <= cand["end"]:
            mode = cand
            break
    links = []
    pool = list(alerts or [])
    if mode["keywords"]:
        for item in pool:
            hay = (str(item.get("title") or "") + " "
                   + str(item.get("summary") or "")).lower()
            if any(k in hay for k in mode["keywords"]):
                links.append({"label": str(item.get("title") or ""),
                              "url": str(item.get("url") or "")})
            if len(links) >= 3:
                break
    else:
        # Default mode features the standing top scams: the newest
        # KC alerts themselves.
        for item in pool[:2]:
            links.append({"label": str(item.get("title") or ""),
                          "url": str(item.get("url") or "")})
    links.append({"label": "Check a suspicious message",
                  "url": "/scam-check"})
    links.append({"label": "Sentinel Academy — free security courses",
                  "url": "https://academy.sentinelsafeguard.net"})
    return {"key": mode["key"], "name": mode["name"],
            "reason": mode["reason"], "links": links,
            "is_default": mode is _SEASONAL_DEFAULT}


# --- item 10: clinic date (single source) ------------------------------

def _clinic_config_path():
    return Path(os.environ.get("SENTINEL_CLINIC_CONFIG")
                or APP_DIR / "clinic_config.json")


def _clinic_info(today=None):
    """The clinic date from clinic_config.json — the ONE place the
    date lives (the app renders it; the RSVP digest job reads the
    same file). Returns None when unset or unparseable, which is
    the shipped state: no date renders anywhere. A past date is
    reported with upcoming=False and the page keeps its
    to-be-announced line — a stale config can never count down
    into the past."""
    try:
        data = json.loads(_clinic_config_path().read_text(encoding="utf-8"))
        if not isinstance(data, dict):
            return None
        raw = str(data.get("clinic_date") or "").strip()
        if not raw:
            return None
        day = datetime.strptime(raw, "%Y-%m-%d").date()
        start = _r3_parse_ts(data.get("clinic_start"))
        if start is None:
            start = datetime(day.year, day.month, day.day,
                             tzinfo=_CHICAGO_TZ)
        today = today or _chicago_today()
        return {"date": day,
                "date_long": "%s %d, %d" % (day.strftime("%B"),
                                            day.day, day.year),
                "target_iso": start.isoformat(timespec="seconds"),
                "upcoming": day >= today}
    except Exception:
        return None


# --- ROUND4-2026-10-31: founding cap + published prices --------------

def _founding_cap():
    """The Founding Clients cap from config — the ONE value the
    /founding-clients page may render as a number. Returns a
    positive int, or None when unset/invalid (the shipped state),
    in which case the page publishes no number at all. Defensive
    re-check on top of _validate_config_schema: a value that is
    not a positive int never reaches the page."""
    v = config.get("founding_cap")
    if isinstance(v, bool) or not isinstance(v, int) or v < 1:
        return None
    return v


# ROUND4-2026-10-31 (item 4): the /prices rows — the eleven
# canonical service pages (the same set _SVC_AREA_PAGES carries),
# each with its published starting figure. The figure census run
# for this page (every service, vertical, and landing template in
# the repo, 2026-10-31) found ZERO published dollar figures and
# zero "starting at" figures anywhere on the site — every service
# page states the same position: no flat price is published, the
# quote is confirmed after assessment, in writing (see /faq,
# "What does it cost?"). So every row's figure is None, which the
# template renders as "By assessment". A figure may be entered
# here ONLY when that exact figure is already published on the
# service's own page; never invent one to fill this table.
PRICES_SERVICES = [
    ("Penetration Testing", "/services/penetration-testing", None),
    ("Cybersecurity Consulting", "/services/cybersecurity-consulting", None),
    ("IT Services", "/services/it-services", None),
    ("Computer & Network Installation",
     "/services/computer-network-installation", None),
    ("Security Camera Installation",
     "/services/security-camera-installation", None),
    ("Access Control Installation",
     "/services/access-control-installation", None),
    ("Data Analysis", "/services/data-analysis", None),
    ("Digital Forensics", "/services/digital-forensics", None),
    ("Incident Response", "/services/incident-response", None),
    ("Cybersecurity Education", "/services/cybersecurity-education", None),
    ("Account Recovery", "/services/account-recovery", None),
    # SEO-GAPS-2026-11-25: the two new canonical services, each
    # with a page of its own; figures None under the same census
    # rule as every row above.
    ("Cyber Risk Assessment", "/services/cyber-risk-assessment", None),
    ("Security Hardening", "/services/security-hardening", None),
    # ESTATE-PROGRAM-2026-11-02 (Item 1): the five hands-on home
    # services the owner added to the Command price book on
    # 2026-11-02 (ids 12-16). They have no service page of their
    # own, so their rows link to the services hub; their figures
    # reach this page through the same publish pipeline as every
    # other row, under their exact Command names.
    ("OS Reinstall (Delete & Reinstall)", "/services", None),
    ("Virus & Malware Removal", "/services", None),
    ("Computer Tune-Up & Cleanup", "/services", None),
    ("New Computer Setup & Data Transfer", "/services", None),
    ("Home Network & Wi-Fi Setup", "/services", None),
]


# REMAINDERS-2026-11-01 (Lane Prices): the published price-book
# pipeline. PRICES_SERVICES above stays the baked fallback (all
# figures None). A figure may reach /prices ONLY through the
# deliberate owner-triggered publish step
# (tools/publish_prices.py), which writes DATA_DIR/"prices.json"
# from a Sentinel Command price-book export (exportpricebook).
# This loader is the page's only window onto that file: it is
# resolved from DATA_DIR at call time (the house pattern, so
# tests can point DATA_DIR at scratch), validated whole, and
# any absence or malformation is simply "no published figures"
# — the page never breaks and never shows a partial file.
def _prices_path():
    """Resolved at call time so tests can point DATA_DIR at a
    scratch directory."""
    return DATA_DIR / "prices.json"


def _format_price_figure(rate_cents, unit=""):
    """rateCents -> 'Starting at $X' figure text. Dollars are
    comma-grouped; cents are shown only when non-zero. A
    non-empty unit other than 'flat' is appended as ' / unit'."""
    dollars, cents = divmod(int(rate_cents), 100)
    if cents:
        money = f"${dollars:,}.{cents:02d}"
    else:
        money = f"${dollars:,}"
    text = f"Starting at {money}"
    unit = str(unit or "").strip()
    if unit and unit != "flat":
        text += f" / {unit}"
    return text


def _load_published_price_items():
    """[{name, rateCents, unit}] from the published prices file
    — the structured form of _load_published_prices, under the
    SAME whole-file validation. Returns [] when the file is
    absent or malformed (the whole file counts as absent).
    Only active items with rateCents > 0 are returned. Never
    raises. GROWTH-2026-11-07 (Lane SITE-A): the ballpark
    estimator reads its figures from here — the same published
    source the price list renders, never a hand-copied figure."""
    try:
        data = json.loads(_prices_path().read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, dict) or data.get("schema") != 1:
        return []
    items = data.get("items")
    if not isinstance(items, list):
        return []
    out = []
    for item in items:
        if not isinstance(item, dict):
            return []
        name = item.get("name")
        rate = item.get("rateCents")
        if not isinstance(name, str) or not name:
            return []
        if isinstance(rate, bool) or not isinstance(rate, int):
            return []
        if rate < 0:
            return []
        if not item.get("active"):
            continue
        if rate > 0:
            unit = item.get("unit")
            out.append({"name": name, "rateCents": rate,
                        "unit": unit if isinstance(unit, str) else ""})
    return out


def _load_published_prices():
    """{name: figure_text} from the published prices file, or
    {} when there is no valid published figure. Never raises.

    Validation (whole file): the payload must be an object with
    schema == 1 and items a list; every item must be an object
    with a string name and an integer rateCents (bools and
    negative values are malformed). Anything malformed makes
    the WHOLE file count as absent. An item contributes a
    figure only when it is active and rateCents > 0; rateCents
    0 and inactive items are valid entries with no figure."""
    return {item["name"]: _format_price_figure(
                item["rateCents"], item["unit"])
            for item in _load_published_price_items()}


# GROWTH-2026-11-07 (Lane SITE-A, Item 2): the ballpark
# estimator's planning cushion. The estimator's range is built
# ONLY from the published starting figure: the low end is the
# starting figure times the quantity (the floor the published
# price already states), and the high end adds this cushion,
# stated on the page in plain words as a planning cushion —
# never a quote. The written quote after the free assessment
# is the real number.
ESTIMATOR_CUSHION_PCT = 50


def _estimator_estimate(rate_cents, qty):
    """(low_cents, high_cents) planning range for rate x qty."""
    low = int(rate_cents) * int(qty)
    high = low + (low * ESTIMATOR_CUSHION_PCT // 100)
    return low, high


def _estimator_view():
    """Estimator rows: the published price-book items whose
    names are rows on the prices page (PRICES_SERVICES), in
    page order, each with its formatted starting figure. An
    item whose name is not a published prices-page row never
    reaches the estimator — the estimator and the list are
    the same published set by construction."""
    items = {i["name"]: i for i in _load_published_price_items()}
    rows = []
    for name, path, _figure in PRICES_SERVICES:
        item = items.get(name)
        if item is not None:
            rows.append({"name": name, "path": path,
                         "slug": _service_slug(name),
                         "rateCents": item["rateCents"],
                         "unit": item["unit"],
                         "figure": _format_price_figure(
                             item["rateCents"], item["unit"])})
    return rows


# ELEVATION-2026-11-07 (Lane FEAT-F1): estimator -> booking
# prefill. The estimator's "book the assessment" link carries
# ONLY deep-link state — ?svc=<slug>[,<slug>...]&qty=<n> — and
# the booking pages rebuild everything else themselves: slugs
# are validated against the price-book vocabulary (unknown ids
# ignored silently), the ballpark range is RECOMPUTED here
# from the published prices (a figure typed into a URL is
# never trusted), and the note text is generated here, never
# taken from the link. A malformed link simply yields no
# prefill and the plain booking page. No server storage of
# partial bookings, no new tables, no cookies.
def _service_slug(name):
    """URL-safe slug for a price-book service name."""
    slug = re.sub(r"[^a-z0-9]+", "-",
                  str(name or "").lower()).strip("-")
    return slug or "service"


ESTIMATOR_PREFILL_BY_SLUG = {
    _service_slug(name): name for name, _p, _f in PRICES_SERVICES}

# The /book form's service vocabulary is the short generic one
# (CONTACT_SERVICES); each price-book service maps to the one
# generic category its work is booked under. The prefill
# banner and note always carry the EXACT price-book names —
# this map only pre-selects the booking form's dropdown.
ESTIMATOR_TO_BOOKING_SERVICE = {
    "Penetration Testing": "Penetration testing",
    "Cybersecurity Consulting": "Cybersecurity & IT",
    "IT Services": "Cybersecurity & IT",
    "Computer & Network Installation": "Security installs",
    "Security Camera Installation": "Security installs",
    "Access Control Installation": "Security installs",
    "Data Analysis": "Cybersecurity & IT",
    "Digital Forensics": "Cybersecurity & IT",
    "Incident Response": "Incident response",
    "Cybersecurity Education": "Cybersecurity & IT",
    "Account Recovery": "Cybersecurity & IT",
    "Cyber Risk Assessment": "Cybersecurity & IT",
    "Security Hardening": "Cybersecurity & IT",
    "OS Reinstall (Delete & Reinstall)": "Cybersecurity & IT",
    "Virus & Malware Removal": "Cybersecurity & IT",
    "Computer Tune-Up & Cleanup": "Cybersecurity & IT",
    "New Computer Setup & Data Transfer": "Cybersecurity & IT",
    "Home Network & Wi-Fi Setup": "Security installs",
}


def _money_plain(cents):
    """'$1,200' — the estimator range's figure format (whole
    dollars, comma-grouped; the published book is whole-dollar
    today and a cents remainder, if one ever appears, is
    rounded the way the estimator's own JS rounds)."""
    return f"${round(int(cents) / 100):,}"


def _estimator_prefill(query_params, lang="en"):
    """Parse the estimator prefill deep link, defensively.

    Returns None when the link carries no recognisable service
    (absent, unknown-only, or malformed — the caller renders
    the plain page). Otherwise a dict: the validated service
    names in link order, the server-recomputed ballpark range
    summed over the chosen services that carry a published
    figure (qty applied to each), the note text for the form's
    details field in the page's language, the /book dropdown
    value when every chosen service books under one category,
    and the first service's exact name (the intake wizard's
    dropdown vocabulary IS the price book)."""
    raw = []
    try:
        values = query_params.get_list("svc")
    except AttributeError:
        try:
            values = query_params.getlist("svc")
        except Exception:
            values = []
    except Exception:
        values = []
    for value in values:
        raw.extend(str(value).split(","))
    names = []
    for slug in raw:
        name = ESTIMATOR_PREFILL_BY_SLUG.get(slug.strip().lower())
        if name is not None and name not in names:
            names.append(name)
        if len(names) >= 16:
            break
    if not names:
        return None
    qty = 1
    try:
        qty = int(str(query_params.get("qty", "")).strip())
    except (TypeError, ValueError):
        qty = 1
    qty = max(1, min(999, qty))
    published = {i["name"]: i for i in _load_published_price_items()}
    low = high = 0
    priced = False
    for name in names:
        item = published.get(name)
        if item is not None:
            lo, hi = _estimator_estimate(item["rateCents"], qty)
            low += lo
            high += hi
            priced = True
    joined = ", ".join(names)
    if lang == "es":
        if priced:
            note = (f"Estimación del estimador: entre "
                    f"{_money_plain(low)} y {_money_plain(high)} "
                    f"para {joined} — la cotización final viene "
                    f"tras la evaluación.")
        else:
            note = (f"Selección del estimador: {joined} — la "
                    f"cotización final viene tras la evaluación.")
    else:
        if priced:
            note = (f"Estimator ballpark: {_money_plain(low)}"
                    f"–{_money_plain(high)} for {joined} — final "
                    f"quote after assessment.")
        else:
            note = (f"Estimator selection: {joined} — final "
                    f"quote after assessment.")
    categories = {ESTIMATOR_TO_BOOKING_SERVICE.get(n) for n in names}
    book_service = (categories.pop()
                    if len(categories) == 1 else None)
    return {"services": names, "qty": qty, "priced": priced,
            "low": low, "high": high, "note": note,
            "book_service": book_service or "",
            "intake_service": names[0]}


def _estimator_restore(query_params):
    """FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 15): parse the
    estimator share link's state, defensively — the restore half
    of "copy my estimate link".

    The link carries ONLY ?est=<slug>:<qty> (comma-separated
    pairs are accepted; the estimator's own UI is a single
    service + quantity, so the FIRST fully valid pair wins).
    Validation is against _estimator_view() — the rows built from
    the published price book (data/prices.json, whole-file
    validated by _load_published_price_items) — never against
    the link itself: an unknown slug, a non-numeric or
    out-of-range quantity, or any malformation yields None and
    the caller renders the plain estimator. No price ever comes
    from the URL: the restored selection is re-priced by the
    page's own estimator from the published figures, exactly as
    _estimator_prefill recomputes for /book. Flat services take
    quantity 1, mirroring the estimator UI. STATELESS: no server
    storage, no new endpoint — the URL is the whole state."""
    try:
        raw = str(query_params.get("est", "") or "")
    except Exception:
        return None
    if not raw.strip():
        return None
    by_slug = {row["slug"]: row for row in _estimator_view()}
    if not by_slug:
        return None
    for pair in raw.split(","):
        slug, sep, qty_raw = pair.partition(":")
        row = by_slug.get(slug.strip().lower())
        if row is None:
            continue
        qty = 1
        if sep:
            try:
                qty = int(qty_raw.strip())
            except (TypeError, ValueError):
                continue
            if qty < 1 or qty > 999:
                continue
        unit = str(row.get("unit") or "").strip()
        if not unit or unit == "flat":
            qty = 1
        return {"slug": row["slug"], "qty": qty}
    return None


def _prices_view():
    """(rows, has_figures) for the /prices render: each
    PRICES_SERVICES row overlaid with its published figure when
    an exactly-named published item carries one, else its baked
    figure (None today, which renders 'By assessment')."""
    figures = _load_published_prices()
    rows = [(name, path, figures.get(name, figure))
            for name, path, figure in PRICES_SERVICES]
    return rows, any(figure for _, _, figure in rows)


# ------------------------------------------------- kc alert subscriptions
# KC-SUBSCRIPTIONS-2026-10-31 (owner's top-three build, lane 3):
# email subscriptions for the KC Scam Alerts page, DOUBLE OPT-IN.
#
# Store: kc_subscribers in the site's own SQLite database (the
# file the nightly Sentinel Live backup already archives whole —
# data/ is swept by construction, so the list rides the existing
# encrypted backup pattern with no script change). Only the email
# address is stored, plus tokens, a status, and timestamps.
# The CONFIRM token is stored as a SHA-256 hash only (the
# news-push-key discipline) and is cleared the moment it is used.
# The UNSUBSCRIBE token is stored in plaintext by design: it must
# be re-sent in every alert email so the link in ANY alert keeps
# working, and its only power is unsubscribing that one address —
# it cannot confirm, read, or change anything else. Both tokens
# are 256-bit random (secrets.token_urlsafe(32)). Unsubscribe
# DELETES the row (and its send records) outright — the privacy
# page says the address is deleted on unsubscribe, so deletion is
# what the code does.
#
# Sending: on-box local submission to the estate's own Postfix,
# envelope/header sender noreply@sentinelsafeguard.net. noreply@
# is a registered send-as identity (sender_logins owners:
# sentinel@/skyler@/omid@); no new credential is created and no
# sender rule is changed. The transport is SMTP to 127.0.0.1:25
# (Postfix trusts loopback processes — mynetworks is loopback
# only), with the local sendmail binary as fallback. Why not
# sendmail first: the sentinel-live systemd unit is hardened
# (ProtectSystem=strict + NoNewPrivileges), which strips the
# setgid the Postfix sendmail binary needs to write the maildrop
# queue — inside the service it exits 75, while SMTP submission
# needs no filesystem privilege at all. Both routes were verified
# live 2026-10-31 to arrive DKIM-signed (d=sentinelsafeguard.net,
# s=mail). SL_SENDMAIL_PATH is a test seam only.
KC_ALERTS_FROM = "noreply@sentinelsafeguard.net"
_KC_SENDMAIL = os.environ.get("SL_SENDMAIL_PATH", "/usr/sbin/sendmail")
_KC_PENDING_MAX_AGE_DAYS = 30


def _kc_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _kc_send_email(to: str, subject: str, body: str,
                   extra_headers=()) -> bool:
    """One plain-text email via on-box local submission to
    Postfix: SMTP to 127.0.0.1:25 first, the local sendmail
    binary as fallback (see the section header for why the order
    is this way around). Returns True only when Postfix accepted
    the message. The recipient and tokens are never logged —
    failures log a class only (the Command automation pattern).
    Headers are kept wire-ASCII via RFC 2047 encoding, because
    raw non-ASCII headers make Postfix mark a message
    SMTPUTF8-required and Dovecot LMTP does not offer SMTPUTF8."""
    import email.header
    import email.utils
    import smtplib
    subject = re.sub(r"[\r\n]+", " ", str(subject or ""))[:200]
    subject = email.header.Header(
        subject, charset="utf-8", header_name="Subject").encode()
    lines = ["From: " + KC_ALERTS_FROM,
             "To: " + str(to),
             "Subject: " + subject,
             "Date: " + email.utils.formatdate(localtime=True),
             "MIME-Version: 1.0",
             "Content-Type: text/plain; charset=utf-8",
             "Content-Transfer-Encoding: 8bit"]
    for _h in extra_headers:
        lines.append(_h)
    msg = "\r\n".join(lines) + "\r\n\r\n" + str(body or "") + "\n"
    try:
        with smtplib.SMTP("127.0.0.1", 25, timeout=20) as smtp:
            refused = smtp.sendmail(KC_ALERTS_FROM, [str(to)],
                                    msg.encode("utf-8"))
        if not refused:
            return True
        log.warning("kc-alerts: smtp submission refused a recipient")
    except Exception:
        log.warning("kc-alerts: smtp submission failed (class=smtp)")
    try:
        p = subprocess.run([_KC_SENDMAIL, "-f", KC_ALERTS_FROM, str(to)],
                           input=msg.encode("utf-8"),
                           stdout=subprocess.PIPE, stderr=subprocess.PIPE,
                           timeout=30)
    except (FileNotFoundError, subprocess.TimeoutExpired, OSError):
        log.warning("kc-alerts: sendmail unavailable or failed (class=os)")
        return False
    if p.returncode != 0:
        log.warning("kc-alerts: sendmail exit %s", p.returncode)
        return False
    return True


def _kc_plain_body(markdown_text: str) -> str:
    """A readable plain-text rendering of a news item's Markdown
    body for email: headings lose their #'s, bold markers drop,
    links become 'text (url)'. Deliberately simple — email gets
    the words, the site keeps the formatting."""
    out = []
    for line in str(markdown_text or "").splitlines():
        line = re.sub(r"^\s{0,3}#{1,6}\s*", "", line)
        line = re.sub(r"\*\*([^*]+)\*\*", r"\1", line)
        line = re.sub(r"\[([^\]]+)\]\((https?://[^)\s]+)\)",
                      r"\1 (\2)", line)
        out.append(line)
    return "\n".join(out).strip()


def _kc_alert_email(item, unsub_token: str):
    """(subject, body, headers) for one alert email to one
    confirmed subscriber — the per-subscriber unsubscribe token
    is what makes each copy's one-click link single-purpose."""
    slug = str(item.get("slug") or "")
    title = str(item.get("title") or "KC Scam Alert")
    try:
        day = datetime.strptime(str(item.get("date") or ""),
                                "%Y-%m-%d").date()
        date_long = "%s %d, %d" % (day.strftime("%B"), day.day, day.year)
    except (TypeError, ValueError):
        date_long = str(item.get("date") or "")
    unsub_url = (_SITE_BASE + "/kc-alerts/unsubscribe?token="
                 + unsub_token)
    body = ("KC Scam Alert — %s\n%s\n\n%s\n"
            % (title, date_long, str(item.get("summary") or "")))
    plain = _kc_plain_body(item.get("body") or "")
    if plain:
        body += "\n" + plain[:6000] + "\n"
    body += ("\nRead this alert on the site:\n%s/sentinel-news/%s\n"
             "\nAll Kansas City alerts:\n%s/kc-scam-alerts\n"
             "\n--\n"
             "You are receiving this because you subscribed to KC "
             "Scam Alerts from Sentinel Safeguard and confirmed "
             "your address. One click unsubscribes you — no login, "
             "and your address is deleted:\n%s\n"
             % (_SITE_BASE, slug, _SITE_BASE, unsub_url))
    headers = ("List-Unsubscribe: <" + unsub_url + ">",
               "List-Unsubscribe-Post: List-Unsubscribe=One-Click")
    return "KC Scam Alert: " + title, body, headers


def _kc_dispatch_sync(item, force=False) -> dict:
    """Send one published KC alert to every CONFIRMED subscriber
    who has not already been sent this slug. Synchronous sqlite +
    sendmail; callers run it in a thread. kc_alert_sends is the
    dedupe ledger: a re-push, an edit, or a CLI re-run can never
    mail the same subscriber the same alert twice. Counts only in
    the result and the log — never an address."""
    slug = str(item.get("slug") or "")
    sent = skipped = failed = 0
    conn = sqlite3.connect(DB_PATH, timeout=30)
    try:
        rows = conn.execute(
            "SELECT id, email, unsub_token FROM kc_subscribers "
            "WHERE status='confirmed'").fetchall()
        for sub_id, addr, token in rows:
            already = conn.execute(
                "SELECT 1 FROM kc_alert_sends WHERE slug=? AND "
                "subscriber_id=?", (slug, sub_id)).fetchone()
            if already and not force:
                skipped += 1
                continue
            subject, body, headers = _kc_alert_email(item, token)
            if _kc_send_email(addr, subject, body, headers):
                conn.execute(
                    "INSERT OR IGNORE INTO kc_alert_sends"
                    "(slug, subscriber_id, sent_at) VALUES(?,?,?)",
                    (slug, sub_id, _utcnow()))
                conn.commit()
                sent += 1
            else:
                failed += 1
    finally:
        conn.close()
    log.info("kc-alerts dispatch: slug=%s sent=%d skipped=%d failed=%d",
             slug, sent, skipped, failed)
    return {"sent": sent, "skipped": skipped, "failed": failed}


async def _kc_maybe_dispatch(item, was_published: bool):
    """The publish-flow hook, called from the news upsert after
    the item file is written. Fires only on the TRANSITION into
    published for an item that belongs on the KC Scam Alerts page
    (scope Kansas City + Threat Watch — the _kc_scam_alerts
    definition), and never lets a mail failure fail the publish:
    the desk's state and the site's file already agree at this
    point, and the send ledger makes a later CLI re-run safe."""
    try:
        if was_published:
            return
        if str(item.get("state") or "") != "published":
            return
        if str(item.get("scope") or "") != "Kansas City":
            return
        if str(item.get("tag") or "") != "Threat Watch":
            return
        await asyncio.to_thread(_kc_dispatch_sync, item)
    except Exception:
        log.exception("kc-alerts dispatch failed (publish unaffected)")


# ------------------------------------------------------- breach domain watch
# R4-S5-2026-10-31 (item 14): BREACH-CHECK DOMAIN WATCH — a
# business registers ONE domain and gets ONE email when a NEW
# breach entry affecting that domain appears.
#
# DATA-SOURCE FINDING (the design constraint, recorded in the
# lane evidence): /breach-check has NO local breach store and
# stores nothing it looks up (pinned by
# tests/test_breach_check_2026_10_27.py). Its email leg proxies
# XposedOrNot live, and its card details come from a cached copy
# of XposedOrNot's /v1/breaches metadata corpus
# (_breach_corpus_parse -> _breach_corpus_cache, refreshed at
# most every 6 hours). That corpus — the parsed card dicts
# {name, date, domain, exposed_data, password_risk,
# exposed_records} — is therefore the ONLY site-side breach
# store that exists, and it is the store this watch diffs. No
# breach records are read from Sentinel Command: there is no
# site-side bridge to Command breach data, and building one is
# outside this lane; the boundary is stated in the evidence.
#
# Machinery: a deliberate mirror of the KC scam-alerts
# subscriptions above — same double opt-in (PENDING row +
# confirmation email; only the link's click activates), same
# token discipline (confirm token stored as a SHA-256 hash and
# burned on use; unsubscribe token plaintext by design because
# it must ride every notice and its only power is removing that
# one watch), same sender/transport (_kc_send_email), same
# per-IP rate limits, same Turnstile gate BEFORE storage, and
# the same deletion-on-unsubscribe. Differences: a watch row
# also stores the ONE watched domain, and the send ledger is
# breach_watch_sends keyed (entry_key, watch_id).
#
# Diff: tools/breach_watch_diff.py (systemd timer, estate
# style) calls _bw_watch_run, which reads the corpus through
# the existing _breach_corpus seam and diffs it against the
# breach_watch_seen ledger. The FIRST successful run only
# seeds the ledger (plus a sentinel baseline row) and sends
# NOTHING — the historical corpus is not "new". An entry whose
# sends all succeed (or which matches no watcher) is marked
# seen; an entry with a failed send stays unseen so the next
# run retries it, and breach_watch_sends makes that retry
# replay-safe (no watcher is ever mailed twice for one entry).
#
# MATCH RULE (documented, unit-tested): normalize both domains
# (lowercase, scheme/path/port stripped, leading www. dropped),
# then a watch matches when the entry's affected domain and the
# watched domain are the same domain OR share the same
# REGISTRABLE domain — so watching shop.example.com matches a
# breach entry for example.com (its registrable parent), an
# entry for example.com matches a watch on example.com exactly,
# and an entry for mail.example.com matches a watch on
# example.com. Registrable = last two labels, or last three
# when the TLD is a two-letter ccTLD under a common second
# level (example.co.uk style). example.com never matches
# example.com.evil.com or other.com.
#
# NOTICE CONTENT RULE (standing rule): a notice carries ONLY
# the breach name, the affected domain, the breach date the
# corpus reports, the kinds of data the corpus reports exposed
# (category names — the same metadata the public /breach-check
# cards show), the date this watch first saw the entry, and
# the reporting source named in words (XposedOrNot). NEVER a
# link to leaked data, never breach contents, never an upstream
# URL: the only links in a notice are Sentinel's own
# /breach-check page and the notice's own unsubscribe link.
_BW_BASELINE_KEY = "\x00baseline"
_BW_MULTI_SLD = frozenset((
    "ac", "co", "com", "edu", "go", "gov", "ne", "net", "or",
    "org"))
_BW_DOMAIN_RE = re.compile(
    r"(?=.{4,253}$)"
    r"(?:[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?\.)+"
    r"[a-z]{2,63}$")


def _bw_normalize_domain(raw) -> str:
    """A pasted domain or URL -> the bare lowercase domain, or
    '' when the shape is not a plausible dotted domain. Leading
    www. is dropped: www.example.com and example.com are the
    same watch and the same breach target."""
    d = str(raw or "").strip().lower().rstrip(".")
    for prefix in ("https://", "http://"):
        if d.startswith(prefix):
            d = d[len(prefix):]
            break
    d = d.split("/")[0].split("?")[0].split("#")[0]
    d = d.split(":")[0].rstrip(".")
    if d.startswith("www."):
        d = d[4:]
    if not d or "@" in d or any(c.isspace() for c in d):
        return ""
    if not _BW_DOMAIN_RE.fullmatch(d):
        return ""
    return d


def _bw_registrable(domain: str) -> str:
    labels = str(domain or "").split(".")
    if len(labels) <= 2:
        return domain
    if len(labels[-1]) == 2 and labels[-2] in _BW_MULTI_SLD:
        return ".".join(labels[-3:])
    return ".".join(labels[-2:])


def _bw_domains_match(watched: str, entry_domain: str) -> bool:
    """The documented match rule (see the section header)."""
    w = _bw_normalize_domain(watched)
    e = _bw_normalize_domain(entry_domain)
    if not w or not e:
        return False
    return w == e or _bw_registrable(w) == _bw_registrable(e)


def _bw_notice_email(entry, first_seen_at: str, watch_domain: str,
                     unsub_token: str):
    """(subject, body, headers) for ONE domain-watch notice to
    ONE confirmed watcher. Content is the allowed-fields list
    from the section header and nothing else — in particular no
    URL except Sentinel's own breach-check page and this
    watch's unsubscribe link."""
    name = str(entry.get("name") or "Unnamed breach")
    domain = _bw_normalize_domain(entry.get("domain")) \
        or str(entry.get("domain") or "")
    date = str(entry.get("date") or "")
    exposed = entry.get("exposed_data")
    if isinstance(exposed, list) and exposed:
        kinds = ", ".join(str(x) for x in exposed)
    else:
        kinds = "not stated in the reporting data"
    unsub_url = (_SITE_BASE + "/breach-watch/unsubscribe?token="
                 + unsub_token)
    body = (
        "Sentinel Safeguard Breach Watch\n"
        "\n"
        "A new breach entry affecting a domain you watch has "
        "appeared in the public breach data behind Sentinel's "
        "Breach Check.\n"
        "\n"
        "Breach (service or site name, as reported): %s\n"
        "Affected domain: %s\n"
        "Your watched domain: %s\n"
        "Breach date reported: %s\n"
        "Kinds of data reported exposed: %s\n"
        "First seen by this watch: %s\n"
        "Reporting source: XposedOrNot public breach metadata "
        "(the same source Sentinel's Breach Check page uses).\n"
        "\n"
        "What to do: if you have an account with that service, "
        "change its password (and anywhere you reused it) and "
        "turn on multi-factor authentication. You can check an "
        "email address against known breaches any time on "
        "Sentinel's Breach Check page:\n"
        "%s/breach-check\n"
        "\n"
        "--\n"
        "You are receiving this because you registered this "
        "domain with Sentinel's Breach Watch and confirmed your "
        "address. This notice names the breach and the kinds of "
        "data reported — it never links to or includes leaked "
        "data. One click stops these notices and deletes your "
        "watch:\n%s\n"
        % (name, domain, watch_domain,
           date or "not stated in the reporting data", kinds,
           str(first_seen_at or "")[:10], _SITE_BASE, unsub_url))
    headers = ("List-Unsubscribe: <" + unsub_url + ">",
               "List-Unsubscribe-Post: List-Unsubscribe=One-Click")
    return ("Breach Watch: " + name + " affects " + domain,
            body, headers)


def _bw_diff_sync(by_name, now_iso=None) -> dict:
    """Diff one corpus snapshot ({breachID: card dict}, the
    _breach_corpus shape) against the seen ledger and mail every
    CONFIRMED watcher of each genuinely new matching entry
    exactly once. Synchronous sqlite + mail; callers run it in a
    thread or a tool process. Counts only — never an address."""
    now_iso = now_iso or _utcnow()
    entries = {}
    for key, meta in (by_name or {}).items():
        if isinstance(key, str) and key and isinstance(meta, dict):
            entries[key] = meta
    sent = skipped = failed = new_count = 0
    conn = sqlite3.connect(DB_PATH, timeout=30)
    try:
        seen = {r[0] for r in conn.execute(
            "SELECT entry_key FROM breach_watch_seen").fetchall()}
        if _BW_BASELINE_KEY not in seen:
            # First successful run ever: seed, send nothing.
            for key in entries:
                conn.execute(
                    "INSERT OR IGNORE INTO breach_watch_seen"
                    "(entry_key, first_seen_at) VALUES(?,?)",
                    (key, now_iso))
            conn.execute(
                "INSERT OR IGNORE INTO breach_watch_seen"
                "(entry_key, first_seen_at) VALUES(?,?)",
                (_BW_BASELINE_KEY, now_iso))
            conn.commit()
            log.info("breach-watch: baseline seeded entries=%d",
                     len(entries))
            return {"baseline": True, "available": True,
                    "entries": len(entries), "new": 0, "sent": 0,
                    "skipped": 0, "failed": 0}
        watches = conn.execute(
            "SELECT id, email, domain, unsub_token FROM "
            "breach_watches WHERE status='confirmed'").fetchall()
        for key in sorted(entries):
            if key in seen:
                continue
            new_count += 1
            entry = entries[key]
            entry_failed = False
            for watch_id, addr, wdomain, token in watches:
                if not _bw_domains_match(
                        wdomain, entry.get("domain") or ""):
                    continue
                already = conn.execute(
                    "SELECT 1 FROM breach_watch_sends WHERE "
                    "entry_key=? AND watch_id=?",
                    (key, watch_id)).fetchone()
                if already:
                    skipped += 1
                    continue
                subject, body, headers = _bw_notice_email(
                    entry, now_iso, wdomain, token)
                if _kc_send_email(addr, subject, body, headers):
                    conn.execute(
                        "INSERT OR IGNORE INTO "
                        "breach_watch_sends(entry_key, watch_id, "
                        "sent_at) VALUES(?,?,?)",
                        (key, watch_id, now_iso))
                    conn.commit()
                    sent += 1
                else:
                    failed += 1
                    entry_failed = True
            if not entry_failed:
                conn.execute(
                    "INSERT OR IGNORE INTO breach_watch_seen"
                    "(entry_key, first_seen_at) VALUES(?,?)",
                    (key, now_iso))
                conn.commit()
    finally:
        conn.close()
    log.info("breach-watch diff: new=%d sent=%d skipped=%d "
             "failed=%d", new_count, sent, skipped, failed)
    return {"baseline": False, "available": True,
            "entries": len(entries), "new": new_count,
            "sent": sent, "skipped": skipped, "failed": failed}


async def _bw_watch_run() -> dict:
    """One full watch cycle: read the breach corpus through the
    existing _breach_corpus seam (cache-aware; a failed refresh
    with no cache at all means NO diff and NO seeding — an
    unavailable corpus is never mistaken for an empty one),
    then diff + notify in a thread."""
    by_name, available = await _breach_corpus()
    if not available:
        log.warning("breach-watch: corpus unavailable — diff "
                    "skipped, nothing seeded or sent")
        return {"baseline": False, "available": False,
                "entries": 0, "new": 0, "sent": 0, "skipped": 0,
                "failed": 0}
    return await asyncio.to_thread(_bw_diff_sync, by_name)


@app.post("/api/breach-watch/subscribe")
async def api_breach_watch_subscribe(request: Request):
    # R4-S5-2026-10-31 (item 14): step one of the double opt-in,
    # mirroring /api/kc-alerts/subscribe exactly — per-IP rate
    # limit first, Turnstile verified BEFORE anything is stored,
    # strict email + domain validation. A subscribe NEVER
    # activates a watch: it stores a PENDING row and emails a
    # confirmation link. An already-confirmed address gets the
    # same generic success with nothing stored or sent (no list
    # enumeration, no mail-bomb vector); a pending or previously
    # unsubscribed address mints fresh tokens (and may correct
    # its domain while still pending).
    rate_limit(request, max_hits=5, window=600)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    email = _s(body, "email").strip().lower()
    if not _breach_email_shape(email):
        raise HTTPException(400, "A valid email address is required.")
    domain = _bw_normalize_domain(_s(body, "domain"))
    if not domain:
        raise HTTPException(
            400, "Enter one valid domain to watch, like "
                 "example.com.")
    confirm_token = secrets.token_urlsafe(32)
    unsub_token = secrets.token_urlsafe(32)
    now = _utcnow()
    send_it = False
    async with await _db() as db:
        await db.execute(
            "DELETE FROM breach_watches WHERE status='pending' "
            "AND created_at < ?",
            ((datetime.now(timezone.utc)
              - timedelta(days=_KC_PENDING_MAX_AGE_DAYS))
             .isoformat(timespec="seconds"),))
        row = (await (await db.execute(
            "SELECT id, status FROM breach_watches WHERE email=?",
            (email,))).fetchone())
        if row is None:
            await db.execute(
                "INSERT INTO breach_watches(email, domain, "
                "confirm_token_hash, unsub_token, status, "
                "created_at, ip) VALUES(?,?,?,?,'pending',?,?)",
                (email, domain, _kc_token_hash(confirm_token),
                 unsub_token, now, _client_ip(request)))
            send_it = True
        elif row[1] == "confirmed":
            send_it = False
        else:
            await db.execute(
                "UPDATE breach_watches SET domain=?, "
                "confirm_token_hash=?, unsub_token=?, "
                "status='pending', created_at=?, confirmed_at='' "
                "WHERE id=?",
                (domain, _kc_token_hash(confirm_token),
                 unsub_token, now, row[0]))
            send_it = True
        await db.commit()
    if send_it:
        link = (_SITE_BASE + "/breach-watch/confirm?token="
                + confirm_token)
        ok = await asyncio.to_thread(
            _kc_send_email, email,
            "Confirm your Breach Watch for " + domain,
            "You (or someone using this address) asked Sentinel "
            "Safeguard to watch the domain " + domain + " and "
            "email you if a new breach entry affecting it "
            "appears in the public breach data behind Sentinel's "
            "Breach Check.\n\n"
            "Confirm this watch — and only this watch — by "
            "opening this link:\n" + link + "\n\n"
            "Until that link is opened, the watch is not active "
            "and you will receive no notices. If you did not ask "
            "for this, do nothing: the request expires on its "
            "own and no notices will ever be sent.\n\n"
            "What you are signing up for, plainly: your email "
            "address and the one domain above, used only to send "
            "you a notice when a new breach entry matches that "
            "domain. A notice names the breach, its date, and "
            "the kinds of data reported exposed — it never links "
            "to or includes leaked data. Every notice carries a "
            "one-click unsubscribe link, and unsubscribing "
            "deletes your watch.\n")
        if not ok:
            raise HTTPException(
                503, "The confirmation email could not be sent "
                     "right now — please try again in a bit.")
    return {"ok": True}


def _bw_result(request: Request, heading: str, message: str,
               status_code: int = 200):
    # ESTATE-SIMPLIFY-2026-11-02: one shared subscribe-result design.
    return templates.TemplateResponse(
        request, "subscribe_result.html",
        _ctx(request, heading=heading, message=message,
             cta_href="/tools#breach-check", cta_label="Go to Breach Check"),
        status_code=status_code)


@app.get("/breach-watch/confirm", response_class=HTMLResponse)
async def breach_watch_confirm(request: Request):
    # Step two of the double opt-in, mirroring the KC confirm:
    # the token is looked up by hash and BURNED on use; an
    # unknown, used, or malformed token gets the same plain
    # refusal page.
    rate_limit(request, max_hits=20, window=600)
    token = (request.query_params.get("token") or "").strip()
    if not token or len(token) > 200:
        return _bw_result(
            request, "That link did not confirm anything",
            "The confirmation link is missing or has already "
            "been used. If you still want a Breach Watch, "
            "register again on the Breach Check page and use the "
            "fresh link that arrives.", 400)
    digest = _kc_token_hash(token)
    async with await _db() as db:
        row = (await (await db.execute(
            "SELECT id FROM breach_watches WHERE "
            "confirm_token_hash=? AND status='pending'",
            (digest,))).fetchone())
        if row is None:
            return _bw_result(
                request, "That link did not confirm anything",
                "The confirmation link is unknown or has already "
                "been used. If you still want a Breach Watch, "
                "register again on the Breach Check page and use "
                "the fresh link that arrives.", 400)
        await db.execute(
            "UPDATE breach_watches SET status='confirmed', "
            "confirm_token_hash='', confirmed_at=? WHERE id=?",
            (_utcnow(), row[0]))
        await db.commit()
    log.info("breach-watch: a watch was confirmed")
    return _bw_result(
        request, "Your Breach Watch is active",
        "Your Breach Watch is confirmed. When a new breach "
        "entry affecting your domain appears in the public "
        "breach data behind the Breach Check, one notice will "
        "arrive by email from noreply@sentinelsafeguard.net. "
        "Every notice carries a one-click unsubscribe link — no "
        "login, and unsubscribing deletes your watch.")


async def _bw_do_unsubscribe(token: str) -> bool:
    """Delete the watch row a valid unsubscribe token names —
    the watch, its tokens, and its send records go, so a later
    diff has no row to send to. The global seen ledger stays:
    it records the corpus, not any watcher."""
    if not token or len(token) > 200:
        return False
    async with await _db() as db:
        row = (await (await db.execute(
            "SELECT id FROM breach_watches WHERE unsub_token=?",
            (token,))).fetchone())
        if row is None:
            return False
        await db.execute(
            "DELETE FROM breach_watch_sends WHERE watch_id=?",
            (row[0],))
        await db.execute(
            "DELETE FROM breach_watches WHERE id=?", (row[0],))
        await db.commit()
    log.info("breach-watch: a watch was removed by unsubscribe")
    return True


@app.get("/breach-watch/unsubscribe", response_class=HTMLResponse)
async def breach_watch_unsubscribe(request: Request):
    # One-click unsubscribe — the link in every notice email,
    # honored immediately. A repeat click or a guessed token
    # lands on the same neutral page.
    rate_limit(request, max_hits=20, window=600)
    await _bw_do_unsubscribe(
        (request.query_params.get("token") or "").strip())
    return _bw_result(
        request, "Your Breach Watch is removed",
        "If this address had a Breach Watch, it has been "
        "removed and its record deleted — no more notices will "
        "be sent to it. You can register a domain again any "
        "time on the Breach Check page.")


@app.post("/breach-watch/unsubscribe")
async def breach_watch_unsubscribe_post(request: Request):
    # RFC 8058 one-click: mail providers POST the token from
    # the List-Unsubscribe header. Same deletion, machine answer.
    rate_limit(request, max_hits=20, window=600)
    token = (request.query_params.get("token") or "").strip()
    if not token:
        try:
            form = await request.form()
            token = str(form.get("token") or "").strip()
        except Exception:
            token = ""
    await _bw_do_unsubscribe(token)
    return {"ok": True}


# ------------------------------------------------------------------ pages
# ROUND2-2026-10-31 (item 2): the Spanish core site. The map is
# the whole parity contract — only these English pages have a
# Spanish twin, and the language switcher in the shared chrome
# (base.html / base_es.html) points each page at its own twin.
# Pages outside the map fall back to the Spanish home
# (from English) or the English home (from Spanish) — an entry
# point, never a fake twin. (C-04, GROWTH-2026-11-07: the EN
# untwinned fallback changed from /es/servicios to /es.)
_ES_COUNTERPARTS = {
    # ESTATE-PROGRAM-2026-11-02 (Item R8): the Spanish landing
    # page is the home page's Spanish counterpart.
    "/": "/es",
    "/services": "/es/servicios",
    "/book": "/es/reservar",
    "/contact": "/es/contacto",
    # COMPLAINTS-2026-11-21: the complaints page's Spanish twin.
    "/complaints": "/es/quejas",
    # SUPPORT-PAGE-2026-11-28: the Support page's Spanish twin.
    "/support": "/es/apoyo",
    # DOWNLOAD-SUBMISSIONS-2026-11-26: the Verified Dev
    # submission door's Spanish twin.
    "/submit-download": "/es/enviar-descarga",
    # FLAGSHIP-PAGES-2026-11-26: the flagship product pages'
    # Spanish twins.
    "/products/command-app": "/es/productos/command-app",
    "/products/hermes": "/es/productos/hermes",
    "/products/sentinel-mail": "/es/productos/sentinel-mail",
    "/products/sentinel-academy": "/es/productos/sentinel-academy",
    "/products/aegis": "/es/productos/aegis",
    "/products/offleash-music": "/es/productos/offleash-music",
    "/products/ogre-browser": "/es/productos/ogre-browser",
    "/products/nitrocore": "/es/productos/nitrocore",
    # GROWTH-SITE-B-2026-11-07 (Items 5+7): the Refer-a-Business
    # and Get-the-Widget pages' Spanish twins.
    "/refer": "/es/recomendar",
    # FEATURE-WAVE-2026-11-09 (Item 19): the referral card twin.
    "/refer/card": "/es/recomendar/tarjeta",
    "/get-the-widget": "/es/obtener-el-widget",
    "/services/landlords-property-managers":
        "/es/servicios/propietarios-y-administradores",
    "/services/churches": "/es/servicios/iglesias",
    "/services/small-medical-offices":
        "/es/servicios/consultorios-medicos-pequenos",
    # GEOCAMS-2026-11-06: the cameras page's Spanish twin.
    "/geopolitical-cameras": "/es/camaras-geopoliticas",
    # GROWTH-2026-11-07 (Lane 3): the What We Found series index's
    # Spanish twin (story pages twin by prefix swap in _lang_paths).
    "/what-we-found": "/es/lo-que-encontramos",
    # GROWTH-2026-11-07 (Lane SITE-A): the prices page's Spanish
    # twin lives at the Spanish slug /precios (the /precios
    # decision — see the precios route), the scorecard's twin
    # under /es/, and the Trust Center's twin at /es/confianza.
    "/prices": "/precios",
    "/security-scorecard": "/es/evaluacion-de-seguridad",
    "/trust": "/es/confianza",
    # ELEVATION-F6-2026-11-07: KC Cyber Week's Spanish twin.
    "/kc-cyber-week": "/es/semana-ciberseguridad",
    # MORE-CONTENT-2026-11-09: the library, the week archive,
    # and the KC Threat Pulse twins.
    "/library": "/es/biblioteca",
    "/kc-cyber-week/archive": "/es/semana-ciberseguridad/archivo",
    "/kc-threat-pulse": "/es/pulso-de-amenazas",
    # FEATURE-WAVE-2026-11-09 (Site Lane 2, Items 9 + 18): the
    # public status page and the guided home check twins.
    "/system-status": "/es/estado-del-sistema",
    "/home-check": "/es/revision-del-hogar",
    # FEATURE-WAVE-2026-11-09 (Items 20/24/25/30): the scam
    # archive index, the overnight-automation page, the
    # password-health checkup, and the breach explainer twins.
    "/scam-archive": "/es/archivo-de-estafas",
    # NEWS-ARCHIVE-2026-11-27: the news month archive's and the
    # news search's Spanish twins.
    "/sentinel-news/archive": "/es/noticias/archivo",
    "/sentinel-news/search": "/es/noticias/buscar",
    "/while-you-sleep": "/es/mientras-duermes",
    "/password-checkup": "/es/revision-de-contrasenas",
    "/email-in-a-breach": "/es/correo-en-una-filtracion",
}
_EN_COUNTERPARTS = {v: k for k, v in _ES_COUNTERPARTS.items()}


def _lang_paths(path: str):
    """(en_path, es_path) for the switcher on `path`."""
    if path in _ES_COUNTERPARTS:
        return path, _ES_COUNTERPARTS[path]
    if path in _EN_COUNTERPARTS:
        return _EN_COUNTERPARTS[path], path
    # GROWTH-2026-11-07 (Lane 3): story pages twin by prefix swap,
    # so the switcher on a story lands on the SAME story in the
    # other language, never on a generic fallback.
    if path.startswith("/what-we-found/"):
        return path, "/es/lo-que-encontramos/" + \
            path[len("/what-we-found/"):]
    if path.startswith("/es/lo-que-encontramos/"):
        return "/what-we-found/" + \
            path[len("/es/lo-que-encontramos/"):], path
    # MORE-CONTENT-2026-11-09: library explainers twin by prefix
    # swap, the story pattern — same explainer, other language.
    if path.startswith("/library/"):
        return path, "/es/biblioteca/" + path[len("/library/"):]
    if path.startswith("/es/biblioteca/"):
        return "/library/" + path[len("/es/biblioteca/"):], path
    # FEATURE-WAVE-2026-11-09 (Item 20): scam archive type
    # pages twin by prefix swap, the library pattern — the
    # type slugs are the shared taxonomy keys in both
    # languages.
    if path.startswith("/scam-archive/"):
        return path, "/es/archivo-de-estafas/" + \
            path[len("/scam-archive/"):]
    if path.startswith("/es/archivo-de-estafas/"):
        return "/scam-archive/" + \
            path[len("/es/archivo-de-estafas/"):], path
    # NEWS-ARCHIVE-2026-11-27: news month pages twin by prefix
    # swap, the scam-archive pattern — the YYYY-MM slug is the
    # shared key in both languages.
    if path.startswith("/sentinel-news/archive/"):
        return path, "/es/noticias/archivo/" + \
            path[len("/sentinel-news/archive/"):]
    if path.startswith("/es/noticias/archivo/"):
        return "/sentinel-news/archive/" + \
            path[len("/es/noticias/archivo/"):], path
    if path.startswith("/es/"):
        return "/", path
    return path, "/es"


def _lang_paired(path: str) -> bool:
    """SEO-2026-11-25: True only for a real twin in the map, so
    hreflang never points a page at a generic fallback."""
    return path in _ES_COUNTERPARTS or path in _EN_COUNTERPARTS


def _ctx(request: Request, **kw):
    _en_path, _es_path = _lang_paths(request.url.path)
    _cyber = _get_cyber_defcon()
    _geo = _get_geo_defcon()
    base = {"request": request, "now": _utcnow(),
            "en_path": _en_path, "es_path": _es_path,
            "lang_paired": _lang_paired(request.url.path),
            "turnstile_enabled": bool(
                (config.get("turnstile") or {}).get("enabled") is True),
            # DEFCON-RESHAPE-2026-10-27: every app page carries
            # the dual badge band (base.html) and the Operations
            # board reads both levels + histories; all getters are
            # cheap and never raise.
            "cyber_defcon": _cyber,
            "cyber_history": _get_cyber_history(),
            "geo_defcon": _geo,
            "geo_history": _get_geo_history(),
            # GROWTH-2026-11-07 (Lane SITE-A, Item S4-ii):
            # Spanish-named display copies for the ES chrome.
            "cyber_defcon_es": _defcon_es(
                _cyber, _CYBER_DEFCON_NAMES_ES),
            "geo_defcon_es": _defcon_es(
                _geo, _GEO_DEFCON_NAMES_ES),
            # SWEEP4-FIX-B (F-M1): per-level staleness flags for
            # the templates — a stale level renders with the
            # out-of-date wording, a fresh one exactly as before.
            "cyber_defcon_stale": _defcon_stale(_cyber),
            "geo_defcon_stale": _defcon_stale(_geo),
            # ADDITIONS2-2026-10-31 (item 5): the public status
            # strip in the shared footer (base.html). Sanitized at
            # this layer — see _status_strip() below; None renders
            # no strip at all (missing/stale monitor state is
            # never guessed at).
            # SUROWSKI-2026-11-08 (Umami): the self-hosted analytics
            # website id for the base templates' tracker tag — ""
            # unless analytics.enabled AND a well-formed id are
            # configured (the tag is never rendered otherwise).
            "analytics_website_id": _analytics_website_id(),
            "status_strip": _status_strip(),
            # ROUND3-2026-10-31 (items 1, 3, 7): the live pulse
            # band (base.html, under the header), the rotating
            # hero intel cards (index.html — every page pays the
            # same cheap getters; only the homepage renders them),
            # and the last-verified stamp (base.html footer, from
            # the shared monitor-state parser). All three are
            # sanitized at their builders and omit/hide when a
            # source has nothing true to say.
            "pulse": _pulse_data(),
            "hero_intel": _hero_intel(),
            "verified_stamp": _verified_stamp(),
            # ROUND3-2026-10-31 (Lane B): the DEFCON change banner
            # (item 8, base.html) and the morning brief card
            # (item 4). Both loaders are fail-closed.
            "defcon_notice": _load_defcon_notice(),
            "morning_brief": _load_morning_brief()}
    base.update(kw)
    return base


@app.get("/", response_class=HTMLResponse)
async def index(request: Request):
    # Front door = the public marketing homepage (owner order
    # 2026-10-23: "Homepage should be front door"). When the static
    # site is present, its index.html IS the homepage — serve the
    # exact bytes /index.html serves. Without a site dir (e.g. the
    # packaged server build), fall back to the operations landing
    # so / still works.
    home = _SITE_DIR / "index.html"
    if home.is_file():
        return FileResponse(home, media_type="text/html")
    return _operations_page(request)


# PRODUCTS-CONSOLIDATION-2026-11-16 (owner order 2026-11-16):
# /products is now THE catalog page. It carries (a) the finished
# product downloads (the DOWNLOADS_* snapshot below — the page
# absorbed /downloads, which now 301-redirects here), (b) the
# project catalog in PRODUCTS_CATALOG: every project from the
# GitHub-exit consolidation (28 projects accounted for in
# backups/github-exit/MANIFEST.md), each with the description
# it carried in its GitHub era and a standing label — Public,
# Private, or Local only — exactly as it stood on GitHub, and
# (c) the public face of the Developer section: visible to
# everyone, its contents locked behind the Sentinel Verified
# Dev badge in Sentinel Command.
#
# This supersedes the PRODUCTS-2026-10-30 GitHub-tribute design
# (featured shelf, achievements, donation block, and the rule
# that private repositories were never named): the account
# stands suspended, the estate has left GitHub, and the owner
# ordered the full catalog published here with standings shown.
# No link on the page points at GitHub. Descriptions for the
# 16 repositories the old snapshot carried are its GitHub API
# descriptions verbatim; the rest derive from each project's
# own README or estate records (provenance per project:
# sentinel-live-deploy/PRODUCTS-CONSOLIDATION-2026-11-16.md).
# Standings evidence: the 2026-11-15 products snapshot
# (unauthenticated GitHub API, type=public) lists 22 public
# repositories; HackProof stood public in the 2026-10-25
# security pass before its later deletion; the four private
# systems are the nightly-mirror fleet (2026-10-30 pull);
# Blackwire Contracting was never on GitHub.
#
# PRODUCTS_AS_OF / PRODUCTS_STATS stay below as the nightly
# refresh job's baked fallback pair (tools/products_refresh.py
# + _products_view) — they are no longer rendered on the page:
# the GitHub figures froze with the suspension and the catalog
# does not present them as current.
#
# PRODUCTS-FILES-AUDIT-2026-11-16 (owner order 2026-11-16):
# every Public-standing project with a surviving local repo now
# carries its ACTUAL files on its catalog card, served from
# this site's own shelf (/static/downloads/repos/): a source
# archive (git archive of the repo's HEAD) and a full git
# bundle (the clone-able repo itself), each with the size and
# SHA-256 of the shelved bytes. The literals below were read
# from the generated files, which were hash-verified on the
# shelf after install and pull-verified from the live page
# after deploy (record: sentinel-live-deploy/
# PRODUCTS-FILES-AUDIT-2026-11-16/RECORD.md). Four mirrors
# (Command-App, DogOS, Ogre-Browser and one more) arrived from
# the consolidation with shallow-truncated history; their
# bundles were rebuilt from healed copies whose missing
# ancestry was restored from sibling local trees of the same
# repos and proven complete by fsck + clone tests — the
# consolidation mirrors themselves were not modified.
# winget-pkgs carries an honest not-recovered note instead of
# files (no local copy exists — MANIFEST GAPS #1). The five
# locked projects (Private x4, Local only x1) carry NO files:
# their cards point at the Developer section lock, and no byte
# of their repos is in any public archive — the generation
# allowlist never opened their mirrors.
PRODUCTS_AS_OF = "October 30, 2026"
# SUPPORT-BLOCK-2026-11-27 (owner order 2026-11-27): the
# Support block returns to /products — the Bitcoin donation
# ask that stood on this page from 2026-10-30 until the
# 2026-11-16 consolidation retired it with the GitHub
# tribute, restored at the owner's direction alongside his
# Throne wishlist ("Just like we ask for donations through
# Bitcoin we should also ask for support on this wishlist").
# The address is the owner's established donation address,
# verbatim from the Donations section of his own profile
# README, exactly as the 2026-10-30 build carried it; the
# products test pins it byte-for-byte. The Throne handle is
# his @JesusTheHacker creator identity, confirmed from his
# own logged-in Throne share dialog 2026-11-27.
PRODUCTS_DONATION_BTC = "bc1qvydns2fmyjzj55wzxq7ta28nxdhcmu9l9m6yg0"
PRODUCTS_THRONE_URL = "https://throne.com/theonecalledjesus"
# PATREON-CARD-2026-11-28 (owner order 2026-11-28): a third
# Support card — the owner's Patreon, under the same
# @JesusTheHacker creator identity (page verified live
# 2026-11-28). A plain link-out card like Throne's: the card
# names no tiers, perks, or patron counts; it just links.
PRODUCTS_PATREON_URL = "https://www.patreon.com/c/JesusTheHacker"
# DONATE-LINK-BUTTON-2026-12-03 (owner ruling 2026-12-03):
# the card-donation channel is a plain link-out card like
# Throne's and Patreon's — one button to the Stripe Payment
# Link below, where the donor chooses the amount on
# Stripe's own page. It replaces the on-site form and its
# POST /support/donate Checkout-Session flow
# (DONATION-FORM-2026-12-02, landed in 438f04c) at the
# owner's direction: he is done with the form entirely.
# The link (plink_1UiL3PCAzPxnxm7nbEoie6ov, on the
# "Support Sentinel Safeguard" product
# prod_VjmxcfMf9ER6uq) was created 2026-12-02 as the
# bridge while the form was queued; its after-completion
# redirect returns donors to /support?donated=1, the
# thank-you state the page still renders. No secret and
# no server-side Stripe call remain: the
# /opt/sentinel-live/stripe.key file the form read is
# dormant once this lands (spec:
# sentinel-live-deploy/DONATION-FORM-2026-12-02.md).
DONATE_LINK_URL = \
    "https://donate.stripe.com/aFa00icFZ5L07Y7dr0bfO01"
# SUPPORT-PAGE-2026-11-28 (owner order 2026-11-28): the three
# channels above now live on the dedicated Support page
# (/support, twin /es/apoyo) — the single home for every
# support channel, present and future. /products keeps a
# compact pointer under its #support anchor. The constants
# keep their PRODUCTS_ names: they are the literals the
# support surfaces render, pinned byte-for-byte by the
# products and support-page suites.
PRODUCTS_STATS = {
    "public_repos": 18,
    "private_systems": 4,
    "total_releases": 108,
    "since": "September 2023",
    "winget_packages": 8,
    "winget_prs": 25,
    "winget_merged": 4,
}
# PRODUCTS-MODEL-PASS-2026-11-18 (owner rulings 2026-11-18):
# the two-tier model is now the page's classification law —
# the public catalog below is the PUBLIC shelf (finished
# products the owner distributes); the Developer section is
# the PRIVATE shelf (unfinished work and products never meant
# for public distribution), behind the dev-badge gate in
# Sentinel Command. A product moves dev -> public only on the
# owner's decision. Two consequences land here:
#   * HELLHOUND LIVES IN DEVS: the Hellhound.exe catalog entry
#     is REMOVED from this public list entirely — no public
#     card, no public files, no public previous versions. Its
#     entry lives in the Developer section data (Command's
#     _DEV_MANIFEST) and its bundle serves only through the
#     dev gate's audit-logged download path from the
#     non-public dev archive. Its public shelf files were
#     pulled 2026-11-18 (their URLs answer 404).
#   * The DOWNLOADS section is no longer rendered on
#     /products (templates/products.html + the nav doors):
#     presentation only — the DOWNLOADS_* snapshot below is
#     unchanged (other systems mirror it) and every file
#     stays live at its /static/downloads/ URL.
# DOWNLOADS-SECTION-RESTORE-2026-11-20 (owner order
# 2026-11-20, from the owner's own screenshot of the page:
# the catalog cards showed source archives and git bundles
# but no installables): the model pass's hide is REVERSED
# for the section itself — the Downloads section and its
# in-page jump link render on /products again from the
# same DOWNLOADS_* snapshot every release push already
# updates (the chrome nav doors stay as the model pass
# left them; /downloads still 301s here). The audit for
# this restore pull-verified the snapshot end to end: all
# 16 editions byte-identical to the literals below. The
# remaining Public catalog projects (Charon.exe,
# Cyra-Helper, sentinel-live) carry NO downloads row:
# no installable artifact for any of them exists on the
# shelf or in the estate archive — no row is invented;
# their cards keep carrying their repo files. One data
# consequence of rendering again: the NitroCore portable
# row's note named the Technicians-Toolkit, a Private
# project whose name renders nowhere on the public page
# under the DEV-CARDS-HIDE-2026-11-19 ruling — the note
# is reworded to the same facts without the name (the
# toolkit relationship stands in the source records,
# not on the public face) (record:
# sentinel-live-deploy/
# DOWNLOADS-SECTION-RESTORE-2026-11-20/RECORD.md).
# The public catalog therefore carried 27 entries; the full
# 28-project accounting stands in the consolidation record
# and the Developer section data.
# CLASSIFICATION-PASS-2026-11-19 (owner rulings 2026-11-19,
# project-by-project): HackProof and Sentinel-App are DELETED
# from the catalog entirely — not moved to dev. HackProof
# (Public, retired October 2026; its successor is Sentinel
# Academy) leaves with its card and both public shelf files
# (their URLs answer 404; the bytes rest in a dated holding
# directory on the box, and the cold GitHub-exit
# consolidation backup remains the archive of record).
# Sentinel-App (Private, locked card, no public files) was
# the Command App's superseded pre-rename repo — the same
# product stood on both shelves under two names.
# TheRealJesusTheHacker (Public, with files) was the former
# profile README repo, not a product: its founder pitch was
# harvested into /about (scrubbed — no GitHub references, no
# project index) before its entry was deleted and both
# public shelf files pulled to the same dated holding.
# winget-pkgs (Public, file-less) is DELETED in the same
# pass — the owner's words: nothing generic from Microsoft.
# Its entry and its not-recovered note are gone (the refresh
# job's baked stats are data machinery, not the catalog,
# and stay untouched). Aegis.exe MOVES public -> dev in the
# same pass, on the owner's ruling that it is not completely
# done: its card flips to a locked Private card and both
# public shelf files were pulled to the same dated holding
# (their URLs answer 404); its dev-archive bundle already
# exists (2026-11-15 set). OWNER CONDITION for Aegis's
# return to public: it ships a phone app with actual APKs.
# Argus.exe and Beerus.exe MOVE public -> dev in the next
# serialized step of the same pass, on the owner's rulings
# that neither is finished: Argus is not yet acting as
# premium antivirus software (OWNER CONDITION for its
# return: premium-grade AV behavior, then public release);
# Beerus is simply not done yet. Both cards flip to locked
# Private cards and their public shelf files were pulled
# to the same dated holding (URLs answer 404); both
# dev-archive bundles already exist (2026-11-15 set).
# DogOS and Lazarus.exe MOVED public -> dev in the same
# pass: DogOS on the owner's ruling (no reason stated);
# Lazarus is not completed — the owner's approval is its
# completion gate. Both cards flipped to locked Private
# cards and their public shelf files were pulled to the
# same dated holding; both dev-archive bundles already
# exist (2026-11-15 set). One further project was REMOVED
# from the catalog entirely under the owner's
# no-public-mention ruling: it is not named anywhere in
# this codebase, its public shelf files were pulled to
# the same dated holding, and the sentinel-live shelf
# archives were rebuilt from the scrubbed tree so no
# public surface carries it (record: sentinel-live-
# deploy/CLASSIFICATION-HACKPROOF-DELETE-2026-11-19/
# RECORD.md). ShibaCuddles, Sphinx, Technicians-Toolkit,
# and VectorZip MOVED public -> dev in the same pass:
# ShibaCuddles on the owner's ruling (no reason stated);
# Sphinx — the owner is unsure it is completely ready
# and Ogre already covers the ad/tracker-blocking job,
# so its separate point is in question; Technicians-
# Toolkit "for right now" (five of its eight bundle
# members moved to dev in this same pass as not ready);
# VectorZip is not ready yet — the owner has not had
# the chance to test it much. All four cards flipped to
# locked Private cards and their public shelf files were
# pulled to the same dated holding; all four dev-archive
# bundles already exist (2026-11-15 set).
# SOGHeatSeeker stays Private; its card copy was
# corrected to the owner's own characterization — a
# DDoS attack tool for the company's client
# penetration-testing work (the earlier "load
# generator" softening is gone). Blackwire Contracting
# stays in the catalog data (Local only) but is FULLY
# HIDDEN from the public rendering on the owner's
# ruling — no card, no name, no description
# (catalog_hidden, filtered in _catalog_view); its
# dev-side record is intact. The catalog data therefore
# carries 22 records (9 Public / 12 Private / 1 Local
# only), of which 21 render publicly (9 Public /
# 12 Private).
# DEV-CARDS-HIDE-2026-11-19 (owner ruling 2026-11-19,
# confirmed by explicit selection): the public rendering
# narrows again — ONLY the 9 Public entries render on
# /products. Every non-Public entry renders NOTHING on
# the public page: no card, no name, no description, no
# anchor. The Developer section's public face is its
# heading and its lock notice alone. The catalog DATA
# below is unchanged by this ruling — all 22 records
# stand with their standings, descriptions, and flags
# exactly as the classification pass left them, and the
# gated dev access behind the badge is untouched; the
# filter lives in _catalog_view.
# AEGIS-PUBLIC-RELEASE-2026-11-20 (owner order 2026-11-20,
# "Make the shield public"): Aegis.exe RETURNS dev -> public.
# The OWNER CONDITION from the classification pass is met —
# the phone app shipped with actual APKs (Android 1.0.4,
# custody-signed, owner-verified in hand: "It's good") —
# and the desktop edition stands at 1.1.3. Its card flips
# back to a Public card carrying the refreshed source pair
# (both source histories: desktop 1.1.3 + mobile 1.0.4),
# and Aegis joins the Downloads shelf as its seventh
# product in the same landing (record:
# aegis-public-release-2026-11-20/RECORD.md). The catalog
# data now carries 22 records (10 Public / 11 Private /
# 1 Local only); under DEV-CARDS-HIDE the 10 Public
# entries render.
# AEGIS-1.0.5-LANDING-2026-11-20: the Aegis pair is
# refreshed for the 1.0.5 ship — the mobile history now
# runs to 50a4c48 (automatic biometric unlock); the desktop
# history is unchanged at 0f685a8 (1.1.3).
# ACADEMY-1.1.4-LANDING-2026-11-20: the Academy pair is
# refreshed for the 1.1.4 ship — the source now runs to
# de8391a in the estate mirror (automatic biometric unlock
# on the PIN app lock); the desktop sources are unchanged
# in content at 1.0.3.
# HERMES-PUBLIC-RELEASE-2026-11-20 (owner's conditional
# order, 2026-11-20): the Hermes list is knocked to zero
# — 1:1 calls, the staged room, two group types, Settings
# + About, the premium polish pass, and biometric unlock
# (client 0.1.4) — so Hermes flips dev -> public as an
# official Sentinel app. Its card carries the source pair
# rebuilt from the estate mirror at de701b3, and Hermes
# joins the Downloads shelf as its eighth product in the
# same landing (record:
# hermes-public-release-2026-11-20/RECORD.md). The
# catalog data now carries 23 records (11 Public /
# 11 Private / 1 Local only); under DEV-CARDS-HIDE the
# 11 Public entries render.
PRODUCTS_CATALOG = [
    {"name": "Aegis.exe", "standing": "Public",
     "description": "Sentinel Safeguard's password manager and authenticator for Android and Windows — one master password guards stored logins and sign-in codes, local-first with no cloud copy; the desktop edition adds sealed file vaults.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/Aegis.exe-source.zip", "size": 412843,
          "sha256": "44cb58b2ff349f79f31e3e07a85645aa5f1fedbce20ade56f9c0e70c084a3bb8"},
         {"label": "Full git bundle",
          "file": "repos/Aegis.exe.bundle", "size": 493124,
          "sha256": "7408723b206fc476491765b9fe0428d7b31adfac2b9e5fb2abf64a9f3526e0db"}],
     "repo_snapshot": {"version": "1.0.5 / desktop 1.1.3", "date": "2026-11-21",
          "commit": "50a4c48c7cac0f677927252c1498a174e5c26d59"}},
    {"name": "Argus.exe", "standing": "Private",
     "description": "ARGUS.EXE — Sentinel Safeguard LLC antivirus & malware detector. All eyes. All detection.",
     "repo_locked": True},
    {"name": "Beerus.exe", "standing": "Private",
     "description": "Sentinel Safeguard's bootable drive-destruction key — Live Boot. NIST 800-88 sanitization with a certificate for every wipe.",
     "repo_locked": True},
    {"name": "Blackwire Contracting", "standing": "Local only",
     "description": "A contracting site built for Tor (onion) hosting — a public gate page plus a local contracts board. Built in November 2026 and never deployed; it was never a GitHub repository.",
     "repo_locked": True, "catalog_hidden": True},
    {"name": "Charon.exe", "standing": "Public",
     "description": "CHARON.EXE — Sentinel Safeguard LLC Windows driver updater. Nobody crosses without paying the toll: a restore point before every update.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/Charon.exe-source.zip", "size": 182278,
          "sha256": "2a63fd738fff72fdce93f0f17dd19dbfd51b30fae396ca7bf9f7a512de59da7b"},
         {"label": "Full git bundle",
          "file": "repos/Charon.exe.bundle", "size": 241874,
          "sha256": "4b18ba796e45a592a3231f72b9e724c2825d0381c3e425cf3a202a1a014a31c6"}],
     "repo_snapshot": {"version": "1.0.6", "date": "2026-11-25",
          "commit": "fc1da159dbabf3cf8604d2a4c0dd2783f128966a"}},
    {"name": "Command-App", "standing": "Public",
     "description": "Sentinel Command in a native app — clients, tickets, scheduling, money, and the CToS OSINT suite, mirroring the Command console.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/Command-App-source.zip", "size": 1732764,
          "sha256": "a43960950a9de755faa1a6d057d4fb4590ef86e2a8806ce118f9176fba32ae4a"},
         {"label": "Full git bundle",
          "file": "repos/Command-App.bundle", "size": 2017247,
          "sha256": "cae661865f4b536949fcced36c5edbf7ce316b2dc84a275d0136967671679398"}],
     "repo_snapshot": {"version": "1.7.38", "date": "2026-12-02",
          "commit": "47a8ad19ec8387223d1be95adca012e47384621b"}},
    # CYRA-CARD-2026-11-28 (owner go, 2026-11-28): description matched to
    # what is built and verified on AURORA (baseline
    # benchmarks/results/2026-11-28-aroura-baseline.md in her repo) and a
    # source snapshot for the coming sync. Still Private + repo_locked:
    # under DEV-CARDS-HIDE-2026-11-19 nothing of this record renders on the
    # public page. Previous text: "A Jarvis-style AI that lives 100% locally
    # on your own machines — one mind across Windows, Parrot Linux, and
    # Android bodies, owned by exactly one person." Backup:
    # app.py.bak-2026-11-28-cyra-card.
    {"name": "Cyra", "standing": "Private",
     "description": "A Jarvis-style AI that lives 100% locally on its owner's own machines, owned by exactly one person — her own windowed app, memory that survives restarts, owner-approved control of the PC (apps, windows, volume, clipboard, reminders and timers), 267 built-in Fabric patterns, and live web search. Windows body running today; Parrot Linux and Android bodies are in the codebase, not yet verified.",
     "repo_locked": True},
    {"name": "Cyra-Helper", "standing": "Public",
     "description": "Donate idle GPU time to a local AI.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/Cyra-Helper-source.zip", "size": 146131,
          "sha256": "bac0099a553dfb96abfb04bc1d71a11dbeab2362f372d700f014113282e6177c"},
         {"label": "Full git bundle",
          "file": "repos/Cyra-Helper.bundle", "size": 160958,
          "sha256": "fa45439c4481ffadc9f32afc3b521bc37da87961d8e122ac3079af8071bdb4db"}],
     "repo_snapshot": {"version": "0.1.3", "date": "2026-11-28",
          "commit": "7447d545c6ecc2d808c900ff79ee9101a2a93225"}},
    {"name": "DogOS", "standing": "Private",
     "description": "DogOS — a security and penetration-testing distro. All Dogs Go To Heaven.",
     "repo_locked": True},
    {"name": "Hermes", "standing": "Public",
     "description": "Hermes — Sentinel Safeguard's meeting app. Sign in with a Command account: 1:1 calls, an open-floor room where everyone can speak, a staged room where approved talkers hold the floor (the audience text chat stays open to all), group chats — text-only or with their own call room — and fingerprint unlock.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/Hermes-source.zip", "size": 389806,
          "sha256": "40b9ac3fbf0ea5ed5790e2e21fdb904dc7709a8a6ebc2a1abcf2c1984474ce80"},
         {"label": "Full git bundle",
          "file": "repos/Hermes.bundle", "size": 412923,
          "sha256": "4b5dd627540aa2765e983bda7b50b93f11822f0cbaee401c39ebf46f2b0c551b"}],
     "repo_snapshot": {"version": "1.0.7", "date": "2026-12-01",
          "commit": "ad5517323a268f8e573dbdfcf78ede1fca07b9d1"}},
    {"name": "Gitea", "standing": "Private",
     "description": "The estate's self-hosted Git server \u2014 the Developer section's repository entryway, where the fleet's repositories are kept, added, and retired. Entry is limited to Sentinel Verified Dev badge holders, who sign in with their Sentinel Command account: https://git.sentinelsafeguard.net",
     "repo_locked": True,
     "catalog_hidden": True},
    {"name": "Lazarus.exe", "standing": "Private",
     "description": "Sentinel Safeguard's backup, restore & file recovery tool for Windows — dead isn't gone.",
     "repo_locked": True},
    {"name": "NecroBot", "standing": "Private",
     "description": "A Python command-and-control (C2) server and remote client for coordinating simulated Bitcoin-mining nodes, with an authenticated socket protocol, an SQLite client/command store, and an owner-only web dashboard.",
     "repo_locked": True},
    {"name": "NitroCore", "standing": "Public",
     "description": "Windows system optimizer — one-click Gaming & Cybersecurity tuning profiles, cleanup, and restore-point safety.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/NitroCore-source.zip", "size": 153622,
          "sha256": "c9d10904a76cac2106d598f990e4c49c85186645d2e2bb17c73e477fa870e333"},
         {"label": "Full git bundle",
          "file": "repos/NitroCore.bundle", "size": 440530,
          "sha256": "13183c103da2c63a86294479c51362fa7da94386f1cae1e46d5873174bab1589"}],
     "repo_snapshot": {"version": "1.1.7", "date": "2026-11-25",
          "commit": "105204f10ad5f8e0e2c7c5b75e863cb4f3c3209f"}},
    {"name": "OffLeash-Music", "display_name": "OffLeash Music",
     "standing": "Public",
     "description": "OffLeash Music — a Cyberdogs music player for Android. Music with the leash off.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/OffLeash-Music-source.zip", "size": 1673989,
          "sha256": "4f9d8a3a78699d452dcdae730267b80f99b7254dba7723e0aad97d13a7532062"},
         {"label": "Full git bundle",
          "file": "repos/OffLeash-Music.bundle", "size": 2474050,
          "sha256": "5313cd68458a3f44584ef91136c59f415436dc722439a3de4659805a6507dd95"}],
     "repo_snapshot": {"version": "0.10.2", "date": "2026-11-21",
          "commit": "f97c47f027ec7322e1cda498b136087fa68a8711"}},
    {"name": "Ogre-Browser", "standing": "Public",
     "description": "A privacy-first browser: strict tracking protection, HTTPS-only browsing, bundled ad blocking, and Tor tabs that fail closed rather than leak.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/Ogre-Browser-source.zip", "size": 22190109,
          "sha256": "01599f9029f27ff00862d85fcfd8d4b2016b1ab9b7b7443a83634c89dec36cb2"},
         {"label": "Full git bundle",
          "file": "repos/Ogre-Browser.bundle", "size": 21163738,
          "sha256": "033747e5baa379160dbe4254df2ef8a263b6516af32f17ff0dc3484d8a785b30"}],
     "repo_snapshot": {"version": "1.3.8", "date": "2026-12-02",
          "commit": "3d243c07d0b9d15a239e31c3f166030034afdc7e"}},
    {"name": "Sentinel-Academy-App", "standing": "Public",
     "description": "Sentinel Academy in an app — the course catalog, lessons in order, and an honest certificate when you finish.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/Sentinel-Academy-App-source.zip", "size": 1145606,
          "sha256": "9a519b9cd333a87fec067fabf29420b84f9f052c07882f156f69c2443c3b8c09"},
         {"label": "Full git bundle",
          "file": "repos/Sentinel-Academy-App.bundle", "size": 1072116,
          "sha256": "0627587fd4e076b52ad4bba6d26bfd451c11c10ca783d0b5dbba606d9cf08369"}],
     "repo_snapshot": {"version": "1.4.0", "date": "2026-12-02",
          "commit": "cb83586d4d659633df4960835ccf0294314523c2"}},
    {"name": "sentinel-live", "standing": "Public",
     "description": "Sentinel Live Server - the server side of the Sentinel Safeguard website: public flight/geopolitical/threat views; admin, briefing, status and health gated.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/sentinel-live-source.zip", "size": 7117974,
          "sha256": "2a0baa6116b3b2476c50838659cab5ae888f339f56a248b49680b5cf84639792"},
         {"label": "Full git bundle",
          "file": "repos/sentinel-live.bundle", "size": 12145151,
          "sha256": "5ee5eb1bb7fefe9daa429cc315eabf8f349205f8ae651c11995980a40cee5ca3"}],
     "repo_snapshot": {"version": None, "date": "2026-12-01",
          "commit": "c37325b04db557f43b7d649c264829a0a90e4969"}},
    {"name": "Sentinel-Mail-App", "standing": "Public",
     "description": "Sentinel Mail, focused: a single-account client for reading and sending your Sentinel mailbox — one account, done well.",
     "repo_files": [
         {"label": "Source archive (.zip)",
          "file": "repos/Sentinel-Mail-App-source.zip", "size": 1238409,
          "sha256": "f6330a22a8e1ffb1ec1cd247f359cb86d5c0b9a8702817abf6d5e4a091fabd40"},
         {"label": "Full git bundle",
          "file": "repos/Sentinel-Mail-App.bundle", "size": 1088775,
          "sha256": "6aabe21aaaae2305141521564d1784941dfdf388bb6c90330ff089fbba281563"}],
     "repo_snapshot": {"version": "1.3.1", "date": "2026-12-01",
          "commit": "c972db06e3a1c14f6913eb90dc396550a88e4227"}},
    {"name": "SOGHeatSeeker", "standing": "Private",
     "description": "SOGHeatSeeker — a distributed denial of service (DDoS) attack tool, built for Sentinel Safeguard's penetration-testing work on its clients. A company tool, held in the Developer section — not offered to the public.",
     "repo_locked": True},
    {"name": "ShibaCuddles", "standing": "Private",
     "description": "ShibaCuddles — multi-threaded network scanner & security testing suite (device discovery, port scanning, service fingerprinting, WiFi assessment)",
     "repo_locked": True},
    {"name": "Sphinx", "standing": "Private",
     "description": "SPHINX — free system-wide ad & tracker blocker. Every request gets questioned. One filtering brain across Android (local VPN mode), Windows, and Debian editions: on-device DNS filtering, no root, no remote servers. A Sentinel Safeguard tool.",
     "repo_locked": True},
    {"name": "Technicians-Toolkit", "standing": "Private",
     "description": "Sentinel Safeguard's Technician's Toolkit — every medic-kit tool in portable form, one USB. Security For Everyone.",
     "repo_locked": True},
    {"name": "VectorZip", "standing": "Private",
     "description": "Completely lossless file compressor (LZ77 + Huffman) with CRC32-verified chunks. Windows & Linux.",
     "repo_locked": True},
]

# R3-11 (ESTATE ADDITIONS ROUND 3, 2026-10-31): the nightly
# products-refresh job (tools/products_refresh.py, timer
# sentinel-r3-products-refresh, 02:50 America/Chicago) writes
# data/products_snapshot.json — the two API-provable headline
# figures (public_repos, total_releases) plus the as-of date,
# in one atomic write. This loader is the page's only window
# onto it: the WHOLE snapshot is validated before any of it is
# used, so the figures and the date always move together (a
# refreshed number under a stale date is a lie), and any
# absence or corruption falls back to the baked literals above
# — the page never breaks and never shows a half-updated pair.
# Only the two refreshed figures are overridden: the private
# count, the winget counts, and "since" stay the baked record
# (the private count is invisible to the job's unauthenticated
# API calls and is never guessed).
def _products_snapshot_path():
    """Resolved at call time so tests can point DATA_DIR (or
    the env override) at a scratch directory."""
    return Path(os.environ.get("SENTINEL_LIVE_PRODUCTS_SNAPSHOT")
                or DATA_DIR / "products_snapshot.json")


def _load_products_snapshot():
    """The refresh job's snapshot, validated whole, or None.
    Never raises: a missing, unreadable, or malformed snapshot
    is simply 'no snapshot' and the baked literals render."""
    try:
        data = json.loads(
            _products_snapshot_path().read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("schema") != 1:
        return None
    pub, tot = data.get("public_repos"), data.get("total_releases")
    as_of, iso = data.get("as_of"), data.get("as_of_iso")
    if isinstance(pub, bool) or isinstance(tot, bool):
        return None
    if not isinstance(pub, int) or not isinstance(tot, int):
        return None
    if pub <= 0 or tot < 0:
        return None
    if not isinstance(as_of, str) or not as_of.strip():
        return None
    try:
        datetime.strptime(str(iso), "%Y-%m-%d")
    except (TypeError, ValueError):
        return None
    return {"public_repos": pub, "total_releases": tot,
            "as_of": as_of.strip()}


def _products_view():
    """(stats, as_of) for the /products render: the snapshot
    overlay when a valid snapshot exists, else the baked
    literals — one pair, never a mix."""
    stats = dict(PRODUCTS_STATS)
    as_of = PRODUCTS_AS_OF
    snap = _load_products_snapshot()
    if snap:
        stats["public_repos"] = snap["public_repos"]
        stats["total_releases"] = snap["total_releases"]
        as_of = snap["as_of"]
    return stats, as_of


@app.get("/about", response_class=HTMLResponse)
async def about(request: Request):
    # About the Company (owner order 2026-10-25): a static-content
    # page in the shared chrome — who the company is, who leads it,
    # what it does, and the proof that is already public. Content is
    # factual-only by the owner's accuracy rules (no client history,
    # no testimonials, future services marked planned).
    return templates.TemplateResponse(request, "about.html", _ctx(request))


@app.get("/about/skyler-henderson", response_class=HTMLResponse)
async def about_skyler_henderson(request: Request):
    # PERSON-PAGE-2026-11-28 (owner order 2026-11-28, SEO Updates
    # chat): the canonical person page for Skyler Paul Henderson —
    # personal-name SEO. Copy is the owner's approved draft of
    # record (workspace/seo-person-page-2026-11-28/PERSON-PAGE-
    # DRAFT.md) under the same factual-only discipline as /about:
    # Kansas City public location only, no client history, planned
    # services marked planned, no photo (none owner-approved yet),
    # no LinkedIn URL (owner to supply; never guessed). The page
    # carries the Person JSON-LD whose @id the article templates'
    # author references and the base schema's founder link point to.
    return templates.TemplateResponse(
        request, "person_skyler_henderson.html", _ctx(request))


@app.get("/onion", response_class=HTMLResponse)
async def onion(request: Request):
    # ONION-VOUCH-2026-11-29 (owner order 2026-11-29, Dark web
    # chat): the clearnet half of the two-way vouch for the
    # Sentinel onion service — this page publishes the mirror's
    # .onion address and the PGP fingerprint, and the homepage
    # carries the matching Onion-Location header (see
    # _BodySizeLimitMiddleware). The onion site's own /trust and
    # /onion-auth pages publish the same pair plus the PGP-signed
    # statement. Copy is the prepared package of record
    # (workspace/sentinel-onion-site/clearnet-vouching/), under
    # the same factual-only discipline as /trust: public-record
    # facts and the public contact block only. EN-only, like the
    # person page — the mirror carries the Spanish site, and the
    # address itself needs no translation.
    return templates.TemplateResponse(
        request, "onion.html", _ctx(request))


@app.get("/services", response_class=HTMLResponse)
async def services(request: Request):
    # Services (owner order 2026-10-25): the five lines of work in
    # full — what each is, who it is for, what the client walks away
    # with — in the shared chrome. Same factual-only discipline as
    # /about (no prices, no client history, no planned services
    # listed); penetration testing is framed authorized-only, and
    # the custom websites & software section is the owner's
    # developer tribute, every claim linked to its public proof.
    # FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 10): the services
    # hub carries the next-openings strip like the service pages.
    return templates.TemplateResponse(
        request, "services.html",
        _ctx(request, next_openings=_next_openings()))


def _catalog_view():
    """Render-ready copies of PRODUCTS_CATALOG with human
    sizes attached to each repo file — the literals stay the
    single source of truth (the suite pins page == literals),
    mirroring _downloads_view."""
    view = []
    for entry in PRODUCTS_CATALOG:
        # CLASSIFICATION-PASS-2026-11-19 (owner ruling):
        # entries flagged catalog_hidden stay in the data
        # (their dev-side record is intact) but never render
        # on the public page — no card, no name, no
        # description, no anchor.
        if entry.get("catalog_hidden"):
            continue
        # DEV-CARDS-HIDE-2026-11-19 (owner ruling
        # 2026-11-19): the public page renders ONLY the
        # Public shelf. Every non-Public entry — the
        # Private twelve and the Local-only record alike —
        # renders NOTHING here: no card, no name, no
        # description, no anchor. The Developer section's
        # public face is its heading and its lock notice
        # alone; the entries themselves live behind the
        # dev-badge gate in Sentinel Command. The catalog
        # DATA is untouched — standings, descriptions, and
        # dev-side records stand exactly as recorded.
        if entry.get("standing") != "Public":
            continue
        e = dict(entry)
        if "repo_files" in e:
            e["repo_files"] = [
                dict(f, size_display=_human_size(f["size"]))
                for f in e["repo_files"]]
        if "repo_snapshot" in e:
            # ITEM-2 (2026-11-21): the pipeline-written
            # snapshot stamp (version/date/commit) renders
            # on the card so pair currency is publicly
            # verifiable.
            snap = dict(e["repo_snapshot"])
            snap["date_display"] = _human_date(snap["date"])
            snap["commit_short"] = snap["commit"][:7]
            e["repo_snapshot"] = snap
        view.append(e)
    return view


@app.get("/products", response_class=HTMLResponse)
async def products(request: Request):
    # PRODUCTS-CONSOLIDATION-2026-11-16 (owner order 2026-11-16):
    # /products is THE catalog page — the finished product
    # downloads (the DOWNLOADS_* snapshot, absorbed from the
    # retired /downloads page), the full project catalog
    # (PRODUCTS_CATALOG: every GitHub-exit project with its
    # GitHub-era description and standing), and the public,
    # locked face of the Developer section. Renders ONLY from
    # the server-side snapshots: no filesystem reads, no network
    # calls, nothing third-party — the strict CSP is untouched.
    ctx = _ctx(request)
    ctx.update({
        "downloads_products": _downloads_view(),
        "downloads_as_of": DOWNLOADS_AS_OF,
        "products_catalog": _catalog_view(),
        # FLAGSHIP-PAGES-2026-11-26: per-card product-page link
        # + verified-build mark, keyed by downloads slug.
        "flagship_by_dl": _FLAGSHIP_BY_DL,
        # SUPPORT-PAGE-2026-11-28: the Support block's cards
        # moved to the dedicated /support page (owner order
        # 2026-11-28); the block below is a compact pointer, so
        # the destinations are no longer in this context — the
        # /support route supplies them via _support_ctx.
    })
    return templates.TemplateResponse(request, "products.html", ctx)


# DOWNLOADS-2026-11-14 (owner order 2026-11-14): the /downloads
# page — every current Sentinel product build, served from this
# origin's own /static/downloads/ shelf.
# PRODUCTS-CONSOLIDATION-2026-11-16: this snapshot now renders
# on /products (the Downloads page retired into it; /downloads
# 301-redirects there). The shelf and the literals are unchanged. Like /products, the page
# renders from a dated server-side snapshot: each row's filename,
# byte count, and SHA-256 were read from the served files
# themselves on the as-of date (full inventory + live
# pull-verification: sentinel-live-deploy/
# DOWNLOADS-PAGE-2026-11-14/RECORD.md) — the page makes NO
# filesystem or network call at render. Only the NEWEST build of
# each product/edition is listed; older builds stay hosted (they
# are the update path's history) but are not listed, and neither
# are the pre-rename builds (Sentinel App, Sentinel Browser) or
# the shelf's documents (checklists, referral cards, KC Week) —
# those live on their own pages. A new release updates these
# literals in the same change that hosts the file; the suite pins
# page == literals, and the delivery rule pull-verifies
# page == served bytes before the change is reported.
# OGRE-1.3.0-REFRESH-2026-11-17 (owner order 2026-11-17):
# Ogre Browser Android row moves to 1.3.0 (Favorites, favorites
# import/export, default-browser request; custody-signed,
# shelf-verified before listing, pull-verified after deploy —
# sentinel-browser-app/OGRE-1.3.0-RECORD.md). The Ogre
# Desktop rows stay at the verified 1.0.2 pair: Desktop 1.1.0's
# .deb is built and shelf-hosted, but its Windows .exe pair
# cannot be built while GitHub (the Windows runner) is
# suspended, and a row is refreshed only when BOTH formats
# shelf-verify (the standing complete-pairs rule). The
# PRODUCTS_CATALOG Ogre-Browser repo files move to the new
# combined HEAD (Android 1.3.0 + Desktop 1.1.0 source).
# OGRE-EXE-WINE-2026-11-17 (later the same day): the Windows
# row now moves to Desktop 1.1.0 as well, completing the pair.
# The .exe was built without GitHub: jpackage under Wine
# produced the Windows app-image from the same Desktop 1.1.0
# source, WiX failed under Wine (c0000135, no 32-bit loader),
# so the image was wrapped with NSIS (makensis) instead. The
# image was verified before wrapping (1.1.0 version resources,
# Favorites/import/default-browser code in the payload jar,
# tor.exe PE32+ x86-64), the loose Skiko natives that belong
# in a Compose distributable ride beside the jars, and the
# installer was shelf-verified before listing and
# pull-verified after deploy (OGRE-1.3.0-RECORD.md §5).
# OGRE-1.3.1-REFRESH-2026-11-17: Ogre Browser Android row
# moves to 1.3.1 (persistent tabs + the Tor hunt fixes;
# custody-signed, shelf-verified before listing,
# pull-verified after deploy —
# sentinel-browser-app/OGRE-1.3.1-RECORD.md). The Ogre
# Desktop rows stay at the verified Desktop 1.1.0 pair and
# every other row stays untouched. DOWNLOADS_AS_OF stays
# November 17, 2026 (same-day refresh).
# OGRE-1.3.2-REFRESH-2026-11-18: Ogre Browser Android row
# moves to 1.3.2 (the Tor prefs-batch lifecycle fix: the
# 1.3.1 device retest failed at Tor routing setup — the
# prefs batch is parked by GeckoView's dispatcher until
# the engine reaches its running state, and the old single
# 15 s window could expire behind a cold engine startup;
# 1.3.2 waits for the running state, retries the batch on
# timeout only, and puts sub-stage timings on the failure
# card). Custody-signed, shelf-verified before listing,
# pull-verified after deploy —
# sentinel-browser-app/OGRE-1.3.2-RECORD.md). The Ogre
# Desktop rows stay at the verified Desktop 1.1.1 pair and
# every other row stays untouched. DOWNLOADS_AS_OF stays
# November 18, 2026 (same-day refresh).
# OGRE-DESKTOP-1.1.1-REFRESH-2026-11-18: both Ogre Desktop
# rows move to 1.1.1 (the Tor fix release: .onion gate,
# fail-closed WebRTC guard, child SOCKS boot probe, full
# session wipe, manager start generation). The .deb was
# built on the Linode sentinel-build route and real-page
# proven on the packaged artifact (Home + local page render,
# .onion typed in a normal tab routed to Tor space, Tor
# failing closed with nothing loaded); the .exe was built
# via the Wine route (jpackage app-image + NSIS wrap) with
# the full payload gate battery. Sizes + SHA-256 below were
# read from the served shelf before listing and both files
# were pull-verified byte-for-byte after deploy
# (ogre-103/OGRE-DESKTOP-1.1.1-RECORD.md). The Android row
# (1.3.1) and every other product stay untouched.
# OGRE-DESKTOP-1.1.2-REFRESH-2026-11-18: both Ogre Desktop
# rows move to 1.1.2 (icon unification: the desktop app icon
# is now the phone launcher icon — green concentric
# onion-rings in a triangle on dark green — everywhere it
# appears: package icon, launcher icon, installer icon; the
# Ogre head remains only as the in-app living mark). No code
# changes from 1.1.1 (source ec82f88 on 1c417eb); the Tor fix
# payload of 1.1.1 carries over unchanged. The .deb was
# built on the Linode sentinel-build route, the desktop
# suite held 122/122, and the packaged artifact was
# real-page proven (Home + local page render); the .exe was
# built via the Wine route (jpackage app-image + NSIS wrap)
# with the full payload gate battery, and the embedded icon
# of BOTH artifacts was extracted and verified as the
# unified phone icon (the .exe's 256px frame is byte-equal
# to the committed ogre-icon-256.png). Sizes + SHA-256 below
# were read from the served shelf before listing and both
# files were pull-verified byte-for-byte after deploy
# (ogre-103/OGRE-DESKTOP-1.1.2-RECORD.md). The Android row
# (1.3.6) and every other product stay untouched.
# OGRE-DESKTOP-1.2.0-REFRESH-2026-11-18: both Ogre Desktop
# rows move to 1.2.0 "Chrome parity" (Parity Release A: the
# shared sources advance to Android 1.3.6 (bab2aae); the
# spec toolbar in both windows — Favorites navigation star,
# rebalanced menu, and a star + 3-dot menu in the Tor
# window; the emerald shield, outline at rest and solid
# when active; the two-tab Favorites surface with the
# bundled Recommendation tab in both spaces). Source
# d3a78fc; the desktop suite held 192/192; the .deb was
# built on the Linode sentinel-build route and real-page
# proven packaged (Home + local page render, the solid
# shield with its blocked badge showing live); the .exe
# was built via the Wine route (jpackage app-image + NSIS
# wrap) with the full payload gate battery. Sizes + SHA-256
# below were read from the served shelf before listing and
# both files were pull-verified byte-for-byte after deploy
# (ogre-103/OGRE-DESKTOP-1.2.0-RECORD.md). The Android row
# (1.3.7) and every other product stay untouched.
# OGRE-1.3.3-REFRESH-2026-11-18: Ogre Browser Android row
# moves to 1.3.3 (the Tor engine recovery ladder: the
# 1.3.2 device retest showed the :tor process's Gecko
# engine already EXITED at the first readiness poll —
# GeckoView's engine thread is one-shot per process, so a
# dead engine could never restart and every re-entry
# failed identically; 1.3.3 detects a terminal engine
# before create, captures profile-lock forensics, wipes
# the Tor profile and recycles the :tor process once per
# open, and fails with the full evidence trail if the
# fresh process dies too). Custody-signed, shelf-verified
# before listing, pull-verified after deploy —
# sentinel-browser-app/OGRE-1.3.3-RECORD.md). Byte count
# coincides with 1.3.2's exactly; the SHA-256 is the
# discriminator. The Ogre Desktop rows stay at the
# verified Desktop 1.1.1 pair and every other row stays
# untouched. DOWNLOADS_AS_OF stays November 18, 2026
# (same-day refresh).
# CATALOG-REFRESH-OGRE-1.3.3-2026-11-18 (owner tidy-up
# order 2026-11-18): the PRODUCTS_CATALOG Ogre-Browser repo
# files move from the combined 1.3.0/1.1.0 HEAD (b9f7779) to
# the current released code — combined HEAD 427c0d3 (Android
# 1.3.3 + Desktop 1.1.1: Android commits 08852a8 + dc2724c +
# b036a41 + 7d26c6f on d7fad13; Desktop commits d821788 +
# 1c417eb on a6cc754; shared tor/TorLogic.kt carries the
# Android 1.3.3 evolution, which already contains Desktop
# 1.1.1's D-06 probe-string correction). Source zip and git
# bundle rebuilt from that HEAD, bundle clone-tested + fsck
# clean, secret-scanned clean, shelf-verified before listing,
# pull-verified after deploy —
# sentinel-live-deploy/CATALOG-REFRESH-OGRE-1.3.3-2026-11-18/
# RECORD.md. Catalog-only change: every Downloads row stays
# untouched. DOWNLOADS_AS_OF stays November 18, 2026
# (same-day refresh).
# ESTATE-POLISH-2026-11-18 (estate polish pass, 2026-11-18):
# B-1 honesty: the Command Desktop Windows 1.0.1 row now
# carries a known-defect note — that build is fatal-on-sign-in
# on Windows (estate record, 2026-11-15) and is superseded by
# 1.0.2; the row stays listed for the record, annotated, not
# silently deleted. The Linux 1.0.1 row is untouched (the
# conviction was for the Windows build). Also in this pass:
# catalog standing labels now use this site's own shelf
# vocabulary (Public — source served from this site / Private
# — in the Developer section / Local only — never published)
# instead of the GitHub-era present tense; the catalog intro
# qualifies its archives as per-project snapshots (most from
# the 2026-11-15 consolidation); OffLeash is "OffLeash Music"
# with one Cyberdogs description on both cards (the catalog
# entry keeps its repo name for its shelf files and gains a
# display_name); the project descriptions are
# plain factual descriptions from their own READMEs.
# OGRE-1.3.5-REFRESH-2026-11-18: Ogre Browser Android row
# moves to 1.3.5 (owner-specified toolbar upgrade, chrome
# only — no Tor logic touched: a 3-dot overflow menu on the
# top toolbar holding Favorites, Settings, and About, plus
# a dedicated Favorites star button beside the Sentinel
# shield, in BOTH the normal browsing toolbar and the Tor
# space toolbar; a favorite opened in Tor space loads in
# the Tor tab through Tor. The 1.3.4 Tor engine
# startup-configuration matrix stands exactly as shipped —
# its persisted winning variant is app-version gated, so
# the first Tor open on 1.3.5 re-proves the startup
# configuration from the top of the search order).
# Custody-signed, shelf-verified before listing,
# pull-verified after deploy —
# sentinel-browser-app/OGRE-1.3.5-RECORD.md). Byte count
# coincides with 1.3.2's, 1.3.3's, and 1.3.4's exactly; the
# SHA-256 is the discriminator. The Ogre Desktop rows stay
# at the verified Desktop 1.1.1 pair and every other row
# stays untouched. DOWNLOADS_AS_OF stays November 18, 2026
# (same-day refresh).
# OGRE-1.3.6-REFRESH-2026-11-18: Ogre Browser Android row
# moves to 1.3.6 (two owner orders, chrome only — no Tor
# logic touched: (1) the toolbar icon color correction —
# the 3-dot overflow button renders emerald green and the
# shield renders emerald OUTLINE at rest, SOLID emerald
# once it has blocked something on the tab, in both the
# normal and Tor toolbars; (2) the Favorites screen gains
# a Recommendation tab carrying eight bundled Sentinel
# links shipped with the app — main site, Products, Trust,
# Sentinel Command, Sentinel Academy, the Command demo,
# the Yelp listing, and Sentinel Mail — separate from the
# user's own favorites and never editable or removable;
# in Tor space a recommended link opens through Tor).
# Custody-signed, shelf-verified before listing,
# pull-verified after deploy —
# sentinel-browser-app/OGRE-1.3.6-RECORD.md). The Ogre
# Desktop rows stay at the verified Desktop 1.1.1 pair and
# every other row stays untouched. DOWNLOADS_AS_OF stays
# November 18, 2026 (same-day refresh).
# CATALOG-CURRENCY-AUDIT-2026-11-18 (owner currency rule
# 2026-11-18: a ship is not complete until BOTH its download
# row AND its catalog repo files show the newest version):
# full 28-project sweep. Three catalog snapshots refreshed —
# Command-App 8e5d4757 -> 7652fd68 (App 1.7.19; bundle rebuilt
# on the healed 2026-11-16 copy + the 11 new commits, clone-
# tested at 121 commits, fsck clean), Ogre-Browser combined
# HEAD 427c0d3 -> c4e60c9 (Android 1.3.6 bab2aae + Desktop
# 1.1.2 ec82f88, subtree-identical to both released HEADs),
# sentinel-live 67ec4896 -> d4ccbdc (this repo's own HEAD at
# audit time; the audit's own deploy commit necessarily
# follows it). Source zips + git bundles rebuilt from those
# HEADs, secret-scanned clean, shelf-verified before listing,
# pull-verified after deploy —
# sentinel-live-deploy/CATALOG-CURRENCY-AUDIT-2026-11-18/
# RECORD.md (full 28-project table). The other 19 file-
# carrying projects verified CURRENT against their repos;
# OffLeash-Music graded UNRESOLVED there (its 0.10.1 source
# exists only as an uncommitted working tree — no committed
# HEAD carries it). Catalog-only change: every Downloads row
# stays untouched. DOWNLOADS_AS_OF stays November 18, 2026
# (same-day refresh).
# CATALOG-CURRENCY-OFFLEASH-2026-11-18 (follow-up, same
# day): the audit's one UNRESOLVED project is closed. The
# 0.10.1 working tree was verified as the release state
# (in-tree versionCode 28 / versionName "0.10.1"; all 302
# files sha256-identical to the consolidation's preserved
# dirty-tree snapshot of 2026-11-15; docs/AUDITS.md carries
# the dated 2026-11-15 0.10.1 ship entry) and committed as
# it stood — nothing edited — as 48520c20 on top of
# f9c14c96. OffLeash-Music source .zip + git bundle rebuilt
# from 48520c20, secret-scanned clean, clone-tested (138
# commits, tree byte-identical) —
# sentinel-live-deploy/CATALOG-CURRENCY-OFFLEASH-2026-11-18/
# RECORD.md. Catalog-only change again: every Downloads
# row stays untouched.
# OGRE-1.3.7-REFRESH-2026-11-19: Ogre Browser Android row
# moves to 1.3.7 (owner defect fix, chrome only — no Tor
# engine/transport logic touched: the Tor space's toolbar
# had kept a separate reduced copy of the bar — URL bar and
# a new-tab button, no shield, no Favorites star, no 3-dot
# menu — reported by the owner from his device 2026-11-18
# 18:48 CT against 1.3.6. The copy is deleted; both spaces
# now render the one shared chrome bar with the full
# ten-entry menu, and Tor space hands History / Downloads /
# Settings / About, private-tab creation and clear-data
# back to the main window; favorites stay read-only in Tor
# space and open through Tor). Custody-signed,
# shelf-verified before listing, pull-verified after
# deploy — sentinel-browser-app/OGRE-1.3.7-RECORD.md. The
# byte count coincides with 1.3.6's exactly, so the SHA-256
# is the discriminator. Per the owner's currency rule the
# Ogre-Browser catalog repo files move in the same ship:
# combined HEAD c4e60c9 -> bca01cd (Android 1.3.7 0f4c10b +
# Desktop 1.1.2 ec82f88), source zip + git bundle rebuilt,
# secret-scanned clean, clone-tested. The Ogre Desktop rows
# stay at the verified Desktop 1.1.2 pair and every other
# row stays untouched. DOWNLOADS_AS_OF moves to
# November 19, 2026.
# CATALOG-REFRESH-OGRE-1.2.0-2026-11-18 (owner currency
# rule): the Ogre-Browser catalog repo files move to the
# post-1.2.0 combined HEAD bca01cd -> 5bb18ba (Android
# 1.3.7 0f4c10b + Desktop 1.2.0 d3a78fc): the desktop/
# subtree advances to Desktop 1.2.0 "Chrome parity"
# (subtree tree-hash identity proven against the released
# desktop HEAD, app/ untouched), source zip + git bundle
# rebuilt from the new combined HEAD, secret-scanned
# clean, clone-tested + fsck clean, shelved with the
# previous pair backed up — sentinel-live-deploy/
# CATALOG-REFRESH-OGRE-1.2.0-2026-11-18/RECORD.md.
# Catalog-only change: every Downloads row stays
# untouched. DOWNLOADS_AS_OF stays November 19, 2026.
# CATALOG-REFRESH-OGRE-1.3.0-2026-11-18 (owner currency
# rule): the Ogre-Browser catalog repo files move to the
# post-1.3.0 combined HEAD 5bb18ba -> c6ca434 (Android
# 1.3.7 0f4c10b + Desktop 1.3.0 6be8a9c): the desktop/
# subtree advances to Desktop 1.3.0 "Session & Home
# parity" (subtree tree-hash identity proven against the
# released desktop HEAD, app/ untouched), source zip +
# git bundle rebuilt from the new combined HEAD,
# secret-scanned clean, clone-tested + fsck clean,
# shelved with the previous pair backed up —
# sentinel-live-deploy/
# CATALOG-REFRESH-OGRE-1.3.0-2026-11-18/RECORD.md.
# Catalog-only change: every Downloads row stays
# untouched. DOWNLOADS_AS_OF stays November 19, 2026.
# CATALOG-REFRESH-OGRE-1.4.0-2026-11-19 (owner currency
# rule): the Ogre-Browser catalog repo files move to the
# post-1.4.0 combined HEAD c6ca434 -> c610360 (Android
# 1.3.7 0f4c10b + Desktop 1.4.0 3a6c0d9): the desktop/
# subtree advances to Desktop 1.4.0 "Blocking depth I"
# (subtree tree-hash identity proven against the
# released desktop HEAD, app/ untouched), source zip +
# git bundle rebuilt from the new combined HEAD,
# secret-scanned clean, clone-tested + fsck clean,
# shelved with the previous pair backed up —
# sentinel-live-deploy/
# CATALOG-REFRESH-OGRE-1.4.0-2026-11-19/RECORD.md.
# Catalog-only change: every Downloads row stays
# untouched. DOWNLOADS_AS_OF stays November 19, 2026.
# CATALOG-REFRESH-OGRE-1.5.0-2026-11-19 (owner currency
# rule): the Ogre-Browser catalog repo files move to the
# post-1.5.0 combined HEAD c610360 -> 14712ea (Android
# 1.3.7 0f4c10b + Desktop 1.5.0 e7154af): the desktop/
# subtree advances to Desktop 1.5.0 "Blocking depth II"
# (subtree tree-hash identity proven against the
# released desktop HEAD, app/ untouched), source zip +
# git bundle rebuilt from the new combined HEAD,
# secret-scanned clean, clone-tested + fsck clean,
# shelved with the previous pair backed up —
# sentinel-live-deploy/
# CATALOG-REFRESH-OGRE-1.5.0-2026-11-19/RECORD.md.
# Catalog-only change: every Downloads row stays
# untouched. DOWNLOADS_AS_OF stays November 19, 2026.
# NITROCORE-SHELF-2026-11-20 (owner work order
# 2026-11-19, classification pass; the repo processing
# ran under the owner's explicit approval of 2026-11-20):
# NitroCore 1.1.6 joins DOWNLOADS_PRODUCTS below as the
# sixth product -- Windows-only, three editions whose
# files are the repo's canonical release artifact names
# (no version string in the filenames): the NSIS
# installer NitroCoreSetup.exe, the Technicians-Toolkit
# portable package NitroCorePortable.zip, and the
# one-file NitroCoreOptimizer.exe. Sizes + SHA-256 were
# read from the staged release artifacts
# (nitrocore-release-2026-11-19), shelf-verified on-box
# before listing, and pull-verified after deploy. The
# NitroCore catalog repo files move in the same ship
# (owner currency rule): combined HEAD f6feedaf ->
# 48263f6a (mirror main 633e92a + the signed-release
# prep commit + the two packaging commits 8720e33 and
# 989e2d1 cherry-picked on top -- the installer source
# joins, nothing already published dropped), source zip
# + git bundle rebuilt, secret-scanned clean,
# clone-tested + fsck clean, shelved with the previous
# pair backed up -- sentinel-live-deploy/
# NITROCORE-SHELF-2026-11-20/RECORD.md. Every other row
# stays untouched. DOWNLOADS_AS_OF moves to
# November 20, 2026.
# RELEASE-AUTOMATION-2026-11-20: DOWNLOADS_AS_OF and the
# DOWNLOADS_PRODUCTS block below are GENERATED by the
# ship->shelf pipeline (~/workspace/sentinel-release-automation
# — contract + runbook in its CONTRACT.md; record:
# sentinel-live-deploy/RELEASE-AUTOMATION-2026-11-20/RECORD.md).
# A shipping lane drops a release manifest; the applier pulls
# the shelved bytes, computes every size + SHA-256 itself,
# regenerates this block, gates on the suite, and deploys.
# Hand-edits to figures in the block are overwritten by the
# next apply — and caught in the meantime by the suite's
# data<->file consistency checks, which pull the hosted files
# and compare. The long ship-log comment above this line is
# the pre-automation record and stays as history.
DOWNLOADS_AS_OF = "December 2, 2026"

# GITHUB-EXIT-2026-11-15 (owner order 2026-11-15): the GitHub
# account stands suspended and the estate is leaving GitHub, so
# every product's source_url above is now None — the "Source on
# GitHub" card link no longer renders — and OffLeash 0.10.1
# joins the page below as an Android-only card (no desktop
# pair exists for it). Its size + SHA-256 were verified from
# the held release artifact before listing and pull-verified
# from the served shelf after install
# (sentinel-live-deploy/GITHUB-EXIT-SITE-2026-11-15/RECORD.md).
DOWNLOADS_PRODUCTS = [
    {"name": "Ogre Browser", "slug": "ogre",
     "tagline": "A privacy-first browser: strict tracking protection, "
                "HTTPS-only browsing, bundled ad blocking, and Tor tabs "
                "that fail closed rather than leak.",
     "publisher": "Sentinel Safeguard LLC",
     "source_url": None,
     "updated": "2026-12-02",
     "releases": [
         {"version": "1.3.8", "date": "2026-12-02",
          "notes": "Ogre Browser 1.3.8: the content blocker now runs on its "
                   "bundled lists only \u2014 runtime list updates are off, so "
                   "nothing leaves the device for list updates. New update "
                   "check in Settings and About: checks the Sentinel "
                   "versions feed on demand, never through Tor, and offers "
                   "the new build when one exists."},
         {"version": "1.5.0", "date": "2026-11-19",
          "notes": "Blocking depth II \u2014 cosmetic filtering: 47,201 cosmetic "
                   "rules compiled from the same filter lists "
                   "(element-hiding selectors, style rules, and the "
                   "procedural subset the engine can evaluate in the page), "
                   "applied while protection is on."}],
     "editions": [
         {"label": "Android", "kind": "APK",
          "file": "Ogre-Browser-1.3.8.apk", "version": "1.3.8", "versionCode": 17, "package": "net.sentinelsafeguard.ogrebrowser",
          "size": 209916867,
          "sha256": "ed2b472f4f48a16c656b599b0e371ae2"
                    "8b1f0c6a885b432df3ad54165d3047d2",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Ogre-Browser-Desktop-1.5.0.deb", "version": "1.5.0",
          "size": 260552272,
          "sha256": "10bd8d784f0b9e07ba93c4455a2c3ac7"
                    "09b78c524d148a0cf239d2055ccb70dc",
          "note": "Desktop edition, stated plainly: Chromium engine \u2014 "
                  "blocking works at the network level from the same filter "
                  "lists (host rules plus path- and type-scoped rules with "
                  "scoped exceptions, tracking-parameter stripping, "
                  "fingerprinting and cryptomining categories, and the "
                  "Global Privacy Control signal), and it hides the page "
                  "elements those ads live in: 47,201 cosmetic rules "
                  "compiled from the same lists \u2014 element-hiding selectors, "
                  "style rules, and the procedural rules this engine can "
                  "evaluate in the page \u2014 applied while protection is on, "
                  "including to content pages add later; not uBlock Origin "
                  "\u2014 scriptlets and dynamic filtering are not reproduced, "
                  "and there is no GeckoView tracking-protection suite or "
                  "background media playback."},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Ogre-Browser-Desktop-1.5.0.exe", "version": "1.5.0",
          "size": 214315872,
          "sha256": "ef6caa1e7993751f4ee2d6f9ae9e0e63"
                    "5b15f540646bbe03d4daf214e9f033db",
          "note": "Desktop edition, stated plainly: Chromium engine \u2014 "
                  "blocking works at the network level from the same filter "
                  "lists (host rules plus path- and type-scoped rules with "
                  "scoped exceptions, tracking-parameter stripping, "
                  "fingerprinting and cryptomining categories, and the "
                  "Global Privacy Control signal), and it hides the page "
                  "elements those ads live in: 47,201 cosmetic rules "
                  "compiled from the same lists \u2014 element-hiding selectors, "
                  "style rules, and the procedural rules this engine can "
                  "evaluate in the page \u2014 applied while protection is on, "
                  "including to content pages add later; not uBlock Origin "
                  "\u2014 scriptlets and dynamic filtering are not reproduced, "
                  "and there is no GeckoView tracking-protection suite or "
                  "background media playback."}],
     "previous": [
         {"label": "Android", "kind": "APK",
          "file": "Ogre-Browser-1.3.7.apk", "version": "1.3.7",
          "size": 209986698,
          "sha256": "a793cbe84b34e5cf270d07f59e83cf02"
                    "047162cd89dfd17b2414cf1479128bf5",
          "date": "2026-11-19",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Ogre-Browser-1.3.6.apk", "version": "1.3.6",
          "size": 209986698,
          "sha256": "ab7d94dc0b27b9a52df95b635aee77b4"
                    "47272ab5e6910f9d356a812001c4d187",
          "date": "2026-11-18",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Ogre-Browser-Desktop-1.4.0.deb", "version": "1.4.0",
          "size": 260053272,
          "sha256": "2d3db5126d1a8ff3a55bfa10b376157a"
                    "0a0a3c9fd80c11bace1ff2727e0c60e7",
          "date": "2026-11-19",
          "note": None},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Ogre-Browser-Desktop-1.4.0.exe", "version": "1.4.0",
          "size": 213834065,
          "sha256": "d57af6fc3af4163d9bdc08cca1b6b5c7"
                    "5bfa1f5e1ee9722dfc9bf62f6e227004",
          "date": "2026-11-19",
          "note": None}]},
    {"name": "Command App", "slug": "command",
     "tagline": "Sentinel Command in a native app \u2014 clients, tickets, "
                "scheduling, money, and the CToS OSINT suite, mirroring the "
                "Command console.",
     "publisher": None,
     "source_url": None,
     "updated": "2026-12-02",
     "releases": [
         {"version": "1.1.0", "date": "2026-12-02",
          "notes": "The desktop makeover: Command Desktop now wears the "
                   "same Emerald Depth face as the phone app and the "
                   "browser panel, with the grouped rail, real layouts on "
                   "every screen and desktop finish throughout. It also "
                   "gains the update standard: the app checks the site "
                   "feed, recommends a newer build when one exists and "
                   "offers the download. Booking is a read-only layout in "
                   "this release."},
         {"version": "1.7.38", "date": "2026-12-01",
          "notes": "Copy alignment: the ownership transfer screens now "
                   "state what the transfer actually does. Ownership moves "
                   "the Owner badge and the OWNER role, the outgoing owner "
                   "keeps the Admin badge and the Admin role, and is signed "
                   "out on every device. No behavior changes."}],
     "editions": [
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.38.apk", "version": "1.7.38", "versionCode": 156, "package": "net.sentinelsafeguard.commandapp",
          "size": 4952458,
          "sha256": "c22dfa948e17ec7070379dfdd6fd4b22"
                    "774e6da4f33c38e856f415045cbdab4f",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "command-app_1.1.0-1_amd64.deb", "version": "1.1.0",
          "size": 42044512,
          "sha256": "e25ba1eedc8c7cbea1832f50d5058ca1"
                    "b0d56d146fabda2d27c6f1fb386f671a",
          "note": "The desktop makeover: Command Desktop now wears the same "
                  "Emerald Depth face as the phone app and the browser "
                  "panel, with the grouped rail, real layouts on every "
                  "screen and desktop finish throughout. It also gains the "
                  "update standard: the app checks the site feed, "
                  "recommends a newer build when one exists and offers the "
                  "download. Booking is a read-only layout in this release. "
                  "Desktop edition covers the Command core: sign-in, "
                  "clients and tiers, tickets, money, booking, OSINT, and "
                  "analytics."},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Command-App-Desktop-1.1.0.exe", "version": "1.1.0",
          "size": 48226487,
          "sha256": "2033319f18601a9304b9b3f1f8e5dc5d"
                    "a76fdf4d16b06edd936e5ab9b272f225",
          "note": "The desktop makeover: Command Desktop now wears the same "
                  "Emerald Depth face as the phone app and the browser "
                  "panel, with the grouped rail, real layouts on every "
                  "screen and desktop finish throughout. It also gains the "
                  "update standard: the app checks the site feed, "
                  "recommends a newer build when one exists and offers the "
                  "download. Booking is a read-only layout in this release. "
                  "Desktop edition covers the Command core: clients and "
                  "tiers, tickets, money, booking, OSINT, and analytics."}],
     "previous": [
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.37.apk", "version": "1.7.37",
          "size": 4952458,
          "sha256": "d062d86136dfe084ad8bc077f09985cc"
                    "a48201ae916671ec94d29dc49dbd9a38",
          "date": "2026-12-01",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.36.apk", "version": "1.7.36",
          "size": 4952458,
          "sha256": "acf5738f3858eced772fa56af26d6ead"
                    "925abfa4d9c8d608f08f85640949817c",
          "date": "2026-12-01",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.35.apk", "version": "1.7.35",
          "size": 4952458,
          "sha256": "816146a3aafe34627362a19503a36bb8"
                    "884b497354853056fc68ee8c2a61db49",
          "date": "2026-11-30",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.34.apk", "version": "1.7.34",
          "size": 4948362,
          "sha256": "a9b9d6f463b0387166ea69836441bdbd"
                    "c2c4de6f6d313a430217948a152069e3",
          "date": "2026-11-30",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.33.apk", "version": "1.7.33",
          "size": 4821106,
          "sha256": "b9a7b83f0aae633fea4238b6ab81ada1"
                    "72bd3ae6d9efef5747abdc20143b5a1c",
          "date": "2026-11-30",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.32.apk", "version": "1.7.32",
          "size": 4706362,
          "sha256": "d6f32ff92bec75d82d0f7eb1a462c976"
                    "1697c7a224441c8c44fa6f8cba279714",
          "date": "2026-11-30",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.31.apk", "version": "1.7.31",
          "size": 4628426,
          "sha256": "f2d2db59c67a0cb6909dc8f4315eb89d"
                    "38d4db8fc6d4c87e6dae098c3ae6dbb0",
          "date": "2026-11-30",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.30.apk", "version": "1.7.30",
          "size": 4653002,
          "sha256": "cd65562a0272783dffafadd136b64e58"
                    "f1460f03b45f4e1ffdd18a7c138793e3",
          "date": "2026-11-30",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.29.apk", "version": "1.7.29",
          "size": 4599754,
          "sha256": "8236fca6bd095a0757d654d013c32a4a"
                    "d7f53a4125c32f4075b8f415a5a51e9e",
          "date": "2026-11-25",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.28.apk", "version": "1.7.28",
          "size": 4591561,
          "sha256": "89c7f7c811de91771dd71213d2790142"
                    "68a4faafe3483c470717e97de127c7fa",
          "date": "2026-11-25",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.27.apk", "version": "1.7.27",
          "size": 4587465,
          "sha256": "a0772a5e701ee9ecf48e045867fab4d4"
                    "05fe6568235e636f2b93cc9c2f6cd746",
          "date": "2026-11-21",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.26.apk", "version": "1.7.26",
          "size": 4550489,
          "sha256": "620825fa7f841655b48ebac5835d83fe"
                    "e2ba42bb959b32494c6251c47edf237d",
          "date": "2026-11-20",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Command-App-1.7.25.apk", "version": "1.7.25",
          "size": 4554641,
          "sha256": "dc3bd95c166ac0d694c70e7e0caccae6"
                    "f81117f6aeed1c3acd70dfb0386bed61",
          "date": "2026-11-20",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Command-App-Desktop-1.0.2.deb", "version": "1.0.2",
          "size": 41678312,
          "sha256": "23cc255c9ba8bbba72eacc210e727ed7"
                    "d289bfdd932930e8167bfc1be4a2a33b",
          "date": "2026-11-20",
          "note": "1.0.2 fixes the sign-in failure that kept valid "
                  "credentials from finishing sign-in on fresh installs in "
                  "1.0.1. Desktop edition covers the Command core: sign-in, "
                  "clients and tiers, tickets, money, booking, OSINT, and "
                  "analytics."},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Command-App-Desktop-1.0.1.deb", "version": "1.0.1",
          "size": 91629388,
          "sha256": "2356193d64c79dd3e9687978413db3c1"
                    "cfbb64d94f57c362c36775b32e742567",
          "date": "2026-11-14",
          "note": "Desktop edition covers the Command core: sign-in, "
                  "clients and tiers, tickets, money, booking, OSINT, and "
                  "analytics."},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Command-App-Desktop-1.0.2.exe", "version": "1.0.2",
          "size": 47887996,
          "sha256": "fefceb77db9cde43c18441a262ba8f30"
                    "f8ee48f29712daa77dbbeba3433cce69",
          "date": "2026-11-20",
          "note": "1.0.2 fixes the sign-in failure that kept valid "
                  "credentials from finishing sign-in on fresh Windows "
                  "installs in 1.0.1. Desktop edition covers the Command "
                  "core: clients and tiers, tickets, money, booking, OSINT, "
                  "and analytics."},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Command-App-Desktop-1.0.1.exe", "version": "1.0.1",
          "size": 48593920,
          "sha256": "00824123792ecc41aabd3f67e710892e"
                    "efc26ab5762ee150b150970ca6a7bfd9",
          "date": "2026-11-14",
          "note": "Known defect in this build: sign-in does not complete on "
                  "Windows \u2014 valid credentials cannot finish signing in. "
                  "This build is superseded by 1.0.2; it stays listed for "
                  "the record, not for new installs. Desktop edition covers "
                  "the Command core: clients and tiers, tickets, money, "
                  "booking, OSINT, and analytics."}]},
    {"name": "Sentinel Mail App", "slug": "mail",
     "tagline": "Sentinel Mail, focused: a single-account client for "
                "reading and sending your Sentinel mailbox \u2014 one account, "
                "done well.",
     "publisher": None,
     "source_url": None,
     "updated": "2026-12-02",
     "releases": [
         {"version": "1.3.1", "date": "2026-12-02",
          "notes": "Sentinel Mail 1.3.1: the app lock gets real teeth. Your "
                   "PIN is now hashed with Argon2id, repeated wrong guesses "
                   "trigger a lockout that grows from 30 seconds up to 15 "
                   "minutes, and fingerprint or face unlock now works "
                   "through the Android Keystore on devices that support "
                   "it. New PINs are at least 6 digits; your existing PIN "
                   "keeps working."},
         {"version": "1.1.1", "date": "2026-12-02",
          "notes": "Sentinel Mail Desktop 1.1.1: the same lock hardening as "
                   "the phone app \u2014 Argon2id PIN hashing and a growing "
                   "lockout after repeated wrong guesses \u2014 with the updated "
                   "1.3.1 mail engine."}],
     "editions": [
         {"label": "Android", "kind": "APK",
          "file": "Sentinel-Mail-App-1.3.1.apk", "version": "1.3.1", "versionCode": 9, "package": "net.sentinelsafeguard.mailapp",
          "size": 3981413,
          "sha256": "8dc7c125993b7c9735a9ff0dae89415e"
                    "bc07093ca687897fd17ecc597e46e70c",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Sentinel-Mail-Desktop-1.1.1.deb", "version": "1.1.1",
          "size": 98098228,
          "sha256": "dd9678f03d62c873cc50ff1077e75ad1"
                    "bf7b0813ba6691395bd1119f52b245b8",
          "note": None},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Sentinel-Mail-Desktop-1.1.1.exe", "version": "1.1.1",
          "size": 40415653,
          "sha256": "d63c6ad5e32dc270287c011080d0b749"
                    "07797b45b71f66cc2a054cb62748e797",
          "note": None}],
     "previous": [
         {"label": "Android", "kind": "APK",
          "file": "Sentinel-Mail-App-1.3.0.apk", "version": "1.3.0",
          "size": 2735007,
          "sha256": "cc96ee8f6203578ba4256c3418984144"
                    "995359189481dccce50482133bf524ab",
          "date": "2026-11-30",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Sentinel-Mail-App-1.2.4.apk", "version": "1.2.4",
          "size": 2706027,
          "sha256": "9c9e3cc74e64f2484b0870b2eefd7fa9"
                    "24f49287bd1e1765f6e2cfd999e3c4cf",
          "date": "2026-11-20",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Sentinel-Mail-App-1.2.3.apk", "version": "1.2.3",
          "size": 2706499,
          "sha256": "f09d1b4baa992ad361d64b8a4f53af61"
                    "b5ce23e076b72f8ed1b855b826051ca6",
          "date": "2026-11-20",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Sentinel-Mail-App-1.2.2.apk", "version": "1.2.2",
          "size": 2727718,
          "sha256": "fbbb6afb932503026f27f04a1f2e03d7"
                    "946ea377f709ec83125305765e90d8be",
          "date": "2026-11-15",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Sentinel-Mail-Desktop-1.1.0.deb", "version": "1.1.0",
          "size": 90905520,
          "sha256": "816598beb886e68cee65b2c9abf01714"
                    "f50a860be5d4244e08dc0a5270ca1dae",
          "date": "2026-11-30",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Sentinel-Mail-Desktop-1.0.3.deb", "version": "1.0.3",
          "size": 93752544,
          "sha256": "d5615e504fe5562e15895cbd6eaee068"
                    "2db7fb5b42ab7c58a7141b0dc1c73072",
          "date": "2026-11-21",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Sentinel-Mail-Desktop-1.0.2.deb", "version": "1.0.2",
          "size": 43093288,
          "sha256": "b17a0225220e7cc41f5d429e8d61126b"
                    "36fd56f1e4b5a3591e4dbd0aa5c9dabe",
          "date": "2026-11-15",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Sentinel-Mail-Desktop-1.0.1.deb", "version": "1.0.1",
          "size": 90767852,
          "sha256": "dc4caaac28c8943d814014842b69a125"
                    "f017192b4df1a67ce0adebbc328c28cb",
          "date": "2026-11-14",
          "note": None},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Sentinel-Mail-Desktop-1.1.0.exe", "version": "1.1.0",
          "size": 49468188,
          "sha256": "f8b14bb9aafdbf1b87724e74312b3cd7"
                    "65011a37ed32a7929ab2921e96649274",
          "date": "2026-11-30",
          "note": None},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Sentinel-Mail-Desktop-1.0.3.exe", "version": "1.0.3",
          "size": 49307590,
          "sha256": "1743b12bc844f1d9be0fbba39cc8d1f4"
                    "4d297ad78983d508d9ada2c3ae0a76f1",
          "date": "2026-11-21",
          "note": None},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Sentinel-Mail-Desktop-1.0.2.exe", "version": "1.0.2",
          "size": 51047936,
          "sha256": "c718445ba5c4174921b913bd3932da9e"
                    "9a71fce89ecbecd263602ac47fa71674",
          "date": "2026-11-15",
          "note": None},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Sentinel-Mail-Desktop-1.0.1.exe", "version": "1.0.1",
          "size": 51039744,
          "sha256": "108d14a4bb3cc1e2ffe45e71cef29e19"
                    "59db9e177143512fe09e7026c8bb1899",
          "date": "2026-11-14",
          "note": None}]},
    {"name": "Sentinel Academy App", "slug": "academy",
     "tagline": "Sentinel Academy in an app \u2014 the course catalog, lessons "
                "in order, and an honest certificate when you finish.",
     "publisher": None,
     "source_url": None,
     "updated": "2026-12-02",
     "releases": [
         {"version": "1.4.0", "date": "2026-12-02",
          "notes": "Expert track is here: the full Expert level unlocks "
                   "with a one-time $99 purchase \u2014 no subscription. Best "
                   "Practice stays free, promo-badge holders keep full "
                   "Expert access, and existing Expert students are "
                   "grandfathered. Plus Desktop 1.0.7 in the source "
                   "snapshot."},
         {"version": "1.0.3", "date": "2026-11-15",
          "notes": "Fix build from the Without-Me proof program \u2014 the "
                   "desktop listing moves from the 1.0.1 pair straight to "
                   "1.0.3; 1.0.2 was never listed."}],
     "editions": [
         {"label": "Android", "kind": "APK",
          "file": "Sentinel-Academy-App-1.4.0.apk", "version": "1.4.0", "versionCode": 11, "package": "net.sentinelsafeguard.academyapp",
          "size": 4632235,
          "sha256": "5d87e6eff917e3af70ded10b9e658b28"
                    "ea993ad0ae2b042b73c22184e72f0937",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Sentinel-Academy-Desktop-1.0.3.deb", "version": "1.0.3",
          "size": 89186212,
          "sha256": "fb8e893f71c61f791cb02359da0f0f17"
                    "ca20bb3a52b104bf40fd67720426af20",
          "note": None},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Sentinel-Academy-Desktop-1.0.3.exe", "version": "1.0.3",
          "size": 48003584,
          "sha256": "ae92690bcbe18420a9bb1f4bacc3311d"
                    "9ba662b77f83b9e96baf888562f17545",
          "note": None}],
     "previous": [
         {"label": "Android", "kind": "APK",
          "file": "Sentinel-Academy-App-1.3.0.apk", "version": "1.3.0",
          "size": 4625879,
          "sha256": "759f69dac92ee6f3202f0ad8fafce5ee"
                    "8dd7730716d84a872c82e7f9f1354304",
          "date": "2026-12-02",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Sentinel-Academy-App-1.1.4.apk", "version": "1.1.4",
          "size": 2344684,
          "sha256": "6b9475b2977d2e2f617b06288b2f4845"
                    "173d0d17cf6898087983be5c6dc85404",
          "date": "2026-11-20",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Sentinel-Academy-App-1.1.3.apk", "version": "1.1.3",
          "size": 1723616,
          "sha256": "a5b3d3732840734b285828bb59c79fe9"
                    "509aa5ba077b62b9f03faff4d9176c45",
          "date": "2026-11-15",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Sentinel-Academy-Desktop-1.0.1.deb", "version": "1.0.1",
          "size": 89185024,
          "sha256": "34f953be53c66eced26699e1a99d5626"
                    "14da5ec5ce4568a35917281debf3add1",
          "date": "2026-11-14",
          "note": None},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Sentinel-Academy-Desktop-1.0.1.exe", "version": "1.0.1",
          "size": 47356416,
          "sha256": "d95b821d2272482bf10fa8e7e59e0d75"
                    "d585ad9a11f7bb43a21dc8433592068f",
          "date": "2026-11-14",
          "note": None}]},
    {"name": "OffLeash Music", "slug": "offleash",
     "tagline": "OffLeash Music \u2014 a Cyberdogs music player for Android. "
                "Music with the leash off.",
     "publisher": None,
     "source_url": None,
     "updated": "2026-11-21",
     "releases": [
         {"version": "0.10.2", "date": "2026-11-21",
          "notes": "Music now keeps playing with the screen off or the "
                   "phone locked, with previous, play and pause, and next "
                   "controls in the media notification. This is also the "
                   "first OffLeash release signed with the Sentinel "
                   "Safeguard release key under the real OffLeash package "
                   "name. Because the package and the signer changed, it "
                   "cannot update the old hunt build in place: uninstall "
                   "the old OffLeash first. Playlists, liked songs and "
                   "downloads stored in the old build are not carried over."}],
     "editions": [
         {"label": "Android", "kind": "APK",
          "file": "OffLeash-0.10.2.apk", "version": "0.10.2", "versionCode": 29, "package": "dev.cyberdogs.offleash",
          "size": 14787900,
          "sha256": "3bd16500e36de7fbd78c512b8ee9738b"
                    "5ac5fc45498f1d036fbf717413d436a6",
          "note": None}],
     "previous": [
         {"label": "Android", "kind": "APK",
          "file": "OffLeash-0.10.1.apk", "version": "0.10.1",
          "size": 20977565,
          "sha256": "4383825e4ecdc982d48970d3042aacca"
                    "83ba40ccbb14c65de2eab96db571c1c2",
          "date": "2026-11-15",
          "note": None}]},
    {"name": "NitroCore", "slug": "nitrocore",
     "tagline": "Windows system optimizer \u2014 one-click Gaming & "
                "Cybersecurity tuning profiles, cleanup, and restore-point "
                "safety.",
     "publisher": "Sentinel Safeguard LLC",
     "source_url": None,
     "updated": "2026-11-25",
     "releases": [
         {"version": "1.1.7", "date": "2026-11-25",
          "notes": "NitroCore 1.1.7 fixes the 1.1.6 launch failure: the "
                   "Windows packages now include the full GUI library that "
                   "was missing, verified by a post-build bundle check and "
                   "a real GUI launch test before release. No optimizer "
                   "behavior changes."}],
     "editions": [
         {"label": "Windows installer", "kind": ".exe installer",
          "file": "NitroCoreSetup.exe", "version": "1.1.7",
          "size": 10349921,
          "sha256": "e58861f8a4e70b23e07dcd5cafab8a9c"
                    "e6ca22c23d775bb917bc1bf77dc17f38",
          "note": "NSIS installer: installs to Program Files with Start "
                  "Menu and desktop shortcuts and an uninstaller. Stated "
                  "plainly: the install, first run, and uninstall have not "
                  "yet been executed end-to-end on a real Windows machine \u2014 "
                  "our build environment cannot run 32-bit installer stubs "
                  "(the same limit the shipped Ogre installers carry); the "
                  "payload passed the repo's own staged start proof, and "
                  "the script follows the shipped Ogre installer pattern "
                  "exactly."},
         {"label": "Windows portable", "kind": ".zip package",
          "file": "NitroCorePortable.zip", "version": "1.1.7",
          "size": 13282798,
          "sha256": "121716643b9fe2e40762c485be7e12bc"
                    "971ad31209f8c539808c756f0b9a0da4",
          "note": "Portable edition: unzip and run NitroCoreOptimizer.exe \u2014 "
                  "no install, nothing to set up."},
         {"label": "Windows standalone", "kind": ".exe (single file)",
          "file": "NitroCoreOptimizer.exe", "version": "1.1.7",
          "size": 12291420,
          "sha256": "f3a0a27f043637e5451e1cd676d3016e"
                    "87c26491e71f750f6c5b30a384e6d310",
          "note": "Single-file build of the same 1.1.7: download and run \u2014 "
                  "nothing to install or unzip."}]},
    {"name": "Aegis", "slug": "aegis",
     "tagline": "Sentinel Safeguard's password manager and authenticator \u2014 "
                "one master password guards your logins and sign-in codes, "
                "local-first with no cloud copy; the desktop edition adds "
                "sealed file vaults.",
     "publisher": "Sentinel Safeguard LLC",
     "source_url": None,
     "updated": "2026-11-20",
     "releases": [
         {"version": "1.1.3", "date": "2026-11-20",
          "notes": "First public release of Aegis desktop \u2014 sealed file "
                   "vaults, password manager, and authenticator under one "
                   "master password; setup keys now accept hyphen grouping, "
                   "matching the phone app."},
         {"version": "1.0.5", "date": "2026-11-20",
          "notes": "Fingerprint unlock now asks on its own when you open "
                   "Aegis \u2014 no button to tap first. Dismissing the prompt "
                   "leaves the password sign-in exactly as before."}],
     "editions": [
         {"label": "Android", "kind": "APK",
          "file": "Aegis-1.0.5.apk", "version": "1.0.5", "versionCode": 6, "package": "net.sentinelsafeguard.aegis",
          "size": 2655336,
          "sha256": "f14cb0221e7d91ec52635b276366f837"
                    "04ce1291fb63c874aecf413278285304",
          "note": None},
         {"label": "Linux desktop", "kind": ".zip package",
          "file": "AegisPortable-1.1.3.zip", "version": "1.1.3",
          "size": 115231763,
          "sha256": "b5af199b77c374fd327750562e12cd24"
                    "a409af88d5eb4c3ce997de8dc2e9ea82",
          "note": "Portable Linux build: unzip anywhere and run the Aegis "
                  "file inside \u2014 no install required. The desktop edition "
                  "adds sealed file vaults to the password manager and "
                  "authenticator."},
         {"label": "Windows desktop", "kind": ".zip package",
          "file": "AegisPortable-Windows-1.1.3.zip", "version": "1.1.3",
          "size": 39294356,
          "sha256": "800eb48e5a6f0b535a73ab323495e354"
                    "2b4058af0ee5ffc383361ee3c217d4d8",
          "note": "Portable Windows build: unzip anywhere and run Aegis.exe "
                  "\u2014 installing is optional and offered inside the app. The "
                  "desktop edition adds sealed file vaults to the password "
                  "manager and authenticator."}],
     "previous": [
         {"label": "Android", "kind": "APK",
          "file": "Aegis-1.0.4.apk", "version": "1.0.4",
          "size": 2655336,
          "sha256": "9fc7e2dd8aa605d10019f5dda6626426"
                    "184d0f01201f02dd0afe8a39921acea7",
          "date": "2026-11-20",
          "note": None}]},
    {"name": "Hermes", "slug": "hermes",
     "tagline": "Sentinel Safeguard's meeting app \u2014 sign in with your "
                "Command account for 1:1 calls, an open-floor room where "
                "everyone can speak, a staged room where approved talkers "
                "hold the floor, and group chats, text-only or with their "
                "own call room.",
     "publisher": "Sentinel Safeguard LLC",
     "source_url": None,
     "updated": "2026-12-01",
     "releases": [
         {"version": "1.0.7", "date": "2026-12-01",
          "notes": "Security fixes: live event streams now reach only the "
                   "people allowed in each space, stored sign-in tokens are "
                   "kept hashed, and call tokens expire in 30 minutes. "
                   "Cleartext traffic is off. The app now checks for "
                   "updates and points to the newest build. Crash capture "
                   "from 1.0.6 is included."},
         {"version": "1.0.5", "date": "2026-11-21",
          "notes": "First desktop release of Hermes for Windows and Linux. "
                   "The desktop line follows the Hermes 1.0.x numbering set "
                   "by the owner, matching the Android 1.0.5 release wave "
                   "so the Hermes shelf rows stay consistent: sign in with "
                   "your Command account for 1:1 calls, an open-floor room, "
                   "a staged room, and group chats."}],
     "editions": [
         {"label": "Android", "kind": "APK",
          "file": "Hermes-1.0.7.apk", "version": "1.0.7", "versionCode": 8, "package": "net.sentinelsafeguard.hermes",
          "size": 64063043,
          "sha256": "5f9cabd1a09e6184169196f1fada3545"
                    "d6389145030e7ee8513198259937f223",
          "note": None},
         {"label": "Linux desktop", "kind": ".deb package",
          "file": "Hermes-Desktop-1.0.5.deb", "version": "1.0.5",
          "size": 76447654,
          "sha256": "98135cdbbb444328ed8b2fe9ba566d90"
                    "033897a8bf6605d83590af83a3e79db0",
          "note": None},
         {"label": "Windows desktop", "kind": ".exe installer",
          "file": "Hermes-Desktop-1.0.5.exe", "version": "1.0.5",
          "size": 82644607,
          "sha256": "a3fe60ec662c5ef3cc2ae978075a8e6c"
                    "1a6198edee5af4c81556505ee5b3d76b",
          "note": None}],
     "previous": [
         {"label": "Android", "kind": "APK",
          "file": "Hermes-1.0.6.apk", "version": "1.0.6",
          "size": 64046578,
          "sha256": "780929b1fabd8fdacc683d45cfd2b686"
                    "a3a6ab012d02954bf9b3b5d48517eaa5",
          "date": "2026-11-21",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Hermes-1.0.5.apk", "version": "1.0.5",
          "size": 64030218,
          "sha256": "3103751f9a341aec4cb6024546327893"
                    "74cc0233662b4baff237060b75b52a9e",
          "date": "2026-11-21",
          "note": None},
         {"label": "Android", "kind": "APK",
          "file": "Hermes-0.1.4.apk", "version": "0.1.4",
          "size": 64071353,
          "sha256": "f7528c6a3fb8393d92c66cddd03c15b9"
                    "2ed68672e1d9f9408ec22908b4280ee2",
          "date": "2026-11-20",
          "note": None}]}
]


def _human_size(num_bytes):
    """Download-row size label: decimal MB with one decimal
    (KB under a megabyte). Computed from the snapshot's real
    byte counts — never typed by hand."""
    if num_bytes >= 1_000_000:
        return f"{num_bytes / 1_000_000:.1f} MB"
    if num_bytes >= 1_000:
        return f"{num_bytes / 1_000:.1f} KB"
    return f"{num_bytes} B"


_MONTH_NAMES = ["January", "February", "March", "April",
                "May", "June", "July", "August", "September",
                "October", "November", "December"]


def _human_date(iso):
    """'2026-11-20' -> 'November 20, 2026'. Locale-free (the
    estate renders the same bytes everywhere)."""
    year, month, day = (int(p) for p in iso.split("-"))
    return "%s %d, %d" % (_MONTH_NAMES[month - 1], day, year)


def _downloads_view():
    """Render-ready copies of DOWNLOADS_PRODUCTS with the
    human-readable size attached — the literals stay the single
    source of truth (the suite pins page == literals).
    RELEASE-AUTOMATION-2026-11-20: the view also derives the
    display forms of the generated fields — each product's
    last-updated date, its release notes' dates, and the
    Previous versions rows (size + ship date)."""
    view = []
    for prod in DOWNLOADS_PRODUCTS:
        p = dict(prod)
        p["editions"] = [
            dict(e, size_display=_human_size(e["size"]))
            for e in prod["editions"]]
        if p.get("previous"):
            p["previous"] = [
                dict(e, size_display=_human_size(e["size"]),
                     date_display=(_human_date(e["date"])
                                   if e.get("date") else None))
                for e in p["previous"]]
        if p.get("updated"):
            p["updated_display"] = _human_date(p["updated"])
        if p.get("releases"):
            p["releases"] = [
                dict(r, date_display=_human_date(r["date"]))
                for r in p["releases"]]
        view.append(p)
    return view


# ITEM-3-UPDATE-SIGNAL-2026-11-21 (estate should-have program):
# the in-app update feed. Every Sentinel Android app checks
# this feed on launch (throttled to once a day, silent on
# failure) and shows a calm, dismissible notice when a newer
# build exists. The feed is a PURE FUNCTION of the generated
# DOWNLOADS_PRODUCTS data above — the same data the release
# pipeline regenerates from the hosted shelf bytes on every
# release — so it cannot drift from /products: a release that
# moves a download row moves this feed in the same deploy.
# versionCode + package on each Android edition were verified
# by the release applier against the hosted APK's own binary
# manifest (never transcribed); an edition without a verified
# versionCode reports null and apps treat null as "no signal"
# rather than guessing from the version name.
# Desktop editions ride the same feed under a "-desktop"
# slug suffix (e.g. "command-desktop", "mail-desktop"):
# every product whose current editions include a
# "Windows desktop" row emits one, keyed for the desktop
# apps' update checkers (versionName / downloadUrl /
# notes / date). Same pure-function guarantee — the entry
# is derived from the same generated row as /products, so
# a desktop release moves the feed in the same deploy.
# Desktop entries carry no package/versionCode: the
# desktop checkers compare version names, and there is no
# binary-manifest code for the applier to verify against.
def _versions_feed():
    apps = {}
    for prod in DOWNLOADS_PRODUCTS:
        ed = next((e for e in prod["editions"]
                   if e["label"] == "Android"), None)
        if ed is not None:
            notes = next((r["notes"] for r in prod.get("releases", [])
                          if r["version"] == ed["version"]), None)
            apps[prod["slug"]] = {
                "name": prod["name"],
                "package": ed.get("package"),
                "versionName": ed["version"],
                "versionCode": ed.get("versionCode"),
                "apkUrl": ("https://sentinelsafeguard.net"
                           "/static/downloads/" + ed["file"]),
                "file": ed["file"],
                "size": ed["size"],
                "sha256": ed["sha256"],
                "notes": notes,
                "date": prod.get("updated"),
            }
        desk = next((e for e in prod["editions"]
                     if e["label"] == "Windows desktop"), None)
        if desk is not None:
            notes = next((r["notes"] for r in prod.get("releases", [])
                          if r["version"] == desk["version"]), None)
            if notes is None:
                notes = desk.get("note")
            apps[prod["slug"] + "-desktop"] = {
                "name": prod["name"],
                "versionName": desk["version"],
                "downloadUrl": ("https://sentinelsafeguard.net"
                                "/static/downloads/" + desk["file"]),
                "file": desk["file"],
                "size": desk["size"],
                "sha256": desk["sha256"],
                "notes": notes,
                "date": prod.get("updated"),
            }
    return {"schema": 1,
            "productsPage": "https://sentinelsafeguard.net/products",
            "apps": apps}


@app.get("/api/versions.json")
async def versions_feed(request: Request):
    # Public by design: every figure here is already published
    # on /products. Apps cache-throttle on their side; the
    # short shared cache keeps a fleet of phones from polling
    # the origin on every cold start.
    return JSONResponse(
        _versions_feed(),
        headers={"Cache-Control": "public, max-age=900"})


@app.get("/downloads")
async def downloads(request: Request):
    # PRODUCTS-CONSOLIDATION-2026-11-16 (owner order 2026-11-16):
    # the Downloads page is retired into /products — the product
    # cards and their download rows live there now. The page
    # route answers with a permanent redirect; the shelf itself
    # (/static/downloads/*) is untouched and keeps serving the
    # same bytes to apps and existing links.
    return RedirectResponse("/products", status_code=301)


def _support_ctx(request: Request, **kw):
    # SUPPORT-PAGE-2026-11-28: the Support page's destinations —
    # the same three literals the /products block rendered
    # (SUPPORT-BLOCK-2026-11-27, PATREON-CARD-2026-11-28), now
    # served from the channels' single home.
    ctx = _ctx(request, **kw)
    ctx.update({
        "donation_btc": PRODUCTS_DONATION_BTC,
        "throne_url": PRODUCTS_THRONE_URL,
        "patreon_url": PRODUCTS_PATREON_URL,
        # DONATE-LINK-BUTTON-2026-12-03: the card-donation
        # card is a link-out (DONATE_LINK_URL); the only
        # state left is the thank-you flag a donor lands
        # back with — ?donated=1 is the Payment Link's
        # after-completion redirect. (The form's
        # donate_available / donate_error / donate_presets
        # state went with the form; the error state had no
        # other producer.)
        "donate_url": DONATE_LINK_URL,
        "donated": request.query_params.get("donated") == "1",
    })
    return ctx


@app.get("/support", response_class=HTMLResponse)
async def support(request: Request):
    # SUPPORT-PAGE-2026-11-28 (owner order 2026-11-28): /support
    # stops being the 301 alias for the /products block
    # (SUPPORT-BLOCK-2026-11-27) and serves the dedicated
    # Support page — the single home for every support channel
    # (Bitcoin, the Throne wishlist, Patreon, and whatever the
    # owner adds next; a future channel is one more card in
    # templates/support.html). /products keeps a compact
    # pointer under the same #support anchor. Inbound links
    # that used the alias (the Facebook support post, the
    # Patreon welcome post) now land on the page itself.
    return templates.TemplateResponse(
        request, "support.html", _support_ctx(request))


@app.get("/services/cybersecurity-kansas-city", response_class=HTMLResponse)
async def kc_cybersecurity(request: Request):
    # CONVERSION-2026-10-26: Kansas City service landing pages —
    # focused doorways into the /services lines of work for local
    # search intent, one per topic, linked from /services and in
    # the sitemap. Same factual-only discipline as /services (no
    # prices, no client history, no invented response times);
    # Liberty is never named — Kansas City / KC metro only.
    return templates.TemplateResponse(
        request, "kc_cybersecurity.html", _ctx(request))


@app.get("/services/it-support-kansas-city", response_class=HTMLResponse)
async def kc_it_support(request: Request):
    # CONVERSION-2026-10-26: see kc_cybersecurity above.
    return templates.TemplateResponse(
        request, "kc_it_support.html", _ctx(request))


@app.get("/services/network-security-installs-kansas-city",
         response_class=HTMLResponse)
async def kc_network_installs(request: Request):
    # CONVERSION-2026-10-26: see kc_cybersecurity above.
    return templates.TemplateResponse(
        request, "kc_network_installs.html", _ctx(request))


# LANE2-2026-10-31: one page per canonical service (the owner's
# recorded ten) plus the service-area hub and one page per served
# city. Same factual-only discipline as /services: capability and
# process copy only — no client history, no testimonials, no
# results claims, no published prices (pricing is scope-based and
# quoted in writing after assessment, exactly as /faq states).
# "Custom websites & software" and data recovery are NOT in the
# canonical ten; their existing mentions elsewhere are an
# owner-held taxonomy decision and are untouched by this lane.
_SVC_AREA_PAGES = [
    ("/services/penetration-testing", "svc_penetration_testing.html"),
    ("/services/cybersecurity-consulting", "svc_cybersecurity_consulting.html"),
    ("/services/it-services", "svc_it_services.html"),
    ("/services/computer-network-installation",
     "svc_computer_network_installation.html"),
    ("/services/security-camera-installation",
     "svc_security_camera_installation.html"),
    ("/services/access-control-installation",
     "svc_access_control_installation.html"),
    ("/services/data-analysis", "svc_data_analysis.html"),
    ("/services/digital-forensics", "svc_digital_forensics.html"),
    ("/services/incident-response", "svc_incident_response.html"),
    ("/services/cybersecurity-education", "svc_cybersecurity_education.html"),
    # ADDITIONS3-2026-10-31: Account Recovery joins the canonical
    # service pages as the eleventh, in the same pattern.
    ("/services/account-recovery", "svc_account_recovery.html"),
    # SEO-GAPS-2026-11-25 (owner keyword targets): Cyber Risk
    # Assessment and Security Hardening join the canonical
    # service pages in the same pattern.
    ("/services/cyber-risk-assessment", "svc_cyber_risk_assessment.html"),
    ("/services/security-hardening", "svc_security_hardening.html"),
    # ADDITIONS4-2026-10-31: three vertical landing pages in the
    # same service-detail pattern (capability/process copy only —
    # no client history; the medical page is HIPAA-aware framing
    # only, with no certification or compliance claim).
    ("/services/landlords-property-managers",
     "svc_landlords_property_managers.html"),
    ("/services/churches", "svc_churches.html"),
    ("/services/small-medical-offices",
     "svc_small_medical_offices.html"),
    ("/service-areas", "area_hub.html"),
    ("/service-areas/kansas-city", "area_kansas_city.html"),
    ("/service-areas/liberty", "area_liberty.html"),
    ("/service-areas/lees-summit", "area_lees_summit.html"),
    ("/service-areas/overland-park", "area_overland_park.html"),
    ("/service-areas/smithville", "area_smithville.html"),
    # SEO-2026-11-25: the computer-repair page for the five home
    # services the owner added 2026-11-02 (no page of their own).
    ("/services/computer-repair-kansas-city", "kc_computer_repair.html"),
    # SEO-2026-11-25 (owner go-ahead): six more metro city pages.
    ("/service-areas/independence", "area_independence.html"),
    ("/service-areas/blue-springs", "area_blue_springs.html"),
    ("/service-areas/gladstone", "area_gladstone.html"),
    ("/service-areas/kansas-city-ks", "area_kansas_city_ks.html"),
    ("/service-areas/olathe", "area_olathe.html"),
    ("/service-areas/lenexa", "area_lenexa.html"),
]


def _make_svc_area_route(template_name):
    async def _route(request: Request):
        # FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 10): every
        # service / service-area page carries the next-openings
        # strip (_next_openings — derived from the same booking
        # machinery as /book; see its block below).
        return templates.TemplateResponse(
            request, template_name,
            _ctx(request, next_openings=_next_openings()))
    return _route


for _path, _tpl in _SVC_AREA_PAGES:
    app.get(_path, response_class=HTMLResponse)(
        _make_svc_area_route(_tpl))


@app.get("/who-we-protect", response_class=HTMLResponse)
async def who_we_protect(request: Request):
    # Who We Protect (owner order 2026-10-25): the named industries
    # are a focus, never a fence — the page is an INVITATION, framed
    # "built for / common calls", never a client résumé (no client
    # base is implied in any vertical; the first booking is still
    # ahead). Residential and the open-door block are the owner's
    # explicit additions: businesses AND homes, and anyone whose
    # world is not named still reads "this means you". Same
    # factual-only discipline as /about and /services.
    return templates.TemplateResponse(request, "who_we_protect.html", _ctx(request))


@app.get("/how-it-works", response_class=HTMLResponse)
async def how_it_works(request: Request):
    # How It Works (owner order 2026-10-25): the engagement process
    # stated plainly for a first-time buyer — reach out, talk and
    # look, in writing and signed before work, the work, report &
    # walkthrough, after — plus the emergencies shortcut and what
    # Sentinel asks of the client. The paperwork named is real: the
    # Engagement Letter, Scope of Work, Penetration Testing
    # Authorization, and Chain of Custody are the company's final
    # approved forms. Same factual-only discipline as /about,
    # /services, and /who-we-protect: no prices, no invented
    # response times or SLAs, no client history.
    return templates.TemplateResponse(request, "how_it_works.html", _ctx(request))


@app.get("/contact", response_class=HTMLResponse)
async def contact(request: Request):
    # Contact (owner order 2026-10-25): the dedicated contact page
    # — the homepage contact form's contract replicated exactly
    # (same fields, same Turnstile widget, same /api/contact
    # payload and success/error handling), the direct phone/email
    # block, what-to-include guidance, and the emergencies strip
    # pointing at /report-issue so the form never reads as the
    # emergency channel. No response-time promises anywhere: the
    # site states none, and this page invents none.
    return templates.TemplateResponse(request, "contact.html", _ctx(request))


@app.get("/complaints", response_class=HTMLResponse)
async def complaints(request: Request):
    # COMPLAINTS-2026-11-21 (owner order): the dedicated
    # complaints page — if a service fell short, this is where a
    # customer says so. The form posts to /api/complaint (see
    # api_complaint below) under the site's current form
    # discipline. The page promises only what the handler keeps:
    # every complaint is stored as written and read by a person,
    # and the reply goes to the email the visitor gave. No
    # response-time promises — the site states none, and this
    # page invents none.
    return templates.TemplateResponse(
        request, "complaints.html", _ctx(request))


@app.get("/book", response_class=HTMLResponse)
async def book(request: Request):
    # BOOKING-2026-10-31 (owner order 2026-10-31): the Book an
    # Appointment page — a booking REQUEST form in the shared
    # chrome. The page states plainly that a request is not a
    # confirmed appointment: Sentinel confirms every appointment
    # by phone or email, and all work is by appointment only.
    # Submissions post to /api/book, which stores them as tickets
    # in the existing intake shape (see api_book below), so they
    # ride the existing /internal/tickets bridge into Sentinel
    # Command with no new plumbing. No prices, no response-time
    # promises, no client history — the site's standing discipline.
    # ESTATE-SIMPLIFY-2026-11-02: the availability block renders
    # on /book as the #availability section.
    # ELEVATION-2026-11-07 (Lane FEAT-F1): an estimator deep
    # link (?svc=&qty=) pre-fills the chosen services + the
    # server-recomputed ballpark note; anything unrecognisable
    # degrades to this plain page (see _estimator_prefill).
    return templates.TemplateResponse(
        request, "book.html",
        _ctx(request, avail=_availability_summary(),
             booking_slots=_booking_slots(),
             est_prefill=_estimator_prefill(
                 request.query_params, "en")))


@app.get("/start-a-project", response_class=HTMLResponse)
async def start_a_project(request: Request):
    # EXPANSION-2026-11-03 (item 1): the Client Intake Wizard —
    # a structured start-a-project flow (service from the real
    # price-book services in PRICES_SERVICES, business size,
    # urgency, contact details) whose submissions post to
    # /api/intake and land in Sentinel Command's Pipeline as
    # qualified leads (see INTAKE_CATEGORY at api_intake below).
    # ELEVATION-2026-11-07 (Lane FEAT-F1): the wizard's service
    # vocabulary IS the price book, so the same estimator deep
    # link pre-selects its service exactly (see /book).
    return templates.TemplateResponse(
        request, "start_project.html",
        _ctx(request,
             intake_services=[name for name, _p, _f in PRICES_SERVICES],
             intake_sizes=INTAKE_BUSINESS_SIZES,
             intake_urgencies=INTAKE_URGENCIES,
             est_prefill=_estimator_prefill(
                 request.query_params, "en")))


@app.get("/refer", response_class=HTMLResponse)
async def refer(request: Request):
    # ADDITIONS-R2-2026-10-31 (item 5, owner order Round 2): the
    # Refer a Business page. The form posts to /api/refer, which
    # stores the referral as a ticket in the existing intake shape
    # (see api_refer below), so it rides the existing
    # /internal/tickets bridge into Sentinel Command with no new
    # plumbing.
    # GROWTH-SITE-B-2026-11-07 (Item 7): the program copy stated
    # the Friends-pricing path as it then stood.
    # FEATURE-WAVE-2026-11-09 (tier-copy audit, owner correction
    # 2026-11-09: "Only I issue friends and family status."):
    # the copy was CORRECTED — a referral, confirmed or not,
    # does NOT bring Friends pricing. Friends and Family status
    # are assigned ONLY by Skyler Henderson personally, per
    # client record; the page now says exactly that, and there
    # is no payout of any kind. The Spanish twin is
    # /es/recomendar (es_refer.html, _ES_PAGES).
    return templates.TemplateResponse(request, "refer.html", _ctx(request))


@app.get("/refer/card", response_class=HTMLResponse)
async def refer_card(request: Request):
    # FEATURE-WAVE-2026-11-09 (Item 19): the shareable referral
    # card — a printable page (plus the referral-card PDFs in
    # static/downloads, built by tools/referral-card/) a client
    # can hand to another business. The card carries the
    # referral URL (sentinelsafeguard.net/refer) and a blank
    # "referred by" line the client writes their name on; the
    # landing form's referrer field is what carries that
    # attribution into the existing /api/refer intake (and a
    # shared link may carry it directly as /refer?ref=<name>,
    # which refer.js uses to prefill the same field). No tier
    # is promised or implied anywhere on the card.
    return templates.TemplateResponse(
        request, "referral_card.html", _ctx(request))


@app.get("/es/recomendar/tarjeta", response_class=HTMLResponse)
async def refer_card_es(request: Request):
    # FEATURE-WAVE-2026-11-09 (Item 19): the referral card's
    # Spanish twin — same card, same URL, same contact block.
    return templates.TemplateResponse(
        request, "referral_card_es.html", _ctx(request))


# ROUND2-2026-10-31 (item 2): the Spanish core site — services,
# booking, contact, and the three vertical pages, in natural
# plain Spanish, at full parity with their English twins: same
# claims, same structure, same calls to action. The booking and
# contact forms keep the English pages' element ids and post
# through the same book.js / contact.js to /api/book and
# /api/contact; their <select> options carry the SAME English
# values the APIs validate against (CONTACT_SERVICES /
# CONTACT_TIME_WINDOWS) with Spanish labels — form behavior is
# identical, only the language of the page is Spanish.
_ES_PAGES = [
    # ESTATE-PROGRAM-2026-11-02 (Item R8): the /es/ landing —
    # an index of the six Spanish twins, in Spanish.
    ("/es", "es_index.html"),
    ("/es/", "es_index.html"),
    ("/es/servicios", "es_services.html"),
    ("/es/contacto", "es_contact.html"),
    # COMPLAINTS-2026-11-21: the complaints page's Spanish twin —
    # same form ids, same complaints.js, same /api/complaint
    # intake; its <select> carries the SAME English topic values
    # the API validates against, with Spanish labels.
    ("/es/quejas", "es_complaints.html"),
    # GROWTH-2026-11-07 (Lane SITE-A, Item S4-v): the Trust
    # Center's Spanish twin. /es/reservar left this list: it
    # has a dedicated route below that also passes the booking
    # slots its open-times section renders (Item S4-i).
    # ES-CONFIANZA-PARITY-2026-11-28: /es/confianza left this
    # list the same way — it has a dedicated route below that
    # also passes the Trust Center's hub data (uptime history,
    # watchdog summary, latest audit program) its three
    # inlined sections render, at parity with /trust.
    ("/es/servicios/propietarios-y-administradores",
     "es_landlords.html"),
    ("/es/servicios/iglesias", "es_churches.html"),
    ("/es/servicios/consultorios-medicos-pequenos",
     "es_medical.html"),
    # GROWTH-SITE-B-2026-11-07 (Item 7): the Refer-a-Business
    # program's Spanish twin — same form ids, same refer.js,
    # same POST /api/refer intake as the English page.
    ("/es/recomendar", "es_refer.html"),
    # FEATURE-WAVE-2026-11-09 (Items 24/25/30): the Spanish
    # twins of the overnight-automation page, the
    # password-health checkup, and the breach explainer.
    ("/es/mientras-duermes", "while_you_sleep_es.html"),
    ("/es/revision-de-contrasenas", "password_checkup_es.html"),
    ("/es/correo-en-una-filtracion", "email_breach_es.html"),
]


def _make_es_route(template_name):
    async def _route(request: Request):
        # FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 10): the ES
        # pages carry the Spanish next-openings data; only
        # es_services.html renders the strip — the other ES
        # templates simply ignore the extra context value.
        return templates.TemplateResponse(
            request, template_name,
            _ctx(request, next_openings=_next_openings(lang="es")))
    return _route


for _es_path, _es_tpl in _ES_PAGES:
    app.get(_es_path, response_class=HTMLResponse)(
        _make_es_route(_es_tpl))


@app.get("/es/reservar", response_class=HTMLResponse)
async def es_book(request: Request):
    # GROWTH-2026-11-07 (Lane SITE-A, Item S4-i): /es/reservar
    # gets its own route (it left _ES_PAGES) so the page can
    # carry the open-times section its English twin has —
    # the same live booking slots, rendered in Spanish.
    # ELEVATION-2026-11-07 (Lane FEAT-F1): the ES twin carries
    # the same estimator prefill flow (/precios -> here), with
    # the note and banner in Spanish.
    return templates.TemplateResponse(
        request, "es_book.html",
        _ctx(request, booking_slots=_booking_slots(lang="es"),
             est_prefill=_estimator_prefill(
                 request.query_params, "es")))


@app.get("/es/confianza", response_class=HTMLResponse)
async def es_trust_center(request: Request):
    # ES-CONFIANZA-PARITY-2026-11-28: the Trust Center's Spanish
    # twin carries the same three inlined data sections as
    # /trust (audit scores, uptime history, changelog), fed by
    # the SAME loaders the /trust route uses — the loaders fail
    # closed to None exactly as there and their sections are
    # simply omitted — and rendered through the Spanish
    # partials (_hub_audit_scores_es / _hub_uptime_es /
    # _hub_changelog_es): same facts, scores, dates and
    # numbers, the prose translated. The generic ES context
    # (next_openings) is passed unchanged.
    return templates.TemplateResponse(
        request, "es_trust.html",
        _ctx(request, next_openings=_next_openings(lang="es"),
             uptime=_uptime_history(),
             watchdog=_watchdog_uptime(),
             latest_program=_latest_audit_program()))


@app.get("/es/apoyo", response_class=HTMLResponse)
async def es_support(request: Request):
    # SUPPORT-PAGE-2026-11-28: the Support page's Spanish twin
    # gets its own route (the /es/reservar and /es/confianza
    # precedent) so it can carry the support destinations the
    # generic ES route does not pass — the same three literals
    # /support renders, byte-identical; only the prose is
    # translated. The generic ES context (next_openings) is
    # passed unchanged.
    return templates.TemplateResponse(
        request, "es_support.html",
        _support_ctx(request,
                     next_openings=_next_openings(lang="es")))


# ROUND2-2026-10-31 (item 3): vertical starter kits — printable
# one-page checklists, one per vertical, rendered in the shared
# chrome with the print sheet in static/round2.css (screen CTA,
# print shows a short URL line instead; @media print drops the
# header/footer chrome the base print sheet already hides).
_KIT_PAGES = [
    ("/kits/landlords", "kit_landlords.html"),
    ("/kits/churches", "kit_churches.html"),
    ("/kits/medical-offices", "kit_medical.html"),
]


def _make_kit_route(template_name):
    async def _route(request: Request):
        return templates.TemplateResponse(
            request, template_name, _ctx(request))
    return _route


for _kit_path, _kit_tpl in _KIT_PAGES:
    app.get(_kit_path, response_class=HTMLResponse)(
        _make_kit_route(_kit_tpl))


@app.get("/insights/feed.xml")
async def insights_feed(request: Request):
    # ESTATE-2026-10-25 (item 7): the Insights RSS feed, built from
    # the same _load_insights() data the pages render — one source,
    # so the feed can never drift from the notebook. Registered
    # BEFORE /insights/{slug} so "feed.xml" is never read as a slug.
    from email.utils import format_datetime as _fmt_dt
    posts = _load_insights()
    items = []
    for post in posts:
        day = datetime.strptime(post["date"], "%Y-%m-%d").replace(
            tzinfo=timezone.utc)
        items.append(
            "<item><title>%s</title><link>%s%s</link>"
            "<guid isPermaLink=\"true\">%s%s</guid>"
            "<pubDate>%s</pubDate><description>%s</description></item>"
            % (_xml_escape(post["title"]), _SITE_BASE, post["url"],
               _SITE_BASE, post["url"], _fmt_dt(day),
               _xml_escape(post["dek"])))
    if posts:
        latest = datetime.strptime(posts[0]["date"], "%Y-%m-%d").replace(
            tzinfo=timezone.utc)
        built = "<lastBuildDate>%s</lastBuildDate>" % _fmt_dt(latest)
    else:
        built = ""
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0"><channel>'
           "<title>Sentinel Safeguard \u2014 Insights</title>"
           "<link>%s/insights</link>"
           "<description>Plain-language security notes for Kansas "
           "City metro businesses and homes, from Sentinel "
           "Safeguard's daily watch.</description>"
           "<language>en-us</language>%s%s</channel></rss>"
           % (_SITE_BASE, built, "".join(items)))
    return Response(content=xml, media_type="application/rss+xml")


@app.get("/insights", response_class=HTMLResponse)
async def insights(request: Request):
    # Insights (owner order 2026-10-25): the public notebook —
    # outsider-safe notes distilled from the daily briefings and
    # the owner's story posts, rendered from data files in the
    # insights/ directory (see _load_insights). The gated /news
    # briefing is never linked or referenced here: this is the
    # curated public layer, and every post on it passed the
    # owner's approval before its file existed.
    return templates.TemplateResponse(
        request, "insights.html",
        _ctx(request, posts=_load_insights(), stories=_load_stories()))


@app.get("/ask-a-hacker", response_class=HTMLResponse)
async def ask_a_hacker(request: Request):
    # R4-13 (2026-10-31): the public Ask a Hacker archive. Lists
    # ONLY published Insights posts carrying the ask-a-hacker
    # category marker (see _load_insights) — a post reaches this
    # page the same way it reaches /insights: its file exists in
    # insights/, which is the owner's publish move from
    # insights-drafts/ (tools/r4/ask_a_hacker.py). Drafts live
    # outside insights/ and can never appear here. With no
    # published Q&A yet, the template renders the honest empty
    # state and the ask form (the contact form's own machinery —
    # same Turnstile widget, same /api/contact endpoint, with the
    # Ask a Hacker category preset).
    posts = [p for p in _load_insights()
             if p.get("category") == "ask-a-hacker"]
    return templates.TemplateResponse(
        request, "ask_a_hacker.html", _ctx(request, posts=posts))


@app.get("/insights/{slug}", response_class=HTMLResponse)
async def insight_post(request: Request, slug: str):
    for post in _load_insights():
        if post["slug"] == slug:
            return templates.TemplateResponse(
                request, "insight_post.html", _ctx(request, post=post))
    # The app's plain 404, same shape as its other 404s — an
    # unknown note is a real 404, never a redirect or a soft 200.
    raise HTTPException(404, "Not found.")


@app.get("/what-we-found", response_class=HTMLResponse)
async def what_we_found(request: Request):
    # GROWTH-2026-11-07 (Lane 3): the "What We Found" series index.
    # _load_stories returns published stories only, so a draft can
    # never appear here; with none published yet the template
    # renders the honest empty state.
    return templates.TemplateResponse(
        request, "what_we_found.html",
        _ctx(request, stories=_load_stories()))


@app.get("/es/lo-que-encontramos", response_class=HTMLResponse)
async def lo_que_encontramos(request: Request):
    # GROWTH-2026-11-07 (Lane 3): the series index's Spanish twin —
    # the same published store, Spanish chrome and fields.
    return templates.TemplateResponse(
        request, "what_we_found_es.html",
        _ctx(request, stories=_load_stories()))


@app.get("/what-we-found/{slug}", response_class=HTMLResponse)
async def story_post(request: Request, slug: str):
    stories = _load_stories()
    for story in stories:
        if story["slug"] == slug:
            more = [s for s in stories if s["slug"] != slug][:3]
            return templates.TemplateResponse(
                request, "story_post.html",
                _ctx(request, story=story, more=more))
    # Same plain 404 as an unknown Insights note — a draft slug
    # and an unknown slug are indistinguishable here, by design.
    raise HTTPException(404, "Not found.")


@app.get("/es/lo-que-encontramos/{slug}", response_class=HTMLResponse)
async def story_post_es(request: Request, slug: str):
    stories = _load_stories()
    for story in stories:
        if story["slug"] == slug:
            more = [s for s in stories if s["slug"] != slug][:3]
            return templates.TemplateResponse(
                request, "story_post_es.html",
                _ctx(request, story=story, more=more))
    raise HTTPException(404, "Not found.")



# ------------------------------------------------------------------ library routes
# MORE-CONTENT-2026-11-09 (item A3): the library indexes + explainer
# pages. Related stories are resolved live from _load_stories() by
# shared price-book service — data-driven, so a story published
# later joins its explainer automatically.
@app.get("/library", response_class=HTMLResponse)
async def library_index(request: Request):
    return templates.TemplateResponse(
        request, "library.html",
        _ctx(request, library_items=_load_library()))


@app.get("/es/biblioteca", response_class=HTMLResponse)
async def library_index_es(request: Request):
    return templates.TemplateResponse(
        request, "library_es.html",
        _ctx(request, library_items=_load_library()))


@app.get("/library/{slug}", response_class=HTMLResponse)
async def library_post(request: Request, slug: str):
    for item in _load_library():
        if item["slug"] == slug:
            related = [s for s in _load_stories()
                       if s["service"] == item["service"]][:3]
            return templates.TemplateResponse(
                request, "library_post.html",
                _ctx(request, item=item, related_stories=related))
    raise HTTPException(404, "Not found.")


@app.get("/es/biblioteca/{slug}", response_class=HTMLResponse)
async def library_post_es(request: Request, slug: str):
    for item in _load_library():
        if item["slug"] == slug:
            related = [s for s in _load_stories()
                       if s["service"] == item["service"]][:3]
            return templates.TemplateResponse(
                request, "library_post_es.html",
                _ctx(request, item=item, related_stories=related))
    raise HTTPException(404, "Not found.")

@app.get("/sentinel-news/feed.xml")
async def sentinel_news_feed(request: Request):
    # SENTINEL-NEWS-2026-10-26: the Sentinel News RSS feed, built
    # from the same _load_news() data the pages render (published
    # items only) — one source, so the feed can never drift from
    # the page or leak a draft. Registered BEFORE
    # /sentinel-news/{slug} so "feed.xml" is never read as a slug.
    from email.utils import format_datetime as _fmt_dt
    # R2-SITE-FIX-2026-11-11 (P-1): newest _NEWS_FEED_SIZE items
    # only (was: every published item, unbounded).
    published = _load_news()[:_NEWS_FEED_SIZE]
    items = []
    for item in published:
        day = datetime.strptime(item["date"], "%Y-%m-%d").replace(
            tzinfo=timezone.utc)
        items.append(
            "<item><title>%s</title><link>%s%s</link>"
            "<guid isPermaLink=\"true\">%s%s</guid>"
            "<pubDate>%s</pubDate><category>%s</category>"
            "<description>%s</description></item>"
            % (_xml_escape(item["title"]), _SITE_BASE, item["url"],
               _SITE_BASE, item["url"], _fmt_dt(day),
               _xml_escape(item["tag"]),
               _xml_escape(item["summary"])))
    if published:
        latest = datetime.strptime(published[0]["date"],
                                   "%Y-%m-%d").replace(
            tzinfo=timezone.utc)
        built = "<lastBuildDate>%s</lastBuildDate>" % _fmt_dt(latest)
    else:
        built = ""
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0"><channel>'
           "<title>Sentinel Safeguard \u2014 Sentinel News</title>"
           "<link>%s/sentinel-news</link>"
           "<description>Announcements, threat watches, and patch "
           "alerts from Sentinel Safeguard, Kansas City metro."
           "</description>"
           "<language>en-us</language>%s%s</channel></rss>"
           % (_SITE_BASE, built, "".join(items)))
    return Response(content=xml, media_type="application/rss+xml")


# ------------------------------------------- audio cyber brief (R2-14)
# ADDITIONS ROUND 2 (2026-10-31), item 14: the Sentinel Audio Cyber
# Brief — a weekly narration of the week's published Sentinel News
# items, produced off-box by the automation lane's pipeline
# (audio_brief.py). Episodes are DATA, not repo files, exactly like
# news items: an episodes.json index plus one .mp3 per episode
# under data/audio-brief/ on the box (SENTINEL_LIVE_AUDIO_DIR
# overrides for tests/rehearsal), staged there by the coordinator.
# An episode carries a state — "draft" or "published" — and ONLY
# published episodes render or serve here; the pipeline stages
# drafts, and publishing is a deliberate human step, the same
# discipline as the News Desk.
_AUDIO_DIR = Path(os.environ.get("SENTINEL_LIVE_AUDIO_DIR")
                  or DATA_DIR / "audio-brief")
_AUDIO_FILE_RE = re.compile(r"[a-z0-9][a-z0-9-]*\.mp3")


def _load_audio_episodes():
    """Every PUBLISHED audio-brief episode, newest first. Strict
    parse, the _news_parse_item discipline: a sloppy entry is
    skipped, never half-rendered, and a draft can never leak."""
    index = _AUDIO_DIR / "episodes.json"
    if not index.is_file():
        return []
    try:
        raw = json.loads(index.read_text(encoding="utf-8"))
        entries = raw.get("episodes") if isinstance(raw, dict) else None
        if not isinstance(entries, list):
            return []
    except Exception:
        log.warning("audio-brief: skipping malformed episodes.json")
        return []
    out = []
    for e in entries:
        if not isinstance(e, dict):
            continue
        if str(e.get("state") or "") != "published":
            continue
        audio_file = str(e.get("audio_file") or "").strip()
        title = str(e.get("title") or "").strip()
        date = str(e.get("date") or "")
        try:
            day = datetime.strptime(date, "%Y-%m-%d").date()
        except (TypeError, ValueError):
            continue
        if not _AUDIO_FILE_RE.fullmatch(audio_file) or not title:
            continue
        if not (_AUDIO_DIR / audio_file).is_file():
            continue
        out.append({
            "title": title, "date": date,
            "date_long": "%s %d, %d" % (day.strftime("%B"), day.day,
                                        day.year),
            "audio_file": audio_file,
            "audio_url": "/sentinel-news/audio/" + audio_file,
            "duration_seconds": e.get("duration_seconds"),
        })
    out.sort(key=lambda x: x["date"], reverse=True)
    return out


@app.get("/sentinel-news/audio/{name}")
async def sentinel_news_audio(name: str):
    # Serve ONLY a file named by a published episode entry, from
    # inside the audio dir — the index is the allowlist, so a
    # draft's file, a stray file, and a traversal attempt are all
    # the same plain 404. Self-hosted on purpose: the site CSP's
    # media-src is 'self', which already covers this route (see
    # the CSP note in tools/audio-brief/README.md — no CSP change
    # is needed or made).
    if not _AUDIO_FILE_RE.fullmatch(name or ""):
        raise HTTPException(404, "Not found.")
    published = {e["audio_file"] for e in _load_audio_episodes()}
    if name not in published:
        raise HTTPException(404, "Not found.")
    path = (_AUDIO_DIR / name).resolve()
    if path.parent != _AUDIO_DIR.resolve() or not path.is_file():
        raise HTTPException(404, "Not found.")
    return FileResponse(path, media_type="audio/mpeg",
                        filename=name)


# REVIEWS-2026-10-31 (Estate Additions Round 4, Item 15): the
# public /reviews page. Sentinel Command is the source of truth
# for reviews; on every Publish/Hide its exporter regenerates ONE
# public facts file — data/reviews.json (SENTINEL_LIVE_REVIEWS_FILE
# overrides the path, the products-snapshot pattern) — carrying
# ONLY published reviews, each as the business name the client
# provided at submission, the star rating, the review text, and
# the month/year it was published. This loader is fail-closed,
# the products-snapshot discipline: a missing, unreadable, or
# malformed file — or ANY malformed entry — renders the honest
# empty state, never a partial or guessed list. There is NO seed,
# sample, or fallback review data anywhere in this app: the store
# ships empty by design, and reviews appear only when a real
# client leaves one and the owner publishes it in Command.
_REVIEW_MONTH_YEAR_RE = re.compile(
    r"^(January|February|March|April|May|June|July|August|"
    r"September|October|November|December) \d{4}$")


def _reviews_path():
    """Resolved at call time so tests can point DATA_DIR (or the
    env override) at a scratch directory."""
    return Path(os.environ.get("SENTINEL_LIVE_REVIEWS_FILE")
                or DATA_DIR / "reviews.json")


def _load_reviews():
    """Published reviews from the exported facts file, newest
    first, validated whole — or [] (the empty state). Never
    raises."""
    try:
        data = json.loads(_reviews_path().read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, dict) or data.get("schema") != 1:
        return []
    raw = data.get("reviews")
    if not isinstance(raw, list):
        return []
    out = []
    for e in raw:
        if not isinstance(e, dict):
            return []
        name = e.get("business_name")
        text = e.get("text")
        rating = e.get("rating")
        month_year = e.get("month_year")
        published_at = e.get("published_at")
        if isinstance(rating, bool) or not isinstance(rating, int) \
                or not 1 <= rating <= 5:
            return []
        if not isinstance(name, str) or not name.strip() \
                or len(name) > 200:
            return []
        if not isinstance(text, str) or not text.strip() \
                or len(text) > 2000:
            return []
        if not isinstance(month_year, str) \
                or not _REVIEW_MONTH_YEAR_RE.match(month_year):
            return []
        if isinstance(published_at, bool) \
                or not isinstance(published_at, int) or published_at < 0:
            return []
        # B4-2026-11-02 (#16): an entry MAY carry a published owner
        # response (Command migration 0130 export). The key is
        # ABSENT when there is none; a present-but-malformed
        # response is off-shape like anything else — fail closed.
        response = e.get("response")
        clean_response = None
        if response is not None:
            if not isinstance(response, dict):
                return []
            r_text = response.get("text")
            r_date = response.get("date")
            r_pub = response.get("published_at")
            if not isinstance(r_text, str) or not r_text.strip() \
                    or len(r_text) > 2000:
                return []
            if not isinstance(r_date, str) \
                    or not _REVIEW_MONTH_YEAR_RE.match(r_date):
                return []
            if isinstance(r_pub, bool) or not isinstance(r_pub, int) \
                    or r_pub < 0:
                return []
            clean_response = {"text": r_text.strip(), "date": r_date,
                              "published_at": r_pub}
        entry = {"business_name": name.strip(),
                 "text": text.strip(), "rating": rating,
                 "month_year": month_year,
                 "published_at": published_at,
                 "stars": "★" * rating + "☆" * (5 - rating)}
        if clean_response is not None:
            entry["response"] = clean_response
        out.append(entry)
    out.sort(key=lambda x: x["published_at"], reverse=True)
    return out


def _reviews_aggregate(reviews):
    """The aggregate rating, computed from the real published set
    ONLY — None (no widget renders) until at least one published
    review exists."""
    if not reviews:
        return None
    avg = sum(r["rating"] for r in reviews) / len(reviews)
    return {"count": len(reviews), "average": round(avg, 1)}


@app.get("/reviews", response_class=HTMLResponse)
async def reviews(request: Request):
    # REVIEWS-2026-10-31: published reviews only (the exporter
    # never writes anything else, and the loader validates the
    # whole file). With no published reviews — including when the
    # export file is missing — the page renders its honest empty
    # state and no aggregate widget.
    _reviews = _load_reviews()
    return templates.TemplateResponse(
        request, "reviews.html",
        _ctx(request, reviews=_reviews,
             reviews_aggregate=_reviews_aggregate(_reviews)))


@app.get("/academy-for-business", response_class=HTMLResponse)
async def academy_for_business(request: Request):
    # ESTATE-PROGRAM-2026-11-02 (Item 19): the business-facing
    # Sentinel Academy page — team seats (organizations + join
    # codes) and employer certificate verification, described
    # exactly as Round 4 shipped them. No pricing (Academy Expert
    # pricing is unannounced), no graduate counts, and the
    # certificates are stated plainly as Sentinel-issued and not
    # accredited. All actions happen on the Academy itself; this
    # page only explains and links.
    return templates.TemplateResponse(
        request, "academy_business.html", _ctx(request))


@app.get("/sentinel-news", response_class=HTMLResponse)
async def sentinel_news(request: Request):
    # SENTINEL-NEWS-2026-10-26: the public news page — published
    # items from the News Desk, newest first. Drafts never reach
    # this handler's data (see _load_news), so nothing the desk
    # has not published can render here.
    # R2-SITE-FIX-2026-11-11 (P-1): paginated at
    # _NEWS_INDEX_PAGE_SIZE — page 1 stays at /sentinel-news and
    # ?page=N carries the tail (the archives' URL shape), so
    # every published item stays reachable from the index.
    _all_items = _load_news()
    _page_items, _page, _pages, _total = _news_paginate(
        _all_items, request.query_params.get("page"),
        page_size=_NEWS_INDEX_PAGE_SIZE)
    return templates.TemplateResponse(
        request, "sentinel_news.html",
        _ctx(request, items=_page_items,
             audio_episodes=_load_audio_episodes(),
             # ELEVATION-F5-2026-11-07: the archive chip row.
             archives=_news_archive_chips(),
             total=_total, page=_page, pages=_pages,
             has_prev=_page > 1, has_next=_page < _pages,
             prev_url="/sentinel-news?page=%d" % (_page - 1),
             next_url="/sentinel-news?page=%d" % (_page + 1)))


@app.get("/sentinel-news/search", response_class=HTMLResponse)
async def sentinel_news_search(request: Request):
    # EXPANSION-2026-11-03 (item 5): the archive search + topic
    # browsing page. Registered BEFORE /sentinel-news/{slug} so
    # "search" is never read as a slug. A plain GET form (no JS,
    # strict-CSP safe): q = full-text terms, tag/scope = facets.
    q = str(request.query_params.get("q") or "")[
        :_NEWS_SEARCH_MAX_LEN]
    tag = str(request.query_params.get("tag") or "")
    if tag not in _NEWS_TAGS:
        tag = ""
    scope = str(request.query_params.get("scope") or "")
    if scope not in _NEWS_SCOPES:
        scope = ""
    tag_counts, scope_counts = _news_facet_counts()
    # A submitted form is a search even when its facet values were
    # off-list (and so ignored): it browses the whole archive.
    searched = bool(q.strip() or tag or scope
                    or request.query_params.get("tag")
                    or request.query_params.get("scope"))
    results = _news_search(q, tag, scope) if searched else []
    return templates.TemplateResponse(
        request, "sentinel_news_search.html",
        _ctx(request, q=q, tag=tag, scope=scope, searched=searched,
             results=results, total=len(_load_news()),
             tag_facets=[{"name": t, "count": tag_counts[t]}
                         for t in _NEWS_TAGS],
             scope_facets=[{"name": s, "count": scope_counts[s]}
                           for s in _NEWS_SCOPES]))


# ELEVATION-F5-2026-11-07: the tag/scope archive pages + their
# per-set RSS feeds. Registered BEFORE /sentinel-news/{slug} so
# "tag"/"scope" are never read as item slugs. An unknown archive
# slug is the surface's plain 404. The news surface has NO
# Spanish tree (the index, search, and permalinks are all
# English-chrome only), so the archives match that posture
# exactly: English chrome, no invented /es news twin.
def _news_archive_page(request: Request, kind: str, slug: str):
    spec = _news_archive_spec(kind, slug)
    items = _news_archive_items(kind, slug)
    if spec is None or items is None:
        raise HTTPException(404, "Not found.")
    page_items, page, pages, total = _news_paginate(
        items, request.query_params.get("page"))
    base_url = "/sentinel-news/%s/%s" % (kind, slug)
    return templates.TemplateResponse(
        request, "sentinel_news_archive.html",
        _ctx(request, archive_label=spec["label"],
             archive_blurb=spec["blurb"], archive_url=base_url,
             feed_url=base_url + "/feed.xml",
             items=page_items, total=total, page=page, pages=pages,
             has_prev=page > 1, has_next=page < pages,
             prev_url="%s?page=%d" % (base_url, page - 1),
             next_url="%s?page=%d" % (base_url, page + 1),
             archives=_news_archive_chips()))


def _news_archive_feed(kind: str, slug: str):
    spec = _news_archive_spec(kind, slug)
    items = _news_archive_items(kind, slug)
    if spec is None or items is None:
        raise HTTPException(404, "Not found.")
    base_url = "/sentinel-news/%s/%s" % (kind, slug)
    xml = _news_feed_xml(
        items,
        "Sentinel Safeguard \u2014 Sentinel News: %s" % spec["label"],
        base_url,
        "%s \u2014 Sentinel News items from Sentinel Safeguard, "
        "Kansas City metro." % spec["label"])
    return Response(content=xml, media_type="application/rss+xml")


@app.get("/sentinel-news/tag/{archive}", response_class=HTMLResponse)
async def sentinel_news_tag_archive(request: Request, archive: str):
    # ELEVATION-F5-2026-11-07: one tag's archive page.
    return _news_archive_page(request, "tag", archive)


@app.get("/sentinel-news/tag/{archive}/feed.xml")
async def sentinel_news_tag_feed(archive: str):
    # ELEVATION-F5-2026-11-07: one tag's RSS feed.
    return _news_archive_feed("tag", archive)


@app.get("/sentinel-news/scope/{archive}", response_class=HTMLResponse)
async def sentinel_news_scope_archive(request: Request, archive: str):
    # ELEVATION-F5-2026-11-07: one scope's archive page (Kansas
    # City is a scope, not a tag — routed as one).
    return _news_archive_page(request, "scope", archive)


@app.get("/sentinel-news/scope/{archive}/feed.xml")
async def sentinel_news_scope_feed(archive: str):
    # ELEVATION-F5-2026-11-07: one scope's RSS feed.
    return _news_archive_feed("scope", archive)


@app.get("/sentinel-news/archive", response_class=HTMLResponse)
async def sentinel_news_archive_index(request: Request):
    # NEWS-ARCHIVE-2026-11-27: the by-month archive index —
    # every month that holds published items, newest first,
    # with true counts. Registered BEFORE /sentinel-news/{slug}
    # so "archive" is never read as an item slug (the search
    # route's posture).
    return templates.TemplateResponse(
        request, "sentinel_news_months.html",
        _ctx(request, months=_news_months(),
             total=len(_load_news()),
             archives=_news_archive_chips()))


@app.get("/sentinel-news/archive/{ym}", response_class=HTMLResponse)
async def sentinel_news_archive_month(request: Request, ym: str):
    # NEWS-ARCHIVE-2026-11-27: one month's published items,
    # paginated, narrowable by the closed-set tag/scope facets.
    # A malformed month is the surface's plain 404.
    return templates.TemplateResponse(
        request, "sentinel_news_month.html",
        _ctx(request, **_news_month_view(request, ym, "en")))


@app.get("/es/noticias/archivo", response_class=HTMLResponse)
async def sentinel_news_archive_index_es(request: Request):
    # NEWS-ARCHIVE-2026-11-27: the Spanish month index — the
    # scam-archive posture: Spanish shelves, English items.
    return templates.TemplateResponse(
        request, "sentinel_news_months_es.html",
        _ctx(request, months=_news_months(),
             total=len(_load_news()),
             archives=_news_archive_chips()))


@app.get("/es/noticias/archivo/{ym}", response_class=HTMLResponse)
async def sentinel_news_archive_month_es(request: Request, ym: str):
    # NEWS-ARCHIVE-2026-11-27: one month's page, Spanish chrome.
    return templates.TemplateResponse(
        request, "sentinel_news_month_es.html",
        _ctx(request, **_news_month_view(request, ym, "es")))


@app.get("/es/noticias/buscar", response_class=HTMLResponse)
async def sentinel_news_search_es(request: Request):
    # NEWS-ARCHIVE-2026-11-27: the archive search's Spanish
    # twin — the same _news_search machinery and closed-set
    # facets as /sentinel-news/search, Spanish chrome. The
    # items stay English and the page says so.
    q = str(request.query_params.get("q") or "")[
        :_NEWS_SEARCH_MAX_LEN]
    tag = str(request.query_params.get("tag") or "")
    if tag not in _NEWS_TAGS:
        tag = ""
    scope = str(request.query_params.get("scope") or "")
    if scope not in _NEWS_SCOPES:
        scope = ""
    tag_counts, scope_counts = _news_facet_counts()
    searched = bool(q.strip() or tag or scope
                    or request.query_params.get("tag")
                    or request.query_params.get("scope"))
    results = _news_search(q, tag, scope) if searched else []
    return templates.TemplateResponse(
        request, "sentinel_news_search_es.html",
        _ctx(request, q=q, tag=tag, scope=scope, searched=searched,
             results=results, total=len(_load_news()),
             tag_facets=[{"name": t, "count": tag_counts[t]}
                         for t in _NEWS_TAGS],
             scope_facets=[{"name": s, "count": scope_counts[s]}
                           for s in _NEWS_SCOPES]))


@app.get("/sentinel-news/{slug}", response_class=HTMLResponse)
async def sentinel_news_item(request: Request, slug: str):
    for item in _load_news():
        if item["slug"] == slug:
            return templates.TemplateResponse(
                request, "sentinel_news_item.html",
                _ctx(request, item=item))
    # A draft's permalink and an unknown slug are the same plain
    # 404 — the page neither confirms nor denies a draft exists.
    raise HTTPException(404, "Not found.")


@app.get("/kc-scam-alerts/feed.xml")
async def kc_scam_alerts_feed(request: Request):
    # KC Scam Alerts 2026-10-27: the KC feed, built from the same
    # _kc_scam_alerts() data the page renders — one source, so the
    # feed can never drift from the page. Registered before the
    # page route for symmetry with the Sentinel News feed.
    from email.utils import format_datetime as _fmt_dt
    published = _kc_scam_alerts()
    items = []
    for item in published:
        day = datetime.strptime(item["date"], "%Y-%m-%d").replace(
            tzinfo=timezone.utc)
        items.append(
            "<item><title>%s</title><link>%s%s</link>"
            "<guid isPermaLink=\"true\">%s%s</guid>"
            "<pubDate>%s</pubDate><category>%s</category>"
            "<description>%s</description></item>"
            % (_xml_escape(item["title"]), _SITE_BASE, item["url"],
               _SITE_BASE, item["url"], _fmt_dt(day),
               _xml_escape(item["tag"]),
               _xml_escape(item["summary"])))
    if published:
        latest = datetime.strptime(published[0]["date"],
                                   "%Y-%m-%d").replace(
            tzinfo=timezone.utc)
        built = "<lastBuildDate>%s</lastBuildDate>" % _fmt_dt(latest)
    else:
        built = ""
    xml = ('<?xml version="1.0" encoding="UTF-8"?>\n'
           '<rss version="2.0"><channel>'
           "<title>Sentinel Safeguard \u2014 KC Scam Alerts</title>"
           "<link>%s/kc-scam-alerts</link>"
           "<description>Kansas City metro scam and fraud alerts "
           "from Sentinel Safeguard.</description>"
           "<language>en-us</language>%s%s</channel></rss>"
           % (_SITE_BASE, built, "".join(items)))
    return Response(content=xml, media_type="application/rss+xml")


@app.get("/kc-scam-alerts", response_class=HTMLResponse)
async def kc_scam_alerts(request: Request):
    # KC Scam Alerts 2026-10-27: Kansas City metro scam/fraud
    # alerts — the Kansas City-scoped Threat Watch items from
    # Sentinel News, on their own page.
    _alerts = _kc_scam_alerts()
    return templates.TemplateResponse(
        request, "kc_scam_alerts.html",
        _ctx(request, items=_alerts,
             seasonal=_seasonal_scam_mode(alerts=_alerts)))


@app.get("/scam-of-the-week", response_class=HTMLResponse)
async def scam_of_the_week(request: Request):
    # EXPANSION-2026-11-03 (item 4): the public Scam of the Week
    # archive. The weekly tool files a DRAFT column in the News
    # Desk (Sundays); only columns the owner has published from
    # the desk reach this page (see _scam_of_week_archive). With
    # none published yet, the template renders the honest empty
    # state — no invented entries, no fake history. Filed under
    # the Kansas City nav group beside KC Scam Alerts (the
    # columns are drawn from those records).
    return templates.TemplateResponse(
        request, "scam_of_the_week.html",
        _ctx(request, items=_scam_of_week_archive()))


@app.get("/scam-archive", response_class=HTMLResponse)
async def scam_archive_index(request: Request):
    # FEATURE-WAVE-2026-11-09 (Item 20): the by-type index of
    # the published Scam of the Week columns. Derived at
    # request time from the published store (see
    # _scam_archive_view) — no manual upkeep, and a draft can
    # never appear. Spanish twin: /es/archivo-de-estafas.
    views, total = _scam_archive_view("en")
    return templates.TemplateResponse(
        request, "scam_archive.html",
        _ctx(request, scam_types=views, total_columns=total))


@app.get("/scam-archive/{type_slug}", response_class=HTMLResponse)
async def scam_archive_type(request: Request, type_slug: str):
    views, _total = _scam_archive_view("en")
    for view in views:
        if view["slug"] == type_slug:
            return templates.TemplateResponse(
                request, "scam_type.html",
                _ctx(request, scam_type=view,
                     items=view["items"]))
    raise HTTPException(404, "Unknown scam type.")


@app.get("/es/archivo-de-estafas", response_class=HTMLResponse)
async def scam_archive_index_es(request: Request):
    # FEATURE-WAVE-2026-11-09 (Item 20): the Spanish index —
    # the shelves are Spanish, the columns stay English and
    # are labeled as such on the page (no fabricated twins).
    views, total = _scam_archive_view("es")
    return templates.TemplateResponse(
        request, "scam_archive_es.html",
        _ctx(request, scam_types=views, total_columns=total))


@app.get("/es/archivo-de-estafas/{type_slug}",
         response_class=HTMLResponse)
async def scam_archive_type_es(request: Request, type_slug: str):
    views, _total = _scam_archive_view("es")
    for view in views:
        if view["slug"] == type_slug:
            return templates.TemplateResponse(
                request, "scam_type_es.html",
                _ctx(request, scam_type=view,
                     items=view["items"]))
    raise HTTPException(404, "Unknown scam type.")


@app.get("/while-you-sleep", response_class=HTMLResponse)
async def while_you_sleep(request: Request):
    # FEATURE-WAVE-2026-11-09 (Item 24): the overnight
    # automation page — only claims verifiable from the
    # estate's own records (the stated cadences ARE the
    # record); no uptime percentages, no SLA numbers.
    # Spanish twin: /es/mientras-duermes.
    return templates.TemplateResponse(
        request, "while_you_sleep.html", _ctx(request))


@app.get("/password-checkup", response_class=HTMLResponse)
async def password_checkup(request: Request):
    # FEATURE-WAVE-2026-11-09 (Item 25): the password-health
    # checkup — stateless, client-side, and with NO password
    # field anywhere (the page's hard rule, pinned by test).
    # Spanish twin: /es/revision-de-contrasenas.
    return templates.TemplateResponse(
        request, "password_checkup.html", _ctx(request))


@app.get("/email-in-a-breach", response_class=HTMLResponse)
async def email_in_a_breach(request: Request):
    # FEATURE-WAVE-2026-11-09 (Item 30): the exposure-check
    # explainer — no lookup tool, no breach data held or
    # queried, and deliberately NO email field at all.
    # Spanish twin: /es/correo-en-una-filtracion.
    return templates.TemplateResponse(
        request, "email_breach.html", _ctx(request))


@app.get("/es/es-una-estafa", response_class=HTMLResponse)
async def scam_check_es(request: Request):
    # FEATURE-WAVE-2026-11-09 (Item 2): the scam checker's
    # Spanish twin — the same client-side checker (scam-check.js
    # carries the Spanish rule set), the same no-retention
    # posture: nothing is posted, stored, or logged. The
    # English checker lives in the /tools hub, so the switcher
    # on this page points back at that section exactly.
    return templates.TemplateResponse(
        request, "es_scam_check.html",
        _ctx(request, en_path="/tools#scam-check",
             es_path="/es/es-una-estafa"))


@app.get("/kc-scam-alerts/flyer", response_class=HTMLResponse)
async def kc_scam_alerts_flyer(request: Request):
    # ROUND4-2026-10-31 item 5: the monthly printable flyer —
    # this Chicago month's real KC Scam Alerts as a one-page
    # poster (print CSS in static/flyer.css makes exactly one
    # sheet). An empty month renders the honest no-alerts
    # edition with the standing safety tips. The QR code is
    # generated server-side by the vendored stdlib encoder —
    # the flyer renders fully offline, no external QR service.
    alerts, label = _flyer_month()
    return templates.TemplateResponse(
        request, "kc_scam_flyer.html",
        _ctx(request, flyer_alerts=alerts, flyer_month_label=label,
             flyer_qr=_qr_svg(_FLYER_URL),
             flyer_what_to_do=_FLYER_WHAT_TO_DO,
             flyer_tips=_FLYER_SAFETY_TIPS))


@app.get("/partners", response_class=HTMLResponse)
async def partners(request: Request):
    # ROUND4-2026-10-31 item 6: the KC Partner Directory. The
    # entries come from _PARTNER_DIRECTORY, whose strict basis
    # rule (an actual recorded relationship, never a pitch) left
    # the qualifying set empty at build time — the template
    # renders the honest intro and an empty state, no listings.
    return templates.TemplateResponse(
        request, "partners.html",
        _ctx(request, partner_entries=_PARTNER_DIRECTORY))


@app.get("/kc-cyber-weather", response_class=HTMLResponse)
async def kc_cyber_weather(request: Request):
    # ADDITIONS-2026-10-31 (owner order): KC Cyber Weather — this
    # week's local risk in plain English, server-rendered at
    # request time ONLY from data the estate already holds: the
    # dual DEFCON posture (via _ctx), the KC Scam Alerts items
    # (_kc_scam_alerts), other Kansas City-scoped Sentinel News
    # items (the store's scope field), and a rotating generic
    # fix of the week. No new pipelines, no external feeds.
    alerts = _kc_scam_alerts()
    headlines = _kc_news_headlines(
        exclude_slugs=[i.get("slug") for i in alerts])
    # EXPANSION-2026-11-03 (item 6): the readings history — the
    # append-only archive's merged daily series + its chart.
    weather_history = _kc_weather_history()
    return templates.TemplateResponse(
        request, "kc_cyber_weather.html",
        _ctx(request, kc_items=alerts[:5], kc_headlines=headlines,
             fix=_kc_fix_of_the_week(),
             weather_history=weather_history,
             weather_chart=_kc_weather_chart_svg(
                 weather_history["rows"])))


@app.get("/kc-cyber-week", response_class=HTMLResponse)
async def kc_cyber_week(request: Request):
    # ELEVATION-F6-2026-11-07: KC Cyber Week — the rolling 7-day
    # Kansas City picture (see _kc_week_view): KC-scoped
    # published news in the window + the recorded KC Cyber
    # Weather levels for the same window, live at request time.
    # No nav entry (the What We Found / Get-the-Widget
    # precedent): reached from /kc-cyber-weather, the news
    # index, the sitemap, and the language switcher.
    view = _kc_week_view()
    return templates.TemplateResponse(
        request, "kc_cyber_week.html", _ctx(request, **view))


@app.get("/es/semana-ciberseguridad", response_class=HTMLResponse)
async def kc_cyber_week_es(request: Request):
    # ELEVATION-F6-2026-11-07: the Spanish twin — same live
    # view, Spanish chrome and labels. News headlines/summaries
    # render exactly as published (the desk publishes in
    # English; nothing is machine-translated into a new claim).
    view = _kc_week_view()
    return templates.TemplateResponse(
        request, "kc_cyber_week_es.html", _ctx(request, **view))


# ------------------------------------------------------------------ kc archive + pulse
# MORE-CONTENT-2026-11-09 (item A4): the week archive — the same
# live view machinery as the week page, grouped over all recorded
# weeks by _kc_archive_view. No stored copy exists to go stale.
@app.get("/kc-cyber-week/archive", response_class=HTMLResponse)
async def kc_cyber_week_archive(request: Request):
    return templates.TemplateResponse(
        request, "kc_cyber_week_archive.html",
        _ctx(request, weeks=_kc_archive_view()))


@app.get("/es/semana-ciberseguridad/archivo", response_class=HTMLResponse)
async def kc_cyber_week_archive_es(request: Request):
    return templates.TemplateResponse(
        request, "kc_cyber_week_archive_es.html",
        _ctx(request, weeks=_kc_archive_view()))


def _pulse_view():
    """Everything the KC Threat Pulse renders, from already-public
    stores only: the week's view (DEFCON readings + chart), the
    newest published news, and the current KC scam alerts. Spanish
    long dates are added to COPIES — cached store dicts are never
    mutated. Never raises by construction of its sources."""
    news = []
    for item in _load_news()[:8]:
        copy = dict(item)
        try:
            day = datetime.strptime(copy["date"], "%Y-%m-%d").date()
            copy["date_long_es"] = _story_date_long_es(day)
        except (TypeError, ValueError, KeyError):
            copy["date_long_es"] = copy.get("date_long", "")
        news.append(copy)
    alerts = []
    for item in _kc_scam_alerts()[:5]:
        copy = dict(item)
        try:
            day = datetime.strptime(copy["date"], "%Y-%m-%d").date()
            copy["date_long_es"] = _story_date_long_es(day)
        except (TypeError, ValueError, KeyError):
            copy["date_long_es"] = copy.get("date_long", "")
        alerts.append(copy)
    return {"news": news, "alerts": alerts, "week": _kc_week_view()}


# MORE-CONTENT-2026-11-09 (item B6): KC Threat Pulse — one public
# page over already-public data. It is rendered per request from
# the live stores (whose own refresh loops run continuously), and
# its script refreshes the DEFCON + headline readouts from the
# public /api/pulse and /api/cyber-defcon endpoints on the threat
# map's 60-second cadence — there is no snapshot to go stale, and
# a stale level is labelled out-of-date by the shared staleness
# flags instead of being served as current.
@app.get("/kc-threat-pulse", response_class=HTMLResponse)
async def kc_threat_pulse(request: Request):
    return templates.TemplateResponse(
        request, "kc_threat_pulse.html",
        _ctx(request, pulse_view=_pulse_view()))


@app.get("/es/pulso-de-amenazas", response_class=HTMLResponse)
async def kc_threat_pulse_es(request: Request):
    return templates.TemplateResponse(
        request, "kc_threat_pulse_es.html",
        _ctx(request, pulse_view=_pulse_view()))


# GROWTH-SITE-B-2026-11-07 (Item 5): the widget's cache policy —
# public, five minutes. The fragment's own meta refresh is 900s
# (the DEFCON recompute cadence); a 300s shared-cache window
# keeps embedder traffic off the origin without ever serving a
# reading older than one refresh cycle by much, and the semantic
# ETag below lets caches revalidate cheaply (304) whenever the
# underlying readings have not moved.
_WIDGET_CACHE_CONTROL = "public, max-age=300"


# ELEVATION-F8-2026-11-07: widget SIZE VARIANTS. The embed
# mechanism gains a `size` query parameter: "compact" renders
# the reduced single-line form, "full" renders the complete
# existing presentation, and anything else (including no
# parameter at all) is the DEFAULT — which renders through the
# exact pre-F8 code path, byte-identical to the widget that
# shipped in the growth program, so existing embeds never
# change. Posture unchanged in kind: same scoped CSP (the
# middleware keys on path only), same per-IP rate limit, same
# ACAO *, no cookies/trackers, same shared data getters.
_WIDGET_SIZES = ("compact", "full")


def _widget_size(request):
    """Normalize the ?size= embed parameter: only the two named
    variants are honored; every other value (or none) degrades
    to the default rendering."""
    _s = (request.query_params.get("size") or "").strip().lower()
    return _s if _s in _WIDGET_SIZES else "default"


def _widget_etag(lang, cyber, geo, alert, size="default"):
    """Semantic ETag for one widget rendering: a hash of exactly
    the values the fragment can show — both levels with their
    computed_at stamps, the latest alert's identity, and the
    language. Same data in, same tag out; any reading change
    moves the tag. The render-time checked_at is deliberately
    NOT an input (it changes every render and would defeat
    revalidation).

    ELEVATION-F8-2026-11-07: for a named size variant the size
    joins the hash, so a variant's ETag can never collide with
    the default's (their bytes differ, or — for "full" — the
    variant is at minimum cache-keyed separately). For the
    DEFAULT the computation is exactly the pre-F8 one, so
    existing caches/revalidators see no change."""
    parts = ([lang] if size == "default" else [lang, size]) + [
             repr((cyber or {}).get("defcon"),
                  ) + "|" + str((cyber or {}).get("computed_at")),
             repr((geo or {}).get("defcon"),
                  ) + "|" + str((geo or {}).get("computed_at")),
             str((alert or {}).get("slug")),
             str((alert or {}).get("date")),
             str((alert or {}).get("title"))]
    digest = hashlib.sha256(
        "\x1f".join(parts).encode("utf-8")).hexdigest()
    return '"%s"' % digest[:32]


def _widget_response(request: Request, lang: str, size: str = "default"):
    # GROWTH-SITE-B-2026-11-07 (Item 5) completion of the
    # R4-S5-2026-10-31 widget (see widget_kc_weather below for the
    # founding notes, which all still hold):
    #   * rate-limited per IP (generous — embedder pages load it
    #     once per reader view; the cap only stops abuse loops);
    #   * cache-friendly: Cache-Control public + a semantic ETag
    #     with If-None-Match revalidation (304, no body);
    #   * Access-Control-Allow-Origin: * — the fragment is
    #     public data, and the header lets embedders fetch-embed
    #     as well as iframe-embed; it carries no credentials and
    #     sets no cookies, so * widens nothing private;
    #   * localized: lang "es" renders widget_kc_weather_es.html
    #     from the SAME getters — one data source, two languages.
    rate_limit(request, max_hits=240, window=600)
    alerts = _kc_scam_alerts()
    _cyber = _get_cyber_defcon()
    _geo = _get_geo_defcon()
    _alert = alerts[0] if alerts else None
    etag = _widget_etag(lang, _cyber, _geo, _alert, size)
    _cache_headers = {
        "Cache-Control": _WIDGET_CACHE_CONTROL,
        "ETag": etag,
        "Access-Control-Allow-Origin": "*"}
    if (request.headers.get("if-none-match") or "").strip() == etag:
        return Response(status_code=304, headers=_cache_headers)
    # ELEVATION-F8-2026-11-07: "compact" selects the reduced
    # fragment (per language); "full" and the default share the
    # complete existing fragments — full IS today's presentation.
    if size == "compact":
        _tpl = ("widget_kc_weather_compact_es.html" if lang == "es"
                else "widget_kc_weather_compact.html")
    else:
        _tpl = ("widget_kc_weather_es.html" if lang == "es"
                else "widget_kc_weather.html")
    resp = templates.TemplateResponse(
        request, _tpl,
        {"request": request,
         "cyber_defcon": _cyber,
         "geo_defcon": _geo,
         "cyber_defcon_stale": _defcon_stale(_cyber),
         "geo_defcon_stale": _defcon_stale(_geo),
         "kc_alert": _alert,
         "checked_at": _utcnow()})
    for _k, _v in _cache_headers.items():
        resp.headers[_k] = _v
    return resp


@app.get("/widget/kc-weather", response_class=HTMLResponse)
async def widget_kc_weather(request: Request):
    # R4-S5-2026-10-31 (item 16): the EMBEDDABLE KC Cyber Weather
    # widget — a minimal standalone fragment (NOT a full site
    # page: it deliberately does not extend base.html, renders
    # no shared footer and no navigation, and carries no
    # external assets — the item-19(c) footer/social rule's one
    # documented exception, because an embed fragment framed
    # inside someone else's page must not carry another site's
    # chrome). It renders from the SAME real stores as
    # /kc-cyber-weather: the dual DEFCON getters and
    # _kc_scam_alerts — the latest alert only. Every value it
    # shows is ALREADY PUBLIC on /kc-cyber-weather, which is
    # what makes framing it from any site safe.
    #
    # Refresh: a <meta http-equiv="refresh" content="900"> in
    # the fragment (15 minutes, the DEFCON recompute cadence) —
    # chosen over polling the read APIs because the fragment
    # must stay script-free (its scoped CSP is script-src-less
    # by construction: default-src 'none'). No tracking, and NO
    # cookies: this path is deliberately NOT added to
    # _VISITOR_PUBLIC_PATHS, so the visitor middleware neither
    # logs it nor issues the svid cookie — pinned by test.
    #
    # Headers: this route is the program's ONE deliberate CSP
    # exception — see the scoped override in
    # _BodySizeLimitMiddleware (frame-ancestors * instead of
    # 'none', and no X-Frame-Options on this route only).
    #
    # GROWTH-SITE-B-2026-11-07 (Item 5): rendering, caching,
    # rate limiting and localization live in _widget_response
    # above. Language mechanism: ?lang=es on this route, or the
    # /widget/kc-weather/es path variant — both render the
    # Spanish fragment from the same data; anything else is the
    # English default. (SWEEP4-FIX-B F-M1 still holds inside
    # _widget_response: each level is stamped with its own
    # computed_at, never a render-time stamp.)
    _lang = (request.query_params.get("lang") or "").strip().lower()
    # ELEVATION-F8-2026-11-07: ?size=compact|full selects a size
    # variant; absent/invalid renders the default unchanged.
    return _widget_response(request, "es" if _lang == "es" else "en",
                            _widget_size(request))


@app.get("/widget/kc-weather/es", response_class=HTMLResponse)
async def widget_kc_weather_es(request: Request):
    # GROWTH-SITE-B-2026-11-07 (Item 5): the widget's Spanish
    # path variant — same handler, same data, Spanish fragment.
    # The middleware's scoped widget CSP covers this path too.
    # ELEVATION-F8-2026-11-07: ?size= applies here too.
    return _widget_response(request, "es", _widget_size(request))


@app.get("/get-the-widget", response_class=HTMLResponse)
async def get_the_widget(request: Request):
    # GROWTH-SITE-B-2026-11-07 (Item 5): the public Get-the-
    # Widget page — copy-paste snippets (EN + ES), a live preview
    # iframe of the real widget, and the honest terms (free; the
    # attribution link back to sentinelsafeguard.net stays in
    # the widget; no data collected from embedder sites or their
    # visitors). The preview iframe is why this route carries
    # the scoped frame-src 'self' CSP adjustment in the
    # middleware. Spanish twin: /es/obtener-el-widget.
    return templates.TemplateResponse(
        request, "widget_get.html", _ctx(request))


@app.get("/es/obtener-el-widget", response_class=HTMLResponse)
async def get_the_widget_es(request: Request):
    # GROWTH-SITE-B-2026-11-07 (Item 5): Spanish twin of
    # /get-the-widget (registered directly, not via _ES_PAGES,
    # because its route does not sit under the generic /es/*
    # page set's naming; the language pairing is recorded in
    # _ES_COUNTERPARTS either way).
    return templates.TemplateResponse(
        request, "widget_get_es.html", _ctx(request))


@app.get("/audit-scores", response_class=HTMLResponse)
async def audit_scores(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/trust#audit-scores", status_code=301)


@app.post("/api/kc-alerts/subscribe")
async def api_kc_alerts_subscribe(request: Request):
    # KC-SUBSCRIPTIONS-2026-10-31: step one of the double opt-in.
    # Same discipline as the other public forms: per-IP rate limit
    # first, Turnstile verified server-side BEFORE anything is
    # stored (fail-closed while enabled), strict email shape.
    # A subscribe NEVER activates anything — it stores a PENDING
    # row and emails a confirmation link; only the link's click
    # confirms. Re-subscribing an address that is already
    # confirmed answers the same generic success without storing
    # or sending anything new (no list enumeration, no mail bomb
    # vector); re-subscribing a pending or previously
    # unsubscribed address mints a fresh confirm token and sends
    # a fresh confirmation.
    rate_limit(request, max_hits=5, window=600)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    email = _s(body, "email").strip().lower()
    if not _breach_email_shape(email):
        raise HTTPException(400, "A valid email address is required.")
    confirm_token = secrets.token_urlsafe(32)
    unsub_token = secrets.token_urlsafe(32)
    now = _utcnow()
    send_it = False
    async with await _db() as db:
        # Opportunistic hygiene: pending rows that never confirmed
        # within the window are deleted, so an address nobody
        # verified does not sit in the store indefinitely.
        await db.execute(
            "DELETE FROM kc_subscribers WHERE status='pending' "
            "AND created_at < ?",
            ((datetime.now(timezone.utc)
              - timedelta(days=_KC_PENDING_MAX_AGE_DAYS))
             .isoformat(timespec="seconds"),))
        row = (await (await db.execute(
            "SELECT id, status FROM kc_subscribers WHERE email=?",
            (email,))).fetchone())
        if row is None:
            await db.execute(
                "INSERT INTO kc_subscribers(email, "
                "confirm_token_hash, unsub_token, status, "
                "created_at, ip) VALUES(?,?,?,'pending',?,?)",
                (email, _kc_token_hash(confirm_token), unsub_token,
                 now, _client_ip(request)))
            send_it = True
        elif row[1] == "confirmed":
            send_it = False
        else:  # pending again, or unsubscribed re-joining
            await db.execute(
                "UPDATE kc_subscribers SET confirm_token_hash=?, "
                "unsub_token=?, status='pending', created_at=?, "
                "confirmed_at='' WHERE id=?",
                (_kc_token_hash(confirm_token), unsub_token, now,
                 row[0]))
            send_it = True
        await db.commit()
    if send_it:
        link = _SITE_BASE + "/kc-alerts/confirm?token=" + confirm_token
        ok = await asyncio.to_thread(
            _kc_send_email, email,
            "Confirm your KC Scam Alerts subscription",
            "You (or someone using this address) asked to receive "
            "KC Scam Alerts from Sentinel Safeguard — the Kansas "
            "City metro scam and fraud warnings published at "
            "sentinelsafeguard.net/kc-scam-alerts.\n\n"
            "Confirm this subscription — and only this "
            "subscription — by opening this link:\n" + link + "\n\n"
            "Until that link is opened, the subscription is not "
            "active and you will receive no alerts. If you did not "
            "ask for this, do nothing: the request expires on its "
            "own and no alerts will ever be sent.\n\n"
            "What you are signing up for, plainly: your email "
            "address only, used only to send you KC scam alerts "
            "when one is published. It is never sold or shared. "
            "Every alert carries a one-click unsubscribe link, "
            "and unsubscribing deletes your address.\n")
        if not ok:
            raise HTTPException(
                503, "The confirmation email could not be sent "
                     "right now — please try again in a bit.")
    return {"ok": True}


def _kc_result(request: Request, heading: str, message: str,
               status_code: int = 200):
    # ESTATE-SIMPLIFY-2026-11-02: one shared subscribe-result design.
    return templates.TemplateResponse(
        request, "subscribe_result.html",
        _ctx(request, heading=heading, message=message,
             cta_href="/kc-scam-alerts", cta_label="Go to KC Scam Alerts"),
        status_code=status_code)


@app.get("/kc-alerts/confirm", response_class=HTMLResponse)
async def kc_alerts_confirm(request: Request):
    # KC-SUBSCRIPTIONS-2026-10-31: step two of the double opt-in.
    # The token is looked up by hash and BURNED on use (hash
    # cleared, status confirmed) — a confirmation link works
    # exactly once. An unknown, used, or malformed token gets the
    # same plain refusal page; nothing is confirmed by a guess.
    rate_limit(request, max_hits=20, window=600)
    token = (request.query_params.get("token") or "").strip()
    if not token or len(token) > 200:
        return _kc_result(
            request, "That link did not confirm anything",
            "The confirmation link is missing or has already been "
            "used. If you still want KC Scam Alerts, subscribe "
            "again on the KC Scam Alerts page and use the fresh "
            "link that arrives.", 400)
    digest = _kc_token_hash(token)
    async with await _db() as db:
        row = (await (await db.execute(
            "SELECT id FROM kc_subscribers WHERE "
            "confirm_token_hash=? AND status='pending'",
            (digest,))).fetchone())
        if row is None:
            return _kc_result(
                request, "That link did not confirm anything",
                "The confirmation link is unknown or has already "
                "been used. If you still want KC Scam Alerts, "
                "subscribe again on the KC Scam Alerts page and "
                "use the fresh link that arrives.", 400)
        await db.execute(
            "UPDATE kc_subscribers SET status='confirmed', "
            "confirm_token_hash='', confirmed_at=? WHERE id=?",
            (_utcnow(), row[0]))
        await db.commit()
    log.info("kc-alerts: a subscription was confirmed")
    return _kc_result(
        request, "You are subscribed",
        "Your KC Scam Alerts subscription is confirmed. When a "
        "Kansas City scam or fraud alert is published, it will "
        "arrive by email from noreply@sentinelsafeguard.net. "
        "Every alert carries a one-click unsubscribe link — no "
        "login, and unsubscribing deletes your address.")


async def _kc_do_unsubscribe(token: str) -> bool:
    """Delete the subscriber row a valid unsubscribe token names.
    Deletion is the whole design: the address, both tokens, and
    the send records go, so a later alert send has no row to send
    to. Returns True when a row was deleted."""
    if not token or len(token) > 200:
        return False
    async with await _db() as db:
        row = (await (await db.execute(
            "SELECT id FROM kc_subscribers WHERE unsub_token=?",
            (token,))).fetchone())
        if row is None:
            return False
        await db.execute(
            "DELETE FROM kc_alert_sends WHERE subscriber_id=?",
            (row[0],))
        await db.execute(
            "DELETE FROM kc_subscribers WHERE id=?", (row[0],))
        await db.commit()
    log.info("kc-alerts: a subscription was removed by unsubscribe")
    return True


@app.get("/kc-alerts/unsubscribe", response_class=HTMLResponse)
async def kc_alerts_unsubscribe(request: Request):
    # KC-SUBSCRIPTIONS-2026-10-31: ONE-CLICK unsubscribe — the
    # link in every alert email, no login, honored immediately
    # (the row is deleted before this page answers). A repeat
    # click or a guessed token lands on the same neutral page:
    # either way the address is not subscribed, which is the only
    # fact the page states.
    rate_limit(request, max_hits=20, window=600)
    await _kc_do_unsubscribe(
        (request.query_params.get("token") or "").strip())
    return _kc_result(
        request, "You are unsubscribed",
        "If this address was subscribed to KC Scam Alerts, it "
        "has been removed and its record deleted — no more alerts "
        "will be sent to it. You can subscribe again any time on "
        "the KC Scam Alerts page.")


@app.post("/kc-alerts/unsubscribe")
async def kc_alerts_unsubscribe_post(request: Request):
    # RFC 8058 one-click: mail providers POST the token from the
    # List-Unsubscribe header. Same deletion, machine answer.
    rate_limit(request, max_hits=20, window=600)
    token = (request.query_params.get("token") or "").strip()
    if not token:
        try:
            form = await request.form()
            token = str(form.get("token") or "").strip()
        except Exception:
            token = ""
    await _kc_do_unsubscribe(token)
    return {"ok": True}


@app.get("/privacy", response_class=HTMLResponse)
async def privacy(request: Request):
    # Privacy (owner order 2026-10-25): the site's data handling
    # stated plainly — what the forms collect, the visitor log and
    # its 90-day retention, the one cookie (svid), the named third
    # parties, and the never list. Every sentence traces to the
    # verified data-flow inventory in PRIVACY-PAGE-2026-10-25:
    # the page discloses the collection that exists and claims no
    # absence that the inventory contradicts (it never says "we
    # collect nothing", "no cookies", or "anonymous").
    return templates.TemplateResponse(request, "privacy.html", _ctx(request))


@app.get("/data-sources", response_class=HTMLResponse)
async def data_sources(request: Request):
    # SHADOWBROKER-ADOPT-2026-12-01 (item 3): the published
    # data-source & attribution table for Sentinel Live — every
    # source the live views actually use, what it feeds, its
    # refresh cadence, and its attribution terms, grounded in the
    # fetchers in feeds.py and this module (surveyed 2026-12-01).
    # Static content: zero runtime cost, no store reads.
    return templates.TemplateResponse(request, "data_sources.html",
                                      _ctx(request))


@app.get("/terms", response_class=HTMLResponse)
async def terms(request: Request):
    # LAUNCH-CHECKLIST-2026-12-01: the Terms of Use page — the
    # launch checklist's item 2, the one legal page the site was
    # missing. Plain-language terms grounded in how the estate
    # actually operates: disclosure-only security testing,
    # services governed by engagement paperwork, products as-is,
    # support as a gift that buys no service (the /support
    # framing), Missouri law. Companion to /privacy.
    return templates.TemplateResponse(request, "terms.html", _ctx(request))


@app.get("/protect-your-data", response_class=HTMLResponse)
async def protect_your_data(request: Request):
    # ADDITIONS4-2026-10-31: How We Protect Your Data — the
    # plain-language companion to /privacy. /privacy inventories
    # what this SITE collects; this page states how Sentinel's
    # own infrastructure is run (age-encrypted off-box backups,
    # dedicated service users, the gated owner-only Command,
    # published audit scores, self-hosted mail kept with no
    # automatic deletion timer, and the never list). Every claim
    # traces to ESTATE-AUDIT-2026-10-31 and its lane records;
    # wording is kept consistent with /privacy (never sold,
    # no trackers, demo is fictional data only).
    return templates.TemplateResponse(
        request, "protect_your_data.html", _ctx(request))


@app.get("/assessment", response_class=HTMLResponse)
async def assessment(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/protect-your-data#self-check", status_code=301)


@app.get("/tools", response_class=HTMLResponse)
async def tools_page(request: Request):
    # ESTATE-2026-10-25 (item 2): the passphrase generator + the
    # transparent strength checker. Both run client-side only —
    # crypto.getRandomValues on the device, nothing sent anywhere.
    return templates.TemplateResponse(request, "tools.html",
                                      _ctx(request))


@app.get("/training/phishing", response_class=HTMLResponse)
async def training_phishing(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/protect-your-data#phishing-training", status_code=301)


@app.get("/faq", response_class=HTMLResponse)
async def faq(request: Request):
    # ESTATE-2026-10-25 (item 6): only facts already true elsewhere
    # on the site — appointment-only, authorization-first testing,
    # KC metro, the /how-it-works flow, and cost framed as what
    # drives it (scope, size, systems) with no numbers anywhere.
    return templates.TemplateResponse(request, "faq.html", _ctx(request))


@app.get("/disclosure", response_class=HTMLResponse)
async def disclosure(request: Request):
    # ESTATE-2026-10-25 (item 4): the responsible-disclosure page —
    # the human-readable companion to /.well-known/security.txt.
    return templates.TemplateResponse(request, "disclosure.html",
                                      _ctx(request))


# ------------------------------------------------------- availability
# ESTATE-2026-10-25 (item 10, built LAST per the sweep order): the
# public availability page reads the server lane's monitor log
# (contract B in estate-sweep-sections/server.md — path, JSONL
# format, and target list are FIXED there; this code consumes, it
# does not redefine). The path is overridable by environment for
# staging/tests; production uses the contract path.
AVAILABILITY_LOG_PATH = Path(
    os.environ.get("SENTINEL_AVAILABILITY_LOG")
    or "/var/lib/sentinel-status/availability.jsonl")
_AVAIL_TARGETS = [
    ("public_site", "Public website"),
    ("live_loopback", "Website server"),
    ("command_gate", "Sentinel Command gate"),
    ("command_loopback", "Command server"),
    ("mail_imap_993", "Mail \u2014 receiving"),
    ("mail_submit_587", "Mail \u2014 sending"),
    ("mail_smtp_25", "Mail \u2014 delivery"),
    ("tunnel_public_dns", "Domain name resolution"),
]
_AVAIL_WINDOW_MS = 30 * 24 * 3600 * 1000
_AVAIL_STALE_MS = 15 * 60 * 1000


def _avail_fmt_ms(ms):
    d = datetime.fromtimestamp(ms / 1000, timezone.utc).astimezone(
        _CHICAGO_TZ)
    return "%s %d, %d" % (d.strftime("%B"), d.day, d.year)


def _avail_fmt_ms_time(ms):
    d = datetime.fromtimestamp(ms / 1000, timezone.utc).astimezone(
        _CHICAGO_TZ)
    return "%s %d, %d, %s CT" % (
        d.strftime("%B"), d.day, d.year,
        d.strftime("%I:%M %p").lstrip("0"))


_availability_cache = {"key": None, "summary": None}


def _availability_summary():
    """SECAUDIT-2026-10-25: cached front for the compute below.
    /availability is a public, unauthenticated page and the raw
    compute re-reads and re-parses the whole 35-day monitor log on
    every hit — free CPU amplification for anyone who cares to
    refresh hard. Cache on the log's (path, mtime, size) plus a
    one-minute time bucket: an unchanged log is re-parsed at most
    once a minute no matter the request rate, a fresh monitor
    append invalidates immediately, and the bucket keeps the
    "stale" flag honest (it is recomputed at least once a minute
    even when the log has stopped moving)."""
    try:
        st = AVAILABILITY_LOG_PATH.stat()
        key = (str(AVAILABILITY_LOG_PATH), st.st_mtime_ns, st.st_size,
               int(time.time()) // 60)
    except Exception:
        return _availability_summary_compute()
    if _availability_cache["key"] == key:
        return _availability_cache["summary"]
    summary = _availability_summary_compute()
    _availability_cache["key"] = key
    _availability_cache["summary"] = summary
    return summary


def _availability_summary_compute():
    """Compute the availability page's data from the monitor log.

    Honesty rules (coordinator contract): "checking since" is the
    FIRST entry's date — no backfill; current state is the latest
    entry per target; uptime is ok/total over the logged window,
    capped at 30 days; a log whose newest entry is older than the
    stale threshold is flagged, never silently presented as live.
    A missing/unreadable/empty log is "not available yet", not an
    error and never faked numbers."""
    try:
        lines = AVAILABILITY_LOG_PATH.read_text(
            encoding="utf-8").splitlines()
    except Exception:
        return {"available": False}
    entries = []
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
            entries.append((int(e["ts"]), str(e["target"]),
                            bool(e["ok"]), int(e.get("ms") or 0)))
        except Exception:
            continue  # a torn final line must never break the page
    if not entries:
        return {"available": False}
    entries.sort(key=lambda x: x[0])
    first_ts = entries[0][0]
    last_ts = entries[-1][0]
    cutoff = last_ts - _AVAIL_WINDOW_MS
    window = [e for e in entries if e[0] >= cutoff]
    rows = []
    for target, label in _AVAIL_TARGETS:
        mine = [e for e in window if e[1] == target]
        if not mine:
            continue
        latest = mine[-1]
        ok_count = sum(1 for e in mine if e[2])
        uptime = 100.0 * ok_count / len(mine)
        uptime_txt = ("%d" % uptime) if uptime == int(uptime) else (
            "%.2f" % uptime).rstrip("0").rstrip(".")
        rows.append({"target": target, "label": label,
                     "ok": latest[2], "ms": latest[3],
                     "total": len(mine), "uptime": uptime_txt})
    if not rows:
        return {"available": False}
    import time as _time
    now_ms = int(_time.time() * 1000)
    return {"available": True, "rows": rows,
            "all_ok": all(r["ok"] for r in rows),
            "since_long": _avail_fmt_ms(first_ts),
            "last_long": _avail_fmt_ms_time(last_ts),
            "stale": (now_ms - last_ts) > _AVAIL_STALE_MS}


# ------------------------------------------- booking availability
# EXPANSION-2026-11-03 (item 2): LIVE BOOKING AVAILABILITY on
# /book. The owner's Google Calendar is reachable only from the
# Muse VM (Batch 4 §13: Google auth lives in the VM's agent
# runtime; the box has no Google credential). The read path rides
# that plumbing READ-ONLY: the VM helper
# (~/workspace/b4h-gcal-helper/booking_freebusy.py, run by the
# existing 15-minute gcal transport) queries Google's free/busy
# endpoint for the owner's calendar and writes ONLY busy
# intervals — start/end pairs, no titles, no attendees, no
# calendar identifiers — to data/booking-availability.json in
# this app's data dir (env SENTINEL_LIVE_BOOKING_AVAIL_FILE
# overrides, the tests' seam; resolved at call time like the
# other data-dir bridges). The site never writes to the calendar
# from this path, and the /api/book request flow is unchanged:
# this display ADDS real availability to the page, nothing else.
#
# Honesty rules: a missing/malformed snapshot means "not
# available" — the section says so and invents nothing. A
# snapshot older than BOOKING_AVAIL_STALE_MIN still renders, but
# flagged stale in plain language with its update time. Slots are
# the site's existing booking windows (Morning / Afternoon /
# Evening) with their clock boundaries stated on the page; a
# window is "Booked" only when a busy interval actually overlaps
# it, otherwise "Open". An all-day busy entry books the whole
# day. Nothing internal (file paths, calendar ids, event data)
# ever reaches the page — the snapshot carries none to begin with.
BOOKING_AVAIL_STALE_MIN = 90
BOOKING_WINDOWS = (
    ("Morning", "8 AM – noon", 8, 12),
    ("Afternoon", "noon – 5 PM", 12, 17),
    ("Evening", "5 PM – 9 PM", 17, 21),
)
_BOOKING_AVAIL_DAYS = 7


def _booking_avail_path():
    return Path(os.environ.get("SENTINEL_LIVE_BOOKING_AVAIL_FILE")
                or DATA_DIR / "booking-availability.json")


def _parse_iso_ms(value):
    """RFC3339/ISO timestamp -> epoch ms, or None. Naive values
    are read as UTC (the producer always writes an offset)."""
    if not isinstance(value, str) or not value.strip():
        return None
    try:
        dt = datetime.fromisoformat(value.strip().replace("Z", "+00:00"))
    except ValueError:
        return None
    if dt.tzinfo is None:
        dt = dt.replace(tzinfo=timezone.utc)
    return int(dt.timestamp() * 1000)


def _load_booking_availability(now_ms=None):
    """The free/busy snapshot, validated whole, or None when it
    cannot be trusted right now. Never raises. Whole-file
    discipline like _load_verifications: any malformed busy entry
    poisons the file rather than half-rendering a calendar."""
    import time as _time
    if now_ms is None:
        now_ms = int(_time.time() * 1000)
    try:
        data = json.loads(
            _booking_avail_path().read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("schema") != 1:
        return None
    gen_ms = _parse_iso_ms(data.get("generated_at"))
    if gen_ms is None or gen_ms > now_ms + 10 * 60 * 1000:
        return None
    raw_busy = data.get("busy")
    if not isinstance(raw_busy, list):
        return None
    busy = []
    for entry in raw_busy:
        if not isinstance(entry, dict):
            return None
        start = _parse_iso_ms(entry.get("start"))
        end = _parse_iso_ms(entry.get("end"))
        if start is None or end is None or end <= start:
            return None
        busy.append((start, end))
    return {"generated_ms": gen_ms, "busy": busy,
            "stale": (now_ms - gen_ms) > BOOKING_AVAIL_STALE_MIN * 60000}


# GROWTH-2026-11-07 (Lane SITE-A, Item S4-i): Spanish names for
# the booking open-times rendering on /es/reservar — the same
# slots, the same honesty rules, only the language differs.
_BOOKING_WEEKDAYS_ES = ("lunes", "martes", "miércoles", "jueves",
                        "viernes", "sábado", "domingo")
_BOOKING_MONTHS_ES = ("enero", "febrero", "marzo", "abril",
                      "mayo", "junio", "julio", "agosto",
                      "septiembre", "octubre", "noviembre",
                      "diciembre")


def _booking_slots(now=None, lang="en"):
    """Open/booked windows for the next 7 Chicago days, or
    {"available": False} when there is no trustworthy snapshot.
    `now` is a Chicago-aware datetime for tests. lang="es"
    renders the weekday / date strings in Spanish (the
    /es/reservar open-times section); every other value is
    identical."""
    if now is None:
        now = datetime.now(_CHICAGO_TZ)
    snap = _load_booking_availability(
        now_ms=int(now.timestamp() * 1000))
    if snap is None:
        return {"available": False}
    busy = snap["busy"]
    days = []
    for offset in range(_BOOKING_AVAIL_DAYS):
        day = now.date() + timedelta(days=offset)
        windows = []
        for name, label, start_h, end_h in BOOKING_WINDOWS:
            w_start = datetime(day.year, day.month, day.day, start_h,
                               tzinfo=_CHICAGO_TZ)
            w_end = datetime(day.year, day.month, day.day, end_h,
                             tzinfo=_CHICAGO_TZ)
            ws_ms = int(w_start.timestamp() * 1000)
            we_ms = int(w_end.timestamp() * 1000)
            booked = any(bs < we_ms and be > ws_ms for bs, be in busy)
            windows.append({"name": name, "label": label,
                            "open": not booked,
                            "past": w_end <= now})
        if any(not w["past"] for w in windows):
            if lang == "es":
                days.append({
                    "date_long": "%d de %s de %d" % (
                        day.day, _BOOKING_MONTHS_ES[day.month - 1],
                        day.year),
                    "weekday": _BOOKING_WEEKDAYS_ES[
                        day.weekday()].capitalize(),
                    "windows": windows})
            else:
                days.append({
                    "date_long": "%s %d, %d" % (
                        day.strftime("%B"), day.day, day.year),
                    "weekday": day.strftime("%A"),
                    "windows": windows})
    gen = datetime.fromtimestamp(
        snap["generated_ms"] / 1000, timezone.utc).astimezone(_CHICAGO_TZ)
    if lang == "es":
        updated = "%d de %s de %d, %s CT" % (
            gen.day, _BOOKING_MONTHS_ES[gen.month - 1], gen.year,
            gen.strftime("%I:%M %p").lstrip("0"))
    else:
        updated = "%s %d, %d, %s CT" % (
            gen.strftime("%B"), gen.day, gen.year,
            gen.strftime("%I:%M %p").lstrip("0"))
    return {"available": True, "days": days, "stale": snap["stale"],
            "updated_long": updated}


# -------------------------------------- next openings (Item 10)
# FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 10): the next-openings
# strip on the service pages, the service-area pages, and the
# services hubs (EN + ES). It is a DERIVATION of _booking_slots()
# above — the same snapshot, the same honesty rules, the same
# stale flag — flattened to the first _NEXT_OPENINGS_N windows
# that are open and not past, so the strip can never disagree
# with /book's open-times table. When the snapshot cannot be
# trusted the strip renders its honest zero-state (no slots are
# shown or guessed); when every window is booked or past it says
# so. Nothing here invents a slot: every entry traces to a window
# _booking_slots() itself marked open.
_NEXT_OPENINGS_N = 3
_BOOKING_WINDOW_NAMES_ES = {"Morning": "Mañana",
                            "Afternoon": "Tarde",
                            "Evening": "Noche"}


def _next_openings(now=None, lang="en"):
    """The next open booking windows, or the honest zero-state.

    Returns {"available": False} when _booking_slots() has no
    trustworthy snapshot; otherwise {"available": True, "slots":
    [...], "stale": bool, "updated_long": str} where slots holds
    at most _NEXT_OPENINGS_N entries in calendar order, each with
    the day strings _booking_slots() rendered (plus name_es, the
    Spanish window name the ES strip shows)."""
    slots_view = _booking_slots(now=now, lang=lang)
    if not slots_view.get("available"):
        return {"available": False}
    slots = []
    for day in slots_view["days"]:
        for w in day["windows"]:
            if w["open"] and not w["past"]:
                slots.append({
                    "weekday": day["weekday"],
                    "date_long": day["date_long"],
                    "name": w["name"], "label": w["label"],
                    "name_es": _BOOKING_WINDOW_NAMES_ES.get(
                        w["name"], w["name"])})
                if len(slots) >= _NEXT_OPENINGS_N:
                    break
        if len(slots) >= _NEXT_OPENINGS_N:
            break
    return {"available": True, "slots": slots,
            "stale": slots_view["stale"],
            "updated_long": slots_view["updated_long"]}


# ------------------------------------------------------- status strip
# ADDITIONS2-2026-10-31 (item 5, owner order): a small public
# "systems" indicator in the shared footer, rendered from the SAME
# monitor log the /availability page reads (contract above: JSONL
# lines of {"ts": epoch-ms, "target": str, "ok": bool, "ms": int},
# appended by sentinel-availability.timer about every 5 minutes).
#
# Sanitization is BY CONSTRUCTION, at this layer: the log contributes
# only (a) whether a target named in the explicit table below was
# seen and (b) its boolean ok flag and timestamp. Labels and states
# rendered on the page come ONLY from the constant tables here —
# internal target names, ports, IPs, file paths, and any free text
# from the log can never reach the page, because no string from the
# log is ever copied into the output.
#
# The whitelist is exactly the public services. Academy and Demo
# began as whitelisted labels with NO monitor target: the
# availability probe did not check them, so they were omitted
# rather than given a state borrowed from another service's
# checks. ADDITIONS3-2026-10-31 (item 5c, probes-crew handoff):
# the monitor now writes academy_loopback and demo_loopback lines
# (verified live, ok:true), so both join this table explicitly,
# mapped to their OWN targets only. The two names are deliberately
# NOT added to _AVAIL_TARGETS above: that table is the
# /availability page's display set, and this closeout changes the
# strip only.
_STATUS_STRIP_SERVICES = [
    ("Website", ("public_site", "live_loopback", "tunnel_public_dns")),
    ("Academy", ("academy_loopback",)),
    ("Demo", ("demo_loopback",)),
    ("Mail", ("mail_imap_993", "mail_submit_587", "mail_smtp_25")),
    # HERMES-COVERAGE-2026-11-21 (estate premium audit blocker #2):
    # the monitor writes hermes_loopback lines (the Hermes backend,
    # loopback-only), so Hermes joins this table mapped to its OWN
    # target only, exactly as Academy/Demo did in ADDITIONS3. Like
    # theirs, hermes_loopback is deliberately NOT in _AVAIL_TARGETS:
    # that table is the /availability page's display set, and this
    # change is the strip only.
    ("Hermes", ("hermes_loopback",)),
]
_STATUS_STRIP_STALE_MS = 20 * 60 * 1000  # 4 missed 5-minute cycles
_STATUS_STRIP_TAIL_BYTES = 256 * 1024
_STATUS_STRIP_SKEW_MS = 60 * 1000  # entries >60s in the future: ignored

_status_strip_cache = {"key": None, "value": None}


def _status_strip_compute(path=None, now_ms=None):
    """The footer's public status strip, or None to render nothing.

    Fail-safe: a missing, unreadable, empty, or stale log (newest
    consumed entry older than _STATUS_STRIP_STALE_MS — the probe
    writes about every 5 minutes, so 20 minutes is four missed
    cycles: long enough that a slow cycle never blanks the strip,
    short enough that a dead monitor cannot leave a stale "all
    Operational" standing) yields None, never a guessed state.
    Per service, the latest check of each mapped target decides:
    all ok -> Operational, some ok -> Degraded, none ok -> Down.
    A whitelisted service with no mapped target present in the log
    is omitted — no data, no claim.
    """
    return _monitor_state_compute(path, now_ms)[0]


def _monitor_state_compute(path=None, now_ms=None):
    """The ONE sanitized parse of the monitor log, shared by the
    status strip and (ROUND3-2026-10-31, item 7) the last-verified
    stamp: returns (strip, newest_ms) where strip is the strip
    list or None (missing/unreadable/empty/stale log) and
    newest_ms is the newest consumed entry's timestamp (None when
    no valid entry was consumed at all). There is deliberately no
    second parser: any surface that speaks about monitor freshness
    reads it from here, so the whitelist and the staleness rule
    can never drift apart."""
    import time as _time
    path = Path(path) if path else AVAILABILITY_LOG_PATH
    if now_ms is None:
        now_ms = int(_time.time() * 1000)
    try:
        with open(path, "rb") as fh:
            fh.seek(0, 2)
            size = fh.tell()
            fh.seek(max(0, size - _STATUS_STRIP_TAIL_BYTES))
            raw = fh.read()
    except Exception:
        return None, None
    if size > _STATUS_STRIP_TAIL_BYTES:
        # The tail read may start mid-line; drop the partial line.
        nl = raw.find(b"\n")
        if nl < 0:
            return None, None
        raw = raw[nl + 1:]
    wanted = {}
    for _label, targets in _STATUS_STRIP_SERVICES:
        for t in targets:
            wanted[t] = None  # target -> latest (ts, ok)
    newest = None
    for line in raw.decode("utf-8", "replace").splitlines():
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
            ts = int(e["ts"])
            target = e["target"]
            ok = e["ok"]
        except Exception:
            continue  # a torn or poisoned line must never break this
        if target not in wanted or not isinstance(ok, bool):
            continue
        if ts > now_ms + _STATUS_STRIP_SKEW_MS:
            continue  # a future-dated entry cannot pin the strip
        if wanted[target] is None or ts >= wanted[target][0]:
            wanted[target] = (ts, ok)
        if newest is None or ts > newest:
            newest = ts
    if newest is None or (now_ms - newest) > _STATUS_STRIP_STALE_MS:
        return None, newest
    strip = []
    for label, targets in _STATUS_STRIP_SERVICES:
        seen = [wanted[t] for t in targets if wanted.get(t) is not None]
        if not seen:
            continue
        oks = [ok for _ts, ok in seen]
        if all(oks):
            state = "Operational"
        elif any(oks):
            state = "Degraded"
        else:
            state = "Down"
        strip.append({"label": label, "state": state})
    return (strip or None), newest


def _status_strip():
    """Cached front for _status_strip_compute (same pattern as
    _availability_summary): keyed on the log's (path, mtime, size)
    plus a one-minute bucket, so the tail read happens at most once
    a minute per log state no matter the request rate, a fresh
    monitor append invalidates immediately, and the staleness check
    is still re-evaluated at least once a minute."""
    try:
        st = AVAILABILITY_LOG_PATH.stat()
        key = (str(AVAILABILITY_LOG_PATH), st.st_mtime_ns, st.st_size,
               int(time.time()) // 60)
    except Exception:
        return _status_strip_compute()
    if _status_strip_cache["key"] == key:
        return _status_strip_cache["value"]
    value = _status_strip_compute()
    _status_strip_cache["key"] = key
    _status_strip_cache["value"] = value
    return value


# ------------------------------------------------- last-verified stamp
# ROUND3-2026-10-31 (item 7): a small "Independently checked N
# minutes ago" stamp on app-rendered public pages, sourced from
# the SAME sanitized monitor state as the status strip — it reads
# _monitor_state_compute above, the single parser, so there is no
# second whitelist or staleness rule to drift. The age derives
# from the monitor's own newest timestamp; when the state is
# stale by the strip's own rule (>20 minutes) the stamp is None
# and the page renders nothing — a stamp that cannot tell the
# truth hides rather than lying.

_verified_stamp_cache = {"key": None, "value": None}


def _verified_stamp_compute(path=None, now_ms=None):
    """{"minutes": int, "checked_ms": int} or None. Pure and
    path/now-injectable for tests, like the strip compute."""
    import time as _time
    if now_ms is None:
        now_ms = int(_time.time() * 1000)
    strip, newest = _monitor_state_compute(path, now_ms)
    if strip is None or newest is None:
        return None
    return {"minutes": max(0, (now_ms - newest) // 60000),
            "checked_ms": newest}


def _verified_stamp():
    """Cached front for _verified_stamp_compute (the strip's own
    cache pattern: log (path, mtime, size) + one-minute bucket)."""
    try:
        st = AVAILABILITY_LOG_PATH.stat()
        key = (str(AVAILABILITY_LOG_PATH), st.st_mtime_ns, st.st_size,
               int(time.time()) // 60)
    except Exception:
        return _verified_stamp_compute()
    if _verified_stamp_cache["key"] == key:
        return _verified_stamp_cache["value"]
    value = _verified_stamp_compute()
    _verified_stamp_cache["key"] = key
    _verified_stamp_cache["value"] = value
    return value


# ------------------------------------------------------- live pulse
# ROUND3-2026-10-31 (item 1): the slim pulse band under the header
# (base.html) and its read endpoint GET /api/pulse share this one
# builder. Every segment is sanitized at this layer: the DEFCON
# name comes ONLY from _CYBER_DEFCON_NAMES (a stored name that
# does not match the constant for its level omits the segment),
# the status state comes ONLY from the strip's whitelist states,
# and news/KC titles are the news store's own parsed fields (the
# parser has already validated slug/tag/scope). A source that is
# empty or off-shape contributes NOTHING — its segment is omitted,
# never faked — and if every source is empty the whole band hides.
_PULSE_STATUS_STATES = ("Operational", "Degraded", "Down")


def _pulse_data():
    """The pulse dict, or None when no segment has real data.
    Never raises: each source is isolated so one bad store can
    only lose its own segment."""
    out = {}
    try:
        cur = _get_cyber_defcon()
        if isinstance(cur, dict):
            lvl = int(cur.get("defcon") or 0)
            if lvl in _CYBER_DEFCON_NAMES and \
                    cur.get("name") == _CYBER_DEFCON_NAMES[lvl] and \
                    not _defcon_stale(cur):
                # SWEEP4-FIX-B (F-M1): a stale DEFCON level is
                # OMITTED from the pulse — the segment's own
                # established no-data behavior — never emitted
                # with no time as if it were current.
                out["defcon"] = {"level": lvl,
                                 "name": _CYBER_DEFCON_NAMES[lvl],
                                 "url": "/operations#cyber-defcon"}
    except Exception:
        pass
    try:
        items = _load_news()
        if items:
            out["headline"] = {"title": items[0]["title"],
                               "url": items[0]["url"]}
    except Exception:
        pass
    try:
        alerts = _kc_scam_alerts()
        if alerts:
            out["kc_alert"] = {"title": alerts[0]["title"],
                               "url": alerts[0]["url"]}
    except Exception:
        pass
    try:
        strip = _status_strip()
        if strip:
            states = [s["state"] for s in strip
                      if s.get("state") in _PULSE_STATUS_STATES]
            if states:
                overall = "Down" if "Down" in states else \
                    "Degraded" if "Degraded" in states else "Operational"
                out["status"] = {"state": overall, "url": "/book#availability"}
    except Exception:
        pass
    return out or None


# ------------------------------------------------------- hero intel
# ROUND3-2026-10-31 (item 3): the homepage hero rotation cards,
# server-rendered from the same real stores as the pulse (plus the
# audit score). The audit figure is static-but-true: 82.7 (B-) is
# the latest audit composite — final AUDIT-MAX figure of
# 2026-10-27, confirmed flat by the 2026-10-31 re-audit on the
# frozen rubric (see templates/audit_scores.html, which quotes
# the records). It changes only when a re-audit record does,
# never at request time. Each card links to its own surface; a
# card whose source is empty is omitted from the rotation.
_HERO_AUDIT_SCORE = "82.7"
_HERO_AUDIT_LABEL = "82.7 (B-) — latest audit, October 31, 2026"


def _hero_intel():
    """Ordered rotation cards: today's Cyber DEFCON, the latest
    KC scam alert, the newest Sentinel News headline, the latest
    audit score. Built from _pulse_data() so the sanitization
    lives in exactly one place."""
    cards = []
    pulse = _pulse_data() or {}
    if pulse.get("defcon"):
        d = pulse["defcon"]
        cards.append({"kicker": "Cyber DEFCON today",
                      "title": "DEFCON %d — %s" % (d["level"], d["name"]),
                      "url": "/operations#cyber-defcon"})
    if pulse.get("kc_alert"):
        cards.append({"kicker": "Latest Kansas City scam alert",
                      "title": pulse["kc_alert"]["title"],
                      "url": "/kc-scam-alerts"})
    if pulse.get("headline"):
        cards.append({"kicker": "Newest Sentinel News headline",
                      "title": pulse["headline"]["title"],
                      "url": "/sentinel-news"})
    cards.append({"kicker": "Latest audit score",
                  "title": _HERO_AUDIT_LABEL,
                  "url": "/trust#audit-scores"})
    return cards


@app.get("/availability", response_class=HTMLResponse)
async def availability(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/book#availability", status_code=301)


# ------------------------------------------------------- trust center
# ADDITIONS-R2-2026-10-31 (item 1, owner order Round 2): the Trust
# Center is a HUB, not a new record. It links the canonical trust
# surfaces that already exist — /audit-scores, the Academy
# integrity page, /protect-your-data, the live status strip (the
# same _status_strip() data _ctx already supplies to every page,
# rendered here in the body as well as the footer), /availability
# and /uptime, and /.well-known/security.txt — and adds no claim
# of its own: every statement on the page is framing for a link to
# the page that carries the record. Placement: the header nav
# already carries 26 destinations, so the hub joins the footer
# legal/trust row on every chrome surface (canonical footer pin
# updated in test_nav_consistency.py), following /protect-your-
# data's footer placement precedent (ADDITIONS4-2026-10-31).
@app.get("/trust", response_class=HTMLResponse)
async def trust_center(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: Trust hub absorbs Audit Scores,
    # Uptime and Changelog as sections (uptime data computed here).
    # EXPANSION-19/20 (2026-11-03): the hub also renders the off-box
    # watchdog summary (uptime section) and the latest recorded
    # audit/sweep program (audit-scores section); both loaders fail
    # closed to None and their sections are simply omitted.
    return templates.TemplateResponse(
        request, "trust.html",
        _ctx(request, uptime=_uptime_history(),
             watchdog=_watchdog_uptime(),
             latest_program=_latest_audit_program()))


# --------------------------------------------- sentinel verified
# ADDITIONS-R4-2026-10-31 (item 11): the public lookup for the
# Sentinel Verified badge. The site can NEVER read Sentinel
# Command's database — the bridge is the estate's established
# file pattern (the products-snapshot seam): a Command-side
# exporter (team-UI action + tools/export_verifications.py in
# Command) writes the PUBLIC facts only (code, business name,
# scope category, issued date, expiry date, status) to a JSON
# file the coordinator places in this app's data dir as
# data/verifications.json (env SENTINEL_LIVE_VERIFICATIONS_FILE
# overrides the path, the tests' seam). Discipline mirrors
# Sentinel Academy's /verify: by-code lookup, facts only,
# revoked is permanent, honest not-a-certification disclaimers.
# FAIL CLOSED: a missing, malformed, or stale export (older
# than VERIFICATIONS_STALE_DAYS by its own generated_at stamp)
# makes every lookup answer "cannot verify right now" — never a
# guess, never a not-found. An EMPTY export is valid and means
# exactly what is true today: no code is found.
VERIFICATIONS_STALE_DAYS = 30
_VERIFIED_CODE_RE = re.compile(r"^SV-[A-Z0-9]{6}-[A-Z0-9]{6}$")
_VERIFIED_CATEGORIES = ("Security Assessment", "Penetration Testing",
                        "Security Installs", "Incident Response",
                        "Cybersecurity Consulting", "IT Services")


def _verifications_path():
    """Resolved at call time so tests can point DATA_DIR (or
    the env override) at a scratch directory."""
    return Path(os.environ.get("SENTINEL_LIVE_VERIFICATIONS_FILE")
                or DATA_DIR / "verifications.json")


def _load_verifications(now=None):
    """The Command export, validated whole, or None when the
    bridge cannot be trusted right now. Never raises. `now` is a
    date for tests. A record that fails validation poisons the
    WHOLE export (fail closed) — a half-trusted list would let a
    corrupt row silently turn a real code into a not-found."""
    try:
        data = json.loads(
            _verifications_path().read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("schema") != 1:
        return None
    gen = data.get("generated_at")
    if not isinstance(gen, str) or not gen.strip():
        return None
    try:
        gen_date = datetime.strptime(gen.strip()[:10], "%Y-%m-%d").date()
    except ValueError:
        return None
    today = now or datetime.now(timezone.utc).date()
    if (today - gen_date).days > VERIFICATIONS_STALE_DAYS or \
            (gen_date - today).days > 1:
        return None
    records = data.get("verifications")
    if not isinstance(records, list):
        return None
    out = {}
    for rec in records:
        if not isinstance(rec, dict):
            return None
        code = str(rec.get("code") or "").strip().upper()
        business = str(rec.get("business_name") or "").strip()
        category = str(rec.get("category") or "").strip()
        issued = str(rec.get("issued") or "").strip()
        expiry = str(rec.get("expiry") or "").strip()
        status = str(rec.get("status") or "").strip()
        if not _VERIFIED_CODE_RE.match(code) or not business \
                or category not in _VERIFIED_CATEGORIES \
                or status not in ("active", "revoked", "expired"):
            return None
        try:
            datetime.strptime(issued, "%Y-%m-%d")
            datetime.strptime(expiry, "%Y-%m-%d")
        except ValueError:
            return None
        if code in out:
            return None
        out[code] = {"code": code, "business_name": business[:200],
                     "category": category, "issued": issued,
                     "expiry": expiry, "status": status}
    return out


def _verified_lookup(code, now=None):
    """(state, result): state is 'unavailable' (bridge missing/
    stale/malformed), 'not_found', or 'found'. The status label
    is COMPUTED here from the record + dates: revoked from the
    record (permanent), expired from the dates, else Valid —
    the export's own status word never overrides the dates."""
    export = _load_verifications(now=now)
    if export is None:
        return "unavailable", None
    norm = str(code or "").strip().upper()
    rec = export.get(norm)
    if rec is None:
        return "not_found", None
    today = now or datetime.now(timezone.utc).date()
    result = dict(rec)
    if rec["status"] == "revoked":
        result["status_label"] = "Revoked"
    elif today.isoformat() > rec["expiry"]:
        result["status_label"] = "Expired"
    else:
        result["status_label"] = "Valid"
    return "found", result


@app.get("/verify")
async def verify_alias():
    return RedirectResponse("/verified", status_code=301)


@app.get("/verified", response_class=HTMLResponse)
async def verified_page(request: Request, code: str = ""):
    # No code: the form + explainer only (no lookup attempted, so
    # a missing export never brands the bare page as broken).
    # With a code: exactly one of unavailable / not_found / found.
    code = (code or "").strip()
    if not code:
        return templates.TemplateResponse(
            request, "verified.html",
            _ctx(request, state="form", result=None, code=""))
    state, result = _verified_lookup(code)
    return templates.TemplateResponse(
        request, "verified.html",
        _ctx(request, state=state, result=result, code=code.upper()))


# ------------------------------------------------------- changelog
# ADDITIONS-R2-2026-10-31 (item 15): the public estate changelog.
# The page shell is this template; the entries body is GENERATED
# from the curated data file tools/changelog/entries.json by
# tools/changelog/generate_changelog.py into
# templates/_changelog_entries.html (committed). Nothing is
# scraped or read from any private record at runtime — the data
# file is the only source, and the generator's lint refuses
# public-unsafe entries (see the generator header).
@app.get("/changelog", response_class=HTMLResponse)
async def changelog(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/trust#changelog", status_code=301)


# ------------------------------------------------------- uptime history
# ADDITIONS-R2-2026-10-31 (item 6): the public uptime HISTORY page,
# fed by the SAME monitor log as /availability and the footer
# status strip (contract above: JSONL lines of {"ts": epoch-ms,
# "target": str, "ok": bool, "ms": int}).
#
# The reader follows the status strip's pattern EXACTLY: the same
# service/target whitelist (_STATUS_STRIP_SERVICES — Website,
# Academy, Demo, Mail), the same states (Operational / Degraded /
# Down, derived per check cycle from the mapped targets' booleans),
# and sanitization by construction — the log contributes only
# booleans and timestamps; every label and state on the page is an
# app constant, and no string from the log is ever copied out.
#
# Honesty rules: the displayed range is the log's ACTUAL range
# (capped at the most recent 90 days) — "history since" is the
# earliest check in that window, never backfilled or fabricated;
# a missing/empty log is an honest "no records yet" state.
_UPTIME_WINDOW_MS = 90 * 24 * 3600 * 1000

_uptime_cache = {"key": None, "value": None}


def _uptime_pct(ok_count, total):
    pct = 100.0 * ok_count / total
    return ("%d" % pct) if pct == int(pct) else (
        "%.2f" % pct).rstrip("0").rstrip(".")


def _uptime_history_compute(path=None, now_ms=None):
    """Per-day uptime history from the monitor log, or an honest
    unavailable marker. See the section header for the rules."""
    import time as _time
    path = Path(path) if path else AVAILABILITY_LOG_PATH
    if now_ms is None:
        now_ms = int(_time.time() * 1000)
    try:
        lines = path.read_text(encoding="utf-8").splitlines()
    except Exception:
        return {"available": False}
    wanted = {}
    for _label, targets in _STATUS_STRIP_SERVICES:
        for t in targets:
            wanted[t] = _label
    # cycles[ts][label] = [ok flags of that service's targets seen
    # at that check cycle]
    cycles = {}
    for line in lines:
        line = line.strip()
        if not line:
            continue
        try:
            e = json.loads(line)
            ts = int(e["ts"])
            target = e["target"]
            ok = e["ok"]
        except Exception:
            continue  # a torn or poisoned line must never break this
        if target not in wanted or not isinstance(ok, bool):
            continue
        if ts > now_ms + _STATUS_STRIP_SKEW_MS:
            continue  # future-dated entries cannot pin history
        cycles.setdefault(ts, {}).setdefault(
            wanted[target], []).append(ok)
    if not cycles:
        return {"available": False}
    stamps = sorted(cycles)
    cutoff = stamps[-1] - _UPTIME_WINDOW_MS
    stamps = [ts for ts in stamps if ts >= cutoff]
    if not stamps:
        return {"available": False}
    labels = [label for label, _t in _STATUS_STRIP_SERVICES]
    # Per service, chronological states; a cycle's state comes only
    # from that service's own targets at that cycle.
    states = {label: [] for label in labels}
    for ts in stamps:
        for label in labels:
            oks = cycles[ts].get(label)
            if not oks:
                continue
            if all(oks):
                state = "Operational"
            elif any(oks):
                state = "Degraded"
            else:
                state = "Down"
            states[label].append((ts, state))
    days = {}
    totals = {}
    for label in labels:
        seq = states[label]
        ok_n = sum(1 for _ts, s in seq if s == "Operational")
        inc = sum(1 for i, (_ts, s) in enumerate(seq)
                  if s != "Operational"
                  and (i == 0 or seq[i - 1][1] == "Operational"))
        totals[label] = {"label": label, "checks": len(seq),
                         "pct": _uptime_pct(ok_n, len(seq)) if seq
                         else None,
                         "incidents": inc}
        prev = None
        for ts, state in seq:
            day = datetime.fromtimestamp(
                ts / 1000, timezone.utc).astimezone(
                    _CHICAGO_TZ).date().isoformat()
            cell = days.setdefault(day, {"cells": {}, "incidents": 0})
            c = cell["cells"].setdefault(
                label, {"checks": 0, "ok": 0})
            c["checks"] += 1
            if state == "Operational":
                c["ok"] += 1
            elif prev != "bad":
                cell["incidents"] += 1
            prev = "bad" if state != "Operational" else "ok"
    day_rows = []
    for day in sorted(days, reverse=True):
        cells = []
        for label in labels:
            c = days[day]["cells"].get(label)
            cells.append({"label": label,
                          "pct": _uptime_pct(c["ok"], c["checks"])
                          if c else None})
        d = datetime.strptime(day, "%Y-%m-%d").date()
        day_rows.append({
            "date_long": "%s %d, %d" % (d.strftime("%B"), d.day,
                                         d.year),
            "cells": cells, "incidents": days[day]["incidents"]})
    # MOTION-2026-11-04 (Reel 5, Level 6): SLO chart geometry — the
    # overall daily availability (all services' checks pooled) as an
    # SVG polyline against the stated 99.9% target. The y scale is
    # 90–100% (stated on the page); days below 90% clip at the floor.
    # Real recorded days only, oldest first; fewer than 2 days of
    # record means no chart (the section is omitted, never faked).
    chart = None
    chrono = list(reversed(day_rows))
    if len(chrono) >= 2:
        pts = []
        for i, row in enumerate(chrono):
            tot_ok = tot_n = 0
            day_key = sorted(days)[i]
            for label in labels:
                c = days[day_key]["cells"].get(label)
                if c:
                    tot_ok += c["ok"]
                    tot_n += c["checks"]
            if not tot_n:
                continue
            pct = 100.0 * tot_ok / tot_n
            x = 30 + (560.0 * i / max(1, len(chrono) - 1))
            y = 110 - max(0.0, min(10.0, pct - 90.0)) / 10.0 * 100
            pts.append("%.1f,%.1f" % (x, y))
        if len(pts) >= 2:
            chart = {"points": " ".join(pts),
                     "target_y": "%.1f" % (110 - 9.9 / 10.0 * 100),
                     "target": "99.9"}
    return {"available": True,
            "since_long": _avail_fmt_ms(stamps[0]),
            "last_long": _avail_fmt_ms_time(stamps[-1]),
            "stale": (now_ms - stamps[-1]) > _STATUS_STRIP_STALE_MS,
            "days": day_rows,
            "chart": chart,
            "totals": [totals[label] for label in labels]}


def _uptime_history():
    """Cached front for _uptime_history_compute (same pattern as
    _availability_summary / _status_strip): keyed on the log's
    (path, mtime, size) plus a one-minute bucket."""
    try:
        st = AVAILABILITY_LOG_PATH.stat()
        key = (str(AVAILABILITY_LOG_PATH), st.st_mtime_ns, st.st_size,
               int(time.time()) // 60)
    except Exception:
        return _uptime_history_compute()
    if _uptime_cache["key"] == key:
        return _uptime_cache["value"]
    value = _uptime_history_compute()
    _uptime_cache["key"] = key
    _uptime_cache["value"] = value
    return value


# ------------------------------------------------- watchdog uptime
# EXPANSION-19 (2026-11-03): the uptime hub section ALSO renders the
# OFF-BOX watchdog's record — an independent checker on a separate
# machine (the estate watchdog) probing the public surfaces every
# 10 minutes. Its history store lives off-box; a VM-side exporter
# publishes a REDACTED summary (state, percentages, counts, times —
# no URLs, IPs, paths, or probe internals) to the shared status dir
# as watchdog-uptime.json, and this loader consumes it.
#
# Sanitization is BY CONSTRUCTION, same discipline as the status
# strip: target keys are matched against the constant table below
# and every label is an app constant; the file contributes only
# states, numbers, and timestamps. A missing, malformed, or
# unparseable export yields None and the section is omitted — the
# page never guesses. An export older than 30 minutes (3 missed
# cycles) is flagged stale on the page, never presented as current.
# History begins the day the watchdog history store did (stated on
# the page from the export's own history_since); windows not yet
# covered by real records say so via their covered span.
_WATCHDOG_UPTIME_SERVICES = [
    ("website", "Website"),
    ("academy", "Academy"),
    ("demo", "Demo"),
    ("command_gate", "Sentinel Command gate"),
    ("mail", "Mail"),
    ("mail_canary", "Mail delivery check"),
]
_WATCHDOG_WINDOWS = [("24h", "Last 24 hours"), ("7d", "Last 7 days"),
                     ("30d", "Last 30 days"), ("90d", "Last 90 days")]
_WATCHDOG_STALE_MS = 30 * 60 * 1000

_watchdog_uptime_cache = {"key": None, "value": None}


def _watchdog_uptime_path():
    """Resolved at call time so tests can point the env override at
    a scratch file (same seam as _verifications_path)."""
    return Path(os.environ.get("SENTINEL_WATCHDOG_UPTIME_FILE")
                or "/var/lib/sentinel-status/watchdog-uptime.json")


def _wd_parse_iso_ms(text):
    d = datetime.strptime(text, "%Y-%m-%dT%H:%M:%SZ").replace(
        tzinfo=timezone.utc)
    return int(d.timestamp() * 1000)


def _wd_span_label(span_hours, full):
    if full:
        return "full window"
    if span_hours < 1:
        return "under an hour of records so far"
    if span_hours < 48:
        n = int(span_hours) if span_hours == int(span_hours) else span_hours
        return "about %s hour%s of records so far" % (
            n, "" if n == 1 else "s")
    days = round(span_hours / 24.0, 1)
    n = int(days) if days == int(days) else days
    return "about %s day%s of records so far" % (n, "" if n == 1 else "s")


def _watchdog_uptime_compute(path=None, now_ms=None):
    """The validated watchdog summary for the page, or None."""
    import time as _time
    path = Path(path) if path else _watchdog_uptime_path()
    if now_ms is None:
        now_ms = int(_time.time() * 1000)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("schema") != 1:
        return None
    try:
        generated_ms = _wd_parse_iso_ms(data["generated_at"])
        since_ms = _wd_parse_iso_ms(data["history_since"])
        raw_targets = {t["key"]: t for t in data["targets"]
                       if isinstance(t, dict)}
    except Exception:
        return None
    rows = []
    for key, label in _WATCHDOG_UPTIME_SERVICES:
        t = raw_targets.get(key)
        if not isinstance(t, dict) or t.get("state") not in ("up", "down"):
            continue
        try:
            change_ms = _wd_parse_iso_ms(t["last_change"])
            windows = []
            for wname, wlabel in _WATCHDOG_WINDOWS:
                w = t["windows"][wname]
                pct = w["pct"]
                if pct is not None and not re.fullmatch(
                        r"\d+(\.\d+)?", str(pct)):
                    raise ValueError("bad pct")
                windows.append({
                    "label": wlabel, "pct": pct,
                    "checks": int(w["checks"]),
                    "span_label": _wd_span_label(float(w["span_hours"]),
                                                 bool(w["full"]))})
        except Exception:
            continue  # one malformed target never breaks the page
        rows.append({"label": label,
                     "state": "Up" if t["state"] == "up" else "Down",
                     "since_long": _avail_fmt_ms_time(change_ms),
                     "windows": windows})
    if not rows:
        return None
    # MOTION-2026-11-04 (Reel 5, Level 6): SLO framing — availability
    # against a stated target. 99.9% is adopted because it is the
    # industry-standard figure the reel names and the estate's own
    # recorded windows sit at or near it; the headline is the public
    # Website surface's own last-30-days figure (the third window),
    # never an average that could hide a weak surface — every row
    # also carries its own met/missed mark in the template.
    slo = None
    try:
        head = next((r for r in rows if r["label"] == "Website"), rows[0])
        head_pct = head["windows"][2]["pct"]
        if head_pct is not None:
            slo = {"target": "99.9", "window": "Last 30 days",
                   "headline_label": head["label"],
                   "headline_pct": head_pct,
                   "headline_met": float(head_pct) >= 99.9}
        for r in rows:
            p = r["windows"][2]["pct"]
            r["slo_met"] = (float(p) >= 99.9) if p is not None else None
    except Exception:
        slo = None
    return {"rows": rows, "slo": slo,
            "history_since_long": _avail_fmt_ms(since_ms),
            "generated_long": _avail_fmt_ms_time(generated_ms),
            "stale": (now_ms - generated_ms) > _WATCHDOG_STALE_MS,
            "windows": [label for _n, label in _WATCHDOG_WINDOWS]}


def _watchdog_uptime():
    """Cached front (same pattern as _uptime_history): keyed on the
    export's (path, mtime, size) plus a one-minute bucket."""
    path = _watchdog_uptime_path()
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size,
               int(time.time()) // 60)
    except Exception:
        return _watchdog_uptime_compute()
    if _watchdog_uptime_cache["key"] == key:
        return _watchdog_uptime_cache["value"]
    value = _watchdog_uptime_compute()
    _watchdog_uptime_cache["key"] = key
    _watchdog_uptime_cache["value"] = value
    return value


# ------------------------------------------ public status page
# FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 9): the PUBLIC
# service-status page (/system-status + /es/estado-del-sistema).
# PATH NOTE: /status itself is the BH-2026-10-23 (H-1) gated
# operator page (exact start time, uptime, feed states) and stays
# gated — this public page therefore lives at /system-status and
# shows ONLY what the task allows: per-service responding / not
# responding + the last-checked time. Nothing else.
#
# Source: the SAME server-side published snapshot the Trust
# Center's uptime section reads — /var/lib/sentinel-status/
# watchdog-uptime.json, published by the VM watchdog's exporter
# (export_uptime.py) under its redaction contract (states, times,
# counts only — no URLs, IPs, paths, probe detail, or HTTP codes
# ever leave the VM). This loader adds the SEVENTH watchdog
# target, estate_health, which the exporter now publishes too;
# the older consumers (_watchdog_uptime for /trust and
# /__sentinel_status.json) keep their six-target tables
# untouched. Sanitization is BY CONSTRUCTION, like the status
# strip: target keys are matched against the constant table
# below, every label is an app constant in the page's language,
# and the file contributes only states and its generated_at.
# A target missing from the snapshot is OMITTED, never faked;
# a missing/malformed snapshot yields {"available": False} and
# the page says so plainly. Staleness: a snapshot older than
# _PUBLIC_STATUS_STALE_MS (15 minutes — the probe/export cadence
# is 10) is flagged stale on the page, never presented as
# current. The 10-minute cadence is also the built-in delay:
# this page can never be fresher than the last published cycle.
_PUBLIC_STATUS_SERVICES = [
    ("website", "Website", "Sitio web"),
    ("academy", "Academy", "Academy"),
    ("demo", "Demo", "Demo"),
    ("command_gate", "Sentinel Command gate",
     "Puerta de Sentinel Command"),
    ("mail", "Mail", "Correo"),
    ("mail_canary", "Mail delivery check",
     "Comprobación de entrega de correo"),
    ("estate_health", "Estate health", "Salud del conjunto"),
]
_PUBLIC_STATUS_STALE_MS = 15 * 60 * 1000

_public_status_cache = {"key": None, "value": {}}


def _public_status_compute(path=None, now_ms=None, lang="en"):
    """The validated public status view, or {"available": False}.

    Pure and path/now-injectable for tests, like the watchdog
    uptime compute it sits beside. Never raises."""
    import time as _time
    path = Path(path) if path else _watchdog_uptime_path()
    if now_ms is None:
        now_ms = int(_time.time() * 1000)
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return {"available": False}
    if not isinstance(data, dict) or data.get("schema") != 1:
        return {"available": False}
    try:
        generated_ms = _wd_parse_iso_ms(data["generated_at"])
        raw_targets = {t["key"]: t for t in data["targets"]
                       if isinstance(t, dict)}
    except Exception:
        return {"available": False}
    rows = []
    for key, label_en, label_es in _PUBLIC_STATUS_SERVICES:
        t = raw_targets.get(key)
        if not isinstance(t, dict) or t.get("state") not in ("up", "down"):
            continue
        rows.append({"key": key,
                     "label": label_es if lang == "es" else label_en,
                     "up": t["state"] == "up"})
    if not rows:
        return {"available": False}
    if lang == "es":
        gen = datetime.fromtimestamp(
            generated_ms / 1000, timezone.utc).astimezone(_CHICAGO_TZ)
        checked = "%d de %s de %d, %s CT" % (
            gen.day, _BOOKING_MONTHS_ES[gen.month - 1], gen.year,
            gen.strftime("%I:%M %p").lstrip("0"))
    else:
        checked = _avail_fmt_ms_time(generated_ms)
    return {"available": True, "rows": rows,
            "all_up": all(r["up"] for r in rows),
            "checked_long": checked,
            "stale": (now_ms - generated_ms) > _PUBLIC_STATUS_STALE_MS}


def _public_status(lang="en"):
    """Cached front for _public_status_compute (the house cache
    pattern: file (path, mtime, size) + one-minute bucket, keyed
    per language)."""
    path = _watchdog_uptime_path()
    try:
        st = path.stat()
        key = (str(path), st.st_mtime_ns, st.st_size,
               int(time.time()) // 60, lang)
    except Exception:
        return _public_status_compute(lang=lang)
    if _public_status_cache["key"] == key:
        return _public_status_cache["value"]
    value = _public_status_compute(lang=lang)
    _public_status_cache["key"] = key
    _public_status_cache["value"] = value
    return value


# --------------------------------- Night Watch light endpoints
# NIGHT-WATCH-2026-11-08: the maintenance page's life support.
# Both endpoints are exempt from the maintenance gate (above), are
# read-only, and reveal nothing beyond their stated contracts:
#   /__sentinel_alive — liveness + the gate's own state, so the
#     maintenance page can notice the site returning. Content-free
#     by design (no feed state, no uptime — /health keeps its gate).
#   /__sentinel_status.json — the PUBLIC watchdog summary (labels +
#     state + generated_at) under the exporter's existing redaction
#     contract: target keys are matched against the constant table,
#     labels are app constants, the file contributes only states
#     and its generated_at. Missing/stale/malformed export ->
#     {"available": false} at 200 (fail-quiet; the strip stays
#     hidden), exactly the honest-unavailable shape the Command
#     analytics widget uses.


@app.get("/__sentinel_alive")
async def sentinel_alive():
    return JSONResponse(
        {"ok": True, "maintenance": _sentinel_maintenance_on()},
        headers={"Cache-Control": "no-store"})


@app.get("/__sentinel_status.json")
async def sentinel_status_json():
    try:
        data = json.loads(
            _watchdog_uptime_path().read_text(encoding="utf-8"))
        if not isinstance(data, dict) or data.get("schema") != 1:
            raise ValueError("bad export")
        generated_at = str(data["generated_at"])
        _wd_parse_iso_ms(generated_at)  # must parse, or unavailable
        raw = {t["key"]: t for t in data["targets"]
               if isinstance(t, dict)}
        targets = []
        for key, label in _WATCHDOG_UPTIME_SERVICES:
            t = raw.get(key)
            if isinstance(t, dict) and t.get("state") in ("up", "down"):
                targets.append({"label": label, "state": t["state"]})
        if not targets:
            raise ValueError("no targets")
        payload = {"available": True, "generated_at": generated_at,
                   "targets": targets}
    except Exception:
        payload = {"available": False}
    return JSONResponse(payload, headers={"Cache-Control": "no-store"})


# -------------------------------------------- audit program scores
# EXPANSION-20 (2026-11-03): the audit-scores hub section gains an
# auto-refreshed "latest program" block, rendered from the newest
# entry of the audit-programs store. The store is written ONLY by
# tools/audit_scores/import_scores.py from a program's scores.json
# sidecar (contract: tools/audit_scores/README.md); the importer
# validates strictly and refuses malformed sidecars without
# touching the last-good store. This loader validates AGAIN and
# fails closed to None (section omitted) on anything unexpected.
# Scores are rendered EXACTLY as recorded — never blended, averaged,
# or recomputed (like-for-like discipline). The 2026-10-27 and
# 2026-10-31 sections in the template are static record and are
# never overwritten by this mechanism.
def _audit_programs_path():
    """Resolved at call time so tests can point the env override at
    a scratch file (same seam as _verifications_path)."""
    return Path(os.environ.get("SENTINEL_LIVE_AUDIT_PROGRAMS_FILE")
                or DATA_DIR / "audit_programs.json")


def _audit_score_entries(raw):
    """Validate one scores list (composites/legs/surfaces); return
    clean dicts or None when anything is off-shape."""
    if raw is None:
        return []
    if not isinstance(raw, list):
        return None
    out = []
    for e in raw:
        if not isinstance(e, dict):
            return None
        label, score = e.get("label"), e.get("score")
        if not isinstance(label, str) or not label.strip():
            return None
        if isinstance(score, bool) or not isinstance(score, (int, float)):
            return None
        if not (0 <= float(score) <= 100):
            return None
        entry = {"label": label,
                 "score": ("%d" % score) if float(score) == int(score)
                 else ("%.2f" % float(score)).rstrip("0").rstrip(".")}
        for opt in ("grade", "note"):
            if e.get(opt) is not None:
                if not isinstance(e[opt], str):
                    return None
                entry[opt] = e[opt]
        out.append(entry)
    return out


def _latest_audit_program(path=None):
    """The newest recorded program entry, or None."""
    path = Path(path) if path else _audit_programs_path()
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
    except Exception:
        return None
    if not isinstance(data, dict) or data.get("schema") != 1:
        return None
    programs = data.get("programs")
    if not isinstance(programs, list) or not programs:
        return None
    p = programs[0]  # importer stores newest-first
    if not isinstance(p, dict):
        return None
    program, date = p.get("program"), p.get("date")
    if not isinstance(program, str) or not program.strip():
        return None
    try:
        d = datetime.strptime(date, "%Y-%m-%d").date()
    except Exception:
        return None
    composites = _audit_score_entries(p.get("composites"))
    legs = _audit_score_entries(p.get("legs"))
    surfaces = _audit_score_entries(p.get("surfaces"))
    if composites is None or legs is None or surfaces is None:
        return None
    if not (composites or legs or surfaces):
        return None
    findings = None
    if p.get("findings") is not None:
        if not isinstance(p["findings"], dict):
            return None
        findings = {}
        for sev in ("critical", "high", "medium", "low", "info"):
            v = p["findings"].get(sev)
            if v is not None:
                if isinstance(v, bool) or not isinstance(v, int) or v < 0:
                    return None
                findings[sev] = v
    summary = p.get("summary")
    if summary is not None and not isinstance(summary, str):
        return None
    date_long = "%s %d, %d" % (d.strftime("%B"), d.day, d.year)
    return {"program": program, "date_long": date_long,
            "kind": p.get("kind") if isinstance(p.get("kind"), str)
            else None,
            "composites": composites, "legs": legs,
            "surfaces": surfaces, "findings": findings,
            "findings_note": p.get("findings_note")
            if isinstance(p.get("findings_note"), str) else None,
            "summary": summary}


@app.get("/system-status", response_class=HTMLResponse)
async def public_status_page(request: Request):
    # FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 9): the public
    # status page — sanitized watchdog states only (see the
    # _public_status block above for the path note: /status
    # stays the gated H-1 operator page).
    return templates.TemplateResponse(
        request, "public_status.html",
        _ctx(request, public_status=_public_status()))


@app.get("/es/estado-del-sistema", response_class=HTMLResponse)
async def public_status_page_es(request: Request):
    # FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 9): the public
    # status page's Spanish twin — same snapshot, same rules.
    return templates.TemplateResponse(
        request, "public_status_es.html",
        _ctx(request, public_status=_public_status(lang="es")))


@app.get("/uptime", response_class=HTMLResponse)
async def uptime(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/trust#uptime", status_code=301)


# ------------------------------------------------------- insights plumbing
_SITE_BASE = "https://sentinelsafeguard.net"
_SITEMAP_PATHS = ["/", "/about",
                  # PERSON-PAGE-2026-11-28: founder person page.
                  "/about/skyler-henderson",
                  "/services", "/products",
                  # PRODUCTS-CONSOLIDATION-2026-11-16: /downloads
                  # retired into /products (301) — off the sitemap.
                  "/services/cybersecurity-kansas-city",
                  "/services/it-support-kansas-city",
                  "/services/network-security-installs-kansas-city",
                  "/who-we-protect",
                  "/how-it-works", "/insights", "/privacy",
                  # LAUNCH-CHECKLIST-2026-12-01: Terms of Use.
                  "/terms",
                  # SHADOWBROKER-ADOPT-2026-12-01 (item 3):
                  # the data-source & attribution page.
                  "/data-sources",
                  # GROWTH-2026-11-07 (Lane 3): the What We Found
                  # series indexes, both languages.
                  "/what-we-found", "/es/lo-que-encontramos",
                  "/operations", "/threat-map",
                  # LIVE-INTEL-MARKETS-DEBTCLOCK-2026-11-15.
                  "/markets", "/us-debt-clock",
                  # GEOCAMS-2026-11-06: the cameras pages.
                  "/geopolitical-cameras", "/es/camaras-geopoliticas",

                  # R2-SITE-FIX-2026-11-11 (B-1): "/report-issue" is
                  # NOT sitemap-listed — the page serves noindex by
                  # owner design (utility intake form), so listing
                  # it contradicted the page's own robots signal.
                  # "/ticket" was already correctly absent.
                  "/contact", "/book",
                  # COMPLAINTS-2026-11-21: the complaints page.
                  "/complaints",
                  # FLAGSHIP-PAGES-2026-11-26: the flagship
                  # product pages, both languages.
                  "/products/command-app", "/products/hermes",
                  "/products/sentinel-mail",
                  "/products/sentinel-academy", "/products/aegis",
                  "/products/offleash-music",
                  "/products/ogre-browser", "/products/nitrocore",
                  "/es/productos/command-app",
                  "/es/productos/hermes",
                  "/es/productos/sentinel-mail",
                  "/es/productos/sentinel-academy",
                  "/es/productos/aegis",
                  "/es/productos/offleash-music",
                  "/es/productos/ogre-browser",
                  "/es/productos/nitrocore",
                  # EXPANSION-2026-11-03: intake wizard + Scam of
                  # the Week archive.
                  "/start-a-project", "/scam-of-the-week",
                  "/tools", 
                  "/faq", "/disclosure", 
                  "/sentinel-news", "/kc-scam-alerts",
                  # ELEVATION-F5F6-2026-11-07: the news tag/scope
                  # archive pages + KC Cyber Week, both languages.
                  # (The per-set RSS feeds stay out, like every
                  # feed on the surface.)
                  "/sentinel-news/tag/threat-watch",
                  "/sentinel-news/tag/patch-alert",
                  "/sentinel-news/tag/announcement",
                  "/sentinel-news/tag/correction",
                  "/sentinel-news/scope/kansas-city",
                  # NEWS-ARCHIVE-2026-11-27: the by-month archive
                  # indexes, both languages (the search pages
                  # stay unlisted, the /sentinel-news/search
                  # posture).
                  "/sentinel-news/archive", "/es/noticias/archivo",
                  "/kc-cyber-week", "/es/semana-ciberseguridad",
                  # MORE-CONTENT-2026-11-09: the library indexes,
                  # the week archive, and the Threat Pulse pair.
                  "/library", "/es/biblioteca",
                  "/kc-cyber-week/archive",
                  "/es/semana-ciberseguridad/archivo",
                  "/kc-threat-pulse", "/es/pulso-de-amenazas",
                  # FEATURE-WAVE-2026-11-09 (Items 2/20/24/25/30):
                  # the scam archive index + type shelves, the
                  # overnight page, the password checkup, the
                  # breach explainer, the scam checker's ES
                  # twin — all in both languages.
                  "/scam-archive", "/es/archivo-de-estafas",
                  "/scam-archive/tech-support",
                  "/scam-archive/gift-card",
                  "/scam-archive/invoice-ach",
                  "/scam-archive/phishing",
                  "/scam-archive/crypto", "/scam-archive/other",
                  "/es/archivo-de-estafas/tech-support",
                  "/es/archivo-de-estafas/gift-card",
                  "/es/archivo-de-estafas/invoice-ach",
                  "/es/archivo-de-estafas/phishing",
                  "/es/archivo-de-estafas/crypto",
                  "/es/archivo-de-estafas/other",
                  "/while-you-sleep", "/es/mientras-duermes",
                  "/password-checkup",
                  "/es/revision-de-contrasenas",
                  "/email-in-a-breach",
                  "/es/correo-en-una-filtracion",
                  "/es/es-una-estafa",
                  # ADDITIONS-2026-10-31: KC Cyber Weather + Audit Scores.
                  "/kc-cyber-weather",
                  # DEFCON-RESHAPE-2026-10-27: the two DEFCON pages.
                  
                  # BREACH-CHECK-2026-10-27: the Breach Check page.
                  
                  # ADDITIONS3-2026-10-31: Scam Check + Clinic.
                  "/clinic",
                  # LANE2-2026-10-31: canonical service pages +
                  # service-area hub and city pages.
                  "/services/penetration-testing",
                  "/services/cybersecurity-consulting",
                  "/services/it-services",
                  "/services/computer-network-installation",
                  "/services/security-camera-installation",
                  "/services/access-control-installation",
                  "/services/data-analysis",
                  "/services/digital-forensics",
                  "/services/incident-response",
                  "/services/cybersecurity-education",
                  "/services/account-recovery",
                  # SEO-GAPS-2026-11-25: the two new canonical
                  # service pages.
                  "/services/cyber-risk-assessment",
                  "/services/security-hardening",
                  # ADDITIONS4-2026-10-31: vertical landing pages
                  # + How We Protect Your Data.
                  "/services/landlords-property-managers",
                  "/services/churches",
                  "/services/small-medical-offices",
                  # ROUND2-2026-10-31: Spanish core site + kits.
                  "/es", "/es/servicios", "/es/reservar", "/es/contacto",
                  # COMPLAINTS-2026-11-21: the complaints twin.
                  "/es/quejas",
                  "/es/servicios/propietarios-y-administradores",
                  "/es/servicios/iglesias",
                  "/es/servicios/consultorios-medicos-pequenos",
                  "/kits/landlords", "/kits/churches",
                  "/kits/medical-offices",
                  "/protect-your-data",
                  # GROWTH-2026-11-07 (Lane SITE-A): the
                  # scorecard pair, the Spanish prices page,
                  # and the Trust Center's Spanish twin.
                  "/security-scorecard",
                  "/es/evaluacion-de-seguridad",
                  "/precios", "/es/confianza",
                  # ADDITIONS-R2-2026-10-31: Trust Center,
                  # Refer a Business, Uptime History, Changelog.
                  "/trust", "/refer",
                  # SUPPORT-PAGE-2026-11-28: the Support page
                  # and its Spanish twin are canonical 200
                  # pages now (the /support alias era ended).
                  "/support", "/es/apoyo",
                  # ONION-VOUCH-2026-11-29: the /onion page
                  # vouches for the Tor mirror's address; the
                  # mirror's daily sync absorbs it from here.
                  "/onion",
                  # GROWTH-SITE-B-2026-11-07 (Items 5+7): the
                  # Get-the-Widget pages + the ES referral twin.
                  # (The widget fragment itself stays a utility
                  # surface, deliberately not a sitemap page.)
                  "/get-the-widget", "/es/obtener-el-widget",
                  "/es/recomendar",
                  # ROUND4-2026-10-31: the hacked emergency page,
                  # Founding Clients, Published Starting Prices.
                  "/hacked", "/prices",
                  # ROUND4-2026-10-31 (coordinator merge pass):
                  # Domain Check, Ask a Hacker, Partner Directory,
                  # Verified lookup, Reviews. (The KC weather
                  # widget and the flyer print view are utility
                  # surfaces, deliberately not sitemap pages.)
                  "/ask-a-hacker", "/partners",
                  "/verified", "/reviews",
                  # ESTATE-PROGRAM-2026-11-02 (Item 19): the
                  # Academy-for-business cross-promotion page.
                  "/academy-for-business",
                  "/service-areas",
                  "/service-areas/kansas-city",
                  "/service-areas/liberty",
                  "/service-areas/lees-summit",
                  "/service-areas/overland-park",
                  "/service-areas/smithville",
                  "/service-areas/independence",
                  "/service-areas/blue-springs",
                  "/service-areas/gladstone",
                  "/service-areas/kansas-city-ks",
                  "/service-areas/olathe",
                  "/service-areas/lenexa",
                  "/services/computer-repair-kansas-city",
                  # FEATURE-WAVE-2026-11-09 (Site Lane 2, Items
                  # 9 + 18): the public status page and the
                  # guided home check, both languages. (The
                  # service-area pages themselves carry no ES
                  # twins — the C-04 pattern — so none are
                  # listed for them.)
                  "/system-status", "/es/estado-del-sistema",
                  "/home-check", "/es/revision-del-hogar"]


def _render_sitemap_xml():
    # ESTATE-2026-10-25 (item 7): every public page + every Insights
    # post (with its real date as lastmod). Gated surfaces are not
    # listed — a sitemap names what the public may read.
    urls = []
    for path in _SITEMAP_PATHS:
        urls.append("<url><loc>%s%s</loc></url>" % (_SITE_BASE, path))
    for post in _load_insights():
        urls.append("<url><loc>%s%s</loc><lastmod>%s</lastmod></url>"
                    % (_SITE_BASE, post["url"], post["date"]))
    # GROWTH-2026-11-07 (Lane 3): published stories join with BOTH
    # language URLs and their dates; drafts never reach
    # _load_stories and are never listed.
    for story in _load_stories():
        for _u in (story["url"], story["url_es"]):
            urls.append(
                "<url><loc>%s%s</loc><lastmod>%s</lastmod></url>"
                % (_SITE_BASE, _u, story["date"]))
    # MORE-CONTENT-2026-11-09: library explainers join with both
    # language URLs (records carry no date, so no lastmod).
    for item in _load_library():
        for _u in (item["url"], item["url_es"]):
            urls.append("<url><loc>%s%s</loc></url>"
                        % (_SITE_BASE, _u))
    # SENTINEL-NEWS-2026-10-26: published news items join the
    # sitemap with their dates; drafts are not public and are
    # never listed.
    # SEO-2026-11-25 (owner go-ahead): the per-audience DEFCON briefs
    # (defcon-brief-*) are near-identical templated pages; they stay
    # public for readers but carry noindex and leave the sitemap so
    # they never read as scaled content against the whole site.
    for item in _load_news():
        if str(item.get("slug") or "").startswith("defcon-brief-"):
            continue
        urls.append("<url><loc>%s%s</loc><lastmod>%s</lastmod></url>"
                    % (_SITE_BASE, item["url"], item["date"]))
    return ('<?xml version="1.0" encoding="UTF-8"?>\n'
            '<urlset xmlns="http://www.sitemaps.org/schemas/sitemap/'
            '0.9">%s</urlset>' % "".join(urls))


# R3-12 (ESTATE ADDITIONS ROUND 3, 2026-10-31): the sitemap-regen
# job (tools/sitemap_regen.py, timer sentinel-r3-sitemap-regen,
# every ~10 min) maintains a materialized copy at
# data/sitemap.xml, regenerated only when the hash of its inputs
# (the _SITEMAP_PATHS inventory + Insights posts + the published
# news set) moves. The route serves that copy when it is present,
# fresh (<= 2h — a dead timer can never freeze the sitemap),
# well-formed, and clean; in every other case it serves the live
# render above, so the sitemap can never break or go silently
# stale because of the cache. The feeds (/insights/feed.xml,
# /sentinel-news/feed.xml, /kc-scam-alerts/feed.xml) stay purely
# per-request renders — they share this route's loaders and need
# no materialized copy.
_SITEMAP_CACHE_MAX_AGE_S = 2 * 3600


def _sitemap_cache_path():
    """Resolved at call time so tests can point DATA_DIR (or
    the env override) at a scratch directory."""
    return Path(os.environ.get("SENTINEL_LIVE_SITEMAP_CACHE")
                or DATA_DIR / "sitemap.xml")


def _load_sitemap_cache():
    """The regen job's materialized sitemap, or None. Never
    raises. A cache is served only when ALL of these hold: the
    file is fresh, it parses as a urlset, every loc is on this
    site, the canonical /products loc is present (a cache that
    lost a canonical page is not this site's inventory), and no
    gated surface (/admin, /news, /status, /health, /api/*,
    /internal/*) appears in it."""
    try:
        import xml.etree.ElementTree as _ET
        path = _sitemap_cache_path()
        if time.time() - path.stat().st_mtime > _SITEMAP_CACHE_MAX_AGE_S:
            return None
        text = path.read_text(encoding="utf-8")
        if len(text) > 4_000_000:
            return None
        root = _ET.fromstring(text)
        if not root.tag.endswith("urlset"):
            return None
        ns = "{http://www.sitemaps.org/schemas/sitemap/0.9}"
        locs = [el.text or "" for el in root.iter(ns + "loc")]
        if not locs or (_SITE_BASE + "/products") not in locs:
            return None
        for loc in locs:
            if not loc.startswith(_SITE_BASE):
                return None
            p = loc[len(_SITE_BASE):]
            if p in ("/admin", "/news", "/status", "/health") \
                    or p.startswith(("/api/", "/internal/")):
                return None
        return text
    except Exception:
        return None


@app.get("/sitemap.xml")
async def sitemap(request: Request):
    cached = _load_sitemap_cache()
    if cached is not None:
        return Response(content=cached, media_type="application/xml")
    return Response(content=_render_sitemap_xml(),
                    media_type="application/xml")


@app.get("/robots.txt")
async def robots(request: Request):
    # Points crawlers at the sitemap. TOPICAL-RELEVANCE-2026-11-11
    # (owner reversal of the earlier sitewide-noindex decision, for
    # public content only): public pages carry an index,follow
    # robots meta from the base templates / static homepage; the
    # keep-list surfaces (utility forms, widget fragments, Night
    # Watch error/maintenance states, gated operator pages and
    # transactional result pages) stay noindex at their own level.
    return PlainTextResponse(
        "User-agent: *\nAllow: /\n\nSitemap: %s/sitemap.xml\n"
        % _SITE_BASE)


# ESTATE-2026-10-25 (item 4): RFC 9116 security.txt, served by the
# app AND committed identically under site/.well-known/ (the static
# copy covers any deployment shape that serves the tree without the
# app route; the two are pinned byte-identical by test). Contact is
# the report page first (the monitored intake) and the sentinel@
# mailbox second — a real mailbox since the 2026-10-25 mail cutover.
SECURITY_TXT = (
    "Contact: https://sentinelsafeguard.net/report-issue\n"
    "Contact: mailto:sentinel@sentinelsafeguard.net\n"
    "Expires: 2027-10-25T17:00:00-05:00\n"
    "Preferred-Languages: en\n"
    "Canonical: https://sentinelsafeguard.net/.well-known/security.txt\n"
    "Policy: https://sentinelsafeguard.net/disclosure\n")


@app.get("/.well-known/security.txt")
async def security_txt(request: Request):
    return PlainTextResponse(SECURITY_TXT)


# SEO-FOLLOWUPS-2026-11-08 (owner: "Do both", part 2): /llms.txt,
# served by the app like /robots.txt and /.well-known/security.txt
# (the estate's well-known-file mechanism is an app route returning
# a module constant, not a file in the static tree). Content is
# factual only, under the public-content honesty rails: the business
# identity block, the service catalog exactly as published
# (PRICES_SERVICES — the eleven service pages plus the five home
# services named on /prices), and links to key public pages, every
# one verified live (200) on 2026-11-08. No client claims, no
# reviews or testimonials, no insurance language, no prices figures
# (the linked /prices page is the figures' only home). The test pin
# (tests/test_seo_followups_2026_11_08.py) asserts the catalog names
# and every linked path stay real.
LLMS_TXT = """# Sentinel Safeguard LLC

> Cybersecurity, IT, penetration testing, and on-site security work for Kansas City metro businesses and homes — by appointment only.

Sentinel Safeguard LLC is a cybersecurity and IT company based in Kansas City, Missouri, serving the Kansas City metro area. Phone: (816) 533-8418. Email: sentinel@sentinelsafeguard.net. By appointment only. Every quote is confirmed in writing after a free assessment.

## Services

- [Services overview](https://sentinelsafeguard.net/services): Every service Sentinel Safeguard offers, in plain language.
- [Penetration Testing](https://sentinelsafeguard.net/services/penetration-testing): Authorized penetration testing for Kansas City metro businesses — controlled, scoped in writing, evidence for every finding, fixes in priority order.
- [Cybersecurity Consulting](https://sentinelsafeguard.net/services/cybersecurity-consulting): An honest picture of where you stand, decisions in plain language, and a plan in priority order.
- [IT Services](https://sentinelsafeguard.net/services/it-services): Assessment, hardening, and dependable day-to-day technology for small businesses and homes, documented and explained.
- [Computer & Network Installation](https://sentinelsafeguard.net/services/computer-network-installation): Wiring, Wi-Fi, switches, and workstations set up securely and documented.
- [Security Camera Installation](https://sentinelsafeguard.net/services/security-camera-installation): Camera placement with intent, hardened recorders and remote viewing, checked the way an intruder would.
- [Access Control Installation](https://sentinelsafeguard.net/services/access-control-installation): Keypads, card and fob entry installed and configured so the right people get in and nobody else does.
- [Data Analysis](https://sentinelsafeguard.net/services/data-analysis): Logs, records, and spreadsheets turned into plain-language answers to specific questions.
- [Digital Forensics](https://sentinelsafeguard.net/services/digital-forensics): Careful, evidence-led examination of devices and accounts, handled under chain of custody.
- [Incident Response](https://sentinelsafeguard.net/services/incident-response): Contain first, then understand — what happened, what was touched, and what keeps it from happening again.
- [Cybersecurity Education](https://sentinelsafeguard.net/services/cybersecurity-education): Practical training for staff, families, and people building security careers, in plain language.
- [Account Recovery](https://sentinelsafeguard.net/services/account-recovery): Help working the provider's own recovery process for a locked or hacked account, then hardening so it does not happen again.
- [Cyber Risk Assessment](https://sentinelsafeguard.net/services/cyber-risk-assessment): A plain-language look at what a business runs on — devices, accounts, network, backups — with the exposures ranked by risk and the fixes in priority order.
- [Security Hardening](https://sentinelsafeguard.net/services/security-hardening): Secure configuration for the devices, accounts, and network a business already owns — defaults replaced, access tightened, updates and backups verified, every change documented.
- [Prices](https://sentinelsafeguard.net/prices): Published starting figures for every service, including OS Reinstall (Delete & Reinstall), Virus & Malware Removal, Computer Tune-Up & Cleanup, New Computer Setup & Data Transfer, and Home Network & Wi-Fi Setup, plus a ballpark estimator.

## Booking & contact

- [Book an appointment](https://sentinelsafeguard.net/book): Request an appointment — all work is by appointment only.
- [Report an issue](https://sentinelsafeguard.net/report-issue/): Open a service ticket with no account and no sign-in: tell us what's wrong and we'll take it from there.

## About & trust

- [About](https://sentinelsafeguard.net/about): What the company is, who leads it, and what it does.
- [Skyler Paul Henderson](https://sentinelsafeguard.net/about/skyler-henderson): Founder and President & Lead Director of Operations of Sentinel Safeguard LLC, Kansas City — what he does, the tools he builds, and his profiles.
- [Trust & legitimacy](https://sentinelsafeguard.net/trust): Public-record facts about Sentinel Safeguard LLC, including its Missouri LLC charter and Kansas City business license.
- [Sentinel on Tor](https://sentinelsafeguard.net/onion): The official Tor onion address of this website, with the PGP fingerprint and signed statement to verify it.
- [Support Sentinel](https://sentinelsafeguard.net/support): Every way to support Sentinel's free tools and builds in one place — Bitcoin, the Throne wishlist, and Patreon. Support is a gift; it buys no service.
- [FAQ](https://sentinelsafeguard.net/faq): Answers to common questions, including what services cost and how booking works.

## Learn & free tools

- [Sentinel Academy](https://academy.sentinelsafeguard.net/): Free Best Practice cybersecurity training track and an Expert track, with certificates of completion.
- [Sentinel News](https://sentinelsafeguard.net/sentinel-news): Cybersecurity news for the Kansas City metro and beyond.
- [Insights](https://sentinelsafeguard.net/insights): Plain-language security guidance articles.
- [Plain-Language Security Library](https://sentinelsafeguard.net/library): Evergreen explainers — passkeys, MFA fatigue, invoice and ACH fraud, router firmware updates, backup restore-testing, tech-support scams, and password managers.
- [KC Threat Pulse](https://sentinelsafeguard.net/kc-threat-pulse): Kansas City's current cyber picture from already-public data — current DEFCON levels, the week's KC Cyber Weather readings, KC scam alerts, and the newest published Sentinel News.
- [This Week in KC Cyber — Archive](https://sentinelsafeguard.net/kc-cyber-week/archive): Past weeks of published Kansas City news and recorded KC Cyber Weather readings.
- [Security Scorecard](https://sentinelsafeguard.net/security-scorecard): A free self-check that scores your security basics and explains what to fix first.
- [Free security tools](https://sentinelsafeguard.net/tools): Free online checks, including an email breach check.

## En español

- [Sentinel Safeguard en español](https://sentinelsafeguard.net/es): El sitio completo en español.
- [Servicios](https://sentinelsafeguard.net/es/servicios): Servicios de ciberseguridad y TI en español.
- [Precios](https://sentinelsafeguard.net/precios): Precios y estimador en español.
"""


@app.get("/llms.txt")
async def llms_txt(request: Request):
    return PlainTextResponse(LLMS_TXT)


@app.get("/operations", response_class=HTMLResponse)
async def operations(request: Request, q: str = ""):
    # ESTATE-SIMPLIFY-2026-11-02: /operations is now the Live Intel
    # hub — it absorbs Internet Weather, Cyber DEFCON, Geopolitical
    # DEFCON + the geopolitical feed, and Flights as sections. The
    # flight lookup keeps the old /flights handler's exact logic.
    result, error, key_missing = None, None, False
    if q.strip():
        api_key = (config["flight_api"].get("api_key") or "").strip()
        if not api_key:
            key_missing = True
        else:
            rate_limit(request)
            result, error = await feeds.lookup_flight(
                q.strip(), api_key, config["feeds"]["request_timeout_seconds"])
    return _operations_page(request, q=q, result=result, error=error,
                            key_missing=key_missing)


def _operations_page(request: Request, q="", result=None, error=None,
                     key_missing=False):
    return templates.TemplateResponse(request, "index.html", _ctx(
        request, threat=store["threat"], geo=store["geo"], news=store["news"],
        q=q, result=result, error=error, key_missing=key_missing,
        airport_coords=feeds.AIRPORT_COORDS,
        geo_pending=_get_geo_pending(), geo_changes=_get_geo_changes()))


# ROUND2-2026-10-31 (item 4): the Kansas City lens on the threat
# map. Data honesty is the whole item: an entry is KC-relevant
# ONLY when an estate source explicitly scopes it to Kansas City
# — the Sentinel News store's own scope field ("Kansas City",
# the same field _kc_scam_alerts trusts) or an explicit scope of
# "Kansas City" already carried by a threat-feed entry. Nothing
# is relabeled, geocoded, or inferred from keywords in titles.
# A category with no KC-scoped entries simply empties under the
# lens (the current DShield/ThreatFox collections carry no KC
# scoping at all, so on today's data they always empty).
def _kc_scoped(entry) -> bool:
    return isinstance(entry, dict) and \
        str(entry.get("scope") or "").strip() == "Kansas City"


def _kc_lens_subset(threat, news_items):
    """The exact KC-scoped subset of the threat-map data.

    `threat` is the store["threat"] dict (markers / feed /
    countries / attack_types / families / arcs collections);
    `news_items` is _load_news() output. Returns every
    collection filtered by _kc_scoped, plus the KC-scoped news
    under "news". Pure and fixture-testable."""
    threat = threat if isinstance(threat, dict) else {}
    out = {"news": [i for i in (news_items or []) if _kc_scoped(i)]}
    for key in ("markers", "feed", "countries", "attack_types",
                "families", "arcs"):
        out[key] = [e for e in (threat.get(key) or [])
                    if _kc_scoped(e)]
    out["total"] = sum(len(v) for v in out.values())
    return out


@app.get("/threat-map", response_class=HTMLResponse)
async def threat_map(request: Request):
    # ?lens=kc turns the Kansas City lens on: the displayed set
    # becomes exactly _kc_lens_subset(...) — see its note above.
    lens = request.query_params.get("lens") == "kc"
    subset = _kc_lens_subset(store["threat"], _load_news()) \
        if lens else None
    return templates.TemplateResponse(
        request, "threat_map.html",
        _ctx(request, kc_lens=lens, kc_subset=subset))


@app.get("/internet-weather", response_class=HTMLResponse)
async def internet_weather(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into the Live Intel hub.
    return RedirectResponse("/operations#internet-weather", status_code=301)


@app.get("/cyber-defcon", response_class=HTMLResponse)
async def cyber_defcon_page(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into the Live Intel hub.
    return RedirectResponse("/operations#cyber-defcon", status_code=301)


@app.get("/geopolitical-defcon", response_class=HTMLResponse)
async def geopolitical_defcon_page(request: Request):
    # DEFCON-RESHAPE-2026-10-27: the geopolitical estimate's own
    # page — hero (estimate-labeled), drivers, methodology,
    # backtest anchors, the self-scoring change log, history.
    # ESTATE-SIMPLIFY-2026-11-02: moved into the Live Intel hub.
    return RedirectResponse("/operations#geopolitical", status_code=301)


@app.get("/breach-check", response_class=HTMLResponse)
async def breach_check_page(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/tools#breach-check", status_code=301)


@app.get("/domain-check", response_class=HTMLResponse)
async def domain_check_page(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/tools#domain-check", status_code=301)


@app.get("/scam-check", response_class=HTMLResponse)
async def scam_check_page(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/tools#scam-check", status_code=301)


@app.get("/clinic", response_class=HTMLResponse)
async def clinic_page(request: Request):
    # ADDITIONS3-2026-10-31 (item 17): the Monthly Security Clinic
    # — a free monthly hour for Kansas City residents and small
    # businesses, PREPARATION ONLY: the first date is the owner's
    # call and the page says "to be announced", exactly. The
    # interest form is the site's existing contact form replicated
    # (same fields, same Turnstile widget, same contact.js, same
    # /api/contact endpoint), with the subject pre-marked as clinic
    # interest — submissions land as normal contact submissions.
    # No new endpoint, no new store, no handler change.
    # ROUND3-2026-10-31 (item 10): the clinic date comes from the
    # single clinic_config.json source (_clinic_info); while it is
    # unset the page renders exactly as ADDITIONS3 shipped it.
    return templates.TemplateResponse(
        request, "clinic.html", _ctx(request, clinic=_clinic_info()))


@app.get("/hacked", response_class=HTMLResponse)
async def hacked_page(request: Request):
    # ROUND4-2026-10-31 (item 1, owner order 2026-10-31): "Think
    # you've been hacked?" — a calm, containment-first emergency
    # checklist for a panicked reader, in the shared chrome and
    # print-friendly like the starter kits. Five steps in the
    # order that protects first: isolate, secure accounts from a
    # clean device, call the bank if money is involved, preserve
    # evidence, then get help. No fear language, no outcome
    # promises — the page promises nothing about recovery, and it
    # ends at the two real doors: /report-issue and /book.
    return templates.TemplateResponse(request, "hacked.html", _ctx(request))


@app.get("/founding-clients", response_class=HTMLResponse)
async def founding_clients_page(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into its hub.
    return RedirectResponse("/prices#founding-clients", status_code=301)


@app.get("/prices", response_class=HTMLResponse)
async def prices_page(request: Request):
    # ROUND4-2026-10-31 (item 4, owner order 2026-10-31): the
    # Published Starting Prices page — an aggregate of ONLY the
    # figures already published elsewhere on this site. The
    # census behind PRICES_SERVICES found zero published figures,
    # so every service renders "By assessment", which is the
    # site's standing position stated on /faq and on every
    # service page. No number is invented for this page.
    # REMAINDERS-2026-11-01: _prices_view() overlays figures the
    # owner deliberately publishes from the Sentinel Command
    # price book via tools/publish_prices.py (data/prices.json);
    # with no such file — the shipped state — the rows and copy
    # render exactly as the Round 4 page did.
    _rows, _has_figures = _prices_view()
    return templates.TemplateResponse(
        request, "prices.html",
        _ctx(request, prices_services=_rows,
             prices_has_figures=_has_figures,
             estimator_items=_estimator_view(),
             est_restore=_estimator_restore(request.query_params),
             founding_cap=_founding_cap()))


@app.get("/precios", response_class=HTMLResponse)
async def precios_page(request: Request):
    # GROWTH-2026-11-07 (Lane SITE-A, Item 2 — the /precios
    # decision, end state (a)): /precios is a REAL Spanish
    # prices page — the same published figures and the same
    # ballpark estimator as /prices, in Spanish, in the ES
    # chrome. The ES nav's Prices entry points here now (the
    # canonical ES pin moved in the same change). The figures
    # come from the same published-prices machinery; the
    # service names are the price book's own names, unchanged.
    _rows, _has_figures = _prices_view()
    return templates.TemplateResponse(
        request, "precios.html",
        _ctx(request, prices_services=_rows,
             prices_has_figures=_has_figures,
             estimator_items=_estimator_view(),
             est_restore=_estimator_restore(request.query_params),
             founding_cap=_founding_cap()))


@app.get("/geopolitical", response_class=HTMLResponse)
async def geopolitical(request: Request):
    # ESTATE-SIMPLIFY-2026-11-02: moved into the Live Intel hub.
    return RedirectResponse("/operations#geopolitical", status_code=301)


# --------------------------------------------------- GEOCAMS-2026-11-06
# Geopolitical Cameras (owner order 2026-11-06): a public page of
# live, publicly available camera feeds from around the world,
# weighted toward geopolitical hotspots — the Live Intel sibling
# of the geopolitical feed, filed in the nav directly after it.
#
# FEED RAILS (owner's public-content IP rule, 2026-11-02): a feed
# ships ONLY when (a) its provider offers a public embed mechanism
# or clearly permits embedding — in practice the official YouTube
# player for channels that enabled embedding, verified per stream
# via YouTube's oEmbed endpoint (200 = embedding permitted; 401/
# 403 = disabled, feed excluded), and the feratel webtv operator
# player for the Berlin cam; (b) the embed URL was fetched and
# frame-checked on the day of the build (2026-11-06); (c) the
# vantage is public/commercial/official — never a private
# residence. Every card credits its source and links to it.
# EarthCam Network pages and SkylineWebcams live video are NOT
# embeddable by third parties (licence / hosts-only) — EarthCam
# cameras appear only through EarthCam's own YouTube embeds.
# Full verification table + excluded list:
# sentinel-live-deploy/GEOPOLITICAL-CAMERAS-2026-11-06.md.
#
# Fields: id, cat (hotspots|chokepoints|landmarks), name/loc (+ES),
# tz (IANA — the card's live local clock), embed (the exact iframe
# src), provider (credit line), watch (canonical source page),
# poster (YouTube still; None where the provider offers none).
def _yt(vid):
    return "https://www.youtube.com/embed/" + vid


def _yt_watch(vid):
    return "https://www.youtube.com/watch?v=" + vid


def _yt_poster(vid):
    return "https://i.ytimg.com/vi/" + vid + "/hqdefault.jpg"


_GEOCAMS = [
    # ---- Hotspots ----
    {"id": "kyiv-multi", "cat": "hotspots", "featured": True,
     "name": "Kyiv & Ukraine — Multi-City Cameras",
     "name_es": "Kiev y Ucrania — cámaras de varias ciudades",
     "loc": "Kyiv, Ukraine", "loc_es": "Kiev, Ucrania",
     "tz": "Europe/Kyiv", "embed": _yt("e2gC37ILQmk"),
     "provider": "TVL Trzcianka via YouTube",
     "watch": _yt_watch("e2gC37ILQmk"),
     # GEOCAMS-FIX 2026-11-06: the provider's only thumbnail is a
     # plain flag graphic, not a camera still — replaced with an
     # estate-designed stream poster (own graphic, site fonts).
     # GEOCAMS-POLISH 2026-11-06: poster_designed flags the one
     # designed (non-camera) poster in the set, so the card can
     # disclose it in its anatomy — the poster's own label line
     # sits in the crop zone of the card thumb's 16:9 frame.
     "poster": "/static/geocams/kyiv-multi.jpg",
     "poster_designed": True},
    # LAUNCH-CHECKLIST-2026-12-01: "ukraine-live-now" (YouTube
    # nGmDNck8upA) removed — the stream is gone (poster 404,
    # oEmbed refuses); the featured Kyiv multi-city cam above
    # remains. Same removal pattern as GEOCAMS-FIX 2026-11-06.
    {"id": "jerusalem-western-wall", "cat": "hotspots",
     "name": "Western Wall Plaza",
     "name_es": "Plaza del Muro Occidental",
     "loc": "Jerusalem, Israel", "loc_es": "Jerusalén, Israel",
     "tz": "Asia/Jerusalem", "embed": _yt("77akujLn4k8"),
     "provider": "EarthCam via YouTube",
     "watch": _yt_watch("77akujLn4k8"),
     "poster": _yt_poster("77akujLn4k8")},
    {"id": "taipei-xiangshan", "cat": "hotspots",
     "name": "Xiangshan Overlook — Taipei 101",
     "name_es": "Mirador de Xiangshan — Taipei 101",
     "loc": "Taipei, Taiwan", "loc_es": "Taipéi, Taiwán",
     "tz": "Asia/Taipei", "embed": _yt("z_fY1pj1VBw"),
     "provider": "Taipei Travel Live Cam (official) via YouTube",
     "watch": _yt_watch("z_fY1pj1VBw"),
     "poster": _yt_poster("z_fY1pj1VBw")},
    {"id": "seoul-han-river", "cat": "hotspots",
     "name": "Han River — Banpo Bridge",
     "name_es": "Río Han — puente Banpo",
     "loc": "Seoul, South Korea", "loc_es": "Seúl, Corea del Sur",
     "tz": "Asia/Seoul", "embed": _yt("PY-3W9aqatI"),
     "provider": "Seoul Live Cam via YouTube",
     "watch": _yt_watch("PY-3W9aqatI"),
     "poster": _yt_poster("PY-3W9aqatI")},
    # LAUNCH-CHECKLIST-2026-12-01: "yerevan-north-station"
    # (YouTube -Uq9P6xOi6s) removed — the video is gone
    # (poster 404, oEmbed 404). Same removal pattern as
    # GEOCAMS-FIX 2026-11-06.
    {"id": "berlin-brandenburg", "cat": "hotspots",
     "name": "Brandenburg Gate — Pariser Platz",
     "name_es": "Puerta de Brandeburgo — Pariser Platz",
     "loc": "Berlin, Germany", "loc_es": "Berlín, Alemania",
     "tz": "Europe/Berlin",
     "embed": "https://webtv.feratel.com/webtv/?design=v4&cam=3385",
     "provider": "feratel webtv — Hotel Adlon Kempinski camera",
     "watch": "https://webtv.feratel.com/webtv/?design=v4&cam=3385",
     # GEOCAMS-FIX 2026-11-06: self-hosted still captured from the
     # operator's own feratel player poster (provider imagery) —
     # a remote feratel URL would need a CSP img-src widening.
     "poster": "/static/geocams/berlin-brandenburg.jpg"},
    {"id": "london-abbey-road", "cat": "hotspots",
     "name": "Abbey Road Crossing",
     "name_es": "Cruce de Abbey Road",
     "loc": "London, United Kingdom",
     "loc_es": "Londres, Reino Unido",
     "tz": "Europe/London", "embed": _yt("zMCea32gpmg"),
     "provider": "EarthCam via YouTube",
     "watch": _yt_watch("zMCea32gpmg"),
     "poster": _yt_poster("zMCea32gpmg")},
    {"id": "washington-white-house", "cat": "hotspots",
     "name": "White House & Washington Monument",
     "name_es": "Casa Blanca y Monumento a Washington",
     "loc": "Washington, DC, USA",
     "loc_es": "Washington, DC, EE. UU.",
     "tz": "America/New_York", "embed": _yt("5p_KGD4fJZs"),
     "provider": "earthTV via YouTube",
     "watch": _yt_watch("5p_KGD4fJZs"),
     "poster": _yt_poster("5p_KGD4fJZs")},
    # ---- Chokepoints ----
    {"id": "rotterdam-amazonehaven", "cat": "chokepoints",
     "name": "Amazonehaven West — Container Terminal",
     "name_es": "Amazonehaven West — terminal de contenedores",
     "loc": "Port of Rotterdam, Netherlands",
     "loc_es": "Puerto de Róterdam, Países Bajos",
     "tz": "Europe/Amsterdam", "embed": _yt("M09NaBVPjAI"),
     "provider": "Port of Rotterdam (official) via YouTube",
     "watch": _yt_watch("M09NaBVPjAI"),
     "poster": _yt_poster("M09NaBVPjAI")},
    {"id": "rotterdam-nieuwe-waterweg", "cat": "chokepoints",
     "name": "Nieuwe Waterweg — Shipping Channel",
     "name_es": "Nieuwe Waterweg — canal de navegación",
     "loc": "Rotterdam, Netherlands",
     "loc_es": "Róterdam, Países Bajos",
     "tz": "Europe/Amsterdam", "embed": _yt("_KVWehizoNU"),
     "provider": "Port of Rotterdam (official) via YouTube",
     "watch": _yt_watch("_KVWehizoNU"),
     "poster": _yt_poster("_KVWehizoNU")},
    # GEOCAMS-FIX 2026-11-06: the original Singapore Strait
    # (p39VVXzGdwI) and Victoria Harbour (7XT3EY_1NPU) feeds are
    # dead in embeds (rendered-QA finding) and no replacement
    # passed verification — both cards REMOVED, never padded.
    {"id": "hamburg-elbe", "cat": "chokepoints",
     "name": "Port of Hamburg — River Elbe",
     "name_es": "Puerto de Hamburgo — río Elba",
     "loc": "Hamburg, Germany", "loc_es": "Hamburgo, Alemania",
     "tz": "Europe/Berlin",
     "embed": "https://www.youtube.com/embed/live_stream"
              "?channel=UCNNQSsm60OvzlbDu-duyS4A",
     "provider": "Port of Hamburg live via YouTube",
     "watch": "https://www.youtube.com/channel/"
              "UCNNQSsm60OvzlbDu-duyS4A/live",
     # GEOCAMS-FIX 2026-11-06: poster = the channel's current
     # live stream still, resolved from the channel /live page
     # (P1A1b3R3Se4 at fix time; the embed stays channel-form).
     "poster": _yt_poster("P1A1b3R3Se4")},
    # ---- World landmarks ----
    {"id": "nyc-times-square", "cat": "landmarks",
     "name": "Times Square — Duffy Square",
     "name_es": "Times Square — Duffy Square",
     "loc": "New York City, USA",
     "loc_es": "Nueva York, EE. UU.",
     # GEOCAMS-FIX 2026-11-06: EarthCam's own z-jYdOIKcTQ stream
     # is dead in embeds; replaced with AE Signage's fixed 4K
     # camera on the American Eagle billboard over Duffy Square
     # (the operator's own stream, embed-permitted).
     "tz": "America/New_York", "embed": _yt("pv-2pVViNwc"),
     "provider": "AE Signage via YouTube",
     "watch": _yt_watch("pv-2pVViNwc"),
     "poster": _yt_poster("pv-2pVViNwc")},
    {"id": "paris-eiffel", "cat": "landmarks",
     "name": "Eiffel Tower — from Palais d'Iéna",
     "name_es": "Torre Eiffel — desde el Palais d'Iéna",
     "loc": "Paris, France", "loc_es": "París, Francia",
     "tz": "Europe/Paris", "embed": _yt("OzYp4NRZlwQ"),
     "provider": "Palais d'Iéna webcam via YouTube",
     "watch": _yt_watch("OzYp4NRZlwQ"),
     "poster": _yt_poster("OzYp4NRZlwQ")},
    {"id": "venice-grand-canal", "cat": "landmarks",
     "name": "Grand Canal",
     "name_es": "Gran Canal",
     "loc": "Venice, Italy", "loc_es": "Venecia, Italia",
     "tz": "Europe/Rome", "embed": _yt("r8N6IsoIkTk"),
     "provider": "I Love You Venice via YouTube",
     "watch": _yt_watch("r8N6IsoIkTk"),
     "poster": _yt_poster("r8N6IsoIkTk")},
    {"id": "tokyo-shibuya", "cat": "landmarks",
     "name": "Shibuya Scramble Crossing",
     "name_es": "Cruce de Shibuya",
     "loc": "Tokyo, Japan", "loc_es": "Tokio, Japón",
     "tz": "Asia/Tokyo", "embed": _yt("dfVK7ld38Ys"),
     "provider": "FNN Prime Online via YouTube",
     "watch": _yt_watch("dfVK7ld38Ys"),
     "poster": _yt_poster("dfVK7ld38Ys")},
    {"id": "sydney-harbour", "cat": "landmarks",
     "name": "Sydney Harbour",
     "name_es": "Bahía de Sídney",
     "loc": "Sydney, Australia", "loc_es": "Sídney, Australia",
     "tz": "Australia/Sydney", "embed": _yt("5uZa3-RMFos"),
     "provider": "WebcamSydney via YouTube",
     "watch": _yt_watch("5uZa3-RMFos"),
     "poster": _yt_poster("5uZa3-RMFos")},
    {"id": "rio-copacabana", "cat": "landmarks",
     "name": "Copacabana Beach — Posto 6",
     "name_es": "Playa de Copacabana — Posto 6",
     "loc": "Rio de Janeiro, Brazil",
     "loc_es": "Río de Janeiro, Brasil",
     "tz": "America/Sao_Paulo", "embed": _yt("Bz9Hkrk1NcY"),
     "provider": "Homes in Rio via YouTube",
     "watch": _yt_watch("Bz9Hkrk1NcY"),
     "poster": _yt_poster("Bz9Hkrk1NcY")},
    {"id": "niagara-falls", "cat": "landmarks",
     "name": "Niagara Falls — Horseshoe Falls",
     "name_es": "Cataratas del Niágara — Horseshoe Falls",
     "loc": "Niagara Falls, Canada",
     "loc_es": "Niágara, Canadá",
     "tz": "America/Toronto", "embed": _yt("qx7gry390YA"),
     "provider": "EarthCam via YouTube",
     "watch": _yt_watch("qx7gry390YA"),
     "poster": _yt_poster("qx7gry390YA")},
]

_GEOCAM_CATS = [("hotspots", "Hotspots", "Puntos calientes"),
                ("chokepoints", "Chokepoints", "Puntos estratégicos"),
                ("landmarks", "World Landmarks",
                 "Lugares emblemáticos")]


@app.get("/geopolitical-cameras", response_class=HTMLResponse)
async def geopolitical_cameras(request: Request):
    # GEOCAMS-2026-11-06: the cameras page — server-rendered
    # cards (name/location/clock/poster are in the HTML before
    # any JS runs); the players load only on a visitor's click.
    return templates.TemplateResponse(
        request, "geopolitical_cameras.html",
        _ctx(request, cams=_GEOCAMS, cats=_GEOCAM_CATS, lang="en"))


@app.get("/es/camaras-geopoliticas", response_class=HTMLResponse)
async def geopolitical_cameras_es(request: Request):
    # GEOCAMS-2026-11-06: the Spanish twin — same feeds, same
    # verification, Spanish chrome + page copy (base_es.html).
    return templates.TemplateResponse(
        request, "geopolitical_cameras_es.html",
        _ctx(request, cams=_GEOCAMS, cats=_GEOCAM_CATS, lang="es"))


@app.get("/flights", response_class=HTMLResponse)
async def flights_page(request: Request, q: str = ""):
    # ESTATE-SIMPLIFY-2026-11-02: moved into the Live Intel hub
    # (the hub handler runs the same lookup for ?q=).
    from urllib.parse import quote as _q
    target = "/operations" + (("?q=" + _q(q.strip())) if q.strip() else "") + "#flights"
    return RedirectResponse(target, status_code=301)


# --------------------------------- LIVE-INTEL-MARKETS-DEBTCLOCK-2026-11-15
# Owner order 2026-11-15: two new Live Intel pages.
#   /markets       — stock / index / crypto lookup + charts.
#                    MONITORING ONLY: no trading links, no buy or
#                    sell calls to action, anywhere, ever.
#   /us-debt-clock — the US debt clock figure set, built from
#                    official sources only.
#
# DATA SOURCES — verified FROM THE BOX (the real fetch origin)
# on 2026-11-15; the full Phase 0 table is in
# sentinel-live-deploy/LIVE-INTEL-MARKETS-DEBTCLOCK-2026-11-15/
# RECORD.md. Markets: CNBC's public quote service (batch quotes
# + OHLC bars) is the backbone — it serves every major index,
# stocks, ETFs, COMEX gold, WTI crude and EUR/USD keyless from
# the box; Nasdaq's public API provides symbol search and a
# fallback quote/history for stocks and ETFs; Binance's public
# API provides crypto quotes and klines; CoinGecko's free API
# verified as a further crypto fallback (unused unless Binance
# fails). REJECTED after box testing: Yahoo Finance (persistent
# HTTP 429 from the box's address), Stooq (endpoint 404 + a
# JavaScript browser-verification wall), Cboe delayed quotes
# (Cloudflare redirect wall), FRED (unreachable from the box —
# HTTP/2 stream errors and read timeouts), Census API (now
# requires a key). Debt: Treasury Fiscal Data (Debt to the
# Penny daily; Monthly Treasury Statement tables 1 + 9 for the
# fiscal-year finals), the World Bank API (GDP + population,
# annual), the BLS public API (labor force, monthly), the IRS
# Statistics of Income (taxpayer count, static, tax year 2023)
# and the 2026 Social Security / Medicare Trustees Reports
# (unfunded obligations, static). Figures with no honest source
# (all-sector US total debt, household debt — both FRED-only in
# practice) are OMITTED, never estimated into existence.
#
# SSRF DISCIPLINE: every upstream URL is built by this code from
# a fixed allowlisted host + a strictly validated symbol; user
# input is never concatenated into a host or path beyond the
# validated symbol segment. Timeouts are short, response bodies
# are size-capped, redirects are not followed.
#
# CACHING: fetch-on-demand behind an in-process TTL cache —
# there are NO background pollers. Upstream volume is bounded by
# the cache, never by visitor count; a failed refresh serves the
# last good value with its original as-of stamp, and a figure
# with no value at all renders "temporarily unavailable" rather
# than a guess.

_MKT_HOSTS = ("quote.cnbc.com", "ts-api.cnbc.com",
              "api.nasdaq.com", "api.binance.com",
              "api.fiscaldata.treasury.gov", "api.worldbank.org",
              "api.bls.gov")
_MKT_UA = ("Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 "
           "Chrome/120 Safari/537.36")
_INTEL_CACHE = {}
_INTEL_CACHE_LOCK = threading.Lock()


def _intel_cache_get(key):
    """(value, fetched_at) or (None, None). Stale values are
    returned too — the caller decides freshness by TTL."""
    with _INTEL_CACHE_LOCK:
        entry = _INTEL_CACHE.get(key)
    if not entry:
        return None, None
    return entry[1], entry[0]


def _intel_cache_set(key, value):
    with _INTEL_CACHE_LOCK:
        _INTEL_CACHE[key] = (time.time(), value)


async def _intel_fetch_json(url, ttl_key, ttl, cap=8_000_000):
    """Cached JSON GET against an allowlisted host. Returns the
    parsed body, or the last good cached body on failure, or
    None when nothing was ever fetched. Never raises."""
    host = urlparse(url).hostname or ""
    if host not in _MKT_HOSTS:
        return None
    cached, fetched_at = _intel_cache_get(ttl_key)
    if cached is not None and fetched_at is not None and \
            (time.time() - fetched_at) < ttl:
        return cached
    try:
        async with httpx.AsyncClient(
                timeout=httpx.Timeout(12.0), follow_redirects=False,
                headers={"User-Agent": _MKT_UA}) as client:
            resp = await client.get(url)
        if resp.status_code != 200 or len(resp.content) > cap:
            return cached
        data = resp.json()
    except Exception:
        return cached
    _intel_cache_set(ttl_key, data)
    return data


def _mkt_num(raw):
    """Parse an upstream numeric string ('$1,234.56', '-0.40%',
    'UNCH', 'N/A', '') to float or None."""
    if raw is None:
        return None
    if isinstance(raw, (int, float)):
        return float(raw)
    s = str(raw).strip().replace("$", "").replace(",", "")
    s = s.replace("%", "").strip()
    if s in ("", "-", "N/A", "UNCH", "unch", "—"):
        return None
    try:
        return float(s)
    except ValueError:
        return None


def _mkt_fmt(value, decimals=2):
    if value is None:
        return "—"
    return f"{value:,.{decimals}f}"


def _mkt_money(value, decimals=2):
    if value is None:
        return "—"
    return "$" + _mkt_fmt(value, decimals)


# The quick-pick board: the majors, each mapped to the verified
# source symbols that serve it. `cnbc` is the CNBC quote/bars
# symbol; `binance` the USDT pair for crypto; `nasdaq` +
# `nasdaq_class` the Nasdaq fallback (history/info) where one
# exists. Aliases feed the lookup box's local matching.
_MKT_BOARD = [
    {"slug": "SPX", "name": "S&P 500", "kind": "index",
     "cnbc": ".SPX", "aliases": ["s&p", "sp500", "s&p 500", "spx"]},
    {"slug": "DJIA", "name": "Dow Jones Industrial Average",
     "kind": "index", "cnbc": ".DJI", "aliases": ["dow", "djia"]},
    {"slug": "IXIC", "name": "Nasdaq Composite", "kind": "index",
     "cnbc": ".IXIC", "nasdaq": "COMP", "nasdaq_class": "index",
     "aliases": ["nasdaq composite", "ixic"]},
    {"slug": "NDX", "name": "Nasdaq-100", "kind": "index",
     "cnbc": ".NDX", "nasdaq": "NDX", "nasdaq_class": "index",
     "aliases": ["nasdaq 100", "nasdaq-100", "ndx", "qqq index"]},
    {"slug": "RUT", "name": "Russell 2000", "kind": "index",
     "cnbc": ".RUT", "aliases": ["russell", "russell 2000", "rut"]},
    {"slug": "VIX", "name": "Volatility Index (VIX)",
     "kind": "index", "cnbc": ".VIX", "aliases": ["vix",
     "volatility"]},
    {"slug": "GOLD", "name": "Gold (COMEX front month)",
     "kind": "future", "cnbc": "@GC.1", "aliases": ["gold", "gc"]},
    {"slug": "WTI", "name": "WTI Crude Oil (front month)",
     "kind": "future", "cnbc": "@CL.1",
     "aliases": ["oil", "crude", "wti", "cl"]},
    {"slug": "EURUSD", "name": "Euro / US Dollar", "kind": "fx",
     "cnbc": "EUR=", "aliases": ["eur", "eur/usd", "euro"]},
    {"slug": "BTC", "name": "Bitcoin", "kind": "crypto",
     "binance": "BTCUSDT", "cnbc": "BTC=",
     "aliases": ["bitcoin", "btc"]},
    {"slug": "ETH", "name": "Ethereum", "kind": "crypto",
     "binance": "ETHUSDT", "cnbc": "ETH=",
     "aliases": ["ethereum", "eth"]},
]
_MKT_BY_SLUG = {b["slug"]: b for b in _MKT_BOARD}
_MKT_RANGES = ("1D", "5D", "1M", "3M", "6M", "1Y", "5Y")
_MKT_SYMBOL_RE = re.compile(r"^[A-Z0-9]{1,6}([.\-][A-Z0-9]{1,4})?$")


def _mkt_valid_symbol(raw):
    """Strict symbol gate: the ONLY shape of user input that may
    reach an upstream URL. Returns the uppercased symbol or
    None."""
    if not raw:
        return None
    s = str(raw).strip().upper()
    if len(s) > 12 or not _MKT_SYMBOL_RE.match(s):
        return None
    return s


def _mkt_parse_cnbc_quote(q):
    """One CNBC FormattedQuote entry -> the house quote dict, or
    None when the entry is an error/unknown-symbol stub."""
    if not isinstance(q, dict) or q.get("code") != 0:
        return None
    last = _mkt_num(q.get("last"))
    if last is None:
        return None
    return {
        "name": q.get("name") or q.get("shortName") or "",
        "last": last,
        "change": _mkt_num(q.get("change")),
        "change_pct": _mkt_num(q.get("change_pct")),
        "open": _mkt_num(q.get("open")),
        "high": _mkt_num(q.get("high")),
        "low": _mkt_num(q.get("low")),
        "prev_close": _mkt_num(q.get("previous_day_closing")),
        "yr_high": _mkt_num(q.get("yrhiprice")),
        "yr_low": _mkt_num(q.get("yrloprice")),
        "asof": (q.get("last_timedate") or "").strip(),
        "source": "CNBC (delayed)",
    }


async def _mkt_cnbc_quotes(cnbc_symbols):
    """Batch quote fetch. Returns {cnbc_symbol: quote dict}."""
    if not cnbc_symbols:
        return {}
    joined = "|".join(cnbc_symbols)
    url = ("https://quote.cnbc.com/quote-html-webservice/"
           "restQuote/symbolType/symbol?symbols="
           + quote(joined, safe="")
           + "&requestMethod=itv&noform=1&partnerId=2&fund=1"
             "&exthrs=1&output=json")
    data = await _intel_fetch_json(url, "cnbc-q:" + joined, 120)
    out = {}
    try:
        entries = (data or {}).get("FormattedQuoteResult", {}) \
            .get("FormattedQuote", [])
        for q in entries:
            parsed = _mkt_parse_cnbc_quote(q)
            if parsed:
                out[q.get("symbol")] = parsed
    except Exception:
        return {}
    return out


async def _mkt_binance_ticker(pair):
    url = ("https://api.binance.com/api/v3/ticker/24hr?symbol="
           + pair)
    data = await _intel_fetch_json(url, "binance-t:" + pair, 120)
    if not isinstance(data, dict):
        return None
    last = _mkt_num(data.get("lastPrice"))
    if last is None:
        return None
    return {
        "name": "",
        "last": last,
        "change": _mkt_num(data.get("priceChange")),
        "change_pct": _mkt_num(data.get("priceChangePercent")),
        "open": _mkt_num(data.get("openPrice")),
        "high": _mkt_num(data.get("highPrice")),
        "low": _mkt_num(data.get("lowPrice")),
        "prev_close": _mkt_num(data.get("prevClosePrice")),
        "yr_high": None, "yr_low": None,
        "volume": _mkt_num(data.get("volume")),
        "asof": "rolling 24 hours",
        "source": "Binance (real-time)",
    }


async def _mkt_board_rows():
    """The quick-pick board: one row per major, in registry
    order. Missing sources render as unavailable rows, never as
    invented numbers."""
    cnbc_syms = [b["cnbc"] for b in _MKT_BOARD if b.get("cnbc")
                 and b["kind"] != "crypto"]
    quotes = await _mkt_cnbc_quotes(cnbc_syms)
    rows = []
    for b in _MKT_BOARD:
        row = {"slug": b["slug"], "name": b["name"],
               "kind": b["kind"], "quote": None}
        if b["kind"] == "crypto":
            row["quote"] = await _mkt_binance_ticker(b["binance"])
        else:
            row["quote"] = quotes.get(b["cnbc"])
        rows.append(row)
    return rows


async def _mkt_search(query):
    """Lookup: local board matches first, then Nasdaq's public
    autocomplete for stocks/ETFs. Returns result dicts with
    slug/name/detail. Never raises."""
    q = (query or "").strip()
    results = []
    if not q:
        return results
    ql = q.lower()
    for b in _MKT_BOARD:
        hay = [b["slug"].lower(), b["name"].lower()] + b["aliases"]
        if ql in hay or any(ql in h for h in hay):
            results.append({"slug": b["slug"], "name": b["name"],
                            "detail": "Index / board major"
                            if b["kind"] == "index" else
                            b["kind"].capitalize()})
    url = ("https://api.nasdaq.com/api/autocomplete/slookup/10"
           "?search=" + quote(q, safe=""))
    data = await _intel_fetch_json(url, "nasdaq-search:" + ql, 300)
    seen = {r["slug"] for r in results}
    try:
        for entry in (data or {}).get("data") or []:
            sym = _mkt_valid_symbol(entry.get("symbol") or "")
            asset = (entry.get("asset") or "").upper()
            if not sym or sym in seen or asset not in (
                    "STOCKS", "ETF"):
                continue
            seen.add(sym)
            results.append({
                "slug": sym,
                "name": entry.get("name") or sym,
                "detail": (entry.get("exchange") or "")
                + (" · ETF" if asset == "ETF" else " · Stock")})
            if len(results) >= 12:
                break
    except Exception:
        pass
    return results


def _mkt_cnbc_bars_url(symbol, interval, start, end):
    fmt = "%Y%m%d%H%M%S"
    return ("https://ts-api.cnbc.com/harmony/app/bars/"
            + quote(symbol, safe="")
            + "/" + interval + "/"
            + start.strftime(fmt) + "/" + end.strftime(fmt)
            + "/adjusted/EST5EDT.json")


def _mkt_parse_cnbc_bars(data):
    """CNBC bars -> [(label, close)] in chronological order.
    Labels keep the source's own tradeTime (exchange-local)."""
    points = []
    try:
        bars = (data or {}).get("barData", {}).get("priceBars", [])
        for b in bars:
            close = _mkt_num(b.get("close"))
            if close is None:
                continue
            points.append((str(b.get("tradeTime") or ""), close))
    except Exception:
        return []
    points.sort(key=lambda p: p[0])
    return points


def _mkt_trim_days(points, days):
    """Keep only the most recent `days` distinct trading dates
    (labels begin with yyyyMMdd)."""
    dates = []
    for label, _ in points:
        d = label[:8]
        if d not in dates:
            dates.append(d)
    keep = set(dates[-days:])
    return [p for p in points if p[0][:8] in keep]


async def _mkt_cnbc_bars(symbol, range_key):
    now = datetime.now(timezone.utc)
    day = timedelta(days=1)
    if range_key == "1D":
        interval, start, end, trim = "5M", now - 3 * day, \
            now + day, 1
    elif range_key == "5D":
        interval, start, end, trim = "30M", now - 9 * day, \
            now + day, 5
    elif range_key == "1M":
        interval, start, end, trim = "1D", now - 35 * day, \
            now + day, None
    elif range_key == "3M":
        interval, start, end, trim = "1D", now - 100 * day, \
            now + day, None
    elif range_key == "6M":
        interval, start, end, trim = "1D", now - 200 * day, \
            now + day, None
    elif range_key == "1Y":
        interval, start, end, trim = "1D", now - 380 * day, \
            now + day, None
    else:  # 5Y — weekly bars keep the payload sane
        interval, start, end, trim = "1W", now - 1900 * day, \
            now + day, None
    url = _mkt_cnbc_bars_url(symbol, interval, start, end)
    ttl = 300 if range_key in ("1D", "5D") else 3600
    data = await _intel_fetch_json(
        url, "cnbc-bars:" + symbol + ":" + range_key, ttl)
    points = _mkt_parse_cnbc_bars(data)
    if trim:
        points = _mkt_trim_days(points, trim)
    return points


async def _mkt_binance_bars(pair, range_key):
    spec = {"1D": ("5m", 288), "5D": ("30m", 240),
            "1M": ("1d", 30), "3M": ("1d", 90),
            "6M": ("1d", 180), "1Y": ("1d", 365),
            "5Y": ("1w", 260)}.get(range_key, ("1d", 90))
    url = ("https://api.binance.com/api/v3/klines?symbol=" + pair
           + "&interval=" + spec[0] + "&limit=" + str(spec[1]))
    ttl = 300 if range_key in ("1D", "5D") else 3600
    data = await _intel_fetch_json(
        url, "binance-bars:" + pair + ":" + range_key, ttl)
    points = []
    try:
        for k in data or []:
            close = _mkt_num(k[4])
            if close is None:
                continue
            ts = datetime.fromtimestamp(
                int(k[6]) / 1000, tz=timezone.utc)
            points.append((ts.strftime("%Y%m%d%H%M%S"), close))
    except Exception:
        return []
    return points


async def _mkt_nasdaq_info(symbol, asset_class):
    url = ("https://api.nasdaq.com/api/quote/" + symbol
           + "/info?assetclass=" + asset_class)
    data = await _intel_fetch_json(
        url, "nasdaq-info:" + asset_class + ":" + symbol, 300)
    try:
        d = (data or {}).get("data")
        if not d:
            return None
        p = d.get("primaryData") or {}
        last = _mkt_num(p.get("lastSalePrice"))
        if last is None:
            return None
        return {
            "name": d.get("companyName") or symbol,
            "last": last,
            "change": _mkt_num(p.get("netChange")),
            "change_pct": _mkt_num(p.get("percentageChange")),
            "open": None, "high": None, "low": None,
            "prev_close": None, "yr_high": None, "yr_low": None,
            "volume": _mkt_num(p.get("volume")),
            "asof": (p.get("lastTradeTimestamp") or "").strip(),
            "source": "Nasdaq (delayed)",
        }
    except Exception:
        return None


async def _mkt_nasdaq_history(symbol, asset_class, range_key):
    """Daily closes from Nasdaq's historical endpoint — the
    fallback chart for stocks/ETFs and the COMP/NDX indices."""
    days = {"1M": 35, "3M": 100, "6M": 200, "1Y": 380,
            "5Y": 1900}.get(range_key)
    if days is None:
        return []
    now = datetime.now(timezone.utc)
    url = ("https://api.nasdaq.com/api/quote/" + symbol
           + "/historical?assetclass=" + asset_class
           + "&fromdate=" + (now - timedelta(days=days))
           .strftime("%Y-%m-%d")
           + "&todate=" + now.strftime("%Y-%m-%d")
           + "&limit=9999")
    data = await _intel_fetch_json(
        url, "nasdaq-hist:" + asset_class + ":" + symbol + ":"
        + range_key, 3600)
    points = []
    try:
        rows = ((data or {}).get("data") or {}) \
            .get("tradesTable", {}).get("rows", [])
        for r in rows:
            close = _mkt_num(r.get("close"))
            if close is None:
                continue
            dt = datetime.strptime(r["date"], "%m/%d/%Y")
            points.append((dt.strftime("%Y%m%d000000"), close))
    except Exception:
        return []
    points.sort(key=lambda p: p[0])
    return points


async def _mkt_nasdaq_intraday(symbol, asset_class):
    url = ("https://api.nasdaq.com/api/quote/" + symbol
           + "/chart?assetclass=" + asset_class)
    data = await _intel_fetch_json(
        url, "nasdaq-chart:" + asset_class + ":" + symbol, 300)
    points = []
    try:
        chart = ((data or {}).get("data") or {}).get("chart") or []
        for pt in chart:
            y = pt.get("y")
            if y is None:
                continue
            ts = datetime.fromtimestamp(
                int(pt["x"]) / 1000, tz=timezone.utc)
            points.append((ts.strftime("%Y%m%d%H%M%S"), float(y)))
    except Exception:
        return []
    return points


def _mkt_svg(points, prev_close=None, money=True, decimals=2):
    """Render the estate SVG line/area chart for [(label, value)]
    points. Pure function — fixture-testable. Up moves are
    green; down moves use the estate's warm amber (the design
    language's muted warm neutral) with the direction carried by
    the arrow markers in the surrounding copy as well, so color
    is never the only signal."""
    if len(points) < 2:
        return ""
    values = [v for _, v in points]
    lo, hi = min(values), max(values)
    if prev_close is not None:
        lo, hi = min(lo, prev_close), max(hi, prev_close)
    span = hi - lo
    pad = span * 0.06 if span > 0 else max(abs(hi) * 0.01, 1.0)
    lo -= pad
    hi += pad
    span = hi - lo
    width, height = 960, 300
    left, right, top, bottom = 8, 86, 14, 26
    iw, ih = width - left - right, height - top - bottom

    def x_at(i):
        return left + iw * i / (len(points) - 1)

    def y_at(v):
        return top + ih * (1 - (v - lo) / span)

    coords = [(x_at(i), y_at(v)) for i, (_, v) in
              enumerate(points)]
    line = "M" + " L".join(f"{x:.1f},{y:.1f}" for x, y in coords)
    area = (line + f" L{coords[-1][0]:.1f},{top + ih:.1f}"
            f" L{coords[0][0]:.1f},{top + ih:.1f} Z")
    up = values[-1] >= values[0]
    tone = "up" if up else "down"
    fmt = (lambda v: _mkt_money(v, decimals)) if money \
        else (lambda v: _mkt_fmt(v, decimals))

    def label_of(lbl):
        if len(lbl) >= 8 and lbl[:8].isdigit():
            base = lbl[4:6] + "/" + lbl[6:8]
            if len(lbl) >= 12 and lbl[8:12] != "0000":
                return base + " " + lbl[8:10] + ":" + lbl[10:12]
            return base + "/" + lbl[2:4]
        return lbl

    parts = [
        f'<svg class="mkt-chart" viewBox="0 0 {width} {height}" '
        f'role="img" aria-label="Price chart">',
        f'<path class="mkt-area mkt-area-{tone}" d="{area}"/>',
    ]
    if prev_close is not None and lo < prev_close < hi:
        y = y_at(prev_close)
        parts.append(
            f'<line class="mkt-base" x1="{left}" y1="{y:.1f}" '
            f'x2="{left + iw}" y2="{y:.1f}"/>')
        parts.append(
            f'<text class="mkt-ax" x="{left + iw + 6}" '
            f'y="{y + 3:.1f}">prev {fmt(prev_close)}</text>')
    parts.append(f'<path class="mkt-line mkt-line-{tone}" '
                 f'd="{line}"/>')
    parts.append(
        f'<text class="mkt-ax" x="{left + iw + 6}" '
        f'y="{y_at(hi - pad) + 3:.1f}">{fmt(hi - pad)}</text>')
    parts.append(
        f'<text class="mkt-ax" x="{left + iw + 6}" '
        f'y="{y_at(lo + pad) + 3:.1f}">{fmt(lo + pad)}</text>')
    parts.append(
        f'<text class="mkt-ax" x="{left}" '
        f'y="{height - 6}">{label_of(points[0][0])}</text>')
    parts.append(
        f'<text class="mkt-ax" text-anchor="end" '
        f'x="{left + iw}" y="{height - 6}">'
        f'{label_of(points[-1][0])}</text>')
    parts.append("</svg>")
    return "".join(parts)


def _mkt_range_bar(low, high, current):
    """A small SVG day/52-week range bar with the current value
    marked — drawn with attributes, no inline styles."""
    if low is None or high is None or current is None \
            or high <= low:
        return ""
    frac = (current - low) / (high - low)
    frac = max(0.0, min(1.0, frac))
    x = 6 + frac * 288
    return (
        '<svg class="mkt-rangebar" viewBox="0 0 300 14" '
        'aria-hidden="true">'
        '<rect class="mkt-rb-track" x="6" y="5" width="288" '
        'height="4" rx="2"/>'
        f'<circle class="mkt-rb-dot" cx="{x:.0f}" cy="7" r="5"/>'
        "</svg>")


async def _mkt_detail(slug, range_key):
    """Assemble one instrument's detail view. Returns a dict or
    None when the symbol resolves nowhere."""
    reg = _MKT_BY_SLUG.get(slug)
    quote = None
    chart = []
    chart_note = ""
    name = ""
    kind = ""
    if reg:
        name, kind = reg["name"], reg["kind"]
        if reg["kind"] == "crypto":
            quote = await _mkt_binance_ticker(reg["binance"])
            chart = await _mkt_binance_bars(
                reg["binance"], range_key)
        else:
            quotes = await _mkt_cnbc_quotes([reg["cnbc"]])
            quote = quotes.get(reg["cnbc"])
            chart = await _mkt_cnbc_bars(reg["cnbc"], range_key)
            if not chart and reg.get("nasdaq"):
                if range_key == "1D":
                    chart = await _mkt_nasdaq_intraday(
                        reg["nasdaq"], reg["nasdaq_class"])
                else:
                    chart = await _mkt_nasdaq_history(
                        reg["nasdaq"], reg["nasdaq_class"],
                        range_key)
        if quote and not quote.get("name"):
            quote["name"] = name
    else:
        symbol = _mkt_valid_symbol(slug)
        if not symbol:
            return None
        kind = "equity"
        quotes = await _mkt_cnbc_quotes([symbol])
        quote = quotes.get(symbol)
        asset_class = None
        if quote is None:
            for ac in ("stocks", "etf"):
                quote = await _mkt_nasdaq_info(symbol, ac)
                if quote:
                    asset_class = ac
                    break
        chart = await _mkt_cnbc_bars(symbol, range_key)
        if not chart:
            ac = asset_class
            if ac is None:
                # Nasdaq knows most US listings; try both classes
                # for the chart fallback.
                for cand in ("stocks", "etf"):
                    pts = await (_mkt_nasdaq_intraday(symbol, cand)
                                 if range_key == "1D" else
                                 _mkt_nasdaq_history(
                                     symbol, cand, range_key))
                    if pts:
                        chart, ac = pts, cand
                        break
            elif range_key == "1D":
                chart = await _mkt_nasdaq_intraday(symbol, ac)
            else:
                chart = await _mkt_nasdaq_history(
                    symbol, ac, range_key)
        if quote is None and not chart:
            return None
        name = (quote or {}).get("name") or symbol
        if quote and asset_class == "etf":
            kind = "etf"
    if quote is None:
        return {"slug": slug, "name": name or slug, "kind": kind,
                "quote": None, "chart": chart, "range": range_key,
                "chart_note": chart_note, "svg": "", "decimals": 2,
                "range_bar_day": "", "range_bar_yr": ""}
    # Volume for equities: CNBC's quote carries none, so top it
    # up from Nasdaq when the instrument is a stock/ETF.
    if quote.get("volume") is None and reg is None:
        symbol = _mkt_valid_symbol(slug)
        if symbol:
            for ac in ("stocks", "etf"):
                info = await _mkt_nasdaq_info(symbol, ac)
                if info and info.get("volume") is not None:
                    quote["volume"] = info["volume"]
                    break
    decimals = 4 if kind == "fx" else 2
    svg = _mkt_svg(chart, prev_close=quote.get("prev_close")
                   if range_key == "1D" else None,
                   decimals=decimals)
    if not chart:
        chart_note = ("No chart history is available from our "
                      "data sources for this instrument right "
                      "now; the quote data above is current.")
    return {"slug": slug, "name": name, "kind": kind,
            "quote": quote, "chart": chart, "range": range_key,
            "svg": svg, "chart_note": chart_note,
            "decimals": decimals,
            "range_bar_day": _mkt_range_bar(
                quote.get("low"), quote.get("high"),
                quote.get("last")),
            "range_bar_yr": _mkt_range_bar(
                quote.get("yr_low"), quote.get("yr_high"),
                quote.get("last"))}


@app.get("/markets", response_class=HTMLResponse)
async def markets_page(request: Request, q: str = ""):
    # LIVE-INTEL-MARKETS-2026-11-15: the Markets monitor —
    # quick-pick board of majors + a lookup box. Monitoring
    # only; there is deliberately no trading affordance.
    results = []
    if q.strip():
        rate_limit(request, max_hits=30, window=600)
        results = await _mkt_search(q.strip())
    rows = await _mkt_board_rows()
    return templates.TemplateResponse(
        request, "markets.html",
        _ctx(request, board=rows, q=q, results=results,
             searched=bool(q.strip())))


@app.get("/markets/{slug}", response_class=HTMLResponse)
async def market_detail_page(request: Request, slug: str,
                             range: str = "1M"):
    # LIVE-INTEL-MARKETS-2026-11-15: one instrument's detail —
    # quote, day + 52-week ranges, range-switchable chart.
    rate_limit(request, max_hits=90, window=600)
    range_key = range.upper() if range.upper() in _MKT_RANGES \
        else "1M"
    slug_up = (slug or "").strip().upper()
    if slug_up not in _MKT_BY_SLUG and \
            not _mkt_valid_symbol(slug_up):
        return templates.TemplateResponse(
            request, "market_detail.html",
            _ctx(request, detail=None, bad_symbol=slug),
            status_code=404)
    detail = await _mkt_detail(slug_up, range_key)
    if detail is None:
        return templates.TemplateResponse(
            request, "market_detail.html",
            _ctx(request, detail=None, bad_symbol=slug),
            status_code=404)
    return templates.TemplateResponse(
        request, "market_detail.html",
        _ctx(request, detail=detail, ranges=_MKT_RANGES))


# ------------------------------------------------ US DEBT CLOCK
# Figure set mirrors the public US Debt Clock's principal
# figures, but every number here comes from an official source
# (see the module note above) and carries its source + as-of.
# Ticking counters: the server supplies a base value + a
# per-second rate; the page's own small script advances them.
# Rates are DERIVED, never invented: the debt rate is the actual
# change in Debt to the Penny over the fetched window; the
# revenue/spending/deficit rates spread the final fiscal-year
# totals evenly across the year (the same modeling the real
# clock discloses); per-person rates divide the debt rate.
_DC_TAXPAYERS = 153_076_443  # IRS SOI, tax year 2023 returns
_DC_TAXPAYERS_ASOF = "IRS Statistics of Income, tax year 2023"
_DC_TRUSTEES = {
    "ss_unfunded": 29.3e12,
    "ss_note": "Social Security (OASDI) 75-year unfunded "
               "obligation, present value",
    "hi_unfunded": 4.2e12,
    "hi_note": "Medicare Part A (HI) 75-year unfunded "
               "obligation, present value",
    "asof": "2026 Trustees Reports (released June 9, 2026)",
    "depletion": "Trust funds: Social Security combined (OASDI) "
                 "reserves deplete in 2034 (83% of benefits "
                 "payable); OASI alone in late 2032 (78%); "
                 "Medicare Part A in 2033 (89%).",
}
_FISCAL = "https://api.fiscaldata.treasury.gov/services/api/" \
          "fiscal_service"


async def _dc_debt():
    """Debt to the Penny: latest total + the per-second rate
    from the change across the fetched window (~8 weeks)."""
    url = (_FISCAL + "/v2/accounting/od/debt_to_penny"
           "?sort=-record_date&page[size]=40&format=json")
    data = await _intel_fetch_json(url, "dc-debt", 6 * 3600)
    try:
        rows = (data or {}).get("data") or []
        if len(rows) < 2:
            return None
        latest = rows[0]
        oldest = rows[-1]
        total = float(latest["tot_pub_debt_out_amt"])
        old_total = float(oldest["tot_pub_debt_out_amt"])
        d0 = datetime.strptime(oldest["record_date"], "%Y-%m-%d")
        d1 = datetime.strptime(latest["record_date"], "%Y-%m-%d")
        seconds = max((d1 - d0).total_seconds(), 1.0)
        return {"total": total, "held_public": float(
                    latest["debt_held_public_amt"]),
                "intragov": float(latest["intragov_hold_amt"]),
                "asof": latest["record_date"],
                "rate": (total - old_total) / seconds,
                "window_days": round(seconds / 86400)}
    except Exception:
        return None


def _dc_mts_pick(rows, fy):
    """From MTS rows of one September statement, pick the
    'Year-to-Date' summary row of fiscal year `fy` by walking
    each row's parent chain to its section header ('FY 2026').
    Pure — fixture-testable."""
    by_id = {r.get("classification_id"): r for r in rows}

    def section_desc(row):
        seen = set()
        cur = row
        while cur is not None:
            desc = (cur.get("classification_desc") or "").strip()
            if desc.startswith("FY "):
                return desc
            pid = cur.get("parent_id")
            if pid in seen or pid not in by_id:
                return ""
            seen.add(pid)
            cur = by_id[pid]
        return ""

    for r in rows:
        if (r.get("classification_desc") or "").strip() == \
                "Year-to-Date" and section_desc(r) == f"FY {fy}":
            return r
    return None


def _dc_mts_functions(rows, fy):
    """The largest budget-function rows from MTS table 9.
    Table 9 is fetched filtered to ONE statement date, so its
    rows carry exactly one fiscal year (the FYTD column at a
    September statement is the full year — its Net Outlays
    Total row cross-checks table 1's Year-to-Date outlays to
    the cent). Function rows carry record_type_cd 'F' and
    parent to the 'Net Outlays' section row. Pure —
    fixture-testable."""
    wanted = ("Social Security", "Medicare", "Health",
              "National Defense", "Net Interest",
              "Income Security")
    out = []
    for r in rows:
        desc = (r.get("classification_desc") or "").strip()
        if desc in wanted and r.get("record_type_cd") == "F":
            amt = _mkt_num(r.get("current_fytd_rcpt_outly_amt"))
            if amt is not None:
                out.append({"name": desc, "amount": amt})
    out.sort(key=lambda x: -x["amount"])
    return out


async def _dc_mts():
    """Latest COMPLETE fiscal year (the most recent September
    statement): revenue, outlays, deficit + largest items."""
    base = _FISCAL + "/v1/accounting/mts/"
    t1 = await _intel_fetch_json(
        base + "mts_table_1?filter=record_calendar_month:eq:09"
        "&sort=-record_date&page[size]=120&format=json",
        "dc-mts-t1", 24 * 3600)
    try:
        rows = (t1 or {}).get("data") or []
        dates = sorted({r["record_date"] for r in rows},
                       reverse=True)
        if not dates:
            return None
        date = dates[0]
        fy = int(date[:4])
        rows_d = [r for r in rows if r["record_date"] == date]
        ytd = _dc_mts_pick(rows_d, fy)
        if ytd is None:
            return None
        revenue = _mkt_num(ytd.get("current_month_gross_rcpt_amt"))
        outlays = _mkt_num(ytd.get("current_month_gross_outly_amt"))
        deficit = _mkt_num(ytd.get("current_month_dfct_sur_amt"))
        if revenue is None or outlays is None:
            return None
        if deficit is None:
            deficit = outlays - revenue
    except Exception:
        return None
    t9 = await _intel_fetch_json(
        base + "mts_table_9?filter=record_date:eq:" + date
        + "&page[size]=200&format=json", "dc-mts-t9:" + date,
        24 * 3600)
    functions = []
    try:
        functions = _dc_mts_functions(
            (t9 or {}).get("data") or [], fy)
    except Exception:
        functions = []
    return {"fy": fy, "asof": date, "revenue": revenue,
            "outlays": outlays, "deficit": abs(deficit),
            "functions": functions}


async def _dc_worldbank(indicator, key):
    url = ("https://api.worldbank.org/v2/country/USA/indicator/"
           + indicator + "?format=json&per_page=8")
    data = await _intel_fetch_json(url, "dc-wb:" + key,
                                   24 * 3600)
    try:
        series = (data or [{}, []])[1] or []
        for entry in series:
            if entry.get("value") is not None:
                return {"value": float(entry["value"]),
                        "year": entry.get("date")}
    except Exception:
        pass
    return None


async def _dc_bls(series_id, key):
    url = ("https://api.bls.gov/publicAPI/v2/timeseries/data/"
           + series_id + "?latest=true")
    data = await _intel_fetch_json(url, "dc-bls:" + key,
                                   24 * 3600)
    try:
        rows = data["Results"]["series"][0]["data"]
        if rows:
            r = rows[0]
            return {"value": float(r["value"]),
                    "period": (r.get("periodName") or "") + " "
                    + str(r.get("year") or "")}
    except Exception:
        pass
    return None


def _dc_figure(label, value, rate=None, decimals=0, source="",
               asof="", note=""):
    return {"label": label, "value": value, "rate": rate,
            "decimals": decimals, "source": source,
            "asof": asof, "note": note}


async def _dc_snapshot():
    """Assemble the whole clock. Every figure independently
    sourced; a failed source omits its figures, never fakes
    them. Pure math lives here so tests can pin it: per-citizen
    = debt / population, per-taxpayer = debt / taxpayers,
    debt-to-GDP = debt / GDP."""
    debt = await _dc_debt()
    mts = await _dc_mts()
    gdp = await _dc_worldbank("NY.GDP.MKTP.CD", "gdp")
    pop = await _dc_worldbank("SP.POP.TOTL", "pop")
    labor = await _dc_bls("LNS11000000", "labor-force")
    employed = await _dc_bls("LNS12000000", "employed")
    unemployed = await _dc_bls("LNS13000000", "unemployed")
    urate = await _dc_bls("LNS14000000", "urate")
    snap = {"figures": [], "functions": [],
            "unavailable": [], "generated": _utcnow()}
    sec_year = 365.0 * 86400.0
    if debt:
        snap["figures"].append(_dc_figure(
            "US National Debt", debt["total"], rate=debt["rate"],
            source="US Treasury, Debt to the Penny",
            asof=debt["asof"],
            note="Total public debt outstanding. Ticks at the "
                 "average pace of the %d days ending %s."
                 % (debt["window_days"], debt["asof"])))
        snap["figures"].append(_dc_figure(
            "Debt Held by the Public", debt["held_public"],
            source="US Treasury, Debt to the Penny",
            asof=debt["asof"]))
        snap["figures"].append(_dc_figure(
            "Intragovernmental Debt", debt["intragov"],
            source="US Treasury, Debt to the Penny",
            asof=debt["asof"]))
        if pop:
            snap["figures"].append(_dc_figure(
                "Debt per Citizen", debt["total"] / pop["value"],
                rate=debt["rate"] / pop["value"], decimals=2,
                source="Debt to the Penny / World Bank",
                asof="population %s" % pop["year"]))
        snap["figures"].append(_dc_figure(
            "Debt per Taxpayer",
            debt["total"] / _DC_TAXPAYERS,
            rate=debt["rate"] / _DC_TAXPAYERS, decimals=2,
            source="Debt to the Penny / IRS SOI",
            asof=_DC_TAXPAYERS_ASOF))
        if gdp:
            snap["debt_gdp"] = debt["total"] / gdp["value"] * 100
            snap["gdp"] = gdp
    else:
        snap["unavailable"].append("National debt (US Treasury)")
    if mts:
        snap["figures"].append(_dc_figure(
            "Federal Revenue", mts["revenue"],
            rate=mts["revenue"] / sec_year,
            source="US Treasury, Monthly Treasury Statement",
            asof="FY%d final (year ended %s)"
                 % (mts["fy"], mts["asof"]),
            note="Receipts for the latest complete fiscal "
                 "year; the counter spreads the annual total "
                 "evenly across the year."))
        snap["figures"].append(_dc_figure(
            "Federal Spending", mts["outlays"],
            rate=mts["outlays"] / sec_year,
            source="US Treasury, Monthly Treasury Statement",
            asof="FY%d final (year ended %s)"
                 % (mts["fy"], mts["asof"]),
            note="Outlays for the latest complete fiscal year; "
                 "spread evenly for display."))
        snap["figures"].append(_dc_figure(
            "Federal Deficit", mts["deficit"],
            rate=mts["deficit"] / sec_year,
            source="US Treasury, Monthly Treasury Statement",
            asof="FY%d final (year ended %s)"
                 % (mts["fy"], mts["asof"]),
            note="The FY%d shortfall of receipts against "
                 "outlays." % mts["fy"]))
        snap["functions"] = mts["functions"]
        snap["functions_fy"] = mts["fy"]
    else:
        snap["unavailable"].append(
            "Federal revenue / spending / deficit (US Treasury)")
    if pop:
        snap["population"] = pop
    if labor and employed and unemployed and urate:
        snap["labor"] = {
            "force": labor["value"] * 1000,
            "employed": employed["value"] * 1000,
            "unemployed": unemployed["value"] * 1000,
            "rate": urate["value"], "asof": labor["period"]}
    snap["trustees"] = _DC_TRUSTEES
    return snap


@app.get("/us-debt-clock", response_class=HTMLResponse)
async def us_debt_clock_page(request: Request):
    # LIVE-INTEL-DEBTCLOCK-2026-11-15: the debt clock — official
    # figures, labeled with source + as-of, ticking only where a
    # derived rate honestly exists.
    snap = await _dc_snapshot()
    return templates.TemplateResponse(
        request, "debt_clock.html", _ctx(request, snap=snap))



@app.get("/news", response_class=HTMLResponse)
async def news_page(request: Request):
    # BH-2026-10-23 (H-1): the news hub + daily briefing are owner
    # surfaces. This gate used to exist ONLY as a Cloudflare Access
    # rule at the edge — the app itself served the page to anyone who
    # reached it. Enforce in-app, same key as /admin; the edge rule
    # stays as a second layer, not the only one.
    require_admin(request)
    return templates.TemplateResponse(request, "news.html", _ctx(
        request, news=store["news"], briefing=store["briefing"]))


@app.get("/admin", response_class=HTMLResponse)
async def admin_page(request: Request):
    require_admin(request)
    return templates.TemplateResponse(request, "admin.html", _ctx(request))


@app.get("/health")
async def health(request: Request):
    # BH-2026-10-23 (H-1): feed states + precise uptime are operational
    # detail, not public information — same in-app gate as /admin.
    # Loopback callers (on-box checks) still pass via the localhost
    # rule inside require_admin.
    require_admin(request)
    now = datetime.now(timezone.utc)
    return {"ok": True, "time": now.isoformat(timespec="seconds"), "frozen": FROZEN,
            "uptime_seconds": int((now - STARTED_AT).total_seconds()) if STARTED_AT else None,
            # cyber_defcon / geo_defcon are dict-or-None store
            # entries (DEFCON-RESHAPE-2026-10-27), not feed dicts —
            # only dict stores report here.
            "feeds": {k: {"updated": v.get("updated"), "status": v.get("status")}
                      for k, v in store.items()
                      if k != "briefing" and isinstance(v, dict)}}


@app.get("/status", response_class=HTMLResponse)
async def status_page(request: Request):
    # BH-2026-10-23 (H-1): exact start time + uptime + feed states are
    # operational detail — in-app gate, as with /news and /health.
    require_admin(request)
    now = datetime.now(timezone.utc)
    uptime = int((now - STARTED_AT).total_seconds()) if STARTED_AT else 0
    feeds = []
    for k, v in store.items():
        if k == "briefing" or not isinstance(v, dict):
            continue
        feeds.append({"name": k, "updated": v.get("updated"),
                      "status": v.get("status", "unknown")})
    return templates.TemplateResponse(request, "status.html", _ctx(
        request, uptime=uptime,
        started=STARTED_AT.isoformat(timespec="seconds") if STARTED_AT else None,
        feeds=feeds))


# ------------------------------------------------------------------ live-data JSON
@app.get("/api/pulse")
async def api_pulse():
    # ROUND3-2026-10-31 (item 1): the live pulse band's read
    # endpoint — ONLY the sanitized fields _pulse_data() builds
    # (DEFCON level + constant name, newest published headline,
    # newest KC scam alert, whitelisted overall status). No raw
    # store content, no monitor internals. An empty dict means
    # every source is empty and the band hides.
    return JSONResponse(_pulse_data() or {})


@app.get("/api/threat-data")
async def api_threat():
    return JSONResponse(store["threat"])


@app.get("/api/geo-data")
async def api_geo():
    return JSONResponse(store["geo"])


@app.get("/api/internet-weather")
async def api_internet_weather():
    return JSONResponse(store["weather"])


@app.get("/api/cyber-defcon")
async def api_cyber_defcon():
    # DEFCON-RESHAPE-2026-10-27: the current Cyber DEFCON plus
    # its history; until the first compute lands, an honest
    # pending shape (defcon null) instead of a fabricated level.
    # (The old /api/threat-level route is removed by this reshape.)
    current = _get_cyber_defcon()
    history = _get_cyber_history()
    if not current:
        return JSONResponse({"defcon": None, "pending": True,
                             "stale": False,
                             "history": history})
    out = dict(current)
    out["history"] = history
    out["pending"] = False
    # SWEEP9 (S6A-H1): the F-M1 staleness flag, carried end-to-end —
    # defcon.js renders the "last computed … — treat as out of date"
    # wording from this field instead of an unconditional "updated".
    out["stale"] = _defcon_stale(current)
    return JSONResponse(out)


@app.get("/api/geo-defcon")
async def api_geo_defcon():
    # DEFCON-RESHAPE-2026-10-27: the geopolitical DEFCON estimate
    # — current (with pressure, families, elevated set, flags,
    # inputs incl. per-family raw counts, clock + GDELT status),
    # the pending (inertia) state, history, and the change log.
    # Until the first compute lands, defcon is null — no invented
    # estimate.
    current = _get_geo_defcon()
    history = _get_geo_history()
    changes = _get_geo_changes()
    pending = _get_geo_pending()
    if not current:
        return JSONResponse({"defcon": None, "pending": pending,
                             "stale": False,
                             "awaiting_first": True,
                             "history": history,
                             "changes": changes})
    out = dict(current)
    out["history"] = history
    out["changes"] = changes
    out["pending"] = pending
    # SWEEP9 (S6A-H1): same end-to-end staleness field as cyber.
    out["stale"] = _defcon_stale(current)
    return JSONResponse(out)


_LIVE_DEFAULT_CENTER = (39.1, -94.6)  # Kansas City — the tracker's home view


@app.get("/api/live-flights")
async def api_live_flights(request: Request, lat: float = None,
                           lon: float = None, dist: int = None):
    # LF-2026-10-25: live aircraft positions (community ADS-B via
    # adsb.lol, ODbL) for the Flight Tracker map. Public like the
    # other read APIs, but capped harder than the form endpoints:
    # the frontend polls every 15s per open tab, so the per-IP bucket
    # allows a few concurrent tabs plus pan/zoom refetches — while
    # feeds.fetch_live_flights guarantees visitor count can never
    # multiply upstream calls (server cache + one global upstream
    # gate), so this endpoint is cheap to serve at any audience.
    rate_limit(request, max_hits=300, window=600)
    if lat is None:
        lat = _LIVE_DEFAULT_CENTER[0]
    if lon is None:
        lon = _LIVE_DEFAULT_CENTER[1]
    if dist is None:
        dist = feeds.LIVE_DEFAULT_DIST
    if not (-90.0 <= lat <= 90.0) or not (-180.0 <= lon <= 180.0):
        raise HTTPException(400, "lat/lon out of range.")
    dist = max(1, min(int(dist), feeds.LIVE_MAX_DIST))
    timeout = config["feeds"]["request_timeout_seconds"]
    payload, _attempted = await feeds.fetch_live_flights(
        lat, lon, dist, timeout=min(timeout, feeds.LIVE_UPSTREAM_TIMEOUT))
    return JSONResponse(payload)


@app.get("/api/gps-interference")
async def api_gps_interference(request: Request):
    # SHADOWBROKER-ADOPT-2026-12-01 (item 1): the GPS-interference
    # grid for the Flight Tracker — baked by feeds._gps_observe out
    # of the ADS-B fetches this server already makes for the live
    # traffic layer (NAC-P degradation aggregated into 1-degree
    # cells over a trailing hour). This endpoint only reads the
    # baked file; it never triggers an upstream fetch, so it is as
    # cheap to serve as the other read APIs. Same rate bucket shape
    # as /api/live-flights (the page polls it once a minute).
    rate_limit(request, max_hits=300, window=600)
    return JSONResponse(feeds.gps_interference_public())


@app.get("/api/news-data")
async def api_news(request: Request):
    # BH-2026-10-23 (H-1): this endpoint returns the FULL briefing
    # object — it was the one gated dataset reachable with no in-app
    # authentication at all. Same gate as /news.
    require_admin(request)
    return JSONResponse({"news": store["news"], "briefing": store["briefing"]})


# ------------------------------------------------------------------ internal visitors
# PV-2026-10-23: the visitor feed for the Sentinel Command Activity
# console. This endpoint does not exist as far as the public internet
# is concerned: three independent gates, and EVERY failure is the
# same plain 404, so nothing about it can be probed from outside.
_INTERNAL_TOKEN_DEFAULT_PATH = "/opt/sentinel-live/internal_token.txt"


def _internal_token() -> str:
    """The shared token for the /internal/* endpoints (visitors and
    the ITEM6 ticket bridge), read from a box-local
    file on every call (rotation needs no restart). The path comes
    from SENTINEL_LIVE_INTERNAL_TOKEN_PATH or the production
    default; a missing/unreadable file means the feature is OFF and
    the endpoint answers 404 to everything, the app unaffected."""
    path = os.environ.get("SENTINEL_LIVE_INTERNAL_TOKEN_PATH") \
        or _INTERNAL_TOKEN_DEFAULT_PATH
    try:
        return Path(path).read_text(encoding="utf-8").strip()
    except Exception:
        return ""


def _visitors_gate(request: Request):
    def _nope():
        # SECAUDIT-2026-10-25: the detail must byte-match the
        # framework's own 404 ("Not Found") for an unmatched path.
        # The app's raised-404 style ("Not found.") is fine on
        # public routes, but here it told an outside prober exactly
        # which paths are real-but-gated and which do not exist —
        # an existence oracle against the stealth contract above.
        raise HTTPException(404, "Not Found")
    # (a) The TCP peer must be loopback — the console calls over SSH
    # or from the same box; tunnel traffic arrives AS loopback too,
    # which is what gate (b) exists for.
    host = request.client.host if request.client else ""
    if host not in ("127.0.0.1", "::1", "localhost"):
        _nope()
    # (b) Cloudflare Tunnel traffic ALWAYS carries CF-Connecting-IP
    # (cloudflared sets it); a genuine box-local call never does.
    # Its presence means the request came in from the internet.
    if request.headers.get("CF-Connecting-IP") is not None:
        _nope()
    # (c) The token itself, constant-time compared.
    expected = _internal_token()
    if not expected:
        _nope()
    got = request.headers.get("X-Internal-Token", "")
    try:
        ok = hmac.compare_digest(got, expected)
    except TypeError:
        ok = False
    if not ok:
        _nope()


@app.get("/internal/visitors")
async def internal_visitors(request: Request, days: str = "2",
                            limit: str = "200"):
    # SWEEP5-2026-10-24: days/limit arrive as raw strings and are
    # parsed only AFTER the gate. As typed int parameters, FastAPI
    # validated them before this handler ran, so a malformed value
    # (days=abc) answered 422 while every gate failure answers the
    # same plain 404 — an oracle that distinguished this endpoint
    # from a nonexistent path, against the stealth design above.
    # Gate first: outsiders get 404 for every malformed request;
    # a gated caller with a bad value still gets a plain 400.
    _visitors_gate(request)
    try:
        days = int(days)
        limit = int(limit)
    except (TypeError, ValueError):
        raise HTTPException(400, "days and limit must be integers.")
    days = max(1, min(days, 90))
    limit = max(1, min(limit, 1000))
    today_start = _chicago_day_start_epoch(0)
    window_start = _chicago_day_start_epoch(days - 1)
    async with await _db() as db:
        await db.execute(_VISITOR_TABLE_SQL)
        await db.execute(
            "CREATE INDEX IF NOT EXISTS idx_visitor_log_ts "
            "ON visitor_log(ts)")
        async with db.execute(
                "SELECT COUNT(*), COUNT(DISTINCT ip), "
                "COUNT(DISTINCT visit_id) FROM visitor_log "
                "WHERE ts >= ?", (today_start,)) as cur:
            views_today, ips_today, visits_today = await cur.fetchone()

        async def _top(sql, key):
            async with db.execute(sql, (window_start,)) as cur:
                return [{key: r[0], "views": r[1]}
                        for r in await cur.fetchall()]

        top_pages = await _top(
            "SELECT path, COUNT(*) AS v FROM visitor_log "
            "WHERE ts >= ? GROUP BY path ORDER BY v DESC, path ASC "
            "LIMIT 10", "path")
        top_refs = await _top(
            "SELECT referrer, COUNT(*) AS v FROM visitor_log "
            "WHERE ts >= ? GROUP BY referrer ORDER BY v DESC, "
            "referrer ASC LIMIT 10", "referrer")
        # An empty referrer IS a direct visit — name it in the
        # summary (the feed keeps the raw stored value).
        for r in top_refs:
            if not r["referrer"]:
                r["referrer"] = "direct"
        top_countries = await _top(
            "SELECT country, COUNT(*) AS v FROM visitor_log "
            "WHERE ts >= ? AND country != '' GROUP BY country "
            "ORDER BY v DESC, country ASC LIMIT 10", "country")
        db.row_factory = aiosqlite.Row
        async with db.execute(
                "SELECT ts, ip, ua, path, referrer, country, visit_id, "
                "bot FROM visitor_log WHERE ts >= ? "
                "ORDER BY ts DESC, id DESC LIMIT ?",
                (window_start, limit)) as cur:
            feed = [{
                "ts": datetime.fromtimestamp(
                    r["ts"], timezone.utc).isoformat(timespec="seconds"),
                "ip": r["ip"], "ua": r["ua"], "path": r["path"],
                "referrer": r["referrer"], "country": r["country"],
                "visitId": r["visit_id"], "bot": bool(r["bot"]),
            } for r in await cur.fetchall()]
    return {"summary": {"viewsToday": views_today,
                        "uniqueIpsToday": ips_today,
                        "visitsToday": visits_today,
                        "topPages": top_pages,
                        "topReferrers": top_refs,
                        "topCountries": top_countries},
            "feed": feed}


@app.get("/internal/tickets")
async def internal_tickets(request: Request, after: str = "0",
                           limit: str = "200"):
    # ITEM6-2026-10-25: the public-ticket bridge feed for Sentinel
    # Command. Same three gates as /internal/visitors (the shared
    # _visitors_gate: loopback peer, no CF-Connecting-IP, box token
    # file) and the same stealth contract — every gate failure is
    # the same plain 404. after/limit are raw strings parsed only
    # AFTER the gate, for the SWEEP5 reason recorded on
    # /internal/visitors: typed int params would be validated by
    # FastAPI before the handler runs and a 422 would oracle this
    # endpoint apart from a nonexistent path.
    #
    # Contract: tickets with id > after, oldest first, so the
    # caller can keep a durable cursor (the highest id it has seen)
    # and never re-fetch history. The response carries maxId — the
    # highest ticket id in the whole table, or 0 when empty — so a
    # caller can distinguish "caught up" from "empty". Reporter IP
    # and admin_notes deliberately do NOT ride this feed: Command
    # needs the ticket, not the abuse-tracking metadata.
    _visitors_gate(request)
    try:
        after = int(after)
        limit = int(limit)
    except (TypeError, ValueError):
        raise HTTPException(400, "after and limit must be integers.")
    after = max(0, after)
    limit = max(1, min(limit, 500))
    async with await _db() as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
                "SELECT COALESCE(MAX(id), 0) FROM tickets") as cur:
            max_id = (await cur.fetchone())[0]
        async with db.execute(
                "SELECT id, created_at, name, email, phone, category,"
                " priority, subject, message, status FROM tickets"
                " WHERE id > ? ORDER BY id ASC LIMIT ?",
                (after, limit)) as cur:
            rows = await cur.fetchall()
    return {"tickets": [{
                "id": r["id"], "createdAt": r["created_at"],
                "name": r["name"], "email": r["email"],
                "phone": r["phone"], "category": r["category"],
                "priority": r["priority"], "subject": r["subject"],
                "message": r["message"], "status": r["status"]}
            for r in rows],
            "maxId": max_id}


# ------------------------------------------------------------------ website backend APIs
def _client_ip(request: Request):
    # BH2-6: store the same client IP the rate limiter and the admin
    # logs already use. The raw TCP peer is always 127.0.0.1 behind the
    # Cloudflare Tunnel, so the stored column was localhost for every
    # public submission — useless for the abuse tracking it's kept for.
    return _real_ip(request)


def _s(body, key):
    """SL5-3: a JSON field as a string. A non-string value (number, list,
    object) becomes "" instead of crashing .strip()/slicing into a 500;
    paired with an isinstance(body, dict) check in each handler."""
    v = body.get(key)
    return v if isinstance(v, str) else ""


async def _json_body(request: Request):
    """Parse a request body that must be a JSON object (SL5-3).

    Factored out of the form handlers, which each repeated this exact
    parse + type check; raises the same 400 "Invalid JSON." they did,
    for both an unparseable body and a non-dict one.

    SECAUDIT-2026-10-25: the media type must be application/json.
    request.json() parses the body whatever Content-Type arrived,
    so a cross-site page could store a form submission with a
    CORS-safelisted text/plain POST (no preflight, no Turnstile
    token of its own — the victim's browser supplies the request).
    Every real caller (the site's forms, the admin API's clients)
    already sends application/json; anything else is a 415 before
    the body is even parsed."""
    _ctype = (request.headers.get("content-type") or "") \
        .split(";")[0].strip().lower()
    if _ctype != "application/json":
        raise HTTPException(415, "Content-Type must be application/json.")
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON.")
    if not isinstance(body, dict):
        raise HTTPException(400, "Invalid JSON.")
    return body


# ------------------------------------------------------------------ turnstile
TURNSTILE_SITEVERIFY_URL = \
    "https://challenges.cloudflare.com/turnstile/v0/siteverify"


async def _turnstile_siteverify(secret: str, token: str, remoteip: str) -> dict:
    """One call to Cloudflare's siteverify endpoint; returns the parsed
    JSON body. Isolated into its own function so the handlers never
    touch the network directly (and tests can stub exactly this seam).
    Raises on any transport or parse failure — the caller fails closed.
    The secret and token travel in the POST body only; neither is ever
    logged."""
    data = {"secret": secret, "response": token}
    if remoteip and remoteip != "?":
        data["remoteip"] = remoteip
    async with httpx.AsyncClient(timeout=10.0) as client:
        resp = await client.post(TURNSTILE_SITEVERIFY_URL, data=data)
    result = resp.json()
    if not isinstance(result, dict):
        raise ValueError("siteverify returned a non-object body")
    return result


async def _verify_turnstile(request: Request, body: dict):
    """Cloudflare Turnstile gate shared by the public form handlers.

    A no-op unless turnstile.enabled is true AND a secret key is
    configured — in every other configuration the forms behave exactly
    as they did before this check existed (local/staging unaffected).
    When active, the payload's cf-turnstile-response token is verified
    with Cloudflare server-side BEFORE anything is stored: a missing
    or rejected token is a plain 400 in the API's usual style, and if
    siteverify itself can't be reached the submission fails CLOSED
    with a 503 pointing at the email/phone fallback — an outage never
    silently waves a submission through."""
    tscfg = config.get("turnstile") or {}
    if not tscfg.get("enabled"):
        return
    secret = (tscfg.get("secret_key") or "").strip()
    if not secret:
        return
    token = _s(body, "cf-turnstile-response").strip()
    if not token:
        raise HTTPException(400, "Please complete the bot check and try again.")
    try:
        result = await _turnstile_siteverify(secret, token, _client_ip(request))
    except Exception:
        log.warning("turnstile siteverify unreachable (path=%s)",
                    request.url.path)
        raise HTTPException(
            503, "Bot check is unavailable right now — please contact us "
                 "by email or phone instead.")
    if result.get("success") is not True:
        # Cloudflare's error-codes are safe to log (they name the
        # failure class, never the secret or the token).
        log.info("turnstile rejected a submission (path=%s codes=%s)",
                 request.url.path, result.get("error-codes"))
        raise HTTPException(
            400, "Bot check failed — please try again, or contact us "
                 "by email or phone.")
    # BH-2026-10-23 (L-1): a token minted for a DIFFERENT site's widget
    # must not pass here — when Cloudflare reports the hostname the
    # challenge was solved on, assert it is one of ours (production
    # domains, or loopback for local installs).
    _solved_on = result.get("hostname")
    if isinstance(_solved_on, str) and _solved_on and _solved_on not in (
            "sentinelsafeguard.net", "www.sentinelsafeguard.net",
            "localhost", "127.0.0.1"):
        log.info("turnstile hostname mismatch (path=%s host=%s)",
                 request.url.path, _solved_on)
        raise HTTPException(
            400, "Bot check failed — please try again, or contact us "
                 "by email or phone.")


# ESTATE-2026-10-25: the booking-upgrade vocabularies for
# /api/contact — mirrored by the /contact form's <select> options and
# pinned by tests/test_estate_sweep_2026_10_25.py. The service list is
# the five lines of work /services names, plus the honest "not sure".
CONTACT_SERVICES = ("Penetration testing", "Cybersecurity & IT",
                    "Security installs", "Incident response",
                    "Custom websites & software", "Not sure yet")
CONTACT_TIME_WINDOWS = ("Morning", "Afternoon", "Evening")
# R4-13 (2026-10-31): the contact form's category concept, added
# minimal. Until now a contact submission carried only a free-text
# subject and the booking-upgrade service list — no category at
# all. This tuple is the whole vocabulary: an OPTIONAL field,
# validated server-side exactly like the service list, stored in
# its own contacts.category column, absent = "" exactly as before.
# Its one member is the Ask a Hacker series: the /ask-a-hacker
# page's form submits through this same endpoint (same Turnstile,
# same contacts store — no new store) with the category preset,
# and the desk tool tools/r4/ask_a_hacker.py picks out exactly
# the rows carrying this marker.
CONTACT_CATEGORIES = ("Ask a Hacker",)
ASK_A_HACKER_CATEGORY = "Ask a Hacker"

# B4-2026-11-02 (Command Batch 4, item 4): the contact-form bridge
# category. A contact submission ALSO lands in the tickets table
# with EXACTLY this category — additively: the contacts-table row
# below is the form's original store and is written exactly as
# before (the admin submissions view and the R4-13 Ask a Hacker
# desk tool read it), and the sender's {"ok": True} response is
# unchanged. The ticket row is what carries the inquiry into
# Sentinel Command: Command's ticket bridge imports it like any
# website ticket and, on this category, also files it into the
# lead pipeline (cf_leads) with source 'contact-form' through the
# pipeline's own email dedupe — the /api/book bridge pattern
# (BOOKING_CATEGORY below) extended to this form. Turnstile still
# gates BEFORE either store: this insert happens only after
# _verify_turnstile has passed, in the same handler, so a
# rejected bot check stores nothing anywhere. The one exception
# is the site-form canary's server-to-server key
# (SITE-CANARY-2026-11-15, _site_form_canary_key_ok below),
# which waives ONLY that bot-check leg for the canary's own
# synthetic call — validation and both stores still run.
CONTACT_FORM_CATEGORY = "Contact form"


def _site_form_canary_key_ok(request: Request) -> bool:
    """SITE-CANARY-2026-11-15: the site contact-form canary's
    server-to-server credential — the news-push key discipline
    (REMEDIATION 5a), applied exactly as the Academy funnel key
    (_academy_optin_key_ok). The canary presents its key in the
    X-Site-Canary-Key header; only the key's SHA-256 digest is
    configured here and the comparison is constant-time, so a
    config read alone never yields the key. An unconfigured
    digest means the key path is OFF: this returns False for
    every caller and /api/contact's Turnstile leg applies to
    everyone, exactly as before the key existed. A wrong key
    also returns False — it falls THROUGH to Turnstile, never
    to acceptance."""
    expected = str(
        config.get("site_form_canary_key_sha256") or "").strip().lower()
    if not expected:
        return False
    got = request.headers.get("X-Site-Canary-Key", "")
    if not got:
        return False
    digest = hashlib.sha256(got.encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, expected)


@app.post("/api/contact")
async def api_contact(request: Request):
    rate_limit(request)
    body = await _json_body(request)
    # SITE-CANARY-2026-11-15: the site contact-form canary's own
    # synthetic call carries its server-to-server key, so its
    # end-to-end proof survives Turnstile being armed. The key
    # waives ONLY this bot-check leg; everything below it
    # (validation, both stores) runs exactly as for a human
    # submission. Every other caller proves itself to Turnstile.
    canary_keyed = _site_form_canary_key_ok(request)
    if not canary_keyed:
        await _verify_turnstile(request, body)
    name, email, message = _s(body, "name").strip(), _s(body, "email").strip(), \
                          _s(body, "message").strip()
    if not name or not email or not message or "@" not in email:
        raise HTTPException(400, "Name, a valid email, and a message are required.")
    if len(message) > 5000:
        raise HTTPException(400, "Message is too long (5000 chars max).")
    # ESTATE-2026-10-25 (booking upgrade): three OPTIONAL fields —
    # the service the message is about, a preferred date, and a
    # preferred time window. All validated server-side against the
    # exact sets the form offers; anything outside them is a plain
    # 400, and an absent field stores "" exactly as before, so the
    # homepage form's original payload keeps working unchanged.
    service = _s(body, "service").strip()
    if service and service not in CONTACT_SERVICES:
        raise HTTPException(400, "Please pick a service from the list.")
    pref_date = _s(body, "pref_date").strip()
    if pref_date:
        try:
            datetime.strptime(pref_date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(400, "Preferred date must be a date.")
        if len(pref_date) != 10:
            raise HTTPException(400, "Preferred date must be a date.")
    pref_window = _s(body, "pref_window").strip()
    if pref_window and pref_window not in CONTACT_TIME_WINDOWS:
        raise HTTPException(400, "Please pick a time window from the list.")
    # R4-13: the optional category (see CONTACT_CATEGORIES) — same
    # validation discipline as the fields above; anything outside
    # the vocabulary is a plain 400, an absent field stores "".
    category = _s(body, "category").strip()
    if category and category not in CONTACT_CATEGORIES:
        raise HTTPException(400, "Please pick a category from the list.")
    subject = _s(body, "subject")[:160]
    async with await _db() as db:
        await db.execute(
            "INSERT INTO contacts(created_at,name,email,subject,message,ip,"
            "service,pref_date,pref_window,category) "
            "VALUES(?,?,?,?,?,?,?,?,?,?)",
            (_utcnow(), name[:120], email[:160], subject,
             message, _client_ip(request), service, pref_date, pref_window,
             category))
        # B4-2026-11-02 (item 4): the additive bridge row — the
        # same submission in the tickets table in the ticket
        # intake's own shape, flagged with CONTACT_FORM_CATEGORY,
        # so the existing Command bridge files it as a pipeline
        # lead (source 'contact-form') alongside the ticket. The
        # structured lines below are the shared format: Command
        # copies them into the lead's notes verbatim. Both rows
        # commit together or not at all.
        bridge_subject = subject or (
            f"Contact form — {service}" if service
            else "Contact form inquiry")
        bridge_message = "\n".join([
            "Contact form inquiry from the Sentinel Safeguard "
            "website.",
            "",
            f"Subject: {subject or '—'}",
            f"Service: {service or '—'}",
            f"Preferred date: {pref_date or '—'}",
            f"Preferred time window: {pref_window or '—'}",
            f"Category: {category or '—'}",
            "",
            "Message:",
            message,
        ])
        await db.execute(
            "INSERT INTO tickets(created_at,name,email,phone,category,"
            "priority,subject,message,ip) VALUES(?,?,?,?,?,?,?,?,?)",
            (_utcnow(), name[:120], email[:160], "",
             CONTACT_FORM_CATEGORY, "Normal", bridge_subject[:200],
             bridge_message, _client_ip(request)))
        await db.commit()
    if canary_keyed:
        log.info("contact submission received (site-form canary key)")
    else:
        log.info("contact submission received")
    return {"ok": True}


# COMPLAINTS-2026-11-21 (owner order): the complaints form's
# topic vocabulary — mirrored by the /complaints form's <select>
# options (and the /es/quejas twin's, which carries the SAME
# English values with Spanish labels, the es_contact.html
# convention) and validated server-side exactly like the contact
# form's service list.
COMPLAINT_TOPICS = ("Service quality", "Scheduling", "Communication",
                    "Billing", "Technician conduct", "Other")

# COMPLAINTS-BRIDGE-2026-11-21 (owner ruling 2026-11-21 02:56 CT:
# "Deploy it, and also send complaints into Command as tickets"):
# the bridge category. A complaint ALSO lands in the tickets
# table with EXACTLY this category — additively, in the same
# transaction as the complaints row (the /api/contact bridge
# pattern, B4-2026-11-02): the complaints-table row stays the
# form's own store, and the ticket row is what carries the
# complaint into Sentinel Command through the ITEM6 bridge feed
# (/internal/tickets). Command's bridge imports every website
# ticket as a plain client-less ticket carrying its category
# verbatim; lead filing there is opt-in per exact category
# ("Booking request", "Contact form", "Intake wizard",
# "Academy owner reset", "Security scorecard", "Referral").
# "Complaint" matches none of those, so a complaint arrives in
# Command as a complaint ticket — never a pipeline lead, and no
# client is minted. Verified against Command's bridge sync in
# sentinel-command-host/server/server.py on 2026-11-21: NO
# Command-side change is required for this category.
COMPLAINT_CATEGORY = "Complaint"

# COMPLAINTS-NOTIFY-2026-11-21 (owner ruling 2026-11-21 02:57 CT:
# "email me and I'll decide whether ticket or not" -> "Or both"):
# every complaint ALSO emails the owner at the public mailbox,
# through the shared _kc_send_email transport (the KC-alerts
# sender: on-box Postfix submission from
# noreply@sentinelsafeguard.net). The stored complaint row and
# the bridge ticket are primary — the notification is sent only
# after both commit, and a failed or refused send never fails
# the submission: _kc_send_email already logs the failure class
# and returns False, and the handler logs the complaint id
# against that outcome.
COMPLAINT_NOTIFY_TO = "sentinel@sentinelsafeguard.net"


def _complaint_owner_email(cid, name, email, phone, topic,
                           service_date, details, resolution):
    """(subject, body) for the owner notification of one filed
    complaint — every field the owner needs, with the CMP-<id>
    reference the visitor was given."""
    reference = f"CMP-{cid}"
    subject = f"New complaint {reference} — {topic}"
    body = "\n".join([
        "A complaint was filed on the Sentinel Safeguard website.",
        "",
        f"Reference: {reference}",
        f"Name: {name}",
        f"Email: {email}",
        f"Phone: {phone or '—'}",
        f"Topic: {topic}",
        f"Date of service: {service_date or '—'}",
        "",
        "What happened:",
        details,
        "",
        "Resolution requested:",
        resolution or "—",
        "",
        "The complaint is stored on the site (admin submissions,",
        "type=complaints) and bridged into Sentinel Command as a",
        "ticket in the Complaint category.",
    ])
    return subject, body


@app.post("/api/complaint")
async def api_complaint(request: Request):
    """Complaints intake — stores a complaint, no login required.

    Same discipline as /api/contact and /api/intake: rate-limited,
    the shared Turnstile gate called before anything is stored
    (a no-op while turnstile.enabled is false, exactly as on the
    other site forms today), the `website` honeypot the intake
    wizard carries (a filled trap answers like a success and
    stores nothing — no oracle), and every field validated
    server-side. The row lands in the complaints table, reviewed
    through the admin submissions surface (type=complaints); the
    same submission also writes the COMPLAINT_CATEGORY bridge
    row into the tickets table (COMPLAINTS-BRIDGE-2026-11-21),
    so the complaint reaches Sentinel Command as a ticket, and
    emails the owner (COMPLAINTS-NOTIFY-2026-11-21) — the send
    rides after the commit and can never fail the submission.
    The answer carries the complaint's reference (CMP-<id>) so
    the visitor can cite it."""
    rate_limit(request)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    # Honeypot: a filled trap field means a bot. Answer like a
    # success (no oracle) and store nothing, anywhere.
    if _s(body, "website").strip():
        log.info("complaint honeypot tripped; submission dropped")
        return {"ok": True}
    name = _s(body, "name").strip()
    email = _s(body, "email").strip()
    phone = _s(body, "phone").strip()
    topic = _s(body, "topic").strip()
    service_date = _s(body, "service_date").strip()
    details = _s(body, "details").strip()
    resolution = _s(body, "resolution").strip()
    if not name:
        raise HTTPException(400, "Your name is required.")
    if not email or "@" not in email:
        raise HTTPException(400, "A valid email is required — "
                                 "Sentinel replies to it.")
    if phone:
        digits = sum(1 for ch in phone if ch.isdigit())
        if (len(phone) > 40 or digits < 7
                or any(not (ch.isdigit() or ch in " +()-.")
                       for ch in phone)):
            raise HTTPException(
                400, "That phone number does not look right.")
    if topic not in COMPLAINT_TOPICS:
        raise HTTPException(
            400, "Please pick what the complaint is about.")
    if service_date:
        try:
            datetime.strptime(service_date, "%Y-%m-%d")
        except ValueError:
            raise HTTPException(
                400, "Date of service must be a date.")
        if len(service_date) != 10:
            raise HTTPException(
                400, "Date of service must be a date.")
    if not details:
        raise HTTPException(
            400, "Please say what happened — the details are "
                 "the complaint.")
    if len(details) > 5000:
        raise HTTPException(
            400, "Details are too long (5000 chars max).")
    if len(resolution) > 2000:
        raise HTTPException(
            400, "Resolution is too long (2000 chars max).")
    if body.get("consent") is not True:
        raise HTTPException(
            400, "Please tick the box agreeing that Sentinel may "
                 "contact you about this complaint.")
    async with await _db() as db:
        cur = await db.execute(
            "INSERT INTO complaints(created_at,name,email,phone,"
            "topic,service_date,details,resolution,ip) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (_utcnow(), name[:120], email[:160], phone[:40],
             topic, service_date, details, resolution,
             _client_ip(request)))
        cid = cur.lastrowid
        # COMPLAINTS-BRIDGE-2026-11-21: the additive bridge row —
        # the same complaint in the tickets table in the ticket
        # intake's own shape, flagged with COMPLAINT_CATEGORY, so
        # the existing Command bridge files it as a complaint
        # ticket alongside the stored complaint (see the category
        # note at COMPLAINT_CATEGORY). The structured lines are
        # the shared bridge format: Command copies them into the
        # ticket's notes verbatim. Both rows commit together or
        # not at all.
        bridge_subject = f"Complaint — {topic} (CMP-{cid})"
        bridge_message = "\n".join([
            "Complaint filed on the Sentinel Safeguard website.",
            "",
            f"Reference: CMP-{cid}",
            f"Topic: {topic}",
            f"Date of service: {service_date or '—'}",
            "",
            "What happened:",
            details,
            "",
            "Resolution requested:",
            resolution or "—",
        ])
        await db.execute(
            "INSERT INTO tickets(created_at,name,email,phone,category,"
            "priority,subject,message,ip) VALUES(?,?,?,?,?,?,?,?,?)",
            (_utcnow(), name[:120], email[:160], phone[:40],
             COMPLAINT_CATEGORY, "Normal", bridge_subject[:200],
             bridge_message, _client_ip(request)))
        await db.commit()
    log.info("complaint #%s received", cid)
    # COMPLAINTS-NOTIFY-2026-11-21: the owner notification rides
    # AFTER the commit and can never fail the submission — the
    # stored rows are the record; a send that throws or is
    # refused is logged and the visitor still gets the reference.
    subject, body = _complaint_owner_email(
        cid, name[:120], email[:160], phone[:40], topic,
        service_date, details, resolution)
    try:
        sent = await asyncio.to_thread(
            _kc_send_email, COMPLAINT_NOTIFY_TO, subject, body)
    except Exception:
        sent = False
    if not sent:
        log.warning("complaint #%s: owner notification email "
                    "not sent", cid)
    return {"ok": True, "complaint_id": cid,
            "reference": f"CMP-{cid}"}


# ------------------------------------------ download submissions
# DOWNLOAD-SUBMISSIONS-2026-11-26 (owner ruling 2026-11-20
# 09:28 CT; built under the owner's 2026-11-26 order to finish
# the list without him): holders of the Sentinel Verified Dev
# badge may submit download files for /products. A submission
# goes live only with ADMIN approval — except an account
# holding BOTH the Admin and the Verified Dev badges, which
# publishes directly. Pending submissions never render
# publicly: the bytes live outside static/ until approval, no
# card, no listing, no URL serves them.
#
# Identity is Sentinel Command's, never this site's invention:
# the sign-in below is Command's own app login
# (POST /api/app/auth/login -> device token), and every
# privileged step re-reads the account's badges from Command's
# GET /api/app/me — the same federation Hermes uses. Badge
# facts are read server-side from that response on every
# mutation, so a revoked badge stops working here at once;
# nothing the browser claims about badges is ever trusted.
# The Command base URL resolves at call time (env
# SENTINEL_LIVE_COMMAND_API_BASE) so the suite can point it at
# a stub Command; production leaves it unset and uses the
# loopback Command on this same box.
#
# Publishing rides the EXISTING release pipeline: approval
# shelves the artifact bytes on this site's own shelf
# (static/downloads, the manifest contract's precondition) and
# writes a contract-shaped manifest into the outbox
# (DATA_DIR/download_submission_outbox). A small VM-side
# courier (sentinel-release-automation/submission_courier.py)
# carries outbox manifests into the watcher inbox; the watcher
# lands them through every gate, exactly like a lane ship. The
# site never edits the downloads data itself — no second
# deploy path.
#
# Every lifecycle step writes a download_submission_audit row:
# who submitted, what (name/size/SHA-256), when, who approved
# or rejected, when it was handed to the pipeline.

_SUB_COOKIE = "sl_sub_session"
_SUB_SESSION_TTL = 12 * 3600
_SUB_ME_CACHE_SECONDS = 60
_SUB_MAX_PENDING_PER_SUBMITTER = 10
_SUB_KINDS_BY_EXT = {".apk": "APK", ".deb": ".deb package",
                     ".exe": ".exe installer", ".zip": ".zip package"}
_SUB_FILENAME_RE = re.compile(
    r"^[A-Za-z0-9][A-Za-z0-9._-]{0,120}\.(apk|exe|deb|zip)$",
    re.IGNORECASE)
_SUB_VERSION_RE = re.compile(r"^[0-9][0-9A-Za-z.+-]{0,19}$")
_SUB_SESSIONS = {}
_SUB_SESSIONS_LOCK = threading.Lock()


def _sub_command_base():
    return (os.environ.get("SENTINEL_LIVE_COMMAND_API_BASE")
            or "http://127.0.0.1:8444").rstrip("/")


def _sub_shelf_dir():
    """The shelf the release pipeline pulls from — this site's
    own static/downloads unless the env seam points elsewhere
    (the suite's scratch shelf). Resolved at call time."""
    return Path(os.environ.get("SENTINEL_LIVE_SHELF_DIR")
                or APP_DIR / "static" / "downloads")


def _sub_store_dir():
    return DATA_DIR / "download_submissions"


def _sub_outbox_dir():
    return DATA_DIR / "download_submission_outbox"


def _sub_max_bytes():
    try:
        return int(os.environ.get(
            "SENTINEL_LIVE_SUBMISSION_MAX_BYTES") or 0) \
            or 320 * 1024 * 1024
    except ValueError:
        return 320 * 1024 * 1024


def _sub_file_path(rec):
    return _sub_store_dir() / "files" / str(rec["id"]) / rec["filename"]


async def _sub_command_post(path, payload):
    """POST to Command's app API. Returns (status, dict); a
    transport failure is a 502 the caller surfaces honestly."""
    try:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            resp = await client.post(_sub_command_base() + path,
                                     json=payload)
    except Exception:
        raise HTTPException(
            502, "Sentinel Command is not answering right now — "
                 "please try again shortly.")
    try:
        out = resp.json()
    except Exception:
        out = {}
    return resp.status_code, out if isinstance(out, dict) else {}


async def _sub_command_me(token):
    """The account behind a Command device token, read fresh
    from Command (GET /api/app/me) — badges and all. None on
    any refusal, exactly Hermes' rule."""
    if not token:
        return None
    try:
        async with httpx.AsyncClient(timeout=10.0, trust_env=False) as client:
            resp = await client.get(
                _sub_command_base() + "/api/app/me",
                headers={"Authorization": "Bearer " + token,
                         "Accept": "application/json"})
    except Exception:
        return None
    if resp.status_code != 200:
        return None
    try:
        out = resp.json()
    except Exception:
        return None
    if not isinstance(out, dict) or out.get("ok") is not True:
        return None
    user = out.get("user")
    if not isinstance(user, dict) or user.get("id") is None:
        return None
    if user.get("active") is False:
        return None
    return user


def _sub_can_submit(me):
    """Command's own Developer-section gate (_dev_access): the
    OWNER role always qualifies; any other account needs the
    Verified Dev badge."""
    if not me:
        return False
    return me.get("role") == "OWNER" or me.get("devBadge") is True


def _sub_can_approve(me):
    if not me:
        return False
    return me.get("role") == "OWNER" or me.get("adminBadge") is True


def _sub_direct(me):
    """The owner's literal rule: BOTH badges — Admin AND
    Verified Dev — publish without a second pair of eyes."""
    if not me:
        return False
    return me.get("devBadge") is True and me.get("adminBadge") is True


async def _sub_session_async(request, fresh=False):
    """(sid, session) for the caller's cookie, or None. The
    badge snapshot refreshes from Command at most every
    _SUB_ME_CACHE_SECONDS on reads, and always when `fresh`
    (every mutation passes fresh=True) — a session whose token
    Command no longer accepts is dropped on the spot."""
    sid = request.cookies.get(_SUB_COOKIE) or ""
    if not sid:
        return None
    now = time.time()
    with _SUB_SESSIONS_LOCK:
        raw = _SUB_SESSIONS.get(sid)
        if raw is None or raw["expires"] <= now:
            _SUB_SESSIONS.pop(sid, None)
            return None
        sess = dict(raw)
    if fresh or now - sess["me_at"] > _SUB_ME_CACHE_SECONDS:
        me = await _sub_command_me(sess["token"])
        if me is None:
            with _SUB_SESSIONS_LOCK:
                _SUB_SESSIONS.pop(sid, None)
            return None
        sess["me"] = me
        sess["me_at"] = time.time()
        with _SUB_SESSIONS_LOCK:
            if sid in _SUB_SESSIONS:
                _SUB_SESSIONS[sid].update(
                    {"me": me, "me_at": sess["me_at"]})
    return (sid, sess)


def _sub_require_csrf(request, sess):
    token = request.headers.get("X-CSRF-Token") or ""
    if not token or not hmac.compare_digest(token, sess["csrf"]):
        raise HTTPException(403, "That form has expired — "
                                 "reload the page and try again.")



@contextlib.asynccontextmanager
async def _sub_db():
    """The site DB with dict-able rows (the _db() callers that
    need Row set it per-connection, after the connect starts;
    so does this flow)."""
    async with await _db() as db:
        db.row_factory = aiosqlite.Row
        yield db


async def _sub_audit(db, submission_id, actor, action, detail=""):
    await db.execute(
        "INSERT INTO download_submission_audit(submission_id, at,"
        " actor_id, actor_name, action, detail) VALUES(?,?,?,?,?,?)",
        (submission_id, _utcnow(),
         (actor or {}).get("id"),
         (actor or {}).get("displayName") or "",
         action, detail))


async def _sub_get(db, submission_id):
    cur = await db.execute(
        "SELECT * FROM download_submissions WHERE id=?",
        (submission_id,))
    row = await cur.fetchone()
    return dict(row) if row is not None else None


def _sub_version_key(version):
    """Leading dotted-numeric prefix as a tuple — enough for
    the shelf's version shapes (1.7.29, 0.10.2, 1.0.6)."""
    nums = []
    for part in str(version).split("."):
        digits = ""
        for ch in part:
            if ch.isdigit():
                digits += ch
            else:
                break
        nums.append(int(digits) if digits else 0)
        if not digits or len(digits) != len(part):
            break
    return tuple(nums)



def _sub_kind_ext(kind):
    """The artifact extension a kind names — the shelf's kind
    strings vary (".exe installer", ".exe (single file)"), so
    the family is read off the kind itself."""
    k = (kind or "").lower()
    for ext in (".apk", ".deb", ".exe", ".zip"):
        if ext in k or (ext == ".apk" and k == "apk"):
            return ext
    return None


def _sub_magic_ok(ext, head):
    if ext in (".apk", ".zip"):
        return head.startswith(b"PK\x03\x04")
    if ext == ".exe":
        return head.startswith(b"MZ")
    if ext == ".deb":
        return head.startswith(b"!<arch>\n")
    return False


def _sub_ship_date():
    return datetime.now(timezone.utc).strftime("%Y-%m-%d")


def _sub_manifest_for(rec, ship_date):
    manifest = {"manifest_version": 1,
                "slug": rec["product_slug"],
                "edition": rec["edition_label"],
                "file": rec["filename"],
                "version": rec["version"],
                "date": ship_date,
                "notes": rec["notes"]}
    if rec["edition_kind"] == "APK":
        manifest["version_code"] = int(rec["version_code"])
    if rec["is_new_edition"]:
        manifest["kind"] = rec["edition_kind"]
    return manifest


def _sha256_file(fpath):
    h = hashlib.sha256()
    with open(fpath, "rb") as f:
        for chunk in iter(lambda: f.read(1 << 20), b""):
            h.update(chunk)
    return h.hexdigest()


async def _sub_publish(db, rec, actor):
    """Approval's effect, shared by the approve action and the
    direct (Admin+Dev) path: verify the stored bytes, shelve
    them, and produce the pipeline manifest in the outbox.
    Raises HTTPException (state untouched) on any refusal."""
    src = _sub_file_path(rec)
    if not src.is_file():
        raise HTTPException(409, "The submitted file is missing "
                                 "from the store — it cannot be "
                                 "published.")
    digest = _sha256_file(src)
    if digest != rec["sha256"]:
        await _sub_audit(db, rec["id"], actor, "PUBLISH_BLOCKED",
                         "stored bytes no longer match the "
                         "intake SHA-256")
        await db.commit()
        raise HTTPException(409, "The stored file no longer "
                                 "matches its intake fingerprint — "
                                 "publication blocked.")
    shelf = _sub_shelf_dir()
    shelf.mkdir(parents=True, exist_ok=True)
    dest = shelf / rec["filename"]
    if dest.is_file():
        if _sha256_file(dest) != digest:
            await _sub_audit(db, rec["id"], actor, "PUBLISH_BLOCKED",
                             "a different file already sits on "
                             "the shelf under this name")
            await db.commit()
            raise HTTPException(
                409, "A different file already sits on the shelf "
                     "under that name — publication blocked "
                     "rather than overwriting it.")
    else:
        staging = shelf / (rec["filename"] + ".subtmp-%d" % rec["id"])
        with open(src, "rb") as fin, open(staging, "wb") as fout:
            for chunk in iter(lambda: fin.read(1 << 20), b""):
                fout.write(chunk)
        os.chmod(staging, 0o644)
        os.replace(staging, dest)
    ship_date = _sub_ship_date()
    manifest = _sub_manifest_for(rec, ship_date)
    edition_slug = re.sub(r"[^a-z0-9]+", "-",
                          rec["edition_label"].lower()).strip("-")
    manifest_name = "%s-%s-%s-%s.json" % (
        ship_date, rec["product_slug"], edition_slug, rec["version"])
    outbox = _sub_outbox_dir()
    outbox.mkdir(parents=True, exist_ok=True)
    target = outbox / manifest_name
    if target.exists():
        manifest_name = "%s-%s-%s-%s-%d.json" % (
            ship_date, rec["product_slug"], edition_slug,
            rec["version"], rec["id"])
        target = outbox / manifest_name
    tmp = outbox / ("." + manifest_name + ".tmp")
    tmp.write_text(json.dumps(manifest, indent=2) + "\n",
                   encoding="utf-8")
    os.replace(tmp, target)
    await db.execute(
        "UPDATE download_submissions SET status='published',"
        " manifest_name=? WHERE id=?", (manifest_name, rec["id"]))
    await _sub_audit(db, rec["id"], actor, "PUBLISHED",
                     "shelved as %s; manifest %s handed to the "
                     "release pipeline" % (rec["filename"],
                                           manifest_name))
    return manifest_name


def _sub_products_view():
    out = []
    for p in DOWNLOADS_PRODUCTS:
        out.append({
            "slug": p["slug"], "name": p["name"],
            "editions": [{"label": e["label"], "kind": e["kind"],
                          "version": e["version"]}
                         for e in p["editions"]]})
    return out


async def _sub_page_ctx(request):
    ctx = {"sub_state": "anon", "sub_me": None,
           "sub_can_submit": False, "sub_can_approve": False,
           "sub_csrf": "", "sub_mine": [], "sub_queue": [],
           "sub_products": _sub_products_view(),
           "sub_kinds": sorted(set(_SUB_KINDS_BY_EXT.values())),
           "sub_max_mb": _sub_max_bytes() // (1024 * 1024)}
    got = await _sub_session_async(request)
    if got is None:
        return ctx
    _sid, sess = got
    me = sess["me"]
    ctx.update({"sub_state": "user", "sub_me": me,
                "sub_can_submit": _sub_can_submit(me),
                "sub_can_approve": _sub_can_approve(me),
                "sub_csrf": sess["csrf"]})
    async with _sub_db() as db:
        cur = await db.execute(
            "SELECT * FROM download_submissions WHERE submitter_id=?"
            " ORDER BY id DESC LIMIT 50", (me["id"],))
        ctx["sub_mine"] = [dict(r) for r in await cur.fetchall()]
        if _sub_can_approve(me):
            cur = await db.execute(
                "SELECT * FROM download_submissions"
                " WHERE status='pending' ORDER BY id ASC LIMIT 50")
            ctx["sub_queue"] = [dict(r) for r in await cur.fetchall()]
    return ctx


@app.get("/submit-download", response_class=HTMLResponse)
async def submit_download(request: Request):
    # DOWNLOAD-SUBMISSIONS-2026-11-26: the Verified Dev
    # submission door. The page itself is public to read (what
    # the flow is, who may use it); every action behind it is
    # badge-gated server-side against Sentinel Command.
    return templates.TemplateResponse(
        request, "submit_download.html",
        _ctx(request, **await _sub_page_ctx(request)))


@app.get("/es/enviar-descarga", response_class=HTMLResponse)
async def submit_download_es(request: Request):
    # The submission door's Spanish twin — same handlers, same
    # gates, same English field values on the wire.
    return templates.TemplateResponse(
        request, "submit_download_es.html",
        _ctx(request, **await _sub_page_ctx(request)))


@app.post("/api/submissions/signin")
async def api_submissions_signin(request: Request):
    rate_limit(request, max_hits=10, window=600, bucket="sub-signin")
    body = await _json_body(request)
    challenge = _s(body, "challenge").strip()
    if challenge:
        payload = {"challenge": challenge,
                   "code": _s(body, "code").strip(),
                   "deviceName": "Sentinel site — download submissions"}
    else:
        name = _s(body, "displayName").strip()
        passphrase = _s(body, "passphrase")
        if not name or not passphrase:
            raise HTTPException(400, "Your Command user name and "
                                     "passphrase are both required.")
        payload = {"displayName": name, "passphrase": passphrase,
                   "deviceName": "Sentinel site — download submissions"}
    status, out = await _sub_command_post("/api/app/auth/login",
                                          payload)
    if out.get("totpRequired"):
        return {"ok": True, "totpRequired": True,
                "challenge": out.get("challenge")}
    token = out.get("token") if status == 200 else None
    if not token:
        raise HTTPException(403, out.get("message") or
                            "Sentinel Command did not accept that "
                            "sign-in.")
    me = await _sub_command_me(token)
    if me is None:
        raise HTTPException(403, "Sentinel Command did not accept "
                                 "that sign-in.")
    if not (_sub_can_submit(me) or _sub_can_approve(me)):
        raise HTTPException(
            403, "That account carries neither the Sentinel "
                 "Verified Dev badge nor an Admin badge — there "
                 "is nothing it can do here.")
    sid = secrets.token_urlsafe(32)
    sess = {"token": token, "csrf": secrets.token_urlsafe(24),
            "me": me, "me_at": time.time(),
            "expires": time.time() + _SUB_SESSION_TTL}
    with _SUB_SESSIONS_LOCK:
        _SUB_SESSIONS[sid] = sess
    resp = JSONResponse({"ok": True})
    resp.set_cookie(_SUB_COOKIE, sid, max_age=_SUB_SESSION_TTL,
                    httponly=True, secure=True, samesite="lax",
                    path="/")
    return resp


@app.post("/api/submissions/signout")
async def api_submissions_signout(request: Request):
    sid = request.cookies.get(_SUB_COOKIE) or ""
    with _SUB_SESSIONS_LOCK:
        _SUB_SESSIONS.pop(sid, None)
    resp = JSONResponse({"ok": True})
    resp.delete_cookie(_SUB_COOKIE, path="/")
    return resp


async def _sub_require_session(request, fresh=True):
    got = await _sub_session_async(request, fresh=fresh)
    if got is None:
        raise HTTPException(401, "Sign in with your Sentinel "
                                 "Command account first.")
    _sid, sess = got
    _sub_require_csrf(request, sess)
    return sess


@app.post("/api/submissions")
async def api_submissions_create(request: Request):
    sess = await _sub_require_session(request)
    me = sess["me"]
    if not _sub_can_submit(me):
        raise HTTPException(
            403, "Submitting downloads requires the Sentinel "
                 "Verified Dev badge.")
    rate_limit(request, max_hits=20, window=600, bucket="sub-create")
    body = await _json_body(request)
    slug = _s(body, "product").strip()
    product = next((p for p in DOWNLOADS_PRODUCTS
                    if p["slug"] == slug), None)
    if product is None:
        raise HTTPException(400, "Pick a product from the list.")
    edition_label = _s(body, "edition").strip()
    is_new = bool(body.get("newEdition"))
    kind = _s(body, "kind").strip()
    existing = next((e for e in product["editions"]
                     if e["label"] == edition_label), None)
    if is_new:
        if existing is not None:
            raise HTTPException(400, "That edition already exists "
                                     "for this product.")
        if kind not in set(_SUB_KINDS_BY_EXT.values()):
            raise HTTPException(400, "Pick the new edition's kind.")
        if not edition_label or len(edition_label) > 40:
            raise HTTPException(400, "Name the new edition "
                                     "(40 characters max).")
    else:
        if existing is None:
            raise HTTPException(400, "Pick an edition from the "
                                     "list, or mark it as new.")
        kind = existing["kind"]
    version = _s(body, "version").strip()
    if not _SUB_VERSION_RE.match(version):
        raise HTTPException(400, "That version does not look "
                                 "right (e.g. 1.7.30).")
    if existing is not None and \
            _sub_version_key(version) < _sub_version_key(
                existing["version"]):
        raise HTTPException(
            400, "Version %s is older than the current %s build "
                 "(%s) — the pipeline refuses downgrades, so this "
                 "door does too." % (version, edition_label,
                                     existing["version"]))
    version_code = body.get("versionCode")
    if kind == "APK":
        try:
            version_code = int(version_code)
        except (TypeError, ValueError):
            raise HTTPException(400, "Android submissions need "
                                     "the build's versionCode.")
        if version_code <= 0:
            raise HTTPException(400, "Android submissions need "
                                     "the build's versionCode.")
    else:
        version_code = None
    notes = _s(body, "notes").strip()
    if not notes:
        raise HTTPException(400, "Release notes are required — "
                                 "they render on the product card.")
    if len(notes) > 600:
        raise HTTPException(400, "Release notes are too long "
                                 "(600 characters max).")
    if "'" in notes or "’" in notes:
        raise HTTPException(400, "Please write the release notes "
                                 "without apostrophes — the release "
                                 "pipeline cannot carry them.")
    filename = _s(body, "filename").strip()
    if not _SUB_FILENAME_RE.match(filename):
        raise HTTPException(
            400, "The file name must be a plain artifact name "
                 "ending .apk, .exe, .deb or .zip.")
    ext = "." + filename.rsplit(".", 1)[-1].lower()
    if _sub_kind_ext(kind) != ext:
        raise HTTPException(
            400, "A %s file does not belong to a %s edition."
                 % (ext, kind))
    async with _sub_db() as db:
        cur = await db.execute(
            "SELECT COUNT(*) AS n FROM download_submissions"
            " WHERE submitter_id=? AND status='pending'",
            (me["id"],))
        row = await cur.fetchone()
        if row["n"] >= _SUB_MAX_PENDING_PER_SUBMITTER:
            raise HTTPException(
                429, "You already have %d submissions waiting — "
                     "let those land or be decided first."
                     % _SUB_MAX_PENDING_PER_SUBMITTER)
        cur = await db.execute(
            "INSERT INTO download_submissions(created_at,"
            " submitter_id, submitter_name, product_slug,"
            " product_name, edition_label, edition_kind,"
            " is_new_edition, version, version_code, notes,"
            " filename, ip) VALUES(?,?,?,?,?,?,?,?,?,?,?,?,?)",
            (_utcnow(), me["id"], me.get("displayName") or "",
             slug, product["name"], edition_label, kind,
             1 if is_new else 0, version, version_code, notes,
             filename, _client_ip(request)))
        sub_id = cur.lastrowid
        await _sub_audit(db, sub_id, me, "CREATED",
                         "%s %s %s — %s" % (product["name"],
                                            edition_label, version,
                                            filename))
        await db.commit()
    return {"ok": True, "id": sub_id}


@app.post("/api/submissions/{sub_id}/file")
async def api_submissions_file(request: Request, sub_id: int):
    sess = await _sub_require_session(request)
    me = sess["me"]
    if not _sub_can_submit(me):
        raise HTTPException(
            403, "Submitting downloads requires the Sentinel "
                 "Verified Dev badge.")
    rate_limit(request, max_hits=6, window=3600, bucket="sub-file")
    async with _sub_db() as db:
        rec = await _sub_get(db, sub_id)
        if rec is None or rec["submitter_id"] != me["id"]:
            raise HTTPException(404, "Submission not found.")
        if rec["status"] != "draft":
            raise HTTPException(409, "That submission already "
                                     "has its file.")
        dest_dir = _sub_store_dir() / "files" / str(sub_id)
        dest_dir.mkdir(parents=True, exist_ok=True)
        tmp = dest_dir / (rec["filename"] + ".part")
        final = dest_dir / rec["filename"]
        max_bytes = _sub_max_bytes()
        h = hashlib.sha256()
        size = 0
        head = b""
        try:
            with open(tmp, "wb") as f:
                async for chunk in request.stream():
                    if not chunk:
                        continue
                    size += len(chunk)
                    if size > max_bytes:
                        raise HTTPException(
                            413, "That file is larger than the "
                                 "%d MB cap for submissions."
                                 % (max_bytes // (1024 * 1024)))
                    if len(head) < 8:
                        head = (head + chunk)[:8]
                    h.update(chunk)
                    f.write(chunk)
        except HTTPException:
            tmp.unlink(missing_ok=True)
            raise
        if size == 0:
            tmp.unlink(missing_ok=True)
            raise HTTPException(400, "No file bytes arrived.")
        ext = "." + rec["filename"].rsplit(".", 1)[-1].lower()
        if not _sub_magic_ok(ext, head):
            tmp.unlink(missing_ok=True)
            raise HTTPException(
                400, "The file's contents do not match its type "
                     "(%s) — refused." % ext)
        os.replace(tmp, final)
        digest = h.hexdigest()
        await db.execute(
            "UPDATE download_submissions SET size=?, sha256=?"
            " WHERE id=?", (size, digest, sub_id))
        await _sub_audit(db, sub_id, me, "SUBMITTED",
                         "%s — %d bytes — SHA-256 %s"
                         % (rec["filename"], size, digest))
        direct = _sub_direct(me)
        if direct:
            rec = await _sub_get(db, sub_id)
            manifest_name = await _sub_publish(db, rec, me)
            await db.execute(
                "UPDATE download_submissions SET direct=1,"
                " decided_by_id=?, decided_by_name=?, decided_at=?"
                " WHERE id=?",
                (me["id"], me.get("displayName") or "", _utcnow(),
                 sub_id))
            await _sub_audit(db, sub_id, me, "AUTO_PUBLISHED",
                             "Admin + Verified Dev badges: "
                             "published without a second approval; "
                             "manifest %s" % manifest_name)
            await db.commit()
            return {"ok": True, "status": "published",
                    "sha256": digest, "size": size}
        await db.execute(
            "UPDATE download_submissions SET status='pending'"
            " WHERE id=?", (sub_id,))
        await db.commit()
    return {"ok": True, "status": "pending",
            "sha256": digest, "size": size}


@app.post("/api/submissions/{sub_id}/approve")
async def api_submissions_approve(request: Request, sub_id: int):
    sess = await _sub_require_session(request)
    me = sess["me"]
    if not _sub_can_approve(me):
        raise HTTPException(403, "Approving downloads requires "
                                 "the Admin badge.")
    async with _sub_db() as db:
        rec = await _sub_get(db, sub_id)
        if rec is None:
            raise HTTPException(404, "Submission not found.")
        if rec["status"] != "pending":
            raise HTTPException(409, "That submission is not "
                                     "waiting for approval.")
        await _sub_publish(db, rec, me)
        await db.execute(
            "UPDATE download_submissions SET decided_by_id=?,"
            " decided_by_name=?, decided_at=? WHERE id=?",
            (me["id"], me.get("displayName") or "", _utcnow(),
             sub_id))
        await _sub_audit(db, sub_id, me, "APPROVED",
                         "approved by %s"
                         % (me.get("displayName") or ""))
        await db.commit()
    return {"ok": True, "status": "published"}


@app.post("/api/submissions/{sub_id}/reject")
async def api_submissions_reject(request: Request, sub_id: int):
    sess = await _sub_require_session(request)
    me = sess["me"]
    if not _sub_can_approve(me):
        raise HTTPException(403, "Rejecting downloads requires "
                                 "the Admin badge.")
    body = await _json_body(request)
    reason = _s(body, "reason").strip()[:300]
    if not reason:
        raise HTTPException(400, "Say why — the submitter reads "
                                 "the reason in the audit trail.")
    async with _sub_db() as db:
        rec = await _sub_get(db, sub_id)
        if rec is None:
            raise HTTPException(404, "Submission not found.")
        if rec["status"] != "pending":
            raise HTTPException(409, "That submission is not "
                                     "waiting for approval.")
        await db.execute(
            "UPDATE download_submissions SET status='rejected',"
            " decided_by_id=?, decided_by_name=?, decided_at=?,"
            " reject_reason=? WHERE id=?",
            (me["id"], me.get("displayName") or "", _utcnow(),
             reason, sub_id))
        await _sub_audit(db, sub_id, me, "REJECTED", reason)
        await db.commit()
    # The bytes go with the refusal; the record and the audit
    # trail stay (they are the trail).
    _sub_file_path(rec).unlink(missing_ok=True)
    return {"ok": True, "status": "rejected"}


@app.get("/api/submissions/{sub_id}/review-file")
async def api_submissions_review_file(request: Request,
                                      sub_id: int):
    # Approver-only review download of a PENDING submission's
    # bytes. Never a public URL: the session is revalidated
    # against Command, and the answer is an attachment with
    # nosniff, served from the store — never from the shelf.
    got = await _sub_session_async(request, fresh=True)
    if got is None:
        raise HTTPException(401, "Sign in with your Sentinel "
                                 "Command account first.")
    _sid, sess = got
    me = sess["me"]
    if not _sub_can_approve(me):
        raise HTTPException(403, "Reviewing a pending file "
                                 "requires the Admin badge.")
    async with _sub_db() as db:
        rec = await _sub_get(db, sub_id)
    if rec is None or rec["status"] not in ("pending", "published"):
        raise HTTPException(404, "Submission not found.")
    path = _sub_file_path(rec)
    if not path.is_file():
        raise HTTPException(404, "The submitted file is missing "
                                 "from the store.")
    return FileResponse(
        path, media_type="application/octet-stream",
        filename=rec["filename"],
        headers={"X-Content-Type-Options": "nosniff",
                 "Cache-Control": "no-store"})



# ------------------------------------------------------------------
# FLAGSHIP-PAGES-2026-11-26 (SITE FEATURES CREW WS2, owner order
# 2026-11-26): a real product page for each installable flagship —
# what it is, screenshots where honest captures exist, system
# requirements, install steps, the full download rows, and a
# verification section. Plus the VERIFIED-BUILD MARK on the page
# and its /products card.
#
# The mark is rendered ONLY where the release record proves all
# three legs, re-verified first-hand by this crew on 2026-11-26
# from the served bytes:
#   * signed — the product's Android APK, pulled from this shelf,
#     carries the Sentinel custody signing certificate
#     (SHA-256 _VERIFIED_SIGNER_SHA256, read with apksigner);
#   * hash-verified — the pulled bytes hash to exactly the
#     SHA-256 on the product's downloads row;
#   * source-available — the product's catalog card carries the
#     hosted source pair (archive + git bundle) with its
#     pipeline snapshot stamp.
# The mark's copy scopes the signature claim to the Android
# edition; the desktop builds' leg is the hash + source pair.
# NitroCore earns NO mark: its Windows builds carry no
# Authenticode signature (PE certificate table empty, checked
# from the served bytes 2026-11-26) — its page states the hash
# and source legs and the unsigned fact plainly instead.
#
# Screenshots are ONLY real captures from the products' own
# release records — no generated or staged images:
#   * NitroCore: the 1.1.7 release smoke-test captures
#     (nitrocore-tkinter-fix-2026-11-21/build/smoke-*.png).
#   * Ogre Browser: the desktop 1.5.0 proof-battery captures
#     (ogre-150/proof/*.png) — the real app running.
# The other flagships have no honest capture in the record, so
# their pages ship without a screenshot section (owner-device
# captures are the listed homework in the crew record).
# ------------------------------------------------------------------
_VERIFIED_SIGNER_SHA256 = (
    "e30cf3915a9a8774025d04bf3625748219ca4b9ea67bf5779cbca0a8b1f1e28d")

_FLAGSHIP_PAGES = {
    "command-app": {
        "dl": "command", "cat": "Command-App",
        "android_min": "Android 8.0 (API 26) or newer",
        "android_min_es": "Android 8.0 (API 26) o más reciente",
        "verified": True, "biometric": True, "shots": []},
    "hermes": {
        "dl": "hermes", "cat": "Hermes",
        "android_min": "Android 9 (API 28) or newer",
        "android_min_es": "Android 9 (API 28) o más reciente",
        "verified": True, "biometric": True, "shots": []},
    "sentinel-mail": {
        "dl": "mail", "cat": "Sentinel-Mail-App",
        "android_min": "Android 8.0 (API 26) or newer",
        "android_min_es": "Android 8.0 (API 26) o más reciente",
        "verified": True, "biometric": True, "shots": []},
    "sentinel-academy": {
        "dl": "academy", "cat": "Sentinel-Academy-App",
        "android_min": "Android 8.0 (API 26) or newer",
        "android_min_es": "Android 8.0 (API 26) o más reciente",
        "verified": True, "biometric": True, "shots": []},
    "aegis": {
        "dl": "aegis", "cat": "Aegis.exe",
        "android_min": "Android 9 (API 28) or newer",
        "android_min_es": "Android 9 (API 28) o más reciente",
        "verified": True, "biometric": True, "shots": []},
    "offleash-music": {
        "dl": "offleash", "cat": "OffLeash-Music",
        "android_min": "Android 8.0 (API 26) or newer",
        "android_min_es": "Android 8.0 (API 26) o más reciente",
        "verified": True, "biometric": False, "shots": []},
    "ogre-browser": {
        "dl": "ogre", "cat": "Ogre-Browser",
        "android_min": "Android 8.0 (API 26) or newer",
        "android_min_es": "Android 8.0 (API 26) o más reciente",
        "verified": True, "biometric": False,
        "shots": [
            {"file": "ogre-shields-panel.png",
             "en": "The Sentinel Shields panel in Ogre Browser "
                   "desktop: what was blocked on the page, counted "
                   "from the browser engine's own blocking log — "
                   "nothing is estimated.",
             "es": "El panel Sentinel Shields en Ogre Browser de "
                   "escritorio: lo que se bloqueó en la página, "
                   "contado desde el registro de bloqueo del propio "
                   "motor del navegador — nada es una estimación."},
            {"file": "ogre-desktop-proof.png",
             "en": "Ogre Browser desktop running its "
                   "cosmetic-filtering proof page: the ad-shaped "
                   "target element is hidden by the engine, and "
                   "the status bar reports 1 blocked.",
             "es": "Ogre Browser de escritorio con su página de "
                   "prueba de filtrado cosmético: el elemento con "
                   "forma de anuncio está oculto por el motor y la "
                   "barra de estado marca 1 bloqueado."}]},
    "nitrocore": {
        "dl": "nitrocore", "cat": "NitroCore",
        "android_min": None, "android_min_es": None,
        "verified": False, "biometric": False,
        "shots": [
            {"file": "nitrocore-standalone.png",
             "en": "NitroCore 1.1.7 (standalone edition) at its "
                   "release smoke test: live CPU, memory and disk "
                   "readouts, the Gaming and Cybersecurity "
                   "profiles, and Preview only on — nothing is "
                   "touched until you run a step.",
             "es": "NitroCore 1.1.7 (edición independiente) en su "
                   "prueba de humo de lanzamiento: lecturas en vivo "
                   "de CPU, memoria y disco, los perfiles Gaming y "
                   "Cybersecurity, y la vista previa activada — "
                   "nada se toca hasta que ejecutas un paso."},
            {"file": "nitrocore-portable.png",
             "en": "The portable edition in the same smoke test: "
                   "the Registry Optimization step spells out "
                   "exactly what it would change before anything "
                   "is applied, and the previous values can be "
                   "restored.",
             "es": "La edición portable en la misma prueba: el "
                   "paso de optimización del registro detalla "
                   "exactamente qué cambiaría antes de aplicar "
                   "nada, y los valores anteriores se pueden "
                   "restaurar."}]},
}

# Downloads-slug keyed view for the /products cards (mark + link).
_FLAGSHIP_BY_DL = {spec["dl"]: {"page": page,
                                "verified": spec["verified"]}
                   for page, spec in _FLAGSHIP_PAGES.items()}


def _flagship_meta_description(name, tagline, lang):
    # SITE-TECHNICAL-SWEEP-2026-11-27: the flagship pages composed
    # their meta/OG descriptions as name + full catalog tagline +
    # a boilerplate suffix, which ran 167-336 chars on all 16
    # flagship pages (EN+ES) — past the ~160-char snippet limit
    # the 2026-11-20 OpenSEO pass restored everywhere else. Compose
    # here instead: strip a tagline that already opens with the
    # product name (OffLeash's tagline does, which doubled the name
    # in the snippet), then trim at a word boundary so the whole
    # description fits the limit. Body copy is untouched.
    suffix = (" Descargas, requisitos del sistema, pasos de "
              "instalación y verificación de la compilación."
              if lang == "es" else
              " Downloads, system requirements, install steps and "
              "build verification.")
    body = (tagline or "").strip()
    if body.lower().startswith(name.lower()):
        body = body[len(name):].lstrip(" \u2014-:|").strip()
    prefix = "%s \u2014 " % name
    # The rendered attribute is HTML-escaped (' -> &#39;, & ->
    # &amp;), which can add a few chars over the raw length —
    # trim against the ESCAPED length so the served attribute
    # itself fits the limit.
    import html as _html
    budget = 160 - len(_html.escape(prefix + suffix, quote=True))
    while body and len(_html.escape(
            prefix + body + suffix, quote=True)) > 160:
        cut = body[:budget].rsplit(" ", 1)[0]
        if not cut or cut == body:
            break
        body = cut.rstrip(" ,;:\u2014-")
    return prefix + body + suffix


def _flagship_ctx(page, lang):
    spec = _FLAGSHIP_PAGES[page]
    dl = next((p for p in _downloads_view()
               if p["slug"] == spec["dl"]), None)
    cat = next((e for e in _catalog_view()
                if e["name"] == spec["cat"]), None)
    if dl is None or cat is None:
        return None
    kinds = [e["kind"] for e in dl["editions"]]
    shots = [{"file": s["file"],
              "caption": s["es" if lang == "es" else "en"]}
             for s in spec["shots"]]
    return {
        "page": page, "name": dl["name"], "tagline": dl["tagline"],
        "meta_description": _flagship_meta_description(
            dl["name"], dl["tagline"], lang),
        "description": cat.get("description") or "",
        "product": dl, "catalog": cat,
        "verified": spec["verified"],
        "signer_sha256": _VERIFIED_SIGNER_SHA256,
        "android_min": (spec["android_min_es"] if lang == "es"
                        else spec["android_min"]),
        "biometric": spec["biometric"], "shots": shots,
        "has_android": "APK" in kinds,
        "has_deb": any(".deb" in k for k in kinds),
        "has_exe": any(".exe" in k for k in kinds),
        "has_zip": any(".zip" in k for k in kinds),
        "es_path": "/es/productos/" + page,
        "en_path": "/products/" + page,
    }


@app.get("/products/{page}", response_class=HTMLResponse)
async def flagship_page(request: Request, page: str):
    if page not in _FLAGSHIP_PAGES:
        raise HTTPException(status_code=404, detail="Not found")
    ctx = _ctx(request)
    fp = _flagship_ctx(page, "en")
    if fp is None:
        raise HTTPException(status_code=404, detail="Not found")
    ctx.update({"fp": fp})
    return templates.TemplateResponse(request, "product_page.html",
                                      ctx)


@app.get("/es/productos/{page}", response_class=HTMLResponse)
async def flagship_page_es(request: Request, page: str):
    if page not in _FLAGSHIP_PAGES:
        raise HTTPException(status_code=404, detail="Not found")
    ctx = _ctx(request, lang="es")
    fp = _flagship_ctx(page, "es")
    if fp is None:
        raise HTTPException(status_code=404, detail="Not found")
    ctx.update({"fp": fp})
    return templates.TemplateResponse(request,
                                      "product_page_es.html", ctx)



@app.post("/api/ticket")
async def api_ticket(request: Request):
    """Get Help ticket intake — stores a ticket, no login required."""
    rate_limit(request, max_hits=10)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    name, email, subject, message = (_s(body, k).strip()
                                    for k in ("name", "email", "subject", "message"))
    if not name or not email or "@" not in email or not subject or not message:
        raise HTTPException(400, "Name, valid email, subject, and message are required.")
    if len(message) > 8000:
        raise HTTPException(400, "Message is too long (8000 chars max).")
    prio = (_s(body, "priority") or "Normal").strip().capitalize()
    if prio not in ("Low", "Normal", "High"):
        prio = "Normal"  # public can never file Critical
    async with await _db() as db:
        cur = await db.execute(
            "INSERT INTO tickets(created_at,name,email,phone,category,priority,subject,message,ip)"
            " VALUES(?,?,?,?,?,?,?,?,?)",
            (_utcnow(), name[:120], email[:160], _s(body, "phone")[:40],
             _s(body, "category")[:80], prio, subject[:200], message,
             _client_ip(request)))
        await db.commit()
        tid = cur.lastrowid
    log.info("ticket #%s opened", tid)
    return {"ok": True, "ticket_id": tid}


# BOOKING-2026-10-31: the booking category is the flag both sides
# read. A booking request is stored as a ticket with EXACTLY this
# category; Sentinel Command's ticket bridge (ITEM6) imports it
# like any website ticket and, on this category, also files it as
# a CRM Lead tagged "booking-request" (see the bridge note in
# Command's server.py). The structured message lines below are the
# shared format: Command copies them into the Lead's notes and
# reads the Preferred date line back as the Lead's follow-up date.
BOOKING_CATEGORY = "Booking request"


@app.post("/api/book")
async def api_book(request: Request):
    """Book an Appointment intake — a booking REQUEST, never a
    confirmed slot. Same discipline as /api/ticket and /api/contact:
    rate-limited, Turnstile-verified before anything is stored
    (fail-closed), and every field validated server-side. The row
    lands in the tickets table in the ticket intake's own shape, so
    the existing Command bridge picks it up unchanged."""
    rate_limit(request, max_hits=10)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    name = _s(body, "name").strip()
    email = _s(body, "email").strip()
    phone = _s(body, "phone").strip()
    service = _s(body, "service").strip()
    pref_date = _s(body, "pref_date").strip()
    pref_window = _s(body, "pref_window").strip()
    details = _s(body, "details").strip()
    if not name:
        raise HTTPException(400, "Your name is required.")
    if not email and not phone:
        raise HTTPException(
            400, "Give a phone number or an email — Sentinel "
                 "confirms every appointment by phone or email.")
    if email and "@" not in email:
        raise HTTPException(400, "That email does not look right.")
    if phone:
        digits = sum(1 for ch in phone if ch.isdigit())
        if (len(phone) > 40 or digits < 7
                or any(not (ch.isdigit() or ch in " +()-.")
                       for ch in phone)):
            raise HTTPException(
                400, "That phone number does not look right.")
    if service not in CONTACT_SERVICES:
        raise HTTPException(400, "Please pick a service from the list.")
    parsed_date = None
    if pref_date and len(pref_date) == 10:
        try:
            parsed_date = datetime.strptime(pref_date, "%Y-%m-%d").date()
        except ValueError:
            parsed_date = None
    if parsed_date is None:
        raise HTTPException(400, "Please pick a preferred date.")
    if parsed_date < datetime.now(_CHICAGO_TZ).date():
        raise HTTPException(
            400, "That date has already passed — please pick a "
                 "date coming up.")
    if pref_window not in CONTACT_TIME_WINDOWS:
        raise HTTPException(400, "Please pick a time window from the list.")
    if len(details) > 2000:
        raise HTTPException(400, "Details are too long (2000 chars max).")
    subject = (f"Booking request — {service} — {pref_date} "
               f"({pref_window})")[:200]
    message = "\n".join([
        "Booking request — a request, not a confirmed appointment. "
        "Sentinel confirms every appointment by phone or email.",
        "",
        f"Service: {service}",
        f"Preferred date: {pref_date}",
        f"Preferred time window: {pref_window} (America/Chicago)",
        f"Phone: {phone or '—'}",
        f"Email: {email or '—'}",
        "",
        "Details:",
        details or "No details given.",
    ])
    async with await _db() as db:
        cur = await db.execute(
            "INSERT INTO tickets(created_at,name,email,phone,category,"
            "priority,subject,message,ip) VALUES(?,?,?,?,?,?,?,?,?)",
            (_utcnow(), name[:120], email[:160], phone[:40],
             BOOKING_CATEGORY, "Normal", subject, message,
             _client_ip(request)))
        await db.commit()
        tid = cur.lastrowid
    log.info("booking request #%s received", tid)
    return {"ok": True, "ticket_id": tid}


# EXPANSION-2026-11-03 (item 1): the Client Intake Wizard's
# bridge contract. An intake submission is stored as a ticket
# with EXACTLY this category; Sentinel Command's ticket bridge
# imports it like any website ticket and, on this category, also
# files it into the lead pipeline (cf_leads) through the
# pipeline's own ingest (_cf2_ingest_lead — the same email
# dedupe the pipeline pins), with the source tagged
# 'intake-wizard' — the /api/book and /api/contact bridge
# pattern extended to the wizard. The structured lines below
# are the shared format: Command copies them into the lead's
# notes verbatim, so service, business size, and urgency are
# what qualify the lead in the pipeline. Like a contact inquiry,
# NO onboarding autopilot runs and no client is auto-created:
# the lead sits in the pipeline as state 'new' until a human
# works it.
INTAKE_CATEGORY = "Intake wizard"
# The wizard's service vocabulary IS the price book: the names
# in PRICES_SERVICES (the site's published price-book rows,
# whose figures — when published — come from Command's price
# book), plus the honest "not sure".
INTAKE_SERVICES = tuple(name for name, _p, _f in PRICES_SERVICES) + (
    "Not sure yet",)
INTAKE_BUSINESS_SIZES = ("Just me", "2–10 people", "11–50 people",
                         "51–200 people", "More than 200 people",
                         "A home, not a business")
INTAKE_URGENCIES = ("Something is wrong right now", "This week",
                    "This month", "Planning ahead — no rush")

# SWEEP2-C1 velocity caps (bug-sweeps-x10 sweep2 §C; WITHOUT-ME
# audit 2026-11-15 §2.9 — spec APPROVED). Turnstile (armed
# 2026-11-15) stops bots; these three controls stop the distinct-
# email junk a scripted poster rotating IPs could otherwise mint
# into Command's Pipeline without limit:
#   (1) a cross-IP per-email cap — the same normalized email may
#       file at most _INTAKE_EMAIL_DAILY_CAP intakes per day,
#       counted from the durable tickets table (so the cap holds
#       across IPs and across restarts), normalized exactly as the
#       pipeline's own dedupe normalizes (lower(trim(email))).
#       Over-cap submissions are dropped SILENTLY ({"ok": True},
#       nothing stored) — the endpoint's honeypot discipline: a
#       hard refusal would be an oracle confirming to any prober
#       that an address has already filed today.
#   (2) a global daily ceiling — once _INTAKE_DAILY_CEILING
#       intakes are stored in a day, further submissions fail SOFT
#       to the contact copy (the wizard's error path appends the
#       standing "email sentinel@sentinelsafeguard.net or call
#       816-533-8418" line) instead of storing. Global state is
#       the same for everyone, so this one may speak plainly. The
#       figure is the recorded coordinator interpretation (the
#       spec fixed no number): legitimate volume is ~0/day today,
#       so 50 is far above any plausible real day while bounding
#       a flood to 50 stored rows/day worst case.
#   (3) a dedicated rate bucket — the handler's per-IP limiter
#       runs in bucket "intake", separate from the shared form
#       bucket (see rate_limit).
# "Per day" is the America/Chicago calendar day (the estate's
# business day — the _chicago_day_start_epoch precedent).
_INTAKE_EMAIL_DAILY_CAP = 3
_INTAKE_DAILY_CEILING = 50


def _intake_day_bounds():
    """(start, end) ISO-UTC strings bounding TODAY in
    America/Chicago. tickets.created_at is _utcnow() ISO text, so
    string bounds compare exactly."""
    start = datetime.fromtimestamp(
        _chicago_day_start_epoch(0), timezone.utc)
    end = datetime.fromtimestamp(
        _chicago_day_start_epoch(-1), timezone.utc)
    return (start.isoformat(timespec="seconds"),
            end.isoformat(timespec="seconds"))


@app.post("/api/intake")
async def api_intake(request: Request):
    """Client Intake Wizard intake — same discipline as
    /api/book and /api/contact: rate-limited, Turnstile-verified
    BEFORE anything is stored (fail-closed, exactly the contact
    bridge's gate), a honeypot field real visitors never see or
    fill, and every field validated server-side against the
    wizard's vocabularies. The row lands in the tickets table in
    the ticket intake's own shape, so the existing Command
    bridge picks it up unchanged."""
    # SWEEP2-C1 control (3): the intake's own rate bucket,
    # separate from the shared per-IP form bucket.
    rate_limit(request, max_hits=10, bucket="intake")
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    # Honeypot: a filled trap field means a bot. Answer like a
    # success (no oracle) and store nothing, anywhere.
    if _s(body, "website").strip():
        log.info("intake honeypot tripped; submission dropped")
        return {"ok": True}
    name = _s(body, "name").strip()
    email = _s(body, "email").strip()
    phone = _s(body, "phone").strip()
    business = _s(body, "business").strip()
    service = _s(body, "service").strip()
    business_size = _s(body, "business_size").strip()
    urgency = _s(body, "urgency").strip()
    details = _s(body, "details").strip()
    if not name:
        raise HTTPException(400, "Your name is required.")
    if not email or "@" not in email:
        raise HTTPException(
            400, "A valid email is required — the lead is filed "
                 "under it and Sentinel replies to it.")
    if phone:
        digits = sum(1 for ch in phone if ch.isdigit())
        if (len(phone) > 40 or digits < 7
                or any(not (ch.isdigit() or ch in " +()-.")
                       for ch in phone)):
            raise HTTPException(
                400, "That phone number does not look right.")
    if len(business) > 160:
        raise HTTPException(400, "Business name is too long.")
    if service not in INTAKE_SERVICES:
        raise HTTPException(400, "Please pick a service from the list.")
    if business_size not in INTAKE_BUSINESS_SIZES:
        raise HTTPException(
            400, "Please pick the size closest to yours.")
    if urgency not in INTAKE_URGENCIES:
        raise HTTPException(400, "Please pick how urgent this is.")
    if len(details) > 2000:
        raise HTTPException(400, "Details are too long (2000 chars max).")
    subject = (f"Intake wizard — {service} — "
               f"{business or name}")[:200]
    message = "\n".join([
        "Project intake from the Sentinel Safeguard website "
        "(intake wizard).",
        "",
        f"Service: {service}",
        f"Business: {business or '—'}",
        f"Business size: {business_size}",
        f"Urgency: {urgency}",
        f"Phone: {phone or '—'}",
        f"Email: {email}",
        "",
        "What they need:",
        details or "No details given.",
    ])
    day_start, day_end = _intake_day_bounds()
    email_norm = email.strip().lower()
    async with await _db() as db:
        # SWEEP2-C1 control (2): the global daily ceiling fails
        # soft to the contact copy instead of storing.
        total_today = (await (await db.execute(
            "SELECT COUNT(*) FROM tickets WHERE category=? "
            "AND created_at>=? AND created_at<?",
            (INTAKE_CATEGORY, day_start, day_end))).fetchone())[0]
        if total_today >= _INTAKE_DAILY_CEILING:
            log.warning(
                "intake daily ceiling reached (%s stored today); "
                "submission soft-failed to the contact copy",
                total_today)
            raise HTTPException(
                429, "Today's online intake list is full, so "
                     "nothing was filed — please contact us "
                     "directly and we will take it from there.")
        # SWEEP2-C1 control (1): the cross-IP per-email cap,
        # counted from stored rows (any source IP), normalized
        # exactly as the pipeline dedupes. Over-cap drops
        # silently — the honeypot's no-oracle discipline.
        same_email_today = (await (await db.execute(
            "SELECT COUNT(*) FROM tickets WHERE category=? "
            "AND created_at>=? AND created_at<? "
            "AND lower(trim(email))=?",
            (INTAKE_CATEGORY, day_start, day_end,
             email_norm))).fetchone())[0]
        if same_email_today >= _INTAKE_EMAIL_DAILY_CAP:
            log.info(
                "intake per-email daily cap reached (%s today); "
                "submission dropped without storing",
                same_email_today)
            return {"ok": True}
        cur = await db.execute(
            "INSERT INTO tickets(created_at,name,email,phone,category,"
            "priority,subject,message,ip) VALUES(?,?,?,?,?,?,?,?,?)",
            (_utcnow(), name[:120], email[:160], phone[:40],
             INTAKE_CATEGORY, "Normal", subject, message,
             _client_ip(request)))
        await db.commit()
        tid = cur.lastrowid
    log.info("intake wizard submission #%s received", tid)
    return {"ok": True, "ticket_id": tid}


# GROWTH-2026-11-07 (Lane SITE-A, Item 1): the KC Business
# Security Scorecard. Ten plain-language questions in six areas;
# the grade, the per-area breakdown, and the three
# highest-impact fixes are ALL derived from the visitor's own
# answers by the rule in _scorecard_grade — weakest areas
# first, each contributing the fix for its weakest answer. No
# generic filler, no invented statistics, no fear copy.
#
# The email gate: entering an email (a) subscribes the address
# through the site's EXISTING newsletter double opt-in
# machinery (_newsletter_subscribe — a pending record plus a
# confirmation email; nothing is confirmed until the emailed
# link is clicked) and (b) files the lead into Sentinel
# Command's Pipeline through the intake pattern: a ticket row
# with SCORECARD_CATEGORY and the structured lines below,
# which the Command bridge imports like any website ticket
# and files as a pipeline lead. The answers are stored ONLY
# in that Command-bound lead record — the site keeps no
# separate answers store.
SCORECARD_CATEGORY = "Security scorecard"
SCORECARD_AREAS = [
    ("passwords", "Passwords & sign-ins",
     "Contraseñas e inicios de sesión"),
    ("backups", "Backups", "Copias de seguridad"),
    ("updates", "Updates", "Actualizaciones"),
    ("email", "Email habits", "Hábitos de correo electrónico"),
    ("wifi", "Wi-Fi & connected devices",
     "Wi-Fi y dispositivos conectados"),
    ("devices", "Devices & people", "Dispositivos y personas"),
]
# Each question: id, area, question (EN, ES), options as
# (label EN, label ES, points 0-2), and the fix (EN, ES) the
# question contributes when it is its area's weakest answer.
SCORECARD_QUESTIONS = [
    ("pw_mfa", "passwords",
     "Is two-step sign-in (multi-factor authentication, MFA) "
     "turned on for your email and banking?",
     "¿La verificación en dos pasos (MFA) está activada en tu "
     "correo electrónico y tu banca?",
     [("Yes, on the important accounts",
       "Sí, en las cuentas importantes", 2),
      ("On some of them", "En algunas de ellas", 1),
      ("No, or I am not sure", "No, o no estoy seguro", 0)],
     "Turn on two-step sign-in (MFA) for your email first, "
     "then banking and anything that can reset other "
     "passwords. It is free, and it stops most account "
     "takeovers cold.",
     "Activa la verificación en dos pasos (MFA) primero en tu "
     "correo electrónico, y luego en la banca y en todo lo que "
     "pueda restablecer otras contraseñas. Es gratis y detiene "
     "la mayoría de los robos de cuentas."),
    ("pw_unique", "passwords",
     "Does every account have its own password, or does the "
     "same password get reused?",
     "¿Cada cuenta tiene su propia contraseña, o se reutiliza "
     "la misma?",
     [("Every account has its own password",
       "Cada cuenta tiene su propia contraseña", 2),
      ("Some passwords are shared or reused",
       "Algunas contraseñas se comparten o se reutilizan", 1),
      ("The same password gets reused a lot",
       "La misma contraseña se reutiliza mucho", 0)],
     "Give every account its own password — a password "
     "manager makes this painless, and it means one leaked "
     "password cannot open everything else.",
     "Dale a cada cuenta su propia contraseña: un gestor de "
     "contraseñas lo hace fácil, y así una contraseña filtrada "
     "no puede abrir todo lo demás."),
    ("bk_tested", "backups",
     "If your main computer died tonight, could you get your "
     "files back?",
     "Si tu computadora principal muriera esta noche, "
     "¿podrías recuperar tus archivos?",
     [("Yes — I have a backup and I have tested restoring it",
       "Sí: tengo una copia y he probado restaurarla", 2),
      ("I have a backup, but I have never tested it",
       "Tengo una copia, pero nunca he probado restaurarla", 1),
      ("No backup, or I am not sure",
       "No tengo copia, o no estoy seguro", 0)],
     "Set up a backup that runs on its own, then test "
     "restoring one file from it. An untested backup is a "
     "hope, not a backup.",
     "Configura una copia de seguridad que se haga sola y "
     "luego prueba restaurar un archivo de ella. Una copia no "
     "probada es una esperanza, no una copia."),
    ("bk_separate", "backups",
     "Is at least one copy of your important files kept "
     "somewhere separate from the computer itself?",
     "¿Al menos una copia de tus archivos importantes está "
     "guardada en un lugar separado de la computadora?",
     [("Yes — a separate copy exists (cloud or offline drive)",
       "Sí: existe una copia separada (nube o disco "
       "desconectado)", 2),
      ("A copy exists, but it stays plugged in all the time",
       "Existe una copia, pero siempre está conectada", 1),
      ("Everything lives in one place",
       "Todo vive en un solo lugar", 0)],
     "Keep one copy of your important files somewhere "
     "separate — cloud storage, or a drive that is unplugged "
     "when it is not backing up — so one failure or one "
     "ransomware attack cannot take every copy.",
     "Guarda una copia de tus archivos importantes en un "
     "lugar separado (la nube, o un disco que se desconecta "
     "cuando no está copiando), para que una falla o un ataque "
     "de ransomware no se lleve todas las copias."),
    ("up_auto", "updates",
     "Do your computers and phones install updates on their "
     "own?",
     "¿Tus computadoras y teléfonos instalan las "
     "actualizaciones por sí solos?",
     [("Yes — automatic updates are on",
       "Sí: las actualizaciones automáticas están activadas", 2),
      ("We update when we get around to it",
       "Actualizamos cuando tenemos tiempo", 1),
      ("Updates get postponed or ignored",
       "Las actualizaciones se posponen o se ignoran", 0)],
     "Turn on automatic updates for every computer, phone, "
     "and the router. Updates close the holes attackers walk "
     "through, and automatic means it actually happens.",
     "Activa las actualizaciones automáticas en cada "
     "computadora, teléfono y el router. Las actualizaciones "
     "cierran los huecos por donde entran los atacantes, y si "
     "son automáticas, de verdad ocurren."),
    ("em_check", "email",
     "An unexpected email asks you to click a link or open an "
     "attachment. What usually happens?",
     "Un correo inesperado te pide hacer clic en un enlace o "
     "abrir un archivo. ¿Qué suele pasar?",
     [("We check the sender, and if in doubt we contact them "
       "another way",
       "Revisamos el remitente y, si hay duda, contactamos "
       "por otro canal", 2),
      ("We glance at it — if it looks right, we click",
       "Le echamos un vistazo: si parece correcto, hacemos "
       "clic", 1),
      ("We click — it usually looks legitimate",
       "Hacemos clic: normalmente parece legítimo", 0)],
     "Make it a habit: an unexpected link, invoice, or "
     "payment request gets checked through a second channel "
     "first — call the number you already have, not the one "
     "in the email — before anyone clicks or pays.",
     "Crea el hábito: un enlace, una factura o una solicitud "
     "de pago inesperados se verifican primero por un segundo "
     "canal (llama al número que ya tienes, no al del correo) "
     "antes de que alguien haga clic o pague."),
    ("em_spoof", "email",
     "Does your business email have the anti-spoofing records "
     "(SPF, DKIM, and DMARC) set up?",
     "¿El correo de tu negocio tiene configurados los "
     "registros contra suplantación (SPF, DKIM y DMARC)?",
     [("Yes, they are set up", "Sí, están configurados", 2),
      ("I am not sure", "No estoy seguro", 1),
      ("No", "No", 0)],
     "Ask whoever runs your email to set up SPF, DKIM, and "
     "DMARC. They are free DNS records that make it harder "
     "for criminals to send mail pretending to be your "
     "business.",
     "Pide a quien administra tu correo que configure SPF, "
     "DKIM y DMARC. Son registros DNS gratuitos que dificultan "
     "que los delincuentes envíen correo haciéndose pasar por "
     "tu negocio."),
    ("wf_separate", "wifi",
     "Is your business Wi-Fi separate from guest Wi-Fi?",
     "¿El Wi-Fi de tu negocio está separado del Wi-Fi de "
     "invitados?",
     [("Yes — separate networks, and a strong password on the "
       "business side",
       "Sí: redes separadas y contraseña fuerte en la del "
       "negocio", 2),
      ("One network for everything, but a strong password",
       "Una sola red para todo, pero con contraseña fuerte", 1),
      ("One network for everyone, or the default password",
       "Una red para todos, o la contraseña de fábrica", 0)],
     "Put guests and smart devices on a separate guest "
     "network, and give the business network a long, unique "
     "password. Visitors and gadgets should never share a "
     "network with your records.",
     "Pon a los invitados y los dispositivos inteligentes en "
     "una red de invitados separada, y dale a la red del "
     "negocio una contraseña larga y única. Las visitas y los "
     "aparatos nunca deben compartir red con tus registros."),
    ("wf_router", "wifi",
     "Has the router's default admin password been changed "
     "from the one printed on the label?",
     "¿La contraseña de administrador del router se cambió "
     "de la que viene impresa en la etiqueta?",
     [("Yes, it has been changed", "Sí, se cambió", 2),
      ("I am not sure", "No estoy seguro", 1),
      ("No — it is still the default", "No: sigue siendo la "
       "de fábrica", 0)],
     "Change the router's admin password from the default — "
     "default passwords are public knowledge — and check for "
     "a router firmware update while you are in there.",
     "Cambia la contraseña de administrador del router: las "
     "contraseñas de fábrica son de conocimiento público. Y "
     "de paso, busca una actualización de firmware del router."),
    ("dv_offboard", "devices",
     "When someone leaves the business, is their access "
     "turned off the same day?",
     "Cuando alguien deja el negocio, ¿su acceso se desactiva "
     "el mismo día?",
     [("Yes — the same day", "Sí: el mismo día", 2),
      ("Within a week or so", "En una semana, más o menos", 1),
      ("Not reliably — accounts can stay active",
       "No siempre: las cuentas pueden quedar activas", 0),
      ("It is just me — nobody else has access",
       "Soy solo yo: nadie más tiene acceso", 2)],
     "Keep a short list of who has access to what, and turn "
     "accounts off the day someone leaves. Old accounts are "
     "open doors nobody is watching.",
     "Lleva una lista corta de quién tiene acceso a qué, y "
     "desactiva las cuentas el día en que alguien se va. Las "
     "cuentas viejas son puertas abiertas que nadie vigila."),
]
SCORECARD_QUESTIONS_BY_ID = {q[0]: q for q in SCORECARD_QUESTIONS}
SCORECARD_MAX = sum(max(o[2] for o in q[4])
                    for q in SCORECARD_QUESTIONS)
# Grade bands: (minimum percent, letter), checked in order.
SCORECARD_BANDS = ((90, "A"), (75, "B"), (60, "C"), (40, "D"))


def _scorecard_grade(answers):
    """Pure grading for the scorecard. `answers` maps question
    id -> chosen option index (already validated). Returns the
    score percent, the letter grade, the per-area breakdown,
    and the THREE highest-impact fixes: the weakest areas
    first (ties keep the canonical area order), each
    contributing the fix of its weakest answer in that area
    (ties keep question order)."""
    area_got = {key: 0 for key, _en, _es in SCORECARD_AREAS}
    area_max = {key: 0 for key, _en, _es in SCORECARD_AREAS}
    total = 0
    weakest = {}  # area -> (points, question)
    for q in SCORECARD_QUESTIONS:
        qid, area, _qen, _qes, options, _fen, _fes = q
        idx = answers[qid]
        points = options[idx][2]
        qmax = max(o[2] for o in options)
        total += points
        area_got[area] += points
        area_max[area] += qmax
        cur = weakest.get(area)
        if cur is None or points < cur[0]:
            weakest[area] = (points, q)
    pct = round(100 * total / SCORECARD_MAX) if SCORECARD_MAX else 0
    grade = "F"
    for floor, letter in SCORECARD_BANDS:
        if pct >= floor:
            grade = letter
            break
    areas = []
    for key, name_en, name_es in SCORECARD_AREAS:
        apct = (round(100 * area_got[key] / area_max[key])
                if area_max[key] else 0)
        areas.append({"key": key, "name_en": name_en,
                      "name_es": name_es, "pct": apct})
    order = {key: i for i, (key, _e, _s) in enumerate(
        SCORECARD_AREAS)}
    ranked = sorted(areas, key=lambda a: (a["pct"], order[a["key"]]))
    fixes = []
    for a in ranked[:3]:
        _pts, q = weakest[a["key"]]
        fixes.append({"area": a["key"], "area_en": a["name_en"],
                      "area_es": a["name_es"],
                      "question_id": q[0],
                      "fix_en": q[5], "fix_es": q[6]})
    return {"score_pct": pct, "grade": grade, "areas": areas,
            "top_fixes": fixes, "total_points": total,
            "max_points": SCORECARD_MAX}


@app.post("/api/scorecard")
async def api_scorecard(request: Request):
    """Security Scorecard submission — the email gate. Same
    discipline as /api/intake: rate-limited, Turnstile-verified
    BEFORE anything is stored, honeypot, every answer validated
    server-side against the question vocabulary, and the grade
    recomputed here (the client's own math is never trusted).
    On success BOTH doors run: the newsletter double opt-in
    (_newsletter_subscribe — pending record + confirmation
    email, never a faked confirmed state) and the Pipeline lead
    (a ticket row in the intake shape with SCORECARD_CATEGORY
    and the structured lines Command's bridge files into the
    pipeline). The full graded result is returned so the page
    can reveal the breakdown and the top three fixes."""
    rate_limit(request, max_hits=10)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    if _s(body, "website").strip():
        log.info("scorecard honeypot tripped; submission dropped")
        return {"ok": True}
    email = _s(body, "email").strip().lower()
    if not _breach_email_shape(email):
        raise HTTPException(400, "A valid email is required.")
    name = _s(body, "name").strip()
    business = _s(body, "business").strip()
    if len(business) > 160:
        raise HTTPException(400, "Business name is too long.")
    lang = _s(body, "lang").strip().lower()
    if lang not in ("en", "es"):
        lang = "en"
    raw = body.get("answers")
    if not isinstance(raw, dict):
        raise HTTPException(400, "Please answer every question.")
    answers = {}
    for q in SCORECARD_QUESTIONS:
        idx = raw.get(q[0])
        if isinstance(idx, bool) or not isinstance(idx, int) \
                or idx < 0 or idx >= len(q[4]):
            raise HTTPException(
                400, "Please answer every question.")
        answers[q[0]] = idx
    result = _scorecard_grade(answers)
    area_names = {a["key"]: (a["name_en"] if lang == "en"
                             else a["name_es"])
                  for a in result["areas"]}
    lines = [
        "Security scorecard from the Sentinel Safeguard website.",
        "",
        f"Score: {result['score_pct']}% (grade {result['grade']})",
        f"Business: {business or '—'}",
        f"Email: {email}",
        "",
        "Per-area results:",
    ]
    for a in result["areas"]:
        nm = a["name_es"] if lang == "es" else a["name_en"]
        lines.append(f"- {nm}: {a['pct']}%")
    lines += ["", "Top three fixes from their answers:"]
    for i, f in enumerate(result["top_fixes"], 1):
        fx = f["fix_es"] if lang == "es" else f["fix_en"]
        lines.append(f"{i}. [{area_names[f['area']]}] {fx}")
    lines += ["", "Answers:"]
    for q in SCORECARD_QUESTIONS:
        opt = q[4][answers[q[0]]]
        label = opt[1] if lang == "es" else opt[0]
        lines.append(f"- {q[0]}: {label} ({opt[2]}/2)")
    subject = (f"Security scorecard — {result['grade']} "
               f"({result['score_pct']}%) — "
               f"{business or name or email}")[:200]
    async with await _db() as db:
        cur = await db.execute(
            "INSERT INTO tickets(created_at,name,email,phone,category,"
            "priority,subject,message,ip) VALUES(?,?,?,?,?,?,?,?,?)",
            (_utcnow(), (name or "Scorecard visitor")[:120],
             email[:160], "", SCORECARD_CATEGORY, "Normal",
             subject, "\n".join(lines), _client_ip(request)))
        await db.commit()
        tid = cur.lastrowid
    try:
        _newsletter_subscribe(email)
    except Exception:
        log.warning("scorecard: newsletter subscribe failed",
                    exc_info=True)
    log.info("scorecard submission #%s received (grade %s)",
             tid, result["grade"])
    return {"ok": True, "ticket_id": tid,
            "score_pct": result["score_pct"],
            "grade": result["grade"],
            "areas": [{"key": a["key"],
                       "name": a["name_es"] if lang == "es"
                       else a["name_en"],
                       "pct": a["pct"]} for a in result["areas"]],
            "top_fixes": [
                {"area": f["area"],
                 "area_name": area_names[f["area"]],
                 "fix": f["fix_es"] if lang == "es"
                 else f["fix_en"]}
                for f in result["top_fixes"]]}


# -------------------------------------------- guided home check
# FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 18): the Guided Home
# Check (/home-check + /es/revision-del-hogar) — a room-by-room
# walkthrough answered IN THE BROWSER. STATELESS by construction:
# there is NO submission endpoint, no form, and no storage — the
# page renders questions + fixes, and static/js/home-check.js
# builds the visitor's fix-first list locally from the answers
# (it makes no network request and writes no storage of any
# kind). HONESTY: this is GUIDANCE — the page carries no score,
# no grade, and no assessment language; the Security Scorecard
# owns scores. The checks and fixes mirror the estate's own
# guidance: the /library explainers (router firmware, password
# managers, MFA fatigue / passkeys, backup restore-testing), the
# printable checklists (checklists/home-network-safety.md and
# small-business-first-week.md — passwords + MFA first, backups
# tested, updates automatic, cameras' defaults changed first),
# and the Scorecard's fix texts where a check overlaps one.
# Priority is the fix-first ordering the summary sorts by:
# account takeover first (MFA, unique passwords), then the
# router's default door, tested backups, and automatic updates,
# then the rest in checklist order.
# Each check: (id, priority, library slug or None, question EN,
# question ES, fix EN, fix ES).
HOME_CHECK_ROOMS = [
    ("network", "Router & Wi-Fi", "Router y Wi-Fi", [
        ("rt_admin", 3, "router-firmware-updates",
         "Has the router's admin password been changed from the "
         "one printed on the label?",
         "¿La contraseña de administrador del router se cambió "
         "de la que viene impresa en la etiqueta?",
         "Change the router's admin password to a long, unique "
         "one used nowhere else — default passwords are public "
         "knowledge.",
         "Cambia la contraseña de administrador del router por "
         "una larga y única, que no uses en ningún otro lugar: "
         "las de fábrica son de conocimiento público."),
        ("rt_wpa", 12, None,
         "Does your Wi-Fi use WPA2 or WPA3 security with a long "
         "passphrase (not a short or clever password)?",
         "¿Tu Wi-Fi usa seguridad WPA2 o WPA3 con una frase "
         "larga (no una contraseña corta ni ingeniosa)?",
         "Set WPA2 or WPA3 in the Wi-Fi settings with a long "
         "passphrase — a long phrase beats a short clever "
         "password — and retire WEP or open networks entirely.",
         "Pon WPA2 o WPA3 en los ajustes del Wi-Fi con una "
         "frase larga — una frase larga supera a una contraseña "
         "corta e ingeniosa — y retira por completo las redes "
         "WEP o abiertas."),
        ("rt_firmware", 9, "router-firmware-updates",
         "Is the router's firmware up to date, or set to update "
         "itself?",
         "¿El firmware del router está actualizado, o "
         "configurado para actualizarse solo?",
         "Update the router firmware, and turn on automatic "
         "updates if the router offers them — the router is the "
         "front door every device behind it depends on.",
         "Actualiza el firmware del router y activa las "
         "actualizaciones automáticas si el router las ofrece: "
         "el router es la puerta principal de la que depende "
         "cada dispositivo detrás de él."),
        ("rt_guest", 13, None,
         "Do visitors join a guest network instead of your main "
         "Wi-Fi?",
         "¿Las visitas se conectan a una red de invitados en "
         "vez de a tu Wi-Fi principal?",
         "Turn on the guest network for visitors, so a guest's "
         "device never shares a network with your computers and "
         "records.",
         "Activa la red de invitados para las visitas, para que "
         "el dispositivo de una visita nunca comparta red con "
         "tus computadoras y tus archivos."),
        ("rt_remote", 17, None,
         "Is remote management of the router from the internet "
         "turned off (unless you turned it on for a specific "
         "reason)?",
         "¿La administración remota del router desde internet "
         "está desactivada (a menos que la hayas activado por "
         "una razón específica)?",
         "Turn off remote management from the internet unless "
         "you turned it on deliberately — an open management "
         "door faces the whole internet.",
         "Desactiva la administración remota desde internet a "
         "menos que la hayas activado a propósito: una puerta de "
         "administración abierta da a todo internet."),
    ]),
    ("cameras", "Cameras & doorbell", "Cámaras y timbre", [
        ("cam_pw", 8, None,
         "Have the default passwords on your cameras, doorbell, "
         "and recorder been changed?",
         "¿Se cambiaron las contraseñas de fábrica de tus "
         "cámaras, timbre y grabador?",
         "Change every device's default password — cameras and "
         "recorders first; their factory passwords are public "
         "knowledge.",
         "Cambia la contraseña de fábrica de cada dispositivo — "
         "primero las cámaras y grabadores; sus contraseñas de "
         "fábrica son de conocimiento público."),
        ("cam_updates", 15, None,
         "Do your cameras and doorbell install their updates, "
         "or do you check for them?",
         "¿Tus cámaras y tu timbre instalan sus actualizaciones, "
         "o las revisas tú?",
         "Turn on automatic updates for cameras and the "
         "doorbell where offered, and check the maker's app for "
         "updates a few times a year.",
         "Activa las actualizaciones automáticas de las cámaras "
         "y el timbre donde se ofrezcan, y revisa la app del "
         "fabricante en busca de actualizaciones varias veces "
         "al año."),
        ("cam_net", 18, None,
         "Are cameras and other smart gadgets on the guest or a "
         "separate network, where your router allows it?",
         "¿Las cámaras y demás aparatos inteligentes están en "
         "la red de invitados o en una separada, donde tu router "
         "lo permite?",
         "Put smart TVs, cameras, plugs, and other gadgets on "
         "the guest network or a separate network where the "
         "router supports it, so a compromised gadget cannot "
         "reach your computers.",
         "Pon los televisores inteligentes, cámaras, enchufes "
         "y demás aparatos en la red de invitados o en una red "
         "separada donde el router lo permita, para que un "
         "aparato comprometido no pueda llegar a tus "
         "computadoras."),
    ]),
    ("devices", "Computers & phones", "Computadoras y teléfonos", [
        ("dv_updates", 5, None,
         "Do your computers and phones install updates on their "
         "own?",
         "¿Tus computadoras y teléfonos instalan las "
         "actualizaciones por sí solos?",
         "Turn on automatic updates for every computer and "
         "phone. Updates close the holes attackers walk through, "
         "and automatic means it actually happens.",
         "Activa las actualizaciones automáticas en cada "
         "computadora y teléfono. Las actualizaciones cierran "
         "los huecos por donde entran los atacantes, y si son "
         "automáticas, de verdad ocurren."),
        ("dv_unused", 14, None,
         "Have you removed software and devices you no longer "
         "use?",
         "¿Has retirado el software y los dispositivos que ya "
         "no usas?",
         "Remove software nobody uses and devices you no "
         "longer need, and update the ones that stay — what is "
         "not installed cannot be exploited.",
         "Retira el software que nadie usa y los dispositivos "
         "que ya no necesitas, y actualiza los que se quedan: "
         "lo que no está instalado no puede explotarse."),
        ("dv_signins", 16, None,
         "Does each person who uses a computer or phone sign in "
         "as themselves, rather than sharing one login?",
         "¿Cada persona que usa una computadora o un teléfono "
         "inicia sesión como ella misma, en vez de compartir un "
         "solo acceso?",
         "Give every person their own sign-in — shared logins "
         "make it impossible to know who did what, and one "
         "leaked password opens the machine to anyone.",
         "Dale a cada persona su propio inicio de sesión: los "
         "accesos compartidos hacen imposible saber quién hizo "
         "qué, y una contraseña filtrada abre la máquina a "
         "cualquiera."),
    ]),
    ("accounts", "Passwords & accounts", "Contraseñas y cuentas", [
        ("ac_mfa", 1, "mfa-fatigue",
         "Is two-step sign-in (multi-factor authentication) "
         "turned on for your email and banking?",
         "¿La verificación en dos pasos (autenticación "
         "multifactor) está activada en tu correo electrónico y "
         "tu banca?",
         "Turn on two-step sign-in for your email first, then "
         "banking and anything that can reset other passwords. "
         "It is free, and it stops most account takeovers cold.",
         "Activa la verificación en dos pasos primero en tu "
         "correo electrónico, y luego en la banca y en todo lo "
         "que pueda restablecer otras contraseñas. Es gratis y "
         "detiene la mayoría de los robos de cuentas."),
        ("ac_unique", 2, "password-managers-explained",
         "Does every account have its own password, or does the "
         "same password get reused?",
         "¿Cada cuenta tiene su propia contraseña, o se "
         "reutiliza la misma?",
         "Give every account its own password — a password "
         "manager makes this painless, and it means one leaked "
         "password cannot open everything else.",
         "Dale a cada cuenta su propia contraseña: un gestor de "
         "contraseñas lo hace fácil, y así una contraseña "
         "filtrada no puede abrir todo lo demás."),
        ("ac_prompts", 10, "mfa-fatigue",
         "Does everyone at home follow the rule: never approve "
         "a sign-in prompt you did not just start?",
         "¿Todos en casa siguen la regla de nunca aprobar un "
         "aviso de inicio de sesión que no acabas de iniciar tú?",
         "Adopt the house rule: never approve a sign-in prompt "
         "you did not just start. Approving an unexpected prompt "
         "hands the attacker the second step.",
         "Adopta la regla de la casa: nunca apruebes un aviso "
         "de inicio de sesión que no acabes de iniciar tú. "
         "Aprobar un aviso inesperado entrega al atacante el "
         "segundo paso."),
        ("ac_manager", 11, "password-managers-explained",
         "Are your passwords kept in a password manager (or, at "
         "home, written down and kept somewhere safe — not on a "
         "sticky note on the screen)?",
         "¿Tus contraseñas están en un gestor de contraseñas "
         "(o, en casa, anotadas y guardadas en un lugar seguro, "
         "no en una nota pegada en la pantalla)?",
         "Keep passwords in a password manager — one vault "
         "beats a notebook, a spreadsheet, and memory. At home, "
         "paper in a drawer beats a sticky note on the screen.",
         "Guarda las contraseñas en un gestor de contraseñas: "
         "una bóveda supera a una libreta, una hoja de cálculo y "
         "la memoria. En casa, el papel en un cajón gana contra "
         "una nota pegada en la pantalla."),
    ]),
    ("backups", "Backups", "Copias de seguridad", [
        ("bk_exists", 6, "backup-restore-testing",
         "Does a backup of your important files run on its own, "
         "without you having to remember?",
         "¿Una copia de seguridad de tus archivos importantes "
         "se hace sola, sin que tengas que acordarte?",
         "Set up a backup that runs on its own for the files "
         "you would miss most — and confirm those files are "
         "actually inside the backup, not beside it.",
         "Configura una copia de seguridad que se haga sola "
         "para los archivos que más extrañarías, y confirma que "
         "esos archivos estén de verdad dentro de la copia, no "
         "al lado de ella."),
        ("bk_tested", 4, "backup-restore-testing",
         "Have you ever restored one file from your backup and "
         "opened it, to see it work?",
         "¿Alguna vez has restaurado un archivo de tu copia de "
         "seguridad y lo has abierto, para ver que funciona?",
         "Restore one real file to a separate folder and open "
         "it. A backup is done when a restore has been seen to "
         "work — an untested backup is a hope, not a backup.",
         "Restaura un archivo real a una carpeta separada y "
         "ábrelo. Una copia está hecha cuando una restauración "
         "se ha visto funcionar: una copia no probada es una "
         "esperanza, no una copia."),
        ("bk_separate", 7, "backup-restore-testing",
         "Is at least one copy of your important files kept "
         "somewhere separate from the computer itself?",
         "¿Al menos una copia de tus archivos importantes está "
         "guardada en un lugar separado de la computadora?",
         "Keep one copy of your important files somewhere "
         "separate — cloud storage, or a drive that is unplugged "
         "when it is not backing up — so one failure or one "
         "ransomware attack cannot take every copy.",
         "Guarda una copia de tus archivos importantes en un "
         "lugar separado (la nube, o un disco que se desconecta "
         "cuando no está copiando), para que una falla o un "
         "ataque de ransomware no se lleve todas las copias."),
    ]),
]


def _home_check_view(lang="en"):
    """The home check's rooms in one language, checks sorted
    within each room by their fix-first priority (the walkthrough
    reads in priority order inside each room, and the summary's
    sort spans rooms by the same numbers)."""
    es = lang == "es"
    rooms = []
    for key, name_en, name_es, checks in HOME_CHECK_ROOMS:
        rendered = []
        for cid, priority, slug, q_en, q_es, f_en, f_es in checks:
            rendered.append({
                "id": cid, "priority": priority, "slug": slug,
                "q": q_es if es else q_en,
                "fix": f_es if es else f_en})
        rendered.sort(key=lambda c: c["priority"])
        rooms.append({"key": key,
                      "name": name_es if es else name_en,
                      "checks": rendered})
    return rooms


@app.get("/home-check", response_class=HTMLResponse)
async def home_check_page(request: Request):
    # FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 18): the guided
    # home check (EN) — guidance only, stateless (see the
    # HOME_CHECK_ROOMS block above).
    return templates.TemplateResponse(
        request, "home_check.html",
        _ctx(request, home_check_rooms=_home_check_view()))


@app.get("/es/revision-del-hogar", response_class=HTMLResponse)
async def home_check_page_es(request: Request):
    # FEATURE-WAVE-2026-11-09 (Site Lane 2, Item 18): the guided
    # home check's Spanish twin — same checks, same priorities.
    return templates.TemplateResponse(
        request, "home_check_es.html",
        _ctx(request, home_check_rooms=_home_check_view(lang="es")))


@app.get("/security-scorecard", response_class=HTMLResponse)
async def security_scorecard_page(request: Request):
    # GROWTH-2026-11-07 (Lane SITE-A, Item 1): the KC Business
    # Security Scorecard (EN). The ES twin is
    # /es/evaluacion-de-seguridad.
    return templates.TemplateResponse(
        request, "scorecard.html",
        _ctx(request, scorecard_questions=SCORECARD_QUESTIONS,
             scorecard_areas=SCORECARD_AREAS,
             scorecard_max=SCORECARD_MAX))


@app.get("/es/evaluacion-de-seguridad", response_class=HTMLResponse)
async def security_scorecard_page_es(request: Request):
    # GROWTH-2026-11-07 (Lane SITE-A, Item 1): the scorecard's
    # Spanish twin — same questions, same grading, same gate;
    # only the language differs.
    return templates.TemplateResponse(
        request, "es_scorecard.html",
        _ctx(request, scorecard_questions=SCORECARD_QUESTIONS,
             scorecard_areas=SCORECARD_AREAS,
             scorecard_max=SCORECARD_MAX))


# ADDITIONS-R2-2026-10-31 (item 5): the referral category and the
# Command referral vocabulary the stored ticket carries. Command's
# migration 0024 (0024_referral_source) gives clients a source from
# a controlled vocabulary — for a person referring a business the
# value is exactly "Referral — person" — plus a free-text detail
# field (clients.source_detail) that names the referrer. A referral
# ticket carries BOTH verbatim in its structured message lines
# below ("Source: ..." / "Source detail: <referrer name>"), in the
# same structured-line pattern the booking flow uses, so the
# existing bridge carries the vocabulary into Command unchanged in
# the ticket's notes; the category is the flag that marks the row
# as a referral, exactly as "Booking request" marks a booking.
REFERRAL_CATEGORY = "Referral"
REFERRAL_SOURCE = "Referral — person"


@app.post("/api/refer")
async def api_refer(request: Request):
    """Refer a Business intake — same discipline as /api/book and
    /api/ticket: rate-limited, Turnstile-verified before anything
    is stored (fail-closed), every field validated server-side,
    and the row lands in the tickets table in the ticket intake's
    own shape. Fields are minimal by design: who is referring,
    how to reach them (optional), which business, and what that
    business needs."""
    rate_limit(request, max_hits=10)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    referrer_name = _s(body, "referrer_name").strip()
    referrer_contact = _s(body, "referrer_contact").strip()
    business = _s(body, "business").strip()
    details = _s(body, "details").strip()
    if not referrer_name:
        raise HTTPException(400, "Your name is required.")
    if not business:
        raise HTTPException(400, "Name the business you are referring.")
    if not details:
        raise HTTPException(
            400, "Say briefly what the business needs.")
    if len(referrer_contact) > 160:
        raise HTTPException(400, "That contact is too long.")
    if len(details) > 2000:
        raise HTTPException(400, "Details are too long (2000 chars max).")
    subject = (f"Referral — {business}")[:200]
    message = "\n".join([
        "Referral from the Sentinel Safeguard website.",
        "",
        f"Source: {REFERRAL_SOURCE}",
        f"Source detail: {referrer_name[:120]}",
        f"Referrer: {referrer_name[:120]}",
        f"Referrer contact: {referrer_contact or '—'}",
        f"Business referred: {business}",
        "",
        "What they need:",
        details,
    ])
    email = referrer_contact if "@" in referrer_contact else ""
    async with await _db() as db:
        cur = await db.execute(
            "INSERT INTO tickets(created_at,name,email,phone,category,"
            "priority,subject,message,ip) VALUES(?,?,?,?,?,?,?,?,?)",
            (_utcnow(), business[:120], email[:160], "",
             REFERRAL_CATEGORY, "Normal", subject, message,
             _client_ip(request)))
        await db.commit()
        tid = cur.lastrowid
    log.info("referral #%s received", tid)
    return {"ok": True, "ticket_id": tid}


# ------------------------------------------------------------------ analytics
# SUROWSKI-2026-11-08 (Umami, UMAMI-DESIGN §3.2): the collection
# endpoint, proxied on this origin to the loopback-only Umami
# service. Same-origin by design: the tracker posts here, so the
# site CSP gains ZERO new origins. Posture:
#   * analytics disabled in config -> plain 404 (indistinguishable
#     from a nonexistent path — the endpoint does not exist until
#     the owner-configured feature is on);
#   * the site's per-IP rate limit applies BEFORE forwarding;
#   * the visitor's real IP is forwarded (X-Forwarded-For) so
#     Umami's country + salted-session derivation sees the visitor,
#     not loopback — the design's client_ip discipline;
#   * FAIL-SOFT always: Umami down/slow/garbage still returns 204 —
#     a pageview beacon must never surface an error to a visitor,
#     and a dead analytics guest must never take the site down.
@app.post("/api/send")
async def api_send(request: Request):
    if not _analytics_cfg().get("enabled"):
        raise HTTPException(404, "Not Found")
    rate_limit(request, max_hits=120, window=600)
    body = await request.body()
    if len(body) > 64 * 1024:
        return Response(status_code=204)
    upstream = str(_analytics_cfg().get("upstream")
                   or "http://127.0.0.1:3000").rstrip("/")
    headers = {"Content-Type": request.headers.get(
                   "content-type", "application/json"),
               "User-Agent": request.headers.get("user-agent", ""),
               "X-Forwarded-For": _real_ip(request)}
    try:
        async with httpx.AsyncClient(
                timeout=httpx.Timeout(3.0, connect=1.0)) as client:
            resp = await client.post(upstream + "/api/send",
                                     content=body, headers=headers)
            return Response(status_code=resp.status_code)
    except Exception:
        return Response(status_code=204)


@app.post("/api/newsletter")
async def api_newsletter(request: Request):
    rate_limit(request)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    email = _s(body, "email").strip()
    if not email or "@" not in email:
        raise HTTPException(400, "A valid email is required.")
    # HOEG-S4-2026-11-11: this legacy route now rides the
    # double-opt-in flow (_newsletter_subscribe — pending record +
    # confirmation email) instead of the old single-opt-in insert
    # into the `newsletter` SQL table. Route kept for old callers;
    # storage unified with /api/newsletter/signup. The response
    # stays {"ok": True} for new/pending/confirmed alike
    # (anti-enumeration), exactly as the modern endpoint answers.
    _newsletter_subscribe(email.lower())
    return {"ok": True}


# ------------------------------------------------- newsletter (Item 9a)
# ESTATE-PROGRAM-2026-11-02 (Item 9a): the Sentinel News email
# newsletter — a DOUBLE OPT-IN signup on /sentinel-news, built to
# the estate program's shared contract (the automations lane's
# generator reads exactly this store):
#
#   store:  DATA_DIR/newsletter/subscribers.json — a JSON list of
#           {email, state: "pending"|"confirmed", token_hash,
#           created_at, confirmed_at}
#   tokens: 256-bit random (secrets.token_urlsafe(32)), stored as
#           a SHA-256 hash ONLY; the raw token travels only in the
#           confirmation email's /newsletter/confirm link and is
#           cleared the moment it is used.
#   mail:   one confirmation email per signup (re-signup while
#           pending rotates the token and re-sends), through the
#           estate's local Postfix via the shared _kc_send_email
#           transport, from noreply@sentinelsafeguard.net.
#
# Anti-enumeration: the signup endpoint answers the same
# {"ok": true} whether the address is new, already pending, or
# already confirmed — and sends mail only when a pending record
# is created or rotated. This store is separate from the legacy
# single-opt-in `newsletter` table behind /api/newsletter, which
# is untouched.
_NL_LOCK = threading.Lock()


def _newsletter_dir():
    """Resolved at call time so tests can point DATA_DIR at a
    scratch directory (the house pattern)."""
    return DATA_DIR / "newsletter"


def _newsletter_path():
    return _newsletter_dir() / "subscribers.json"


def _newsletter_load():
    """The subscriber list, or [] when the store is absent or
    malformed. Never raises."""
    try:
        data = json.loads(
            _newsletter_path().read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [r for r in data if isinstance(r, dict)
            and isinstance(r.get("email"), str)]


def _newsletter_save(rows):
    d = _newsletter_dir()
    d.mkdir(parents=True, exist_ok=True)
    path = _newsletter_path()
    fd, tmp = tempfile.mkstemp(dir=str(d), prefix=".subscribers-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=1, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _newsletter_token_hash(token: str) -> str:
    return hashlib.sha256(token.encode("utf-8")).hexdigest()


def _newsletter_send_confirmation(email: str, token: str) -> bool:
    link = _SITE_BASE + "/newsletter/confirm?token=" + token
    body = (
        "Hello,\n\n"
        "Someone — hopefully you — asked to subscribe this "
        "address to Sentinel News, the email newsletter from "
        "Sentinel Safeguard LLC (Kansas City, Missouri).\n\n"
        "Confirm your subscription by opening this link:\n"
        + link + "\n\n"
        "If you did not ask for this, ignore this email — the "
        "address is not subscribed unless the link is opened, "
        "and the link stops working once it is used.\n\n"
        "— Sentinel Safeguard LLC\n"
        "By appointment only · 816-533-8418\n")
    return _kc_send_email(
        email, "Confirm your Sentinel News subscription", body)


@app.post("/api/newsletter/signup")
async def api_newsletter_signup(request: Request):
    """Newsletter signup — double opt-in, anti-enumeration.

    Turnstile is verified before anything is stored (fail-closed,
    the house pattern). The response is identical for a new
    address, an address already pending, and an address already
    confirmed; only a new or still-pending address causes a
    confirmation email."""
    rate_limit(request, max_hits=5)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    email = _s(body, "email").strip().lower()
    if not _breach_email_shape(email):
        raise HTTPException(400, "A valid email is required.")
    _newsletter_subscribe(email)
    return {"ok": True}


def _newsletter_subscribe(email: str):
    """The newsletter double opt-in, step one — the machinery
    /api/newsletter/signup runs, factored out so another flow
    the visitor explicitly opts into (the Security Scorecard's
    email gate, GROWTH-2026-11-07) subscribes through the SAME
    path: a PENDING record plus a confirmation email; only the
    emailed link's click confirms. Nothing here confirms an
    address, and an already-confirmed address is a no-op.
    Returns True when a confirmation email was sent (a new or
    rotated pending record), False otherwise."""
    token = secrets.token_urlsafe(32)
    send_to = None
    with _NL_LOCK:
        rows = _newsletter_load()
        rec = next((r for r in rows
                    if r["email"].lower() == email), None)
        if rec is not None and rec.get("state") == "confirmed":
            pass  # already subscribed — no mail
        elif rec is not None:  # pending — or unsubscribed and
            # signing up again: reset the row to a fresh pending
            # record (rotate the token, re-send) so the new
            # confirm link flips it like any first signup. Any
            # unsubscribe token minted under the old subscription
            # dies here.
            rec["state"] = "pending"
            rec["confirmed_at"] = None
            rec["token_hash"] = _newsletter_token_hash(token)
            rec.pop("unsub_token_hash", None)
            rec.pop("unsub_token_created_at", None)
            rec.pop("unsubscribed_at", None)
            _newsletter_save(rows)
            send_to = email
        else:
            rows.append({
                "email": email,
                "state": "pending",
                "token_hash": _newsletter_token_hash(token),
                "created_at": _utcnow(),
                "confirmed_at": None,
            })
            _newsletter_save(rows)
            send_to = email
    if send_to is not None:
        # Sent outside the lock; a failed send leaves the pending
        # record in place (a re-signup re-sends), never a
        # half-confirmed one.
        if not _newsletter_send_confirmation(send_to, token):
            log.warning("newsletter: confirmation send failed")
        return True
    return False


@app.get("/newsletter/confirm", response_class=HTMLResponse)
async def newsletter_confirm(request: Request):
    """The confirmation link from the signup email. A valid,
    unused token confirms the subscription and is cleared on
    use; anything else gets the same plain 'link not valid'
    page — no oracle about which addresses exist."""
    token = (request.query_params.get("token") or "").strip()
    confirmed = False
    if token:
        digest = _newsletter_token_hash(token)
        with _NL_LOCK:
            rows = _newsletter_load()
            for rec in rows:
                if rec.get("state") == "pending" and \
                        secrets.compare_digest(
                            str(rec.get("token_hash") or ""), digest):
                    rec["state"] = "confirmed"
                    rec["confirmed_at"] = _utcnow()
                    rec["token_hash"] = ""
                    _newsletter_save(rows)
                    confirmed = True
                    break
    # ESTATE-SIMPLIFY-2026-11-02: shared subscribe-result design.
    if confirmed:
        return templates.TemplateResponse(
            request, "subscribe_result.html",
            _ctx(request, heading="You are subscribed",
                 message="Your subscription to the Sentinel News email "
                         "newsletter is confirmed. The newsletter carries "
                         "the same announcements, threat watches, and patch "
                         "alerts published on Sentinel News \u2014 nothing "
                         "else, and never anything on anyone else's behalf.",
                 cta_href="/sentinel-news", cta_label="Go to Sentinel News"))
    return templates.TemplateResponse(
        request, "subscribe_result.html",
        _ctx(request, heading="That link is not valid",
             message="This confirmation link is not valid \u2014 it may have "
                     "already been used, or it may have been copied "
                     "incompletely. If you still want the newsletter, sign "
                     "up again on the Sentinel News page and use the link "
                     "in the new email.",
             cta_href="/sentinel-news", cta_label="Go to Sentinel News"))


# ------------------------------------------- newsletter unsubscribe
# NEWSLETTER-UNSUBSCRIBE-2026-11-02: the endpoint the Weekly
# Digest generator's subscriber edition requires before any real
# subscriber send (its guard: SENTINEL_NEWSLETTER_UNSUB_URL must
# point at a working unsubscribe page). Two doors, one store:
#
#   * Token door — the one-click link in the unsubscribe email.
#     The plaintext token exists only in that email; at rest the
#     row carries its SHA-256 hash (unsub_token_hash), the same
#     discipline as the signup token above. A matching click
#     moves the row to state="unsubscribed" — the generator
#     addresses ONLY state="confirmed" rows, so the address is
#     never mailed again — and the hash is kept, so a repeat
#     click resolves to the same row and lands on the same calm
#     page. A token minted under an older subscription (older
#     than the row's current confirmation) is dead. A guessed,
#     spent, or stale token gets the same page: it states only
#     that the address is not subscribed, never whether it ever
#     was — no enumeration oracle.
#   * Address door — the form on the same URL (also the address
#     the generator's List-Unsubscribe header points at). Enter
#     an address; when — and only when — it is a confirmed
#     subscriber, a fresh token is minted and the one-click link
#     is mailed to it through the shared _kc_send_email
#     transport. The response is identical for confirmed,
#     pending, unsubscribed, and unknown addresses alike.
def _newsletter_send_unsubscribe_link(email: str,
                                      token: str) -> bool:
    link = _SITE_BASE + "/newsletter/unsubscribe?token=" + token
    body = (
        "Hello,\n\n"
        "Someone — hopefully you — asked to unsubscribe this "
        "address from Sentinel News, the email newsletter from "
        "Sentinel Safeguard LLC (Kansas City, Missouri).\n\n"
        "Unsubscribe by opening this link:\n"
        + link + "\n\n"
        "Opening it unsubscribes the address right away — no "
        "login, nothing else to fill in. If you did not ask for "
        "this, ignore this email: nothing changes unless the "
        "link is opened.\n\n"
        "— Sentinel Safeguard LLC\n"
        "By appointment only · 816-533-8418\n")
    return _kc_send_email(
        email, "Unsubscribe from Sentinel News", body)


def _newsletter_do_unsubscribe(token: str) -> bool:
    """Honor an unsubscribe token against the store: a confirmed
    row whose unsub_token_hash matches moves to
    state="unsubscribed". Returns True when the token matched a
    row (transitioned now, or already unsubscribed — a repeat
    click); the outcome is never surfaced to the visitor, who
    always sees the same page."""
    if not token:
        return False
    digest = _newsletter_token_hash(token)
    with _NL_LOCK:
        rows = _newsletter_load()
        for rec in rows:
            stored = str(rec.get("unsub_token_hash") or "")
            if not stored or not secrets.compare_digest(
                    stored, digest):
                continue
            if rec.get("state") == "confirmed":
                minted = str(rec.get("unsub_token_created_at")
                             or "")
                confirmed_at = str(rec.get("confirmed_at") or "")
                if minted and confirmed_at and \
                        minted < confirmed_at:
                    # Token from an older subscription — dead.
                    return False
                rec["state"] = "unsubscribed"
                rec["unsubscribed_at"] = _utcnow()
                _newsletter_save(rows)
                log.info("newsletter: a subscription was ended "
                         "by unsubscribe")
            return True
    return False


def _newsletter_request_unsubscribe_link(email: str):
    """Mint a fresh unsubscribe token and mail its one-click
    link when the address is a confirmed subscriber; a quiet
    no-op otherwise. Callers answer identically either way."""
    token = secrets.token_urlsafe(32)
    send_to = None
    with _NL_LOCK:
        rows = _newsletter_load()
        rec = next((r for r in rows
                    if r["email"].lower() == email), None)
        if rec is not None and rec.get("state") == "confirmed":
            rec["unsub_token_hash"] = \
                _newsletter_token_hash(token)
            rec["unsub_token_created_at"] = _utcnow()
            _newsletter_save(rows)
            send_to = email
    if send_to is not None:
        if not _newsletter_send_unsubscribe_link(send_to, token):
            log.warning("newsletter: unsubscribe link send "
                        "failed")


@app.get("/newsletter/unsubscribe", response_class=HTMLResponse)
async def newsletter_unsubscribe(request: Request):
    # One-click unsubscribe — the link in the unsubscribe email,
    # honored immediately (the KC alerts / Breach Watch house
    # pattern). A repeat click or a guessed token lands on the
    # same neutral page. With no token, the page carries the
    # address form instead.
    rate_limit(request, max_hits=20, window=600)
    token = (request.query_params.get("token") or "").strip()
    if token:
        _newsletter_do_unsubscribe(token)
        return templates.TemplateResponse(
            request, "subscribe_result.html",
            _ctx(request, heading="You are unsubscribed",
                 message="If this address was subscribed to the Sentinel "
                         "News email newsletter, it has been unsubscribed "
                         "\u2014 no more issues will be sent to it. You can "
                         "sign up again any time on the Sentinel News page.",
                 cta_href="/sentinel-news", cta_label="Go to Sentinel News"))
    return templates.TemplateResponse(
        request, "subscribe_result.html",
        _ctx(request, heading="Unsubscribe from the newsletter",
             message="Enter the email address that receives the Sentinel "
                     "News newsletter. If it is subscribed, Sentinel sends "
                     "it an email with a one-click unsubscribe link "
                     "\u2014 opening that link is all it takes. The answer "
                     "here is the same whether or not the address is "
                     "subscribed.",
             show_unsub_form=True,
             cta_href="/sentinel-news", cta_label="Go to Sentinel News"))


@app.post("/newsletter/unsubscribe")
async def newsletter_unsubscribe_post(request: Request):
    # Two POST shapes share this URL. RFC 8058 one-click: a mail
    # provider POSTs the token from the List-Unsubscribe header
    # (or the bare List-Unsubscribe=One-Click body) — machine
    # answer, never an error. The address form: JSON from the
    # page's script (Turnstile verified first, the house
    # pattern) or a classic form post; it mails the one-click
    # link when the address is a confirmed subscriber and
    # answers the same either way.
    rate_limit(request, max_hits=20, window=600)
    ctype = (request.headers.get("content-type") or "") \
        .split(";")[0].strip().lower()
    if ctype == "application/json":
        body = await _json_body(request)
        token = _s(body, "token").strip()
        if token:
            _newsletter_do_unsubscribe(token)
            return {"ok": True}
        await _verify_turnstile(request, body)
        email = _s(body, "email").strip().lower()
        if _breach_email_shape(email):
            _newsletter_request_unsubscribe_link(email)
        return {"ok": True}
    # Form-encoded posts are parsed from the raw body with the
    # stdlib: the venv carries no form-parsing library, so
    # request.form() cannot be relied on here. (The token also
    # rides the query string on every mailed link — the house
    # fallback the KC / Breach Watch POSTs lean on.)
    fields = {}
    if ctype == "application/x-www-form-urlencoded":
        try:
            raw = (await request.body()).decode(
                "utf-8", "replace")
            fields = {k: v[0] for k, v in
                      parse_qs(raw).items() if v}
        except Exception:
            fields = {}
    token = str(request.query_params.get("token")
                or fields.get("token") or "").strip()
    if token or "List-Unsubscribe" in fields:
        if token:
            _newsletter_do_unsubscribe(token)
        return {"ok": True}
    await _verify_turnstile(request, {
        "cf-turnstile-response":
            str(fields.get("cf-turnstile-response") or "")})
    email = str(fields.get("email") or "").strip().lower()
    if _breach_email_shape(email):
        _newsletter_request_unsubscribe_link(email)
    return templates.TemplateResponse(
        request, "subscribe_result.html",
        _ctx(request, heading="Check your email",
             message="If that address is subscribed to the Sentinel News "
                     "email newsletter, an email with a one-click "
                     "unsubscribe link is on its way to it \u2014 opening "
                     "the link finishes the unsubscribe. If no email "
                     "arrives, the address was not subscribed, and nothing "
                     "has changed either way.",
             cta_href="/sentinel-news", cta_label="Go to Sentinel News"))


# ------------------------------------------ kc cyber alerts (Item 11)
# FEATURE-WAVE-2026-11-09 (Item 11): KC Cyber Alerts — a weekly
# email list DISTINCT from the general Sentinel News newsletter.
# A subscriber to one list is NOT a subscriber to the other:
# separate store, separate confirmation, separate unsubscribe.
#
# Store contract — the newsletter store's contract, in a SIBLING
# file (chosen over adding a list field to subscribers.json:
# the general digest's counts/loaders read that file as one
# audience, and a shared file would let a KC signup silently
# change the general list's audience; a sibling file following
# the same shape keeps both audiences provably separate while
# reusing the exact machinery):
#
#   store:  DATA_DIR/newsletter/kc-cyber-subscribers.json — a
#           JSON list of {email, state: "pending"|"confirmed",
#           token_hash, created_at, confirmed_at, lang}
#   lang:   "en"|"es", captured at signup from the surface's
#           language — an EXTENSION over the general store,
#           which carries no language field today (its digest
#           is EN-only with the site as the ES route). The KC
#           digest sender renders per-subscriber in this lang.
#   tokens: 256-bit random, SHA-256 hash only at rest — the
#           newsletter discipline, verbatim in shape.
#   mail:   confirmation through the shared _kc_send_email
#           transport, from noreply@sentinelsafeguard.net.
#   sender: tools/kc-cyber-alerts-digest/kc_cyber_alerts_digest.py
#           (weekly, Sundays 19:00 America/Chicago; sends ONLY
#           when KC-scoped published items exist that week).
_KCA_LOCK = threading.Lock()


def _kca_path():
    return _newsletter_dir() / "kc-cyber-subscribers.json"


def _kca_load():
    try:
        data = json.loads(_kca_path().read_text(encoding="utf-8"))
    except Exception:
        return []
    if not isinstance(data, list):
        return []
    return [r for r in data if isinstance(r, dict)
            and isinstance(r.get("email"), str)]


def _kca_save(rows):
    d = _newsletter_dir()
    d.mkdir(parents=True, exist_ok=True)
    path = _kca_path()
    fd, tmp = tempfile.mkstemp(dir=str(d), prefix=".kc-cyber-",
                               suffix=".tmp")
    try:
        with os.fdopen(fd, "w", encoding="utf-8") as fh:
            json.dump(rows, fh, indent=1, sort_keys=True)
            fh.write("\n")
        os.replace(tmp, path)
    except Exception:
        try:
            os.unlink(tmp)
        except OSError:
            pass
        raise


def _kca_send_confirmation(email: str, token: str,
                           lang: str) -> bool:
    link = _SITE_BASE + "/kc-cyber-alerts/confirm?token=" + token
    if lang == "es":
        body = (
            "Hola:\n\n"
            "Alguien — esperamos que tú — pidió suscribir esta "
            "dirección a KC Cyber Alerts, las alertas cibernéticas "
            "semanales de Kansas City de Sentinel Safeguard LLC "
            "(Kansas City, Missouri).\n\n"
            "Confirma tu suscripción abriendo este enlace:\n"
            + link + "\n\n"
            "Si no pediste esto, ignora este correo: la dirección "
            "no queda suscrita a menos que se abra el enlace, y el "
            "enlace deja de funcionar cuando se usa.\n\n"
            "— Sentinel Safeguard LLC\n"
            "Solo con cita previa · 816-533-8418\n")
        subject = "Confirma tu suscripción a KC Cyber Alerts"
    else:
        body = (
            "Hello,\n\n"
            "Someone — hopefully you — asked to subscribe this "
            "address to KC Cyber Alerts, the weekly Kansas City "
            "cyber alerts email from Sentinel Safeguard LLC "
            "(Kansas City, Missouri).\n\n"
            "Confirm your subscription by opening this link:\n"
            + link + "\n\n"
            "If you did not ask for this, ignore this email — the "
            "address is not subscribed unless the link is opened, "
            "and the link stops working once it is used.\n\n"
            "— Sentinel Safeguard LLC\n"
            "By appointment only · 816-533-8418\n")
        subject = "Confirm your KC Cyber Alerts subscription"
    return _kc_send_email(email, subject, body)


def _kca_subscribe(email: str, lang: str = "en"):
    """KC Cyber Alerts double opt-in, step one — the newsletter
    machinery's shape: a PENDING record plus a confirmation
    email; only the emailed link's click confirms. An
    already-confirmed address is a no-op. Returns True when a
    confirmation email was sent."""
    token = secrets.token_urlsafe(32)
    send_to = None
    with _KCA_LOCK:
        rows = _kca_load()
        rec = next((r for r in rows
                    if r["email"].lower() == email), None)
        if rec is not None and rec.get("state") == "confirmed":
            pass
        elif rec is not None:
            rec["state"] = "pending"
            rec["confirmed_at"] = None
            rec["lang"] = lang
            rec["token_hash"] = _newsletter_token_hash(token)
            rec.pop("unsub_token_hash", None)
            rec.pop("unsub_token_created_at", None)
            rec.pop("unsubscribed_at", None)
            _kca_save(rows)
            send_to = email
        else:
            rows.append({
                "email": email,
                "state": "pending",
                "token_hash": _newsletter_token_hash(token),
                "created_at": _utcnow(),
                "confirmed_at": None,
                "lang": lang,
            })
            _kca_save(rows)
            send_to = email
    if send_to is not None:
        if not _kca_send_confirmation(send_to, token, lang):
            log.warning("kc-cyber-alerts: confirmation send failed")
        return True
    return False


@app.post("/api/kc-cyber-alerts/signup")
async def api_kc_cyber_alerts_signup(request: Request):
    """KC Cyber Alerts signup — double opt-in, anti-enumeration,
    the newsletter signup's discipline verbatim: Turnstile
    verified before anything is stored, identical {"ok": true}
    for new / pending / confirmed addresses."""
    rate_limit(request, max_hits=5)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    email = _s(body, "email").strip().lower()
    if not _breach_email_shape(email):
        raise HTTPException(400, "A valid email is required.")
    lang = _s(body, "lang").strip().lower()
    if lang not in ("en", "es"):
        lang = "en"
    _kca_subscribe(email, lang)
    return {"ok": True}


@app.get("/kc-cyber-alerts/confirm", response_class=HTMLResponse)
async def kc_cyber_alerts_confirm(request: Request):
    """The confirmation link from the KC Cyber Alerts signup
    email. A valid, unused token confirms and is cleared on use;
    anything else gets the same plain 'link not valid' page."""
    token = (request.query_params.get("token") or "").strip()
    confirmed = False
    lang = "en"
    if token:
        digest = _newsletter_token_hash(token)
        with _KCA_LOCK:
            rows = _kca_load()
            for rec in rows:
                if rec.get("state") == "pending" and \
                        secrets.compare_digest(
                            str(rec.get("token_hash") or ""), digest):
                    rec["state"] = "confirmed"
                    rec["confirmed_at"] = _utcnow()
                    rec["token_hash"] = ""
                    lang = str(rec.get("lang") or "en")
                    _kca_save(rows)
                    confirmed = True
                    break
    if confirmed and lang == "es":
        return templates.TemplateResponse(
            request, "subscribe_result.html",
            _ctx(request, heading="Ya estás suscrito",
                 message="Tu suscripción a KC Cyber Alerts está "
                         "confirmada. KC Cyber Alerts es un correo "
                         "semanal: llega solo en las semanas en que "
                         "Sentinel publica artículos con ámbito de "
                         "Kansas City o alertas de estafas, y cada "
                         "correo lleva la forma de cancelar.",
                 cta_href="/es/semana-ciberseguridad",
                 cta_label="Ir a la Semana Cibernética de KC"))
    if confirmed:
        return templates.TemplateResponse(
            request, "subscribe_result.html",
            _ctx(request, heading="You are subscribed",
                 message="Your KC Cyber Alerts subscription is "
                         "confirmed. KC Cyber Alerts is a weekly "
                         "email: it is sent only in weeks when "
                         "Sentinel publishes Kansas City-scoped "
                         "items or scam alerts, and every email "
                         "carries the way to unsubscribe.",
                 cta_href="/kc-cyber-week",
                 cta_label="Go to KC Cyber Week"))
    return templates.TemplateResponse(
        request, "subscribe_result.html",
        _ctx(request, heading="That link is not valid",
             message="This confirmation link is not valid — it may "
                     "have already been used, or it may have been "
                     "copied incompletely. If you still want KC "
                     "Cyber Alerts, sign up again on the KC Cyber "
                     "Week page and use the link in the new email.",
             cta_href="/kc-cyber-week",
             cta_label="Go to KC Cyber Week"))


def _kca_do_unsubscribe(token: str) -> bool:
    """The newsletter unsubscribe's token door, on the KC store:
    a confirmed row whose unsub_token_hash matches moves to
    state="unsubscribed". True when the token matched a row."""
    if not token:
        return False
    digest = _newsletter_token_hash(token)
    with _KCA_LOCK:
        rows = _kca_load()
        for rec in rows:
            stored = str(rec.get("unsub_token_hash") or "")
            if not stored or not secrets.compare_digest(
                    stored, digest):
                continue
            if rec.get("state") == "confirmed":
                minted = str(rec.get("unsub_token_created_at")
                             or "")
                confirmed_at = str(rec.get("confirmed_at") or "")
                if minted and confirmed_at and \
                        minted < confirmed_at:
                    return False
                rec["state"] = "unsubscribed"
                rec["unsubscribed_at"] = _utcnow()
                _kca_save(rows)
                log.info("kc-cyber-alerts: a subscription was "
                         "ended by unsubscribe")
            return True
    return False


def _kca_request_unsubscribe_link(email: str):
    token = secrets.token_urlsafe(32)
    send_to = None
    lang = "en"
    with _KCA_LOCK:
        rows = _kca_load()
        rec = next((r for r in rows
                    if r["email"].lower() == email), None)
        if rec is not None and rec.get("state") == "confirmed":
            rec["unsub_token_hash"] = \
                _newsletter_token_hash(token)
            rec["unsub_token_created_at"] = _utcnow()
            lang = str(rec.get("lang") or "en")
            _kca_save(rows)
            send_to = email
    if send_to is not None:
        link = (_SITE_BASE + "/kc-cyber-alerts/unsubscribe?token="
                + token)
        if lang == "es":
            body = ("Hola:\n\n"
                    "Alguien — esperamos que tú — pidió cancelar "
                    "esta dirección de KC Cyber Alerts.\n\n"
                    "Cancela abriendo este enlace:\n" + link + "\n\n"
                    "Si no pediste esto, ignora este correo: nada "
                    "cambia a menos que se abra el enlace.\n\n"
                    "— Sentinel Safeguard LLC\n")
            subject = "Cancelar KC Cyber Alerts"
        else:
            body = ("Hello,\n\n"
                    "Someone — hopefully you — asked to "
                    "unsubscribe this address from KC Cyber "
                    "Alerts.\n\n"
                    "Unsubscribe by opening this link:\n" + link
                    + "\n\n"
                    "If you did not ask for this, ignore this "
                    "email: nothing changes unless the link is "
                    "opened.\n\n"
                    "— Sentinel Safeguard LLC\n")
            subject = "Unsubscribe from KC Cyber Alerts"
        if not _kc_send_email(send_to, subject, body):
            log.warning("kc-cyber-alerts: unsubscribe link send "
                        "failed")


@app.get("/kc-cyber-alerts/unsubscribe",
         response_class=HTMLResponse)
async def kc_cyber_alerts_unsubscribe(request: Request):
    rate_limit(request, max_hits=20, window=600)
    token = (request.query_params.get("token") or "").strip()
    if token:
        _kca_do_unsubscribe(token)
        return templates.TemplateResponse(
            request, "subscribe_result.html",
            _ctx(request, heading="You are unsubscribed",
                 message="If this address was subscribed to KC "
                         "Cyber Alerts, it has been unsubscribed "
                         "— no more KC Cyber Alerts emails will "
                         "be sent to it. You can sign up again any "
                         "time on the KC Cyber Week page.",
                 cta_href="/kc-cyber-week",
                 cta_label="Go to KC Cyber Week"))
    return templates.TemplateResponse(
        request, "subscribe_result.html",
        _ctx(request, heading="Unsubscribe from KC Cyber Alerts",
             message="Enter the email address that receives KC "
                     "Cyber Alerts. If it is subscribed, Sentinel "
                     "sends it an email with a one-click "
                     "unsubscribe link — opening that link is all "
                     "it takes. The answer here is the same "
                     "whether or not the address is subscribed.",
             show_unsub_form=True, kca_unsub_form=True,
             cta_href="/kc-cyber-week",
             cta_label="Go to KC Cyber Week"))


@app.post("/kc-cyber-alerts/unsubscribe")
async def kc_cyber_alerts_unsubscribe_post(request: Request):
    # Same two POST shapes as /newsletter/unsubscribe: the
    # RFC 8058 one-click token POST (machine answer), and the
    # address form (JSON, Turnstile first), which mails the
    # one-click link when the address is a confirmed KC Cyber
    # Alerts subscriber and answers the same either way.
    rate_limit(request, max_hits=20, window=600)
    ctype = (request.headers.get("content-type") or "") \
        .split(";")[0].strip().lower()
    if ctype == "application/json":
        body = await _json_body(request)
        token = _s(body, "token").strip()
        if token:
            _kca_do_unsubscribe(token)
            return {"ok": True}
        await _verify_turnstile(request, body)
        email = _s(body, "email").strip().lower()
        if _breach_email_shape(email):
            _kca_request_unsubscribe_link(email)
        return {"ok": True}
    fields = {}
    if ctype == "application/x-www-form-urlencoded":
        try:
            raw = (await request.body()).decode(
                "utf-8", "replace")
            fields = {k: v[0] for k, v in
                      parse_qs(raw).items() if v}
        except Exception:
            fields = {}
    token = (str(request.query_params.get("token") or "")
             or fields.get("token") or "").strip()
    if token or "List-Unsubscribe" in fields:
        if token:
            _kca_do_unsubscribe(token)
        return {"ok": True}
    await _verify_turnstile(request, {
        "cf-turnstile-response":
            str(fields.get("cf-turnstile-response") or "")})
    email = str(fields.get("email") or "").strip().lower()
    if _breach_email_shape(email):
        _kca_request_unsubscribe_link(email)
    return templates.TemplateResponse(
        request, "subscribe_result.html",
        _ctx(request, heading="Check your email",
             message="If that address is subscribed to KC Cyber "
                     "Alerts, an email with a one-click "
                     "unsubscribe link is on its way to it — "
                     "opening the link finishes the unsubscribe. "
                     "If no email arrives, the address was not "
                     "subscribed, and nothing has changed "
                     "either way.",
             cta_href="/kc-cyber-week",
             cta_label="Go to KC Cyber Week"))


# -------------------------------- academy owner reset opt-in (Item 13)
# FEATURE-WAVE-2026-11-09 (Item 13, intake side): the receiving
# end of the Academy "Owner's 30-Minute Security Reset" funnel.
# An Academy learner who finishes the Reset may OPT IN — an
# unchecked-by-default checkbox — to have Sentinel run the check
# on their business. This endpoint is that opt-in's intake,
# built on the Security Scorecard's proven pattern
# (SCORECARD_CATEGORY = "Security scorecard", /api/scorecard):
# a ticket row in the intake shape with the category below,
# which Sentinel Command's ticket bridge imports like any
# website ticket. The Command-side Pipeline filing is SPECIFIED
# in the lane record (the Command lane owns server.py): bridge
# category "Academy owner reset" -> _cf2_ingest_lead with source
# "academy-owner-reset" (which must also be added to
# CF2_LEAD_SOURCES, or the ingest coerces the source to
# "other"). The scorecard's own literal, quoted from this file:
# SCORECARD_CATEGORY = "Security scorecard".
#
# TIER RAIL (owner correction 2026-11-09: "Only I issue friends
# and family status."): this intake carries NO tier field, sets
# NO tier, suggests NO tier, and defaults NO tier. The lead
# arrives tier-less; Skyler marks records personally.
ACADEMY_RESET_CATEGORY = "Academy owner reset"
ACADEMY_RESET_CONSENT_EN = \
    "Have Sentinel run this check on my business"
ACADEMY_RESET_CONSENT_ES = \
    "Que Sentinel haga esta revisión en mi negocio"


def _academy_optin_key_ok(request: Request) -> bool:
    """ARMING-2026-11-15: the Academy owner-reset funnel's
    server-to-server credential — the news-push key discipline
    (REMEDIATION 5a) applied to the funnel. The Academy presents
    its key in the X-Academy-Optin-Key header; only the key's
    SHA-256 digest is configured here and the comparison is
    constant-time, so a config read alone never yields the key.
    An unconfigured digest means the key path is OFF: this returns
    False for every caller and the endpoint's Turnstile leg
    applies to everyone, exactly as before the key existed. A
    wrong key also returns False — it falls THROUGH to Turnstile,
    never to acceptance."""
    expected = str(
        config.get("academy_optin_key_sha256") or "").strip().lower()
    if not expected:
        return False
    got = request.headers.get("X-Academy-Optin-Key", "")
    if not got:
        return False
    digest = hashlib.sha256(got.encode("utf-8")).hexdigest()
    return hmac.compare_digest(digest, expected)


@app.post("/api/academy-owner-reset-optin")
async def api_academy_owner_reset_optin(request: Request):
    """Academy Owner Reset opt-in intake — the scorecard/intake
    discipline: rate-limited, bot-checked BEFORE anything is
    stored (Turnstile — or, for the Academy service's own
    forwarded calls, its server-to-server key; ARMING-2026-11-15),
    honeypot, every field validated server-side, and
    CONSENT REQUIRED: the payload's consent must be exactly
    true (the checkbox is unchecked by default on the Academy
    side; a submission without it stores NOTHING and is a 400).
    On success the row lands in tickets with
    ACADEMY_RESET_CATEGORY and the structured lines Command's
    bridge copies into the lead's notes verbatim."""
    rate_limit(request, max_hits=10)
    body = await _json_body(request)
    # ARMING-2026-11-15: the Academy's own forwarded calls carry
    # its server-to-server key — its human-facing gates (signed-in,
    # completion, consent, honeypot, its own rate limit) already
    # ran on the Academy, which runs no Turnstile widget by
    # design. Every other caller proves itself to Turnstile.
    if not _academy_optin_key_ok(request):
        await _verify_turnstile(request, body)
    if _s(body, "website").strip():
        log.info("academy-reset honeypot tripped; dropped")
        return {"ok": True}
    if body.get("consent") is not True:
        raise HTTPException(
            400, "Please check the consent box — Sentinel only "
                 "runs this check for businesses that ask for it.")
    name = _s(body, "name").strip()
    business = _s(body, "business").strip()
    email = _s(body, "email").strip().lower()
    phone = _s(body, "phone").strip()
    details = _s(body, "details").strip()
    lang = _s(body, "lang").strip().lower()
    if lang not in ("en", "es"):
        lang = "en"
    if not name:
        raise HTTPException(400, "Your name is required.")
    if not _breach_email_shape(email):
        raise HTTPException(
            400, "A valid email is required — Sentinel reaches "
                 "out to it after reviewing the request.")
    if phone:
        digits = sum(1 for ch in phone if ch.isdigit())
        if (len(phone) > 40 or digits < 7
                or any(not (ch.isdigit() or ch in " +()-.")
                       for ch in phone)):
            raise HTTPException(
                400, "That phone number does not look right.")
    if len(business) > 160:
        raise HTTPException(400, "Business name is too long.")
    if len(details) > 2000:
        raise HTTPException(
            400, "Details are too long (2000 chars max).")
    consent_label = (ACADEMY_RESET_CONSENT_ES if lang == "es"
                     else ACADEMY_RESET_CONSENT_EN)
    subject = (f"Academy owner reset — "
               f"{business or name}")[:200]
    message = "\n".join([
        "Academy Owner Reset opt-in from Sentinel Academy "
        "(the Owner's 30-Minute Security Reset).",
        "",
        f"Consent: the visitor checked \u201c{consent_label}\u201d "
        "(the box is unchecked by default; a submission "
        "without it is rejected and stores nothing).",
        f"Business: {business or '—'}",
        f"Email: {email}",
        f"Phone: {phone or '—'}",
        f"Language: {lang}",
        "",
        "Details:",
        details or "No details given.",
    ])
    async with await _db() as db:
        cur = await db.execute(
            "INSERT INTO tickets(created_at,name,email,phone,"
            "category,priority,subject,message,ip) "
            "VALUES(?,?,?,?,?,?,?,?,?)",
            (_utcnow(), name[:120], email[:160], phone[:40],
             ACADEMY_RESET_CATEGORY, "Normal", subject, message,
             _client_ip(request)))
        await db.commit()
        tid = cur.lastrowid
    log.info("academy owner reset opt-in #%s received", tid)
    return {"ok": True, "ticket_id": tid}


# ------------------------------------------------------------------ breach check
# BREACH-CHECK-2026-10-27 (owner order 2026-10-27): the two
# same-origin proxy endpoints behind /breach-check. Both are POST
# only, so a searched value never rides a URL.
#
# Email leg: the address goes to XposedOrNot's keyless check-email
# API (that IS the lookup — the page discloses it plainly), and the
# breach names it returns are joined against a cached copy of
# XposedOrNot's /v1/breaches metadata corpus (refreshed at most
# every 6 hours) for the card details.
#
# Password leg: the visitor's browser SHA-1 hashes the password
# locally and sends ONLY the first 5 hex characters (the prefix).
# This endpoint validates that shape, asks Have I Been Pwned's
# Pwned Passwords range API for that prefix, and returns the
# suffix:count list — the browser finds its own suffix locally.
# The full password and the full hash never reach this server.
#
# PRIVACY (pinned by tests/test_breach_check_2026_10_27.py):
# searched emails, passwords, and prefixes are never stored,
# logged, or written anywhere. In particular the error paths log
# only the event and the exception's CLASS NAME — an httpx error
# string can embed the request URL, and the email leg's URL
# carries the searched address.
XPOSED_CHECK_EMAIL_URL = "https://api.xposedornot.com/v1/check-email/"
XPOSED_BREACHES_URL = "https://api.xposedornot.com/v1/breaches"
PWNED_RANGE_URL = "https://api.pwnedpasswords.com/range/"
_BREACH_CORPUS_TTL = 6 * 3600  # seconds; metadata corpus refresh cap
_BREACH_RANGE_TTL = 3600  # range replies are cacheable public data
_BREACH_RANGE_MAX_BYTES = 256 * 1024  # a range reply is ~30KB
_BREACH_MAX_NAMES = 200  # defensive cap on cards per lookup

_breach_corpus_cache = {"at": 0.0, "ok": False, "by_name": {}}
_breach_range_cache = {}


def _breach_email_shape(email: str) -> bool:
    """Server-side email shape check (the browser's type=email is
    a hint, never the validation): one @, a dotted domain, no
    whitespace, bounded lengths."""
    if not email or len(email) > 254:
        return False
    return bool(re.fullmatch(
        r"[^@\s]{1,64}@[^@\s]{1,190}\.[^@\s]{2,}", email))


def _breach_check_names(payload):
    """XposedOrNot check-email payload -> the flat breach-name
    list, or None when the payload is not the documented shape.
    A found address returns {"breaches": [[name, ...]], ...}
    (note the double-nested list); a clean one returns
    {"Error": "Not found", "email": null}, which parses to []."""
    if not isinstance(payload, dict):
        return None
    if "breaches" not in payload:
        if "Error" in payload:
            return []
        return None
    raw = payload.get("breaches")
    if not isinstance(raw, list):
        return None
    names = []
    for item in raw:
        if isinstance(item, list):
            names.extend(x for x in item if isinstance(x, str))
        elif isinstance(item, str):
            names.append(item)
    out, seen = [], set()
    for name in names:
        name = name.strip()[:120]
        if name and name not in seen:
            seen.add(name)
            out.append(name)
        if len(out) >= _BREACH_MAX_NAMES:
            break
    return out


def _breach_corpus_parse(payload):
    """XposedOrNot /v1/breaches payload -> {breachID: card fields},
    or None when the payload is not the documented shape. Field
    names are the corpus's REAL ones (verified live 2026-10-27):
    breachID, breachedDate, domain, exposedData (a list of data
    type strings), passwordRisk, exposedRecords,
    exposureDescription. Only the card fields ride onward."""
    if not isinstance(payload, dict):
        return None
    rows = payload.get("exposedBreaches")
    if not isinstance(rows, list):
        return None
    by_name = {}
    for row in rows:
        if not isinstance(row, dict):
            continue
        name = row.get("breachID")
        if not isinstance(name, str) or not name.strip():
            continue
        exposed = row.get("exposedData")
        if isinstance(exposed, list):
            exposed = [str(x).strip()[:80] for x in exposed
                       if isinstance(x, str) and x.strip()][:40]
        else:
            exposed = []
        date = row.get("breachedDate")
        date = date.strip()[:10] if isinstance(date, str) else ""
        domain = row.get("domain")
        domain = domain.strip()[:120] if isinstance(domain, str) else ""
        risk = row.get("passwordRisk")
        risk = risk.strip()[:40] if isinstance(risk, str) else ""
        records = row.get("exposedRecords")
        if isinstance(records, bool) or not isinstance(records, int):
            records = None
        by_name[name.strip()] = {
            "name": name.strip(), "date": date, "domain": domain,
            "exposed_data": exposed, "password_risk": risk,
            "exposed_records": records}
    return by_name


def _breach_card(name: str, meta):
    """One result card. meta=None (the breach is missing from the
    metadata corpus, or the corpus itself is unavailable) is the
    honest name-only fallback — the card says so via
    metadata=False and invents no date, domain, or data types."""
    if not isinstance(meta, dict):
        return {"name": name, "date": "", "domain": "",
                "exposed_data": [], "password_risk": "",
                "exposed_records": None, "metadata": False}
    card = dict(meta)
    card["name"] = name
    card["metadata"] = True
    return card


async def _breach_upstream_check_email(email: str):
    """One XposedOrNot check-email call; returns the parsed JSON.
    Isolated as its own seam (like _turnstile_siteverify) so tests
    stub exactly this function and never touch the network."""
    async with feeds._make_client(timeout=15.0) as client:
        resp = await client.get(
            XPOSED_CHECK_EMAIL_URL + quote(email, safe=""),
            headers={"User-Agent": "SentinelLive/1.0 "
                                   "(Sentinel Safeguard LLC)"})
    resp.raise_for_status()
    return resp.json()


async def _breach_upstream_breaches():
    """One XposedOrNot /v1/breaches corpus call (see the seam
    note on _breach_upstream_check_email)."""
    async with feeds._make_client(timeout=20.0) as client:
        resp = await client.get(
            XPOSED_BREACHES_URL,
            headers={"User-Agent": "SentinelLive/1.0 "
                                   "(Sentinel Safeguard LLC)"})
    resp.raise_for_status()
    return resp.json()


async def _breach_upstream_range(prefix: str) -> str:
    """One Pwned Passwords range call; returns the raw
    suffix:count text (see the seam note above)."""
    async with feeds._make_client(timeout=15.0) as client:
        resp = await client.get(
            PWNED_RANGE_URL + prefix,
            headers={"User-Agent": "SentinelLive/1.0 "
                                   "(Sentinel Safeguard LLC)"})
    resp.raise_for_status()
    return resp.text


async def _breach_corpus():
    """The metadata corpus as (by_name, available). A fresh cache
    is served as-is; past the TTL one refresh is attempted, and a
    failed refresh falls back to the stale cache. available=False
    means no corpus at all — cards degrade to name-only."""
    now = time.time()
    cache = _breach_corpus_cache
    if cache.get("ok") and now - float(cache.get("at") or 0) \
            < _BREACH_CORPUS_TTL:
        return cache["by_name"], True
    try:
        by_name = _breach_corpus_parse(await _breach_upstream_breaches())
        if by_name is None:
            raise ValueError("breaches corpus: unexpected shape")
    except Exception as e:
        # Class name only — see the PRIVACY note at this section's
        # head (this call carries no searched value, but the
        # discipline is uniform).
        log.warning("breach-check metadata corpus unavailable (%s)",
                    type(e).__name__)
        if cache.get("ok"):
            return cache["by_name"], True
        return {}, False
    _breach_corpus_cache.update(
        {"at": now, "ok": True, "by_name": by_name})
    return by_name, True


def _breach_range_parse(text):
    """Pwned Passwords range text -> ["SUFFIX:count", ...], or
    None when nothing in the body parses. Defensive: malformed
    lines are skipped, suffixes must be 35 uppercase hex chars,
    counts must be plain integers, and an oversized body is
    refused outright rather than parsed."""
    if not isinstance(text, str) or len(text.encode("utf-8", "ignore")) \
            > _BREACH_RANGE_MAX_BYTES:
        return None
    out = []
    for line in text.splitlines():
        suffix, sep, count = line.strip().partition(":")
        if not sep:
            continue
        suffix = suffix.strip().upper()
        count = count.strip()
        if re.fullmatch(r"[0-9A-F]{35}", suffix) and \
                re.fullmatch(r"[0-9]+", count):
            out.append(f"{suffix}:{int(count)}")
        if len(out) >= 2000:
            break
    return out or None


# BREACH-CHECK-2026-10-27: the two API routes are POST only, and
# say so — without these, a GET falls through to the static mount
# at "/" and answers a plain 404, blurring the contract (a GET
# also has no business carrying a searched value in its URL).
@app.get("/api/breach-check/email")
@app.get("/api/breach-check/password")
async def api_breach_check_post_only(request: Request):
    raise HTTPException(405, "Method not allowed — POST only.")


@app.post("/api/breach-check/email")
async def api_breach_check_email(request: Request):
    rate_limit(request)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    email = _s(body, "email").strip()
    if not _breach_email_shape(email):
        raise HTTPException(400, "Enter a valid email address.")
    try:
        payload = await _breach_upstream_check_email(email)
    except Exception as e:
        log.warning("breach-check email lookup unavailable (%s)",
                    type(e).__name__)
        raise HTTPException(
            503, "Breach lookup is unavailable right now — please "
                 "try again later.")
    names = _breach_check_names(payload)
    if names is None:
        log.warning("breach-check email lookup: unexpected "
                    "upstream shape")
        raise HTTPException(
            503, "Breach lookup is unavailable right now — please "
                 "try again later.")
    if not names:
        return {"ok": True, "found": False, "breaches": [],
                "metadata_available": True}
    by_name, available = await _breach_corpus()
    cards = [_breach_card(name, by_name.get(name)) for name in names]
    return {"ok": True, "found": True, "breaches": cards,
            "metadata_available": available}


@app.post("/api/breach-check/password")
async def api_breach_check_password(request: Request):
    # The password leg gets the same rate limit AND the same
    # Turnstile gate as the email leg (the _verify_turnstile call
    # is one line — prefix calls are cheap to abuse for dictionary
    # grinding, so there is no reason to leave this endpoint
    # ungated where the site has the gate switched on).
    rate_limit(request)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    prefix = _s(body, "prefix")
    if not re.fullmatch(r"[0-9A-F]{5}", prefix or ""):
        raise HTTPException(
            400, "Password check needs exactly the first 5 "
                 "characters of the hash — reload the page and "
                 "try again.")
    now = time.time()
    hit = _breach_range_cache.get(prefix)
    if hit and now - hit[0] < _BREACH_RANGE_TTL:
        return {"ok": True, "prefix": prefix, "suffixes": hit[1]}
    try:
        suffixes = _breach_range_parse(
            await _breach_upstream_range(prefix))
        if suffixes is None:
            raise ValueError("range reply: unexpected shape")
    except Exception as e:
        log.warning("breach-check password lookup unavailable (%s)",
                    type(e).__name__)
        raise HTTPException(
            503, "Password check is unavailable right now — please "
                 "try again later.")
    if len(_breach_range_cache) > 512:
        _breach_range_cache.clear()
    _breach_range_cache[prefix] = (now, suffixes)
    return {"ok": True, "prefix": prefix, "suffixes": suffixes}


# ------------------------------------------------------------------ domain check
# R4-S2-2026-10-31 (ESTATE ADDITIONS ROUND 4, item 2): POST
# /api/domain-check — for one submitted domain, report on PUBLIC
# records only:
#   * SPF + DMARC presence/policy, from DNS TXT records read via
#     DNS-over-HTTPS (the stack already carries httpx; a public
#     resolver's JSON API is stdlib-compatible in shape and needs
#     no new package and no raw-UDP plumbing in this server);
#   * TLS, from a live handshake (stdlib ssl/socket): protocol
#     version, certificate validity, days to expiry, hostname
#     match — folded into the plain-language grade below;
#   * breach presence, from THIS SITE'S OWN breach-check store:
#     the cached XposedOrNot metadata corpus _breach_corpus()
#     already maintains for /breach-check, filtered to entries
#     whose published domain is the queried one. Read-only reuse;
#     the report shows only what that corpus already publishes.
#
# TLS GRADE MAPPING (plain and honest — also stated on the page):
#   A — TLS 1.2 or 1.3 only, certificate valid and matching the
#       hostname, more than 30 days to expiry;
#   B — same, but 8–30 days to expiry (renew soon);
#   C — same, but 0–7 days to expiry (renew now);
#   D — handshake works only below TLS 1.2 (1.0/1.1);
#   F — certificate invalid, expired, or for a different hostname;
#   "Not graded" — the site could not be reached, or its address
#       resolves into a private/reserved range (see SSRF note).
#
# ANTI-ABUSE (pinned by tests/test_domain_check_r4.py):
#   * the strict per-IP rate limit runs first (rate_limit() —
#     the tunnel-safe _real_ip(): CF-Connecting-IP when tunneled,
#     else the socket peer; X-Forwarded-For is deliberately NOT
#     trusted in this app, per SL2-2 — it is attacker-controlled);
#   * Turnstile is verified BEFORE any lookup runs;
#   * the queried domain is NEVER stored: no DB row and no log
#     line contains it — logs carry counts/outcome codes only.
#     The one thing that persists is an aggregate counter (total
#     checks run) in the data dir, in the site's file style;
#   * input validation rejects non-domains, URLs with paths, and
#     internal/reserved targets, and the TLS leg refuses to dial
#     when the domain resolves to a private/loopback/link-local/
#     reserved address, so the endpoint cannot be used as an SSRF
#     oracle into this box's own network.
DOMAIN_LIMITS_COPY = ("Public records only — this is not a "
                      "penetration test and sees nothing inside "
                      "your network.")
_DOMAIN_DOH_URL = "https://cloudflare-dns.com/dns-query"
_DOMAIN_RESERVED_TLDS = {"test", "example", "invalid", "localhost",
                         "local", "internal", "lan", "home", "corp",
                         "intranet", "onion", "localdomain"}
_DOMAIN_LABEL_RE = re.compile(r"[a-z0-9]([a-z0-9-]{0,61}[a-z0-9])?")


def _domain_normalize(raw):
    """A submitted value -> a bare public domain, or None.

    Accepts exactly a domain (example.com, optionally with one
    trailing dot); rejects URLs (scheme, path, query, port, user
    info), IP literals, single labels, whitespace/underscore
    tricks, and internal/reserved suffixes (.local, .test, ...)."""
    if not isinstance(raw, str):
        return None
    d = raw.strip().lower()
    if d.endswith("."):
        d = d[:-1]
    if not d or len(d) > 253 or d == "localhost":
        return None
    if any(c in d for c in "/?#@:") or any(ch.isspace() for ch in d) or "_" in d or ".." in d:
        return None
    labels = d.split(".")
    if len(labels) < 2:
        return None
    if labels[-1] in _DOMAIN_RESERVED_TLDS:
        return None
    if not labels[-1].isalpha() or len(labels[-1]) < 2:
        return None  # also refuses IP literals (numeric last label)
    for label in labels:
        if not _DOMAIN_LABEL_RE.fullmatch(label):
            return None
    return d


async def _domain_doh_txt(name: str):
    """One DNS-over-HTTPS TXT lookup; returns the record strings
    (multi-string TXT values joined). Isolated as its own seam
    (like _turnstile_siteverify / _breach_upstream_*) so tests
    stub exactly this function and never touch the network."""
    async with feeds._make_client(timeout=10.0) as client:
        resp = await client.get(
            _DOMAIN_DOH_URL, params={"name": name, "type": "TXT"},
            headers={"Accept": "application/dns-json",
                     "User-Agent": "SentinelLive/1.0 "
                                   "(Sentinel Safeguard LLC)"})
    resp.raise_for_status()
    payload = resp.json()
    if not isinstance(payload, dict):
        return []
    out = []
    for ans in payload.get("Answer") or []:
        if not isinstance(ans, dict):
            continue
        data = ans.get("data")
        if not isinstance(data, str):
            continue
        parts = re.findall(r'"([^"]*)"', data)
        out.append("".join(parts) if parts else data.strip().strip('"'))
    return out


def _domain_parse_spf(records):
    """TXT records -> the SPF verdict: the first v=spf1 record
    wins (a domain publishing two is broken, and the report says
    the count), plus the closing all-qualifier in plain words."""
    spf = [r for r in records if r.lower().startswith("v=spf1")]
    if not spf:
        return {"present": False, "record_count": 0, "all": ""}
    allq = ""
    m = re.search(r"([~\-+?])all\b", spf[0].lower())
    if m:
        allq = {"-": "fail (hard)", "~": "softfail",
                "+": "pass (open — anyone may send)",
                "?": "neutral"}.get(m.group(1), "")
    return {"present": True, "record_count": len(spf), "all": allq}


def _domain_parse_dmarc(records):
    """TXT records -> the DMARC verdict: presence plus the p=
    policy tag (none / quarantine / reject), read plainly."""
    dmarc = [r for r in records
             if r.lower().lstrip().startswith("v=dmarc1")]
    if not dmarc:
        return {"present": False, "policy": ""}
    m = re.search(r"(?:^|;)\s*p\s*=\s*([a-z]+)", dmarc[0].lower())
    return {"present": True, "policy": m.group(1) if m else ""}


def _domain_resolve_ips(domain: str):
    """Sync seam: the domain's A/AAAA addresses via getaddrinfo.
    Tests stub this; the endpoint checks every result for
    public-ness before any TLS dial happens."""
    infos = socket.getaddrinfo(domain, 443, proto=socket.IPPROTO_TCP)
    ips, seen = [], set()
    for info in infos:
        ip = info[4][0]
        if ip not in seen:
            seen.add(ip)
            ips.append(ip)
    return ips


def _domain_ip_is_public(ip: str) -> bool:
    try:
        addr = ipaddress.ip_address(ip)
    except ValueError:
        return False
    return bool(addr.is_global) and not (
        addr.is_private or addr.is_loopback or addr.is_link_local
        or addr.is_reserved or addr.is_multicast or addr.is_unspecified)


def _domain_tls_handshake(domain: str, ip: str):
    """Sync seam: one verified TLS handshake to (ip, 443) with
    SNI + hostname verification for the domain (stdlib ssl).
    Returns protocol, certificate validity, days to expiry and
    hostname match. Raises on any failure — the caller reports
    the class of failure, never the exception text (which can
    embed the queried name)."""
    ctx = ssl.create_default_context()
    with socket.create_connection((ip, 443), timeout=5) as sock:
        with ctx.wrap_socket(sock, server_hostname=domain) as tls:
            cert = tls.getpeercert()
            version = tls.version() or ""
    expiry = None
    days = None
    not_after = cert.get("notAfter") if isinstance(cert, dict) else None
    if isinstance(not_after, str) and not_after:
        try:
            expiry_dt = datetime.strptime(
                not_after, "%b %d %H:%M:%S %Y %Z").replace(
                    tzinfo=timezone.utc)
            expiry = expiry_dt.date().isoformat()
            days = (expiry_dt - datetime.now(timezone.utc)).days
        except ValueError:
            expiry, days = None, None
    try:
        ssl.match_hostname(cert, domain)
        hostname_match = True
    except Exception:
        hostname_match = False
    return {"reachable": True, "protocol": version,
            "cert_valid": True, "hostname_match": hostname_match,
            "days_to_expiry": days, "expiry": expiry}


def _domain_tls_grade(tls):
    """The grade mapping documented at this section's head."""
    if not tls or tls.get("blocked") or not tls.get("reachable"):
        return "Not graded"
    if not tls.get("cert_valid") or not tls.get("hostname_match"):
        return "F"
    days = tls.get("days_to_expiry")
    if isinstance(days, int) and days < 0:
        return "F"
    proto = tls.get("protocol") or ""
    if proto in ("TLSv1.2", "TLSv1.3"):
        if days is None:
            return "B"  # valid + modern, expiry unreadable: no A on a guess
        if days > 30:
            return "A"
        if days >= 8:
            return "B"
        return "C"
    if proto in ("TLSv1.1", "TLSv1"):
        return "D"
    return "F"


async def _domain_breach_lookup(domain: str):
    """Breach presence from the site's OWN breach-check store:
    the same cached XposedOrNot metadata corpus /breach-check
    joins against (_breach_corpus), filtered to entries whose
    published domain is the queried one. Read-only; the cards
    are _breach_card() output — exactly what /breach-check
    already reports publicly, nothing more."""
    by_name, available = await _breach_corpus()
    if not available:
        return {"available": False, "found": False, "breaches": []}
    cards = [_breach_card(name, meta) for name, meta in
             sorted(by_name.items())
             if (meta.get("domain") or "").lower().rstrip(".") == domain]
    return {"available": True, "found": bool(cards), "breaches": cards}


def _domain_counter_path():
    """Resolved at call time so tests can point DATA_DIR at a
    scratch directory (the site's other data-file loaders do
    the same)."""
    return DATA_DIR / "domain_check_counts.json"


def _bump_domain_counter() -> int:
    """The ONLY state a domain check persists: the aggregate
    total of checks run. No domain, no IP, no timestamp of an
    individual check — a single integer in a small JSON file."""
    path = _domain_counter_path()
    total = 0
    try:
        data = json.loads(path.read_text(encoding="utf-8"))
        if isinstance(data, dict) and isinstance(data.get("total"), int):
            total = data["total"]
    except Exception:
        total = 0
    total += 1
    try:
        path.write_text(json.dumps({"total": total}), encoding="utf-8")
    except Exception as e:
        log.warning("domain-check counter write failed (%s)",
                    type(e).__name__)
    return total


@app.get("/api/domain-check")
async def api_domain_check_post_only(request: Request):
    raise HTTPException(405, "Method not allowed — POST only.")


@app.post("/api/domain-check")
async def api_domain_check(request: Request):
    # Strict per-IP limit, then Turnstile — both BEFORE any
    # lookup runs (the estate's form order, tightened: 5/10 min).
    rate_limit(request, max_hits=5, window=600)
    body = await _json_body(request)
    await _verify_turnstile(request, body)
    domain = _domain_normalize(_s(body, "domain"))
    if domain is None:
        raise HTTPException(
            400, "Enter just a domain — like example.com, with no "
                 "https://, no page path, and no spaces.")
    # DNS leg (SPF on the domain, DMARC on _dmarc.<domain>).
    dns_available = True
    try:
        txt_records = await _domain_doh_txt(domain)
    except Exception as e:
        log.warning("domain-check dns unavailable (%s)",
                    type(e).__name__)
        txt_records, dns_available = [], False
    spf = _domain_parse_spf(txt_records)
    try:
        dmarc_records = await _domain_doh_txt("_dmarc." + domain)
    except Exception as e:
        log.warning("domain-check dns unavailable (%s)",
                    type(e).__name__)
        dmarc_records, dns_available = [], False
    dmarc = _domain_parse_dmarc(dmarc_records)
    # TLS leg — SSRF guard first: if ANY resolved address is not
    # public, the leg is refused outright (a name that points
    # both out and in is not dialed at all).
    tls = None
    tls_blocked = False
    try:
        ips = await asyncio.to_thread(_domain_resolve_ips, domain)
    except Exception as e:
        log.warning("domain-check resolve failed (%s)",
                    type(e).__name__)
        ips = []
    if ips:
        if not all(_domain_ip_is_public(ip) for ip in ips):
            tls_blocked = True
            tls = {"reachable": False, "blocked": True,
                   "protocol": "", "cert_valid": False,
                   "hostname_match": False, "days_to_expiry": None,
                   "expiry": None}
        else:
            try:
                tls = await asyncio.to_thread(
                    _domain_tls_handshake, domain, ips[0])
            except ssl.SSLCertVerificationError:
                tls = {"reachable": True, "blocked": False,
                       "protocol": "", "cert_valid": False,
                       "hostname_match": False,
                       "days_to_expiry": None, "expiry": None}
            except Exception as e:
                log.warning("domain-check tls failed (%s)",
                            type(e).__name__)
                tls = {"reachable": False, "blocked": False,
                       "protocol": "", "cert_valid": False,
                       "hostname_match": False,
                       "days_to_expiry": None, "expiry": None}
    grade = _domain_tls_grade(tls)
    if tls is None:
        tls = {"reachable": False, "blocked": False, "protocol": "",
               "cert_valid": False, "hostname_match": False,
               "days_to_expiry": None, "expiry": None}
    tls = dict(tls)
    tls["grade"] = grade
    tls["blocked"] = tls_blocked
    # Breach leg — the estate's own corpus, read-only.
    breach = await _domain_breach_lookup(domain)
    total = _bump_domain_counter()
    # Outcome codes + counts ONLY — the domain never enters a log.
    log.info("domain-check run outcome=ok dns=%s spf=%s dmarc=%s "
             "tls=%s breach=%s total=%d",
             int(dns_available), int(spf["present"]),
             int(dmarc["present"]), grade,
             int(breach["found"]), total)
    return {"ok": True, "limits": DOMAIN_LIMITS_COPY,
            "dns_available": dns_available,
            "spf": spf, "dmarc": dmarc, "tls": tls,
            "breach": breach, "checks_total": total}


# ------------------------------------------------------------------ briefing ingest
@app.post("/api/briefing")
async def api_briefing(request: Request):
    # SL6-3: a daily briefing is one post a day; the shared form limiter
    # (20/10min/IP) still caps token guessing and write spam.
    rate_limit(request)
    token = config.get("briefing_token") or ""
    if not token and _is_tunneled(request):
        # SL5-5: no token configured + the public tunnel on = anyone on
        # the internet could inject briefing content onto /news. Fail
        # closed in exactly that configuration; the tokenless setup
        # keeps working when the server is localhost-only (same trust
        # level as the admin localhost bypass).
        raise HTTPException(403, "Briefing token is not configured.")
    if token:
        # SL3-1: token is header-only now — ?token= in the query string is
        # no longer accepted (it leaks into logs, proxies, and history).
        got = request.headers.get("X-Briefing-Token", "")
        # SL3-2: constant-time comparison (hmac already imported).
        try:
            ok = hmac.compare_digest(got, token)
        except TypeError:
            ok = False
        if not ok:
            raise HTTPException(403, "Bad briefing token.")
    try:
        body = await request.json()
    except Exception:
        raise HTTPException(400, "Invalid JSON.")
    # SL2-4: sections must be a dict — anything else used to 500 below.
    if not isinstance(body, dict) or not isinstance(body.get("sections"), dict):
        raise HTTPException(400, 'Body must be {"date": "...", "sections": {...}}.')
    # sanitize briefing URLs (defense against javascript: scheme XSS)
    _sanitize_briefing_urls(body)
    body["ingested_at"] = _utcnow()
    # Write via a temp file + atomic replace: a crash or a concurrent
    # ingest mid-write must never leave a torn briefing.json behind
    # (the loader ignores a corrupt file, which would silently drop
    # the day's briefing from /news).
    _brief_tmp = BRIEFING_PATH.with_name(BRIEFING_PATH.name + ".tmp")
    _brief_tmp.write_text(json.dumps(body, ensure_ascii=False, indent=2),
                          encoding="utf-8")
    _brief_tmp.replace(BRIEFING_PATH)
    store["briefing"] = body
    log.info("briefing ingested for %s", body.get("date"))
    return {"ok": True, "date": body.get("date")}


# ------------------------------------------------------------------ admin API
_TABLES = {"contacts": "contacts", "tickets": "tickets", "newsletter": "newsletter",
           # COMPLAINTS-2026-11-21: complaints are reviewed on the
           # same admin submissions surface as the contact form.
           "complaints": "complaints"}


def _admin_table(type: str) -> str:
    """Whitelist-resolve an admin `type` parameter to a table name —
    the one validation the admin read endpoints share."""
    table = _TABLES.get(type)
    if not table:
        raise HTTPException(400, "type must be contacts, tickets, newsletter, or complaints")
    return table


@app.get("/api/admin/submissions")
async def admin_submissions(request: Request, type: str = "tickets",
                            limit: int = 100, offset: int = 0):
    require_admin(request)
    table = _admin_table(type)
    limit = max(1, min(limit, 500))
    # SWEEP5-2026-10-24: offset was bound raw while limit was
    # clamped — an offset past SQLite's INTEGER range (2**63-1)
    # raised OverflowError on binding and surfaced as a 500.
    # Clamp into the bindable range; any offset past the row
    # count still returns an empty page, exactly as before, and
    # a negative offset keeps SQLite's treated-as-zero result.
    offset = max(0, min(offset, 9223372036854775807))
    async with await _db() as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(
                f"SELECT * FROM {table} ORDER BY id DESC LIMIT ? OFFSET ?",
                (limit, offset)) as cur:
            rows = [dict(r) for r in await cur.fetchall()]
        async with db.execute(f"SELECT COUNT(*) FROM {table}") as cur:
            total = (await cur.fetchone())[0]
    return {"ok": True, "type": type, "total": total, "rows": rows}


@app.get("/api/admin/export")
async def admin_export(request: Request, type: str = "tickets", format: str = "csv"):
    require_admin(request)
    table = _admin_table(type)
    # SWEEP5-2026-10-24: an invalid `type` is a 400 (above), but an
    # invalid `format` silently fell back to a CSV download — a
    # caller asking for format=xml got CSV bytes under a .csv name
    # with no signal anything was wrong. Validate the documented
    # pair (case-insensitively, so CSV/JSON keep working) instead.
    format = format.lower()
    if format not in ("csv", "json"):
        raise HTTPException(400, "format must be csv or json")
    async with await _db() as db:
        db.row_factory = aiosqlite.Row
        async with db.execute(f"SELECT * FROM {table} ORDER BY id DESC") as cur:
            rows = [dict(r) for r in await cur.fetchall()]
    if format == "json":
        return JSONResponse({"ok": True, "type": type, "rows": rows})
    buf = io.StringIO()
    if rows:
        fields = list(rows[0].keys())
        w = csv.writer(buf)
        w.writerow(fields)
        # SL5-4: spreadsheet formula injection — a stored submission
        # whose cell starts with =, +, -, @ (or tab/CR) is executed as a
        # formula when the export is opened in Excel/Sheets. Prefix
        # those cells with a quote so they stay inert text.
        # SL6-5: also catch the formula char hidden behind leading
        # spaces/tabs ("  =..."), which Sheets/Excel still evaluate.
        def _csv_safe(v):
            if not isinstance(v, str) or not v:
                return v
            # BH2-14: a leading newline hid the formula char from both
            # checks ("<LF>=..." with no space/tab to strip) — include
            # \n in the first-char set and in the stripped prefix.
            if v[:1] in ("=", "+", "-", "@", "\t", "\r", "\n") or \
                    v.lstrip(" \t\r\n")[:1] in ("=", "+", "-", "@"):
                return "'" + v
            return v

        w.writerows([_csv_safe(r[k]) for k in fields] for r in rows)
    return StreamingResponse(
        io.BytesIO(buf.getvalue().encode("utf-8")), media_type="text/csv",
        headers={"Content-Disposition": f"attachment; filename=sentinel-{type}.csv"})


@app.patch("/api/admin/tickets/{ticket_id}")
async def admin_ticket_update(request: Request, ticket_id: int):
    require_admin(request)
    body = await _json_body(request)
    # SWEEP5-2026-10-24: this is a PATCH — the field a caller omits
    # must keep its stored value. The old handler required status
    # on every call and rewrote admin_notes from the body
    # unconditionally, so a status-only update silently erased the
    # ticket's admin notes (verified: notes set, status-only PATCH,
    # notes read back empty), and a notes-only update was a 400.
    if not 0 <= ticket_id <= 9223372036854775807:
        # Past SQLite's INTEGER range no ticket can exist; binding
        # the raw value raised OverflowError and surfaced as a 500.
        raise HTTPException(404, "Ticket not found.")
    has_status = "status" in body
    has_notes = "admin_notes" in body
    if not has_status and not has_notes:
        raise HTTPException(
            400, "Nothing to update: provide status and/or admin_notes.")
    status = None
    if has_status:
        status = _s(body, "status").strip().lower()
        if status not in ("new", "open", "in_progress", "resolved", "closed"):
            raise HTTPException(400, "Invalid status.")
    notes = None
    if has_notes:
        if not isinstance(body.get("admin_notes"), str):
            raise HTTPException(400, "admin_notes must be a string.")
        notes = body["admin_notes"][:2000]
    async with await _db() as db:
        async with db.execute(
                "SELECT status, admin_notes FROM tickets WHERE id=?",
                (ticket_id,)) as cur:
            row = await cur.fetchone()
        if row is None:
            # BH2-3: the update matched no ticket — say so instead of
            # reporting (and logging) a success that never happened.
            raise HTTPException(404, "Ticket not found.")
        new_status = status if has_status else row[0]
        new_notes = notes if has_notes else (row[1] or "")
        await db.execute(
            "UPDATE tickets SET status=?, admin_notes=? WHERE id=?",
            (new_status, new_notes, ticket_id))
        await db.commit()
    log.info("ticket #%s -> %s (admin)", ticket_id, new_status)
    return {"ok": True, "id": ticket_id, "status": new_status}


# ------------------------------------------------- Sentinel Academy payments
# Optional pass-through to the Sentinel Academy payments service
# (payments/** in the Academy codebase), which runs on this same machine
# bound to loopback.
# Config: academy_payments.enabled (default OFF — the routes below do
# not exist at all while it is off). When enabled, Sentinel Live fronts
# the service so one server faces the world and the payments service
# never needs a port of its own exposed.
#
# ONLY the three public payments routes are proxied. /api/admin/* is
# NEVER proxied: the payments review queue stays reachable only directly
# on loopback, behind its own admin token.
_hp_cfg = _payments_cfg_section(config)
if not isinstance(_hp_cfg, dict):
    _hp_cfg = {}
HP_PAYMENTS_ENABLED = bool(_hp_cfg.get("enabled"))
HP_PAYMENTS_UPSTREAM = str(
    _hp_cfg.get("upstream") or "http://127.0.0.1:8787").rstrip("/")

_payments_client = None

# BH2-11: cap on the upstream reply body. Payments replies are small
# JSON documents; the old code buffered resp.content with no limit, so
# a hung/buggy/compromised upstream could OOM this server with one
# endless response. Anything past the cap is a clean 502, same shape
# as an unreachable upstream.
HP_PROXY_MAX_RESPONSE_BYTES = 5 * 1024 * 1024

_hp_hits = defaultdict(list)


def _hp_rate_limit(request: Request, category: str, max_hits: int):
    """BH2-8: throttle for the proxied routes, with its OWN buckets.

    The three routes shipped with no throttling at all: order creation
    makes the upstream lock BTC prices and store orders, certificate
    submission can trigger email, and order-status reads enumerate
    payment state (a paid reply carries the license key). This cannot
    share rate_limit()'s per-IP bucket, though: a buyer legitimately
    polls order status for minutes, and in a shared bucket those polls
    would eat the small POST allowance and then 429 the certificate
    submission the whole flow exists for. Buckets are per category.
    """
    ip = _real_ip(request)
    now = time.time()
    if len(_hp_hits) > 4096:
        for _k in [k for k, v in _hp_hits.items()
                   if not v or now - max(v) >= 600]:
            _hp_hits.pop(_k, None)
    key = (category, ip)
    keep = [t for t in _hp_hits[key] if now - t < 600]
    if len(keep) >= max_hits:
        log.warning("academy proxy rate-limit 429: ip=%s route=%s",
                    ip, category)
        raise HTTPException(429, "Too many requests — please slow down "
                                 "and retry.")
    keep.append(now)
    _hp_hits[key] = keep


def _get_payments_client():
    global _payments_client
    if _payments_client is None:
        # Order creation asks the upstream to lock a live BTC price and
        # certificate issuance sends email, so reads may take a while;
        # the connect timeout stays short so a dead upstream fails fast.
        _payments_client = httpx.AsyncClient(
            timeout=httpx.Timeout(65.0, connect=5.0))
    return _payments_client


async def _proxy_payments(request: Request, upstream_path: str):
    """Forward one request to the payments service and return its reply
    untouched: same status, same body bytes. The certificate flow depends
    on the exact 200/201/202/400 semantics, so nothing is re-shaped.

    Only Content-Type/Accept are forwarded (BH2 sweep: the admin key,
    cookies and any Authorization header a client sends this server
    must never leak upstream), and only Content-Type is returned, so
    no hop-by-hop or upstream session headers pass through either.
    The reply is streamed under HP_PROXY_MAX_RESPONSE_BYTES (BH2-11).
    """
    headers = {}
    for _h in ("content-type", "accept"):
        _v = request.headers.get(_h)
        if _v:
            headers[_h] = _v
    try:
        async with _get_payments_client().stream(
                request.method, HP_PAYMENTS_UPSTREAM + upstream_path,
                content=await request.body(), headers=headers) as resp:
            chunks, total = [], 0
            async for chunk in resp.aiter_bytes():
                total += len(chunk)
                if total > HP_PROXY_MAX_RESPONSE_BYTES:
                    log.warning("academy payments upstream response "
                                "too large: %s %s", request.method,
                                upstream_path)
                    raise HTTPException(
                        502, "The Sentinel Academy payment service returned "
                             "an oversized response — please try again "
                             "later.")
                chunks.append(chunk)
            status = resp.status_code
            ctype = resp.headers.get("content-type", "application/json")
    except httpx.HTTPError:
        log.warning("academy payments upstream unreachable: %s %s",
                    request.method, upstream_path)
        raise HTTPException(
            502, "The Sentinel Academy payment service is unavailable right now "
                 "— please try again in a few minutes.")
    return Response(content=b"".join(chunks), status_code=status,
                    headers={"Content-Type": ctype})


if HP_PAYMENTS_ENABLED:
    @app.post("/api/orders")
    async def hp_create_order(request: Request):
        _hp_rate_limit(request, "orders-create", 10)
        return await _proxy_payments(request, "/api/orders")

    @app.get("/api/orders/{order_id}")
    async def hp_order_status(request: Request, order_id: str):
        # Generous cap: a checkout page polls this while a BTC payment
        # confirms; the cap's job is stopping id enumeration/abuse,
        # not breaking a waiting buyer (see _hp_rate_limit).
        _hp_rate_limit(request, "order-status", 300)
        # BH2-9: order ids are machine-issued tokens. Anything outside
        # a plain token charset is rejected here instead of being
        # quoted and forwarded: quoting alone left ".." to be
        # normalized by the HTTP client into a different upstream path
        # and left %2F-style smuggling to whatever decoding the
        # upstream happens to do — either could reshape the fixed
        # /api/orders/{id} path toward routes that must never be
        # proxied (e.g. the payments service's /api/admin/*).
        if ".." in order_id or \
                not re.fullmatch(r"[A-Za-z0-9._-]+", order_id):
            raise HTTPException(400, "Invalid order id.")
        return await _proxy_payments(
            request, "/api/orders/" + quote(order_id, safe=""))

    @app.post("/api/certificates")
    async def hp_submit_certificate(request: Request):
        _hp_rate_limit(request, "certificates", 10)
        return await _proxy_payments(request, "/api/certificates")

    log.info("Sentinel Academy payments pass-through enabled (upstream %s)",
             HP_PAYMENTS_UPSTREAM)


# ------------------------------------------------------------------ optional static site
_SITE_DIR = APP_DIR / "site"
if _SITE_DIR.is_dir():
    # Mounted LAST so /api/*, /threat-map, etc. keep priority.
    app.mount("/", StaticFiles(directory=_SITE_DIR, html=True), name="site")
    log.info("serving static site from %s", _SITE_DIR)


# ------------------------------------------------------------------ entry
if __name__ == "__main__":
    import uvicorn
    srv = config["server"]
    log.info("starting uvicorn on %s:%s", srv["host"], srv["port"])
    # BH-2026-10-23 (L-5): don't volunteer the framework banner —
    # server_header=False drops uvicorn's "Server: uvicorn" line.
    uvicorn.run(app, host=srv["host"], port=int(srv["port"]), log_level="warning",
                server_header=False)
