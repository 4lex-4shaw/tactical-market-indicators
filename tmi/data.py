"""Shared data layer. Every function downloads real data from a free, keyless public source.

Sources
- Cboe daily index history CSVs (VIX, VVIX): https://cdn.cboe.com/api/global/us_indices/daily_prices/
- Yahoo Finance chart API (daily OHLC and adjusted close, 5-minute bars): https://query1.finance.yahoo.com/v8/finance/chart/
- FRED graph CSV (ICE BofA US High Yield OAS, BAMLH0A0HYM2): https://fred.stlouisfed.org/graph/fredgraph.csv
"""
import io
import json
import time
import urllib.parse
import urllib.request
from datetime import datetime
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parent.parent
CACHE = ROOT / "data" / "cache"
UA = {"User-Agent": "Mozilla/5.0 (X11; Linux x86_64) AppleWebKit/537.36 (KHTML, like Gecko) Chrome/120 Safari/537.36"}
_MEM = {}


def http_get(url, tries=4, timeout=90, headers=None):
    last = None
    for i in range(tries):
        try:
            req = urllib.request.Request(url, headers=headers or UA)
            with urllib.request.urlopen(req, timeout=timeout) as r:
                return r.read()
        except Exception as e:  # noqa: BLE001
            last = e
            time.sleep(2 * (i + 1))
    raise RuntimeError("download failed: %s (%s)" % (url, last))


def _cache_write(name, raw):
    CACHE.mkdir(parents=True, exist_ok=True)
    (CACHE / name).write_bytes(raw)


def cboe_daily(symbol):
    """Cboe daily history. Returns a DataFrame indexed by date. VIX has OPEN/HIGH/LOW/CLOSE, VVIX has VVIX."""
    key = ("cboe", symbol)
    if key in _MEM:
        return _MEM[key]
    raw = http_get("https://cdn.cboe.com/api/global/us_indices/daily_prices/%s_History.csv" % symbol)
    _cache_write("cboe_%s.csv" % symbol, raw)
    df = pd.read_csv(io.BytesIO(raw))
    df["DATE"] = pd.to_datetime(df["DATE"], format="%m/%d/%Y")
    df = df.set_index("DATE").sort_index()
    df = df[~df.index.duplicated(keep="last")]
    _MEM[key] = df
    return df


def cboe_close(symbol):
    df = cboe_daily(symbol)
    col = "CLOSE" if "CLOSE" in df.columns else symbol
    return df[col].astype(float).rename(symbol)


def _yahoo_chart(symbol, interval="1d", rng=None):
    q = urllib.parse.quote(symbol)
    if rng:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?interval=%s&range=%s" % (q, interval, rng)
    else:
        url = "https://query1.finance.yahoo.com/v8/finance/chart/%s?period1=0&period2=9999999999&interval=%s&events=div,split" % (q, interval)
    raw = http_get(url, headers={"User-Agent": "Mozilla/5.0"})
    _cache_write("yahoo_%s_%s.json" % (symbol.replace("^", "_").replace("/", "_"), interval), raw)
    j = json.loads(raw)
    res = j["chart"]["result"]
    if not res:
        raise RuntimeError("no Yahoo data for %s" % symbol)
    return res[0]


def yahoo_daily(symbol):
    """Daily bars from Yahoo. Columns: open, high, low, close, adjclose, volume. Index: exchange-local date.
    Rows for the current session are kept; callers drop an unfinished session with completed_sessions()."""
    key = ("yd", symbol)
    if key in _MEM:
        return _MEM[key]
    r = _yahoo_chart(symbol)
    q = r["indicators"]["quote"][0]
    tz = r["meta"].get("exchangeTimezoneName", "America/New_York")
    idx = pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert(tz).normalize().tz_localize(None)
    df = pd.DataFrame({k: q.get(k) for k in ("open", "high", "low", "close", "volume")}, index=idx, dtype=float)
    adj = r["indicators"].get("adjclose")
    df["adjclose"] = adj[0]["adjclose"] if adj else df["close"]
    df = df[df["close"].notna()]
    df = df[~df.index.duplicated(keep="last")].sort_index()
    df.attrs["regular_market_time"] = r["meta"].get("regularMarketTime")
    df.attrs["symbol"] = symbol
    _MEM[key] = df
    return df


INCLUDE_PARTIAL = False  # verification sets this when the live page already shows the unfinished session


def completed_sessions(df, now=None):
    """Drop today's row while the US cash session is still open (before 16:15 ET)."""
    if INCLUDE_PARTIAL:
        return df
    now = now or pd.Timestamp.now(tz="America/New_York")
    today = pd.Timestamp(now.date())
    if len(df) and df.index[-1] == today and (now.hour, now.minute) < (16, 15):
        return df.iloc[:-1]
    return df


def yahoo_5m(symbol, rng="5d"):
    r = _yahoo_chart(symbol, interval="5m", rng=rng)
    idx = pd.to_datetime(r["timestamp"], unit="s", utc=True).tz_convert("America/New_York")
    s = pd.Series(r["indicators"]["quote"][0]["close"], index=idx, dtype="float64").dropna()
    return s[~s.index.duplicated(keep="last")]


def fred_series(series_id):
    key = ("fred", series_id)
    if key in _MEM:
        return _MEM[key]
    raw = http_get("https://fred.stlouisfed.org/graph/fredgraph.csv?id=%s" % series_id, headers={"User-Agent": "curl/8.5.0"})
    _cache_write("fred_%s.csv" % series_id, raw)
    df = pd.read_csv(io.BytesIO(raw))
    s = pd.Series(pd.to_numeric(df.iloc[:, 1], errors="coerce").values, index=pd.to_datetime(df.iloc[:, 0]), name=series_id).dropna()
    _MEM[key] = s
    return s


def now_et():
    return datetime.now(tz=pd.Timestamp.now(tz="America/New_York").tz).strftime("%Y-%m-%d %H:%M ET")
