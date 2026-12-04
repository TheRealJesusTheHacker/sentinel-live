"""LIVE-INTEL-MARKETS-DEBTCLOCK-2026-11-15 (owner order
2026-11-15) — the Markets Monitor (/markets + /markets/{symbol})
and the US Debt Clock (/us-debt-clock), two new Live Intel
pages.

What these pins hold:
  * Both pages render 200 in the canonical chrome, carry
    index/follow, sit in the sitemap + visitor public-path
    sets, and appear in the Live Intel nav (the canonical nav
    pin itself lives in test_nav_consistency.py).
  * Markets is MONITORING ONLY: the disclaimer ships on both
    markets templates and there is no trading call to action
    or external market link anywhere on either page.
  * Every upstream is STUBBED at the httpx seam with fixtures —
    the suite never touches a live third party — while the
    real fetch + cache code runs: a second page view inside
    the TTL makes no new upstream call.
  * Symbol input is validated against a strict pattern before
    it can reach any upstream URL; junk symbols 404.
  * Debt math is pinned against fixtures: per-citizen =
    debt / population, per-taxpayer = debt / IRS taxpayer
    count, debt-to-GDP = debt / GDP, the tick rate = the
    Debt-to-the-Penny window delta per second, and the MTS
    extraction picks the right fiscal year's Year-to-Date row
    and the six largest budget functions.
  * Figures with no source do not render as numbers: with all
    upstreams down both pages still render 200 and say so.
"""
import importlib.util
import json
import re
import shutil
import sys
from pathlib import Path

import httpx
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
    tmp = tmp_path_factory.mktemp("sl-intel")
    return _load_app(tmp, "sl_app_intel")


# ------------------------------------------------------- fixtures
def _cnbc_quote(symbol, name, last, change="-30.73",
                pct="-0.40%"):
    return {"code": 0, "symbol": symbol, "name": name,
            "last": last, "change": change, "change_pct": pct,
            "open": "7,590.00", "high": "7,600.00",
            "low": "7,550.00", "previous_day_closing": "7,592.40",
            "yrhiprice": "7,700.00", "yrloprice": "5,800.00",
            "last_timedate": "11/13/26 EST"}


CNBC_BATCH = {"FormattedQuoteResult": {"FormattedQuote": [
    _cnbc_quote(".SPX", "S&P 500", "7,561.67"),
    _cnbc_quote(".DJI", "Dow Jones Industrial Average",
                "47,000.50", "120.25", "0.26%"),
    _cnbc_quote(".IXIC", "NASDAQ Composite", "25,700.10"),
    _cnbc_quote(".NDX", "NASDAQ-100", "25,300.20"),
    _cnbc_quote(".RUT", "Russell 2000 Index", "2,450.30"),
    _cnbc_quote(".VIX", "Volatility S&P 500 Index", "19.30",
                "-0.50", "-2.53%"),
    _cnbc_quote("@GC.1", "Gold COMEX (Dec'26)", "3,887.60",
                "12.10", "0.31%"),
    _cnbc_quote("@CL.1", "Crude Oil WTI (Dec'26)", "78.40"),
    _cnbc_quote("EUR=", "Euro/US Dollar", "1.1021", "0.0012",
                "0.11%"),
    _cnbc_quote("AAPL", "Apple Inc", "356.27", "2.10", "0.59%"),
]}}


def _daily_bars():
    bars = []
    for i in range(30):
        day = 15 + i
        month, d = (10, day) if day <= 31 else (11, day - 31)
        bars.append({"tradeTime": f"2026{month:02d}{d:02d}000000",
                     "close": f"{7500 + i * 2:.2f}", "open": "1",
                     "high": "1", "low": "1"})
    return {"barData": {"priceBars": bars}}


def _intraday_bars():
    bars = []
    for h in range(9, 16):
        bars.append({"tradeTime": f"20261113{h:02d}300000",
                     "close": f"{7550 + h:.2f}", "open": "1",
                     "high": "1", "low": "1"})
    return {"barData": {"priceBars": bars}}


PENNY = {"data": [
    {"record_date": "2026-11-12",
     "tot_pub_debt_out_amt": "40000000000000.00",
     "debt_held_public_amt": "32000000000000.00",
     "intragov_hold_amt": "8000000000000.00"},
    {"record_date": "2026-10-04",
     "tot_pub_debt_out_amt": "39000000000000.00",
     "debt_held_public_amt": "31200000000000.00",
     "intragov_hold_amt": "7800000000000.00"}]}

MTS_T1 = {"data": [
    {"classification_id": "1", "parent_id": None,
     "classification_desc": "FY 2026", "record_date": "2026-09-30",
     "record_type_cd": "SL"},
    {"classification_id": "2", "parent_id": None,
     "classification_desc": "FY 2025", "record_date": "2026-09-30",
     "record_type_cd": "SL"},
    {"classification_id": "11", "parent_id": "1",
     "classification_desc": "Year-to-Date",
     "record_date": "2026-09-30", "record_type_cd": "SL",
     "current_month_gross_rcpt_amt": "5400000000000.00",
     "current_month_gross_outly_amt": "7400000000000.00",
     "current_month_dfct_sur_amt": "-2000000000000.00"},
    {"classification_id": "12", "parent_id": "2",
     "classification_desc": "Year-to-Date",
     "record_date": "2026-09-30", "record_type_cd": "SL",
     "current_month_gross_rcpt_amt": "5200000000000.00",
     "current_month_gross_outly_amt": "7000000000000.00",
     "current_month_dfct_sur_amt": "-1800000000000.00"}]}

MTS_T9 = {"data": [
    {"classification_id": "90", "parent_id": None,
     "classification_desc": "Net Outlays", "record_type_cd": "SL",
     "current_fytd_rcpt_outly_amt": None},
    {"classification_id": "91", "parent_id": "90",
     "classification_desc": "Social Security",
     "record_type_cd": "F",
     "current_fytd_rcpt_outly_amt": "1600000000000.00"},
    {"classification_id": "92", "parent_id": "90",
     "classification_desc": "Medicare", "record_type_cd": "F",
     "current_fytd_rcpt_outly_amt": "1000000000000.00"},
    {"classification_id": "93", "parent_id": "90",
     "classification_desc": "Health", "record_type_cd": "F",
     "current_fytd_rcpt_outly_amt": "1010000000000.00"},
    {"classification_id": "94", "parent_id": "90",
     "classification_desc": "National Defense",
     "record_type_cd": "F",
     "current_fytd_rcpt_outly_amt": "900000000000.00"},
    {"classification_id": "95", "parent_id": "90",
     "classification_desc": "Net Interest", "record_type_cd": "F",
     "current_fytd_rcpt_outly_amt": "1050000000000.00"},
    {"classification_id": "96", "parent_id": "90",
     "classification_desc": "Income Security",
     "record_type_cd": "F",
     "current_fytd_rcpt_outly_amt": "690000000000.00"},
    {"classification_id": "97", "parent_id": "90",
     "classification_desc": "Energy", "record_type_cd": "F",
     "current_fytd_rcpt_outly_amt": "20000000000.00"},
    {"classification_id": "98", "parent_id": None,
     "classification_desc": "Individual Income Taxes",
     "record_type_cd": "RSG",
     "current_fytd_rcpt_outly_amt": "2800000000000.00"}]}


def _route(url):
    if "restQuote" in url:
        return CNBC_BATCH
    if "harmony/app/bars" in url:
        return _intraday_bars() if "/5M/" in url else _daily_bars()
    if "api.binance.com/api/v3/ticker/24hr" in url:
        if "ETHUSDT" in url:
            return {"lastPrice": "2100.50", "priceChange": "-20.00",
                    "priceChangePercent": "-0.94",
                    "openPrice": "2120.50", "highPrice": "2150.00",
                    "lowPrice": "2080.00",
                    "prevClosePrice": "2120.50", "volume": "9000"}
        return {"lastPrice": "118,000.00", "priceChange": "500.00",
                "priceChangePercent": "0.43",
                "openPrice": "117,500.00", "highPrice": "119,000.00",
                "lowPrice": "116,800.00",
                "prevClosePrice": "117,500.00", "volume": "1234.5"}
    if "api.binance.com/api/v3/klines" in url:
        out = []
        for i in range(30):
            out.append([1762000000000 + i * 86400000, "1", "1",
                        "1", f"{117000 + i * 30:.2f}", "1",
                        1762000000000 + i * 86400000])
        return out
    if "api/autocomplete" in url:
        return {"data": [{"symbol": "AAPL", "name": "Apple Inc",
                          "asset": "STOCKS", "exchange": "NASDAQ"}]}
    if "api.nasdaq.com/api/quote/" in url and "/info" in url:
        return {"data": {"companyName": "Apple Inc",
                         "primaryData": {
                             "lastSalePrice": "$356.27",
                             "netChange": "2.10",
                             "percentageChange": "0.59%",
                             "volume": "52,000,000",
                             "lastTradeTimestamp": "Nov 13, 2026"}}}
    if "api.nasdaq.com/api/quote/" in url and "/chart" in url:
        return {"data": {"chart": [
            {"x": 1762700000000 + i * 300000, "y": 7500 + i}
            for i in range(20)]}}
    if "api.nasdaq.com/api/quote/" in url and "/historical" in url:
        return {"data": {"tradesTable": {"rows": [
            {"date": "11/13/2026", "close": "$356.27"},
            {"date": "11/12/2026", "close": "$354.00"},
            {"date": "11/11/2026", "close": "$350.50"}]}}}
    if "debt_to_penny" in url:
        return PENNY
    if "mts_table_1" in url:
        return MTS_T1
    if "mts_table_9" in url:
        return MTS_T9
    if "api.worldbank.org" in url and "NY.GDP" in url:
        return [{}, [{"date": "2025", "value": 30000000000000}]]
    if "api.worldbank.org" in url and "SP.POP" in url:
        return [{}, [{"date": "2025", "value": 340000000}]]
    if "api.bls.gov" in url:
        series = url.rsplit("/", 1)[-1].split("?")[0]
        vals = {"LNS11000000": "170000", "LNS12000000": "163000",
                "LNS13000000": "7000", "LNS14000000": "4.1"}
        return {"Results": {"series": [{"data": [
            {"year": "2026", "periodName": "October",
             "value": vals.get(series, "0")}]}]}}
    return {}


CALLS = []


class _Resp:
    def __init__(self, payload):
        self.status_code = 200
        self._payload = payload
        self.content = json.dumps(payload).encode()

    def json(self):
        return self._payload


class _Client:
    def __init__(self, *args, **kwargs):
        pass

    async def __aenter__(self):
        return self

    async def __aexit__(self, *exc):
        return False

    async def get(self, url):
        CALLS.append(str(url))
        return _Resp(_route(str(url)))


@pytest.fixture(scope="module")
def client(app_mod):
    real = httpx.AsyncClient
    httpx.AsyncClient = _Client
    try:
        with TestClient(app_mod.app,
                        raise_server_exceptions=False) as c:
            yield c
    finally:
        httpx.AsyncClient = real


# ------------------------------------------------------------ pages
def test_markets_page_renders_board(client):
    resp = client.get("/markets")
    assert resp.status_code == 200
    assert 'content="index, follow"' in resp.text
    assert "S&amp;P 500" in resp.text
    assert "7,561.67" in resp.text          # fixture .SPX last
    assert "Bitcoin" in resp.text
    assert "118,000.00" in resp.text        # fixture BTC last
    assert "not investment advice" in resp.text
    assert "monitoring" in resp.text.lower()


def test_markets_nav_entries(client):
    resp = client.get("/markets")
    assert '<a href="/markets" class="active"' in resp.text
    assert '<a href="/us-debt-clock">US Debt Clock</a>' in resp.text \
        or 'href="/us-debt-clock"' in resp.text


def test_markets_in_sitemap_and_visitor_paths(app_mod, client):
    assert "/markets" in app_mod._SITEMAP_PATHS
    assert "/us-debt-clock" in app_mod._SITEMAP_PATHS
    assert "/markets" in app_mod._VISITOR_PUBLIC_PATHS
    assert "/us-debt-clock" in app_mod._VISITOR_PUBLIC_PATHS
    resp = client.get("/sitemap.xml")
    assert resp.status_code == 200
    assert "https://sentinelsafeguard.net/markets" in resp.text
    assert "https://sentinelsafeguard.net/us-debt-clock" in resp.text


def test_markets_search_resolves_stock_and_board(client):
    resp = client.get("/markets?q=apple")
    assert resp.status_code == 200
    assert 'href="/markets/AAPL"' in resp.text
    resp = client.get("/markets?q=bitcoin")
    assert resp.status_code == 200
    assert 'href="/markets/BTC"' in resp.text


def test_market_detail_index_chart_and_quote(client):
    resp = client.get("/markets/SPX")
    assert resp.status_code == 200
    assert "7,561.67" in resp.text
    assert '<svg class="mkt-chart"' in resp.text
    assert "CNBC (delayed)" in resp.text
    assert "?range=5Y" in resp.text
    assert "52-week range" in resp.text


def test_market_detail_intraday_has_prev_close_baseline(client):
    resp = client.get("/markets/SPX?range=1D")
    assert resp.status_code == 200
    assert '<svg class="mkt-chart"' in resp.text
    assert "mkt-base" in resp.text


def test_market_detail_crypto(client):
    resp = client.get("/markets/BTC")
    assert resp.status_code == 200
    assert "118,000.00" in resp.text
    assert "Binance" in resp.text
    assert '<svg class="mkt-chart"' in resp.text


def test_market_detail_stock_via_lookup(client):
    resp = client.get("/markets/AAPL")
    assert resp.status_code == 200
    assert "Apple Inc" in resp.text
    assert "356.27" in resp.text


def test_debt_clock_renders_all_panels(client):
    resp = client.get("/us-debt-clock")
    assert resp.status_code == 200
    assert 'content="index, follow"' in resp.text
    assert "US National Debt" in resp.text
    assert "$40,000,000,000,000" in resp.text
    assert "Debt per Citizen" in resp.text
    assert "Social Security" in resp.text
    assert "$29.3 trillion" in resp.text
    assert "Largest budget items" in resp.text
    assert "Unemployment rate" in resp.text
    assert "/static/js/debt-clock.js" in resp.text
    assert "not" in resp.text and "live Treasury feed" in resp.text


# ------------------------------------------------------- debt math
def test_debt_clock_math_against_fixtures(client):
    resp = client.get("/us-debt-clock")
    text = resp.text
    debt, pop = 40_000_000_000_000.0, 340_000_000.0
    per_citizen = debt / pop
    assert f"${per_citizen:,.2f}" in text           # 117,647.06
    per_taxpayer = debt / 153_076_443
    assert f"${per_taxpayer:,.2f}" in text
    assert "133.3%" in text                          # debt / GDP
    m = re.search(r'data-dc-rate="([0-9.]+)"', text)
    assert m, "national debt figure must carry a tick rate"
    expected_rate = 1_000_000_000_000.0 / (39 * 86400)
    assert abs(float(m.group(1)) - expected_rate) < 1.0
    # FY2026 MTS finals from the fixture
    assert "$5,400,000,000,000" in text              # revenue
    assert "$7,400,000,000,000" in text              # spending
    assert "$2,000,000,000,000" in text              # deficit
    assert "$1,600,000,000,000" in text              # SocSec item


def test_mts_pick_selects_the_right_fiscal_year(app_mod):
    row = app_mod._dc_mts_pick(MTS_T1["data"], 2026)
    assert row is not None
    assert row["current_month_gross_rcpt_amt"] == "5400000000000.00"
    row25 = app_mod._dc_mts_pick(MTS_T1["data"], 2025)
    assert row25["current_month_gross_rcpt_amt"] == "5200000000000.00"


def test_mts_functions_six_largest_only(app_mod):
    fns = app_mod._dc_mts_functions(MTS_T9["data"], 2026)
    names = [f["name"] for f in fns]
    assert names == ["Social Security", "Net Interest", "Health",
                     "Medicare", "National Defense",
                     "Income Security"]
    assert "Energy" not in names
    assert "Individual Income Taxes" not in names


# ------------------------------------------------------ validation
def test_symbol_validation_unit(app_mod):
    v = app_mod._mkt_valid_symbol
    assert v("aapl") == "AAPL"
    assert v("BRK.B") == "BRK.B"
    assert v("BRK-B") == "BRK-B"
    assert v("") is None
    assert v("../etc/passwd") is None
    assert v("AA BB") is None
    assert v("AA/BB") is None
    assert v("A" * 13) is None
    assert v("ÅAPL") is None
    assert v("AAPL?x=1") is None


def test_bad_symbols_404(client):
    for path in ("/markets/BAD!SYM", "/markets/..%2F..%2Fetc",
                 "/markets/NOSUCHSYMBOLZZ"):
        resp = client.get(path)
        assert resp.status_code == 404, path


def test_svg_builder_tones(app_mod):
    up = app_mod._mkt_svg([("20260101000000", 10.0),
                           ("20260102000000", 12.0)])
    assert "mkt-line-up" in up
    down = app_mod._mkt_svg([("20260101000000", 12.0),
                             ("20260102000000", 10.0)])
    assert "mkt-line-down" in down
    assert app_mod._mkt_svg([("20260101000000", 10.0)]) == ""


# ------------------------------------------------------------ cache
def test_board_fetch_is_cache_bounded(client):
    before = sum(1 for u in CALLS if "restQuote" in u)
    client.get("/markets")
    client.get("/markets")
    after = sum(1 for u in CALLS if "restQuote" in u)
    assert after == before      # second view served from cache


def test_debt_fetch_is_cache_bounded(client):
    before = sum(1 for u in CALLS if "debt_to_penny" in u)
    client.get("/us-debt-clock")
    client.get("/us-debt-clock")
    after = sum(1 for u in CALLS if "debt_to_penny" in u)
    assert after == before


# ------------------------------------------------- honesty / rails
def test_no_trading_affordance(client):
    for path in ("/markets", "/markets/SPX", "/markets/BTC"):
        text = client.get(path).text.lower()
        for banned in ("start trading", "buy now", "open an "
                       "account", "sign up to trade", "trade now"):
            assert banned not in text, (path, banned)
        # no outbound market links of any kind
        assert "robinhood" not in text
        assert "coinbase" not in text
        assert 'href="https://www.binance' not in text


def test_no_new_third_parties(client):
    # Everything these pages LOAD (scripts, styles, images) is
    # same-origin. (Anchor hrefs to the estate's own social
    # profiles live in the canonical footer chrome and are not
    # something these pages add.)
    for path in ("/markets", "/markets/SPX", "/us-debt-clock"):
        text = client.get(path).text
        for src in re.findall(r'<script[^>]+src="([^"]+)"', text):
            assert src.startswith("/") or src.startswith(
                "https://sentinelsafeguard.net/"), (path, src)
        for href in re.findall(r'<link[^>]+href="([^"]+)"', text):
            assert href.startswith("/") or href.startswith(
                "https://sentinelsafeguard.net/"), (path, href)
        for src in re.findall(r'<img[^>]+src="([^"]+)"', text):
            assert src.startswith("/") or \
                "sentinelsafeguard.net" in src, (path, src)


def test_pages_render_when_upstreams_down(app_mod, monkeypatch):
    async def _none(url, key, ttl, cap=8_000_000):
        return None
    monkeypatch.setattr(app_mod, "_intel_fetch_json", _none)
    app_mod._INTEL_CACHE.clear()
    c = TestClient(app_mod.app, raise_server_exceptions=False)
    resp = c.get("/markets")
    assert resp.status_code == 200
    assert "temporarily unavailable" in resp.text
    resp = c.get("/us-debt-clock")
    assert resp.status_code == 200
    assert "Temporarily unavailable" in resp.text
    resp = c.get("/markets/SPX")
    assert resp.status_code == 200
