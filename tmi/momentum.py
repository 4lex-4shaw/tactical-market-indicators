"""Momentum core shared by the Momentum Study and Momentum Scanner replicas."""
import numpy as np
import pandas as pd

from . import data as D

YAHOO_MAP = {"SPX": "^GSPC", "RTY": "^RUT", "NDX": "^NDX", "VIX": "^VIX"}
HISTORY_YEARS = 12
Z_YEARS = 5
STRETCH = 2.0
COOLDOWN = 21
FRESH_DAYS = 7
EXTREME_LOOKBACK = 10


def yahoo_symbol(s):
    return YAHOO_MAP.get(s, s)


def adj_close(sym):
    df = D.completed_sessions(D.yahoo_daily(yahoo_symbol(sym)))
    return df["adjclose"].astype(float)


def series(query):
    """Adjusted close for a ticker, or the ratio of two adjusted closes for 'A/B'."""
    if "/" in query:
        a, b = query.split("/", 1)
        j = pd.concat([adj_close(a), adj_close(b)], axis=1, sort=True).dropna()
        return (j.iloc[:, 0] / j.iloc[:, 1]).rename(query)
    return adj_close(query).rename(query)


def ppo(c, fast=12, slow=26):
    e1 = c.ewm(span=fast, adjust=False).mean()
    e2 = c.ewm(span=slow, adjust=False).mean()
    return (e1 - e2) / e2 * 100


def trend_label(c):
    m65, m200 = c.rolling(65).mean(), c.rolling(200).mean()
    slope = m200 - m200.shift(20)
    C = c.iloc[-1]
    if C > m200.iloc[-1] and m65.iloc[-1] > m200.iloc[-1] and slope.iloc[-1] > 0:
        return "Bullish"
    if (C < m65.iloc[-1] and C < m200.iloc[-1]) or m65.iloc[-1] < m200.iloc[-1]:
        return "Bearish"
    return "Neutral / Transition"


def quadrant(p, h):
    if p > 0:
        return "Leading" if h > 0 else "Weakening"
    return "Improving" if h > 0 else "Lagging"


def study(query, z_mode="window_sample"):
    raw = series(query)
    asof = raw.index[-1]
    c = raw[raw.index >= asof - pd.DateOffset(years=HISTORY_YEARS) - pd.Timedelta(days=27)]
    p = ppo(c)
    sig = p.ewm(span=9, adjust=False).mean()
    hist = p - sig
    zstart = asof - pd.DateOffset(years=Z_YEARS)
    if z_mode == "window_sample":
        w = p[p.index >= zstart]
        z = (w - w.mean()) / w.std()
    else:
        z = ((p - p.rolling(1260).mean()) / p.rolling(1260).std())
        z = z[z.index >= zstart]
    sgn = np.sign(hist)
    flips = sgn.ne(sgn.shift()) & sgn.shift().notna()
    cross_idx = list(flips[flips].index)
    days_since = int((c.index > cross_idx[-1]).sum()) if cross_idx else None
    rel = None
    if "/" not in query and query not in ("SPX", "^GSPC"):
        spx = D.completed_sessions(D.yahoo_daily("^GSPC"))["close"]
        j = pd.concat([c, spx], axis=1, sort=True).dropna()
        rel = ppo(j.iloc[:, 0] / j.iloc[:, 1])
    C = c.iloc[-1]
    w65 = c.iloc[-65:]
    out = dict(query=query, as_of=asof.strftime("%Y-%m-%d"), history_start=c.index[0].strftime("%Y-%m-%d"), trading_days=len(c),
               close=float(C), z=float(z.iloc[-1]), dz5=float(z.iloc[-1] - z.iloc[-6]), zpk10=float(z.iloc[-EXTREME_LOOKBACK:].max()),
               ztr10=float(z.iloc[-EXTREME_LOOKBACK:].min()), z_pct=float((z < z.iloc[-1]).mean() * 100),
               ppo=float(p.iloc[-1]), signal=float(sig.iloc[-1]), hist=float(hist.iloc[-1]), days_since_cross=days_since,
               cross_dir="bull" if hist.iloc[-1] > 0 else "bear", quadrant=quadrant(p.iloc[-1], hist.iloc[-1]), trend=trend_label(c),
               ret5=float((C / c.iloc[-6] - 1) * 100), ret21=float((C / c.iloc[-22] - 1) * 100), ret63=float((C / c.iloc[-64] - 1) * 100),
               vs20=float((C / c.iloc[-20:].mean() - 1) * 100), vs65=float((C / c.iloc[-65:].mean() - 1) * 100), vs200=float((C / c.iloc[-200:].mean() - 1) * 100),
               range65_pos=float((C - w65.min()) / (w65.max() - w65.min()) * 100), rel_spx_ppo=None if rel is None else float(rel.iloc[-1]))
    out["stage"] = stage(out)
    series_out = dict(c=c, ppo=p, signal=sig, hist=hist, z=z, rel=rel, crosses=cross_idx)
    return out, series_out


def stage(o):
    q = o["quadrant"]
    if o["zpk10"] >= STRETCH and q == "Weakening":
        return "peaked"
    if o["ztr10"] <= -STRETCH and q == "Improving":
        return "bottoming"
    if o["z"] >= STRETCH:
        return "stretched_high"
    if o["z"] <= -STRETCH:
        return "stretched_low"
    if o["days_since_cross"] is not None and o["days_since_cross"] <= FRESH_DAYS:
        return "fresh_turn_up" if o["hist"] > 0 else "fresh_turn_down"
    return "mid_move_bull" if o["hist"] > 0 else "mid_move_bear"


STAGE_LABEL = {"peaked": "Peaked / Rolling", "bottoming": "Bottoming / Turning", "stretched_high": "Stretched High", "stretched_low": "Stretched Low",
               "fresh_turn_up": "Fresh Turn Up", "fresh_turn_down": "Fresh Turn Down", "mid_move_bull": "Mid-Move Bull", "mid_move_bear": "Mid-Move Bear"}


def extreme_stats(z, c, cooldown=COOLDOWN):
    """+/-2 sigma events: a day with z at or beyond the threshold, at least 21 trading days after the previous same-side event."""
    out = []
    for label, th, hi in (("Stretched High", STRETCH, True), ("Stretched Low", -STRETCH, False)):
        last, ev = -10 ** 9, []
        for i, v in enumerate(z.values):
            if (v >= th if hi else v <= th) and i - last >= cooldown:
                ev.append(z.index[i])
                last = i
        f = {21: [], 63: []}
        pend = {21: 0, 63: 0}
        for d in ev:
            k = c.index.get_loc(d)
            for h in (21, 63):
                if k + h < len(c):
                    f[h].append((c.iloc[k + h] / c.iloc[k] - 1) * 100)
                else:
                    pend[h] += 1
        row = dict(label=label, events=len(ev), dates=[d.strftime("%Y-%m-%d") for d in ev])
        for h in (21, 63):
            row["mature_%dd" % h] = len(f[h])
            row["pending_%dd" % h] = pend[h]
            row["avg_%dd_pct" % h] = round(float(np.mean(f[h])), 2) if f[h] else None
            row["median_%dd_pct" % h] = round(float(np.median(f[h])), 2) if f[h] else None
            row["pos_rate_%dd_pct" % h] = round(100.0 * sum(x > 0 for x in f[h]) / len(f[h]), 1) if f[h] else None
        out.append(row)
    return out
