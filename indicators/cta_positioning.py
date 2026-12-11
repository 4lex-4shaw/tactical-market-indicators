"""CTA / Managed Futures ETF Positioning, replica of https://tabuladesk.com/cta.

Positioning is read from the daily holdings files that seven managed futures ETFs publish for free.
For each fund and futures root, positioning = sum of signed futures notional / fund net assets x 100.
HFMF is divided by 2 (vol scale 0.5) on the live page, which is reproduced here.
"""
import io
import json
import re
from datetime import timedelta
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go

from tmi import data as D
from tmi import live as L
from tmi import render as R

TITLE = "CTA / Managed Futures ETF Positioning"
SOURCE_URL = "https://tabuladesk.com/cta"
ROOT = Path(__file__).resolve().parent.parent
HISTORY = ROOT / "data" / "cta_history.csv"
HORIZONS = {"1D": 1, "2D": 2, "5D": 5, "7D": 7, "10D": 10}
CURL = {"User-Agent": "curl/8.5.0"}
MOZ = {"User-Agent": "Mozilla/5.0"}

FUNDS = {
    "DBMF": dict(bucket="replicator", vol_scale=1.0, name="iMGP DBi Managed Futures Strategy ETF"),
    "HFMF": dict(bucket="replicator", vol_scale=0.5, name="Unlimited HFMF Managed Futures ETF"),
    "RSST": dict(bucket="replicator", vol_scale=1.0, name="Return Stacked US Stocks & Managed Futures ETF"),
    "AHLT": dict(bucket="direct_trend", vol_scale=1.0, name="American Beacon AHL Trend ETF"),
    "ASMF": dict(bucket="direct_trend", vol_scale=1.0, name="Virtus AlphaSimplex Managed Futures ETF"),
    "CTA": dict(bucket="direct_trend", vol_scale=1.0, name="Simplify Managed Futures Strategy ETF"),
    "KMLM": dict(bucket="direct_trend", vol_scale=1.0, name="KraneShares Mount Lucas Managed Futures Index Strategy ETF"),
}

# (regex on the issuer's contract description, root, label, asset class). First match wins, so specific patterns come first.
ROOTS = [
    (r"US 2YR", "ZT", "US 2Y Note", "Rates"), (r"US 5YR", "ZF", "US 5Y Note", "Rates"),
    (r"10YR ULTRA|ULTRA 10|ULTRA T-?NOTE", "TN", "US 10Y Ultra", "Rates"), (r"US 10YR", "ZN", "US 10Y Note", "Rates"),
    (r"ULTRA BOND|ULTRA T-?BOND", "UB", "US Ultra Bond", "Rates"), (r"US LONG BOND|US 30YR|US BOND", "ZB", "US 30Y Bond", "Rates"),
    (r"EURO-?BUND", "FGBL", "Euro-Bund", "Rates"), (r"EURO-?BOBL", "FGBM", "Euro-Bobl", "Rates"),
    (r"EURO-?SCHATZ", "FGBS", "Euro-Schatz", "Rates"), (r"EURO-?BUXL", "FGBX", "Euro-Buxl 30Y", "Rates"),
    (r"LONG GILT", "FLG", "UK Long Gilt", "Rates"), (r"JPN 10Y|JGB", "JGB", "Japan 10Y Bond", "Rates"),
    (r"CAN 10|CANADA 10|CAN 10YR", "CGB", "Canada 10Y Bond", "Rates"),
    (r"S\+P500|S&P500|S&P 500|SP500|S\+P 500", "ES", "S&P 500", "Equities"), (r"NASDAQ|NASDQ", "NQ", "Nasdaq 100", "Equities"),
    (r"RUSS(ELL)? ?2000", "RTY", "Russell 2000", "Equities"), (r"\bDAX\b", "FDAX", "DAX", "Equities"),
    (r"STOXX ?50|EURO STOXX", "VG", "Euro Stoxx 50", "Equities"), (r"FTSE 100|FTSE", "FTSE", "FTSE 100", "Equities"),
    (r"TOPIX", "TOPIX", "TOPIX", "Equities"), (r"NIKKEI", "NK", "Nikkei 225", "Equities"), (r"SPI ?200", "SPI", "Australia SPI 200", "Equities"),
    (r"MSCI EMG|MSCI EM\b|EMGMKT|MSCI EMERG", "MME", "MSCI EM", "Equities"), (r"EAFE", "MFS", "MSCI EAFE", "Equities"),
    (r"TSX|S&P60|S\+P/TSX", "PT", "S&P/TSX 60", "Equities"), (r"\bVIX\b", "VX", "CBOE VIX", "Equities"),
    (r"YEN|JPY", "6J", "JPY/USD", "FX"), (r"EURO FX|EUR/USD|EURUSD|EUR FX", "6E", "EUR/USD", "FX"),
    (r"BP CURR|BRITISH POUND|GBP", "6B", "GBP/USD", "FX"), (r"AUD", "6A", "AUD/USD", "FX"),
    (r"C\$|CAD CURR|CANADIAN DOLLAR|CAD/USD|CADUSD", "6C", "CAD/USD", "FX"), (r"CHF|SWISS FRANC", "6S", "CHF/USD", "FX"),
    (r"BRENT", "BZ", "Brent Crude", "Energy"), (r"WTI|LIGHT SWEET|CRUDE OIL", "CL", "WTI Crude", "Energy"),
    (r"RBOB|GASOLINE", "RB", "RBOB Gasoline", "Energy"), (r"ULSD|HEATING OIL|NY HARB", "HO", "Heating Oil / ULSD", "Energy"),
    (r"GASOIL|GAS OIL", "LSGO", "ICE Gasoil", "Energy"), (r"NATURAL GAS|NATURAL GAS|NAT GAS|NATL GAS", "NG", "Natural Gas", "Energy"),
    (r"GOLD", "GC", "Gold", "Metals"), (r"SILVER", "SI", "Silver", "Metals"), (r"COPPER", "HG", "CME Copper", "Metals"),
    (r"SOYBEAN OIL|SOY OIL", "ZL", "Soybean Oil", "Ag/Softs"), (r"SOYBEAN MEAL|SOY MEAL", "ZM", "Soybean Meal", "Ag/Softs"),
    (r"SOYBEAN", "ZS", "Soybeans", "Ag/Softs"), (r"CORN", "ZC", "Corn", "Ag/Softs"), (r"WHEAT", "ZW", "CBOT Wheat", "Ag/Softs"),
    (r"SUGAR", "SB", "Sugar #11", "Ag/Softs"), (r"COFFEE", "KC", "Coffee", "Ag/Softs"), (r"COCOA", "CC", "Cocoa", "Ag/Softs"),
    (r"COTTON", "CT", "Cotton", "Ag/Softs"), (r"LIVE CATTLE", "LE", "Live Cattle", "Ag/Softs"), (r"LEAN HOG", "HE", "Lean Hogs", "Ag/Softs"),
]
# DBMF descriptions on its holdings page are sometimes wrong (ECH7 is listed as E-MINI CRUDE OIL), so DBMF maps by ticker prefix.
DBMF_PREFIX = {"EC": "6E", "JY": "6J", "BP": "6B", "AD": "6A", "CD": "6C", "SF": "6S", "TU": "ZT", "FV": "ZF", "TY": "ZN", "US": "ZB",
               "WN": "UB", "UXY": "TN", "ES": "ES", "NQ": "NQ", "RTY": "RTY", "MES": "MME", "MFS": "MFS", "CL": "CL", "CO": "BZ",
               "GC": "GC", "SI": "SI", "HG": "HG", "NG": "NG", "XB": "RB", "HO": "HO"}
DBMF_YAHOO = {"6E": "EURUSD=X", "6B": "GBPUSD=X", "6A": "AUDUSD=X", "6C": "6C=F", "6S": "6S=F", "ZT": "ZT=F", "ZF": "ZF=F", "ZN": "ZN=F",
              "ZB": "ZB=F", "UB": "UB=F", "ES": "ES=F", "NQ": "NQ=F", "RTY": "RTY=F", "CL": "CL=F", "GC": "GC=F", "SI": "SI=F", "HG": "HG=F"}
META = {root: (label, ac) for _, root, label, ac in ROOTS}


def classify(desc):
    d = str(desc).upper()
    for pat, root, _, _ in ROOTS:
        if re.search(pat, d):
            return root
    return None


def num(x):
    if x is None or (isinstance(x, float) and pd.isna(x)):
        return 0.0
    s = str(x).replace(",", "").replace("$", "").replace("%", "").strip()
    try:
        return float(s)
    except ValueError:
        return 0.0


def _bdays_back(n=8):
    from datetime import datetime
    from zoneinfo import ZoneInfo
    d = datetime.now(ZoneInfo("America/New_York")).date()
    out = []
    while len(out) < n:
        if d.weekday() < 5:
            out.append(d)
        d -= timedelta(days=1)
    return out


def _prev_bday(d):
    d -= timedelta(days=1)
    while d.weekday() >= 5:
        d -= timedelta(days=1)
    return d


def _try_dated(fmt, days, headers=None):
    for d in days:
        url = d.strftime(fmt)
        try:
            raw = D.http_get(url, tries=1, timeout=60, headers=headers or MOZ)
        except RuntimeError:
            continue
        if raw[:15].lower().startswith((b"<!doctype", b"<html")):
            continue
        return url, raw
    raise RuntimeError("no holdings file found for %s" % fmt)


def parse_kmlm(raw):
    txt = raw.decode("utf-8", "replace")
    as_of = re.search(r"As of (\d{4}-\d{2}-\d{2})", txt).group(1)
    df = pd.read_csv(io.StringIO(txt), skiprows=1)
    nav = df["Market Value($)"].map(num).sum()
    fut = df[df["Type"].astype(str).str.strip() == "Future"]
    legs = [(r["Company Name"], r["Ticker"], num(r["Notional Value($)"])) for _, r in fut.iterrows()]
    return as_of, nav, legs


def parse_ahlt(raw):
    df = pd.read_csv(io.BytesIO(raw))
    as_of = str(df["as_of_date"].iloc[0])
    fut = df[df["constituent_notional_value"].map(num) != 0]
    other = df[(df["constituent_notional_value"].map(num) == 0) & (df["constituent_weight"].map(num).abs() > 0.01)]
    top = other.loc[other["constituent_weight"].map(num).abs().idxmax()]
    nav = num(top["constituent_market_value"]) / num(top["constituent_weight"])  # weight = market value / net assets on the largest line
    legs = [(r["constituent_description"], r["constituent_ticker"], num(r["constituent_notional_value"])) for _, r in fut.iterrows()]
    return as_of, nav, legs


def parse_cta(raw):
    df = pd.read_excel(io.BytesIO(raw), sheet_name="Simplify Portfolio Tracker", header=None)
    as_of = pd.to_datetime(str(df.iloc[0, 6])).strftime("%Y-%m-%d")
    rows = df[df[0].astype(str).str.strip() == "CTA"]
    nav = float(rows[10].dropna().iloc[0])
    fut = rows[rows[20].astype(str).str.strip() == "Future"]
    legs = [(r[1], r[2], num(r[8])) for _, r in fut.iterrows()]
    return as_of, nav, legs


def parse_asmf(raw):
    df = pd.read_excel(io.BytesIO(raw), header=None)
    stamp = re.search(r"(\d{1,2}/\d{1,2}/\d{4})", str(df.iloc[0, 0])).group(1)
    as_of = pd.to_datetime(stamp).strftime("%Y-%m-%d")  # file date as printed, which is how the live page dates ASMF
    body = df.iloc[3:]
    nav = body[11].map(num).sum()
    fut = body[body[4].astype(str).str.strip() == "Future"]
    legs = [(r[2], r[3], num(r[10])) for _, r in fut.iterrows()]
    return as_of, nav, legs


def parse_tidal(raw, fund=None):
    df = pd.read_csv(io.BytesIO(raw))
    as_of = pd.to_datetime(df["Date"].iloc[0]).strftime("%Y-%m-%d")  # file date as printed, which is how the live page dates the Tidal funds
    nav = float(df["NetAssets"].iloc[0])
    is_fut = df["StockTicker"].astype(str).str.contains(r" (?:INDEX|COMDTY|CURNCY)$", case=False, regex=True)
    legs = [(r["SecurityName"], r["StockTicker"], num(r["MarketValue"])) for _, r in df[is_fut].iterrows()]
    if fund == "RSST":
        # RSST stacks 100% US equity under the trend book. The live page nets the S&P 500 ETF holding and the ES futures against that 100%
        # stock leg, so ES shows only the trend sleeve's equity tilt.
        etf = df[~is_fut & df["SecurityName"].astype(str).str.contains("S&P 500", case=False)]["MarketValue"].map(num).sum()
        legs.append(("S&P 500 equity stack net of 100% NAV", "SPYM", etf - nav, "ES"))
    return as_of, nav, legs


def parse_dbmf(raw, aum_raw):
    h = raw.decode("utf-8", "replace")
    as_of = pd.to_datetime(re.search(r"As of ([A-Z][a-z]{2} \d{1,2}, \d{4})", re.sub(r"<[^>]+>", " ", h)).group(1)).strftime("%Y-%m-%d")
    m = re.search(r'aum:"\$([\d.]+)([BMK])"', aum_raw.decode("utf-8", "replace"))
    nav = float(m.group(1)) * {"B": 1e9, "M": 1e6, "K": 1e3}[m.group(2)]
    tab = pd.read_html(io.StringIO(h))[0]
    legs = []
    for _, r in tab.iterrows():
        sym = str(r["Symbol"]) if pd.notna(r["Symbol"]) else ""
        if not sym:
            continue
        root = next((v for k, v in sorted(DBMF_PREFIX.items(), key=lambda kv: -len(kv[0])) if re.fullmatch(k + r"[FGHJKMNQUVXZ]\d{1,2}", sym)), None)
        w = num(r["% Weight"])
        if abs(w) > 300 and root in DBMF_YAHOO:  # broken weight on the source page: rebuild from units x futures price
            px = D.yahoo_daily(DBMF_YAHOO[root])["close"]
            w = round(num(r["Shares"]) * float(px[px.index <= pd.Timestamp(as_of)].iloc[-1]) / nav * 100)  # whole percent like the other DBMF rows
        legs.append((r["Name"], sym, w / 100 * nav, root))
    return as_of, nav, legs


def fetch_fund(fund, days=None):
    days = days or _bdays_back()
    if fund == "KMLM":
        url, raw = _try_dated("https://kraneshares.com/csv/%m_%d_%Y_kmlm_holdings.csv", days)
        return url, parse_kmlm(raw)
    if fund == "AHLT":
        url, raw = _try_dated("https://americanbeaconfunds.com/downloads/holdings/%m%d%Y_AHLT_Holdings.csv", days)
        return url, parse_ahlt(raw)
    if fund == "CTA":
        url, raw = _try_dated("https://www.simplify.us/sites/default/files/excel_holdings/%Y_%m_%d_Simplify_Portfolio_EOD_Tracker.xlsx", days)
        return url, parse_cta(raw)
    if fund == "ASMF":
        url = "https://www.virtus.com/assets/files/7zm/positions_asmf.xls"
        return url, parse_asmf(D.http_get(url, headers=MOZ))
    if fund in ("HFMF", "RSST"):
        url = {"HFMF": "https://unlimitedetfs.com/wp-content/uploads/data/TidalFG_Holdings_HFMF.csv",
               "RSST": "https://static.returnstackedetfs.com/data/TidalFG_Holdings_RSST.csv"}[fund]
        for i in range(4):
            raw = D.http_get(url, headers=MOZ)
            if not raw[:15].lower().startswith((b"<!doctype", b"<html")):
                return url, parse_tidal(raw, fund)
            import time
            time.sleep(5 * (i + 1))
        raise RuntimeError("%s returned a captcha page instead of the CSV" % url)
    if fund == "DBMF":
        url = "https://stockanalysis.com/etf/dbmf/holdings/"
        return url, parse_dbmf(D.http_get(url, headers=CURL), D.http_get("https://stockanalysis.com/etf/dbmf/", headers=CURL))
    raise KeyError(fund)


def positions(fund, parsed):
    as_of, nav, legs = parsed
    scale = FUNDS[fund]["vol_scale"]
    agg, unmapped = {}, []
    for leg in legs:
        root = leg[3] if len(leg) > 3 else classify(leg[0])
        if root is None:
            unmapped.append(str(leg[0]))
            continue
        agg[root] = agg.get(root, 0.0) + leg[2]
    rows = [dict(as_of_date=as_of, fund=fund, bucket=FUNDS[fund]["bucket"], asset_root=k, label=META.get(k, (k, ""))[0],
                 asset_class=META.get(k, ("", "Other"))[1], raw_pct=v / nav * 100, notional_pct=v / nav * 100 * scale) for k, v in agg.items()]
    snap = dict(as_of_date=as_of, fund=fund, bucket=FUNDS[fund]["bucket"], vol_scale_factor=scale, net_assets_usd=nav,
                gross_notional_pct=sum(abs(v) for v in agg.values()) / nav * 100, futures_count=len(legs), unmapped=unmapped)
    return rows, snap


def load():
    rows, snaps, errors = [], [], {}
    for f in FUNDS:
        try:
            url, parsed = fetch_fund(f)
        except Exception as e:  # noqa: BLE001
            errors[f] = str(e)[:200]
            continue
        r, s = positions(f, parsed)
        s["source"] = url
        rows += r
        snaps.append(s)
    return pd.DataFrame(rows), snaps, errors


def backfill(hist):
    """Funds whose holdings URL carries the date can be read for past sessions. Fill up to 10 missing sessions."""
    have = set(zip(hist["as_of_date"], hist["fund"])) if len(hist) else set()
    add = []
    for f, fmt_days in (("KMLM", 0), ("AHLT", 0), ("CTA", 0)):
        for d in _bdays_back(12)[1:]:
            ds = d.strftime("%Y-%m-%d")
            if (ds, f) in have:
                continue
            try:
                url, parsed = fetch_fund(f, [d])
            except Exception:  # noqa: BLE001
                continue
            if parsed[0] != ds:
                continue
            add += positions(f, parsed)[0]
    return pd.DataFrame(add)


def update_history(cur):
    hist = pd.read_csv(HISTORY) if HISTORY.exists() else pd.DataFrame(columns=["as_of_date", "fund", "asset_root", "notional_pct"])
    extra = backfill(hist)
    new = pd.concat([hist, cur[["as_of_date", "fund", "asset_root", "notional_pct"]], extra[["as_of_date", "fund", "asset_root", "notional_pct"]] if len(extra) else None])
    new = new.drop_duplicates(["as_of_date", "fund", "asset_root"], keep="last").sort_values(["as_of_date", "fund", "asset_root"])
    new["notional_pct"] = new["notional_pct"].astype(float).round(4)
    HISTORY.parent.mkdir(parents=True, exist_ok=True)
    new.to_csv(HISTORY, index=False)
    return new


def deltas(hist, cur):
    """Change versus N fund-reporting days earlier. A root missing on the earlier day counts as 0 when the fund reported that day."""
    out = []
    for _, r in cur.iterrows():
        fh = hist[hist["fund"] == r["fund"]]
        dates = sorted(fh["as_of_date"].unique())
        if r["as_of_date"] not in dates:
            continue
        i = dates.index(r["as_of_date"])
        d = {}
        for h, n in HORIZONS.items():
            if i - n < 0:
                d[h] = None
                continue
            prev = fh[(fh["as_of_date"] == dates[i - n]) & (fh["asset_root"] == r["asset_root"])]["notional_pct"]
            p = float(prev.iloc[0]) if len(prev) else 0.0
            d[h] = r["notional_pct"] - p
        out.append(dict(fund=r["fund"], asset_root=r["asset_root"], **d))
    return pd.DataFrame(out)


def divergences(cur):
    out = []
    for root, g in cur.groupby("asset_root"):
        rep = g[g["bucket"] == "replicator"]
        dt = g[g["bucket"] == "direct_trend"]
        if len(rep) == 0 or len(dt) == 0:
            continue
        a, b = rep["notional_pct"].mean(), dt["notional_pct"].mean()
        out.append(dict(asset_root=root, label=META.get(root, (root,))[0], asset_class=META.get(root, ("", ""))[1], replicator_avg_pct=a,
                        direct_trend_avg_pct=b, spread_pct=a - b, is_opposite_sign=(a > 0) != (b > 0) and a != 0 and b != 0,
                        replicator_funds=",".join(sorted(rep["fund"])), direct_trend_funds=",".join(sorted(dt["fund"]))))
    return sorted(out, key=lambda x: -abs(x["spread_pct"]))


def compute():
    cur, snaps, errors = load()
    hist = update_history(cur)
    dl = deltas(hist, cur)
    cur = cur.merge(dl, on=["fund", "asset_root"], how="left") if len(dl) else cur
    agg = cur.groupby(["asset_root", "label", "asset_class"])["notional_pct"].agg(["mean", "count"]).reset_index().sort_values(["asset_class", "mean"])
    sm = dict(as_of=max(s["as_of_date"] for s in snaps) if snaps else None, funds=snaps, fetch_errors=errors,
              history_dates=sorted(hist["as_of_date"].unique().tolist()), divergences=divergences(cur),
              consensus=[dict(asset_root=r.asset_root, label=r.label, asset_class=r.asset_class, avg_pct=r["mean"], funds=int(r["count"])) for _, r in agg.iterrows()])
    return cur, hist, sm


def build(out_dir, verification=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    cur, hist, sm = compute()
    order = (cur.groupby(["asset_class", "asset_root"])["notional_pct"].mean().reset_index().sort_values(["asset_class", "notional_pct"]))
    roots = order["asset_root"].tolist()
    funds = [f for f in FUNDS if f in set(cur["fund"])]
    z = [[(cur[(cur.fund == f) & (cur.asset_root == r)]["notional_pct"].sum() if len(cur[(cur.fund == f) & (cur.asset_root == r)]) else None) for r in roots] for f in funds]
    fig = go.Figure(go.Heatmap(z=z, x=["%s %s" % (r, META.get(r, (r,))[0]) for r in roots], y=funds, zmid=0, colorscale="RdBu", zmin=-80, zmax=80,
                               colorbar=dict(title="% NAV"), hovertemplate="%{y} %{x}: %{z:.1f}% of NAV<extra></extra>"))
    fig.update_layout(height=430, template="plotly_white", margin=dict(l=60, r=30, t=30, b=140), xaxis_tickangle=-60)
    cons = pd.DataFrame(sm["consensus"]).sort_values("avg_pct")
    fig2 = go.Figure(go.Bar(x=cons["avg_pct"], y=cons["asset_root"] + " " + cons["label"], orientation="h",
                            marker_color=[R.COLORS["bull"] if v > 0 else R.COLORS["bear"] for v in cons["avg_pct"]]))
    fig2.update_layout(height=max(400, 18 * len(cons)), template="plotly_white", margin=dict(l=170, r=30, t=20, b=30), xaxis_title="average % of NAV across reporting funds")
    tops = hist.copy()
    tops["as_of_date"] = pd.to_datetime(tops["as_of_date"])
    key_roots = cons.reindex(cons["avg_pct"].abs().sort_values(ascending=False).index)["asset_root"].head(6).tolist()
    fig3 = go.Figure()
    for r in key_roots:
        s = tops[tops.asset_root == r].groupby("as_of_date")["notional_pct"].mean()
        fig3.add_scatter(x=s.index, y=s.values, mode="lines+markers", name="%s %s" % (r, META.get(r, (r,))[0]))
    fig3.update_layout(height=380, template="plotly_white", margin=dict(l=50, r=30, t=20, b=30), yaxis_title="average % of NAV (funds in history)")
    _png(out / "chart.png", cons, sm)
    snaps = [dict(fund=s["fund"], bucket=s["bucket"], as_of=s["as_of_date"], nav="{:,.0f}".format(s["net_assets_usd"]), gross="%.1f" % s["gross_notional_pct"],
                  n=s["futures_count"], unmapped=", ".join(s["unmapped"]) or "-") for s in sm["funds"]]
    rows = cur.sort_values(["fund", "asset_class", "asset_root"]).to_dict("records")
    for r in rows:
        for h in HORIZONS:
            v = r.get(h)
            r[h] = None if v is None or pd.isna(v) else round(float(v), 2)
    div = [dict(d, replicator_avg_pct=round(d["replicator_avg_pct"], 2), direct_trend_avg_pct=round(d["direct_trend_avg_pct"], 2), spread_pct=round(d["spread_pct"], 2))
           for d in sm["divergences"][:15]]
    errs = "".join("<p>%s: %s</p>" % (k, v) for k, v in sm["fetch_errors"].items())
    R.write_page(out / "index.html", TITLE, "Holdings as of %s | %d funds | replica of %s" % (sm["as_of"], len(sm["funds"]), SOURCE_URL),
                 [("FUND SNAPSHOTS", R.table_html(snaps, [("fund", "Fund"), ("bucket", "Bucket"), ("as_of", "As of"), ("nav", "Net assets $"), ("gross", "Gross % NAV"), ("n", "Futures legs"), ("unmapped", "Unmapped legs")]) + errs),
                  ("POSITIONING HEATMAP (% OF NAV, HFMF AT 0.5 VOL SCALE)", R.fig_html(fig, "heat")),
                  ("CONSENSUS: AVERAGE % OF NAV PER ASSET", R.fig_html(fig2, "cons")),
                  ("HISTORY OF THE LARGEST CONSENSUS POSITIONS", R.fig_html(fig3, "hist")),
                  ("REPLICATOR VS DIRECT TREND DIVERGENCES", R.table_html(div, [("asset_root", "Root"), ("label", "Asset"), ("replicator_avg_pct", "Replicators %"), ("direct_trend_avg_pct", "Direct trend %"), ("spread_pct", "Spread"), ("is_opposite_sign", "Opposite sign")], numeric={"replicator_avg_pct", "direct_trend_avg_pct", "spread_pct"})),
                  ("ALL POSITIONS", R.table_html(rows, [("fund", "Fund"), ("asset_class", "Class"), ("asset_root", "Root"), ("label", "Asset"), ("notional_pct", "% NAV"), ("raw_pct", "Raw % NAV"), ("1D", "1D"), ("5D", "5D"), ("10D", "10D")], numeric={"notional_pct", "raw_pct", "1D", "5D", "10D"}))],
                 METHODOLOGY, verification)
    (out / "summary.json").write_text(json.dumps(sm, indent=1, default=str))
    return sm


METHODOLOGY = """Data: the free daily holdings files of DBMF (stockanalysis.com holdings page, issuer data via StockFit), HFMF and RSST (Tidal CSVs),
AHLT (American Beacon CSV), ASMF (Virtus XLS), CTA (Simplify EOD tracker XLSX) and KMLM (KraneShares CSV). Each futures leg is mapped to a root
from its contract description (DBMF maps by ticker prefix because its page mislabels some contracts). Position = sum of signed futures notional for the root
divided by fund net assets, times 100. Notional is the issuer's notional column where one exists (KMLM, AHLT, ASMF, CTA) and the market value column for
the Tidal funds, which report futures at full notional. Net assets: KMLM, AHLT and ASMF sum the non-futures market values, CTA and the Tidal funds report
net assets directly, and DBMF uses the AUM on stockanalysis.com. DBMF weights are whole percent on the source page. When a DBMF weight is broken
(more than 300% of NAV), it is rebuilt as units x the Yahoo continuous futures close. HFMF positions are multiplied by 0.5 as on the live page.
Replicators are DBMF, HFMF and RSST. Direct trend funds are AHLT, ASMF, CTA and KMLM. Deltas compare against N earlier reporting days of the same fund
from data/cta_history.csv, which this repo appends to on every build and backfills for the funds whose file URLs carry a date. The live page's AI commentary
(Gemini) is not reproduced because it needs a paid API key."""


def _png(path, cons, sm):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(10, max(5, 0.22 * len(cons))), dpi=130)
    ax.barh(cons["asset_root"] + " " + cons["label"], cons["avg_pct"], color=[R.COLORS["bull"] if v > 0 else R.COLORS["bear"] for v in cons["avg_pct"]])
    ax.axvline(0, color="#999", lw=0.8)
    ax.set_title("Managed futures ETF consensus positioning, %% of NAV, holdings as of %s" % sm["as_of"], fontsize=10)
    ax.tick_params(labelsize=7)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def verify():
    page = L.get("/api/cta/positioning")
    page_asof = page["analytics"]["as_of_date"]
    cur, hist, sm = compute()
    mine_asof = {s["fund"]: s["as_of_date"] for s in sm["funds"]}
    source = "live endpoint"
    target = max(v for f, v in mine_asof.items() if f in ("KMLM", "AHLT", "CTA", "DBMF"))
    if page_asof != target:
        snap = L.snapshot("cta", target)
        if snap:
            page, page_asof, source = snap, target, "local snapshot of the live endpoint for %s" % target
    L.save_snapshot("cta_%s" % page_asof, page)
    res = dict(page_as_of=page_asof, compared_with=source, funds={})
    tot_ok = tot = 0
    for f in FUNDS:
        fdate = max([m["as_of_date"] for m in page["analytics"]["movers_and_flips"] if m["fund"] == f] or [None])
        prow = [m for m in page["analytics"]["movers_and_flips"] if m["fund"] == f and m["as_of_date"] == fdate]
        if mine_asof.get(f) != fdate:
            res["funds"][f] = dict(status="not compared", reason="replica holdings file dated %s, page holdings dated %s" % (mine_asof.get(f), fdate))
            continue
        mine = {r.asset_root: r.notional_pct for r in cur[cur.fund == f].itertuples()}
        tol = 0.6 if f == "DBMF" else 0.05
        ok, miss = 0, []
        for p in prow:
            m = mine.get(p["asset_root"], 0.0)
            good = abs(m - p["current_pct"]) <= tol
            ok += good
            if not good:
                miss.append((p["asset_root"], round(p["current_pct"], 2), round(m, 2)))
        extra = sorted(set(k for k, v in mine.items() if abs(v) > 0.005) - set(p["asset_root"] for p in prow))
        ps = next((s for s in page["analytics"]["fund_snapshots"] if s["fund"] == f), {})
        ms = next(s for s in sm["funds"] if s["fund"] == f)
        res["funds"][f] = dict(roots_matching="%d of %d" % (ok, len(prow)), match_pct=L.pct(ok, len(prow)), mismatches=miss, roots_only_in_replica=extra,
                               nav_page=ps.get("net_assets_usd"), nav_replica=round(ms["net_assets_usd"], 2))
        tot_ok += ok
        tot += len(prow)
    # History: the live page keeps its own daily snapshots (with gaps), so its 1D/5D deltas use different base dates.
    # The like-for-like test is each historical position the page stores for a date this repo also has.
    hk = {(r.as_of_date, r.fund, r.asset_root): r.notional_pct for r in hist.itertuples()}
    hdates = set(zip(hist["as_of_date"], hist["fund"]))
    h_ok = h_n = 0
    h_miss = []
    for p in page.get("history", []):
        if (p["as_of_date"], p["fund"]) not in hdates or p["as_of_date"] == mine_asof.get(p["fund"]):
            continue
        m = hk.get((p["as_of_date"], p["fund"], p["asset_root"]), 0.0)
        h_n += 1
        good = abs(m - p["notional_pct"]) <= (0.6 if p["fund"] == "DBMF" else 0.05)
        h_ok += good
        if not good and len(h_miss) < 12:
            h_miss.append((p["as_of_date"], p["fund"], p["asset_root"], round(p["notional_pct"], 2), round(m, 2)))
    res["history_points_matching"] = "%d of %d" % (h_ok, h_n)
    res["history_match_pct"] = L.pct(h_ok, h_n)
    res["history_mismatch_examples"] = h_miss
    res["all_funds_roots_matching"] = "%d of %d" % (tot_ok, tot)
    res["match_pct"] = L.pct(tot_ok, tot)
    return res
