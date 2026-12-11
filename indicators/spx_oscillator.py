"""SPX Trend Regime and Tactical Oscillator (tabuladesk.com/indicator/spx-oscillator).

Trend: Bullish when close > 200-DMA, 50-DMA > 200-DMA and the 200-DMA 20-day change > 0. Bearish when close is below both the 50-DMA and
200-DMA, or 50-DMA < 200-DMA. Neutral / Transition otherwise.
Oscillator (default dma20_5y): d_t = close / SMA20 - 1; m_t = rolling 1260-day median of d; MAD_t = rolling 1260-day median of |d - m|;
osc_t = d_t / (1.4826 * MAD_t). Alternative roc5_z: ROC5 = close / close 5 days ago - 1, z-scored on a 63-day mean and sample std.
Oversold at -3, overbought at +3.
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from tmi import data as D
from tmi import live as L
from tmi import render as R

SLUG = "spx-oscillator"
TITLE = "SPX Trend Regime and Tactical Oscillator"
SOURCE_URL = "https://tabuladesk.com/indicator/spx-oscillator"
MAD_WINDOW = 1260
MAD_MIN = 252
BOUND = 3.0


def load():
    return D.completed_sessions(D.yahoo_daily("^GSPC"))


def osc_dma20_5y(c):
    d = c / c.rolling(20).mean() - 1
    med = d.rolling(MAD_WINDOW, min_periods=MAD_MIN).median()
    mad = (d - med).abs().rolling(MAD_WINDOW, min_periods=MAD_MIN).median()
    return d / (1.4826 * mad)


def osc_roc5_z(c):
    roc = c / c.shift(5) - 1
    return (roc - roc.rolling(63).mean()) / roc.rolling(63).std()


def trend_series(c):
    m50, m200 = c.rolling(50).mean(), c.rolling(200).mean()
    slope = m200 - m200.shift(20)
    bull = (c > m200) & (m50 > m200) & (slope > 0)
    bear = ((c < m50) & (c < m200)) | (m50 < m200)
    t = pd.Series("Neutral / Transition", index=c.index)
    t[bear] = "Bearish"
    t[bull] = "Bullish"
    return t, m50, m200, slope


def compute(oscillator="dma20_5y"):
    px = load()
    c = px["close"]
    osc = osc_dma20_5y(c) if oscillator == "dma20_5y" else osc_roc5_z(c)
    trend, m50, m200, slope = trend_series(c)
    cur = float(osc.iloc[-1])
    tact = "OVERSOLD" if cur <= -BOUND else ("OVERBOUGHT" if cur >= BOUND else "NEUTRAL")
    # crossings of the bounds, for the signal table
    sig = []
    for i in range(1, len(osc)):
        a, b = osc.iloc[i - 1], osc.iloc[i]
        if np.isnan(a) or np.isnan(b):
            continue
        if a > -BOUND >= b:
            sig.append(dict(date=osc.index[i].strftime("%Y-%m-%d"), side="oversold", close=round(float(c.iloc[i]), 2), osc=round(float(b), 2)))
        if a < BOUND <= b:
            sig.append(dict(date=osc.index[i].strftime("%Y-%m-%d"), side="overbought", close=round(float(c.iloc[i]), 2), osc=round(float(b), 2)))
    sm = dict(as_of=c.index[-1].strftime("%Y-%m-%d"), close=round(float(c.iloc[-1]), 2), oscillator=oscillator, osc=round(cur, 3),
              tactical=tact, trend=trend.iloc[-1], status_label="%s / %s" % (tact, trend.iloc[-1].upper()),
              dma50=round(float(m50.iloc[-1]), 2), dma200=round(float(m200.iloc[-1]), 2), slope200_20d=round(float(slope.iloc[-1]), 1),
              vs50_pct=round(float((c.iloc[-1] / m50.iloc[-1] - 1) * 100), 2), vs200_pct=round(float((c.iloc[-1] / m200.iloc[-1] - 1) * 100), 2),
              bound_crossings=sig[::-1][:12])
    return px, osc, m50, m200, trend, sm


def build(out_dir, verification=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    px, osc, m50, m200, trend, sm = compute()
    _, osc2, *_ = compute("roc5_z")
    w = px[px.index >= px.index[-1] - pd.DateOffset(years=2)]
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.6, 0.4], vertical_spacing=0.05)
    fig.add_trace(go.Ohlc(x=w.index, open=w.open, high=w.high, low=w.low, close=w.close, name="S&P 500",
                          increasing_line_color=R.COLORS["ink"], decreasing_line_color=R.COLORS["ink"]), row=1, col=1)
    fig.add_scatter(x=w.index, y=m50.reindex(w.index), name="50-DMA", line=dict(color=R.COLORS["accent"], width=1.4), row=1, col=1)
    fig.add_scatter(x=w.index, y=m200.reindex(w.index), name="200-DMA", line=dict(color=R.COLORS["line"], width=1.6), row=1, col=1)
    fig.add_scatter(x=w.index, y=osc.reindex(w.index), name="20-DMA (5Y MAD) %.2f" % sm["osc"], line=dict(color=R.COLORS["line"], width=1.6), row=2, col=1)
    fig.add_scatter(x=w.index, y=osc2.reindex(w.index), name="5-day ROC z (63d)", line=dict(color=R.COLORS["muted"], width=1, dash="dot"), visible="legendonly", row=2, col=1)
    for y, c in ((BOUND, R.COLORS["bear"]), (-BOUND, R.COLORS["bull"]), (0, R.COLORS["muted"])):
        fig.add_hline(y=y, line=dict(color=c, dash="dash", width=1), row=2, col=1)
    fig.update_layout(height=660, template="plotly_white", hovermode="x unified", xaxis_rangeslider_visible=False, legend=dict(orientation="h", y=1.06),
                      margin=dict(l=50, r=30, t=40, b=30))
    _png(out / "chart.png", w, osc, m50, m200, sm)
    kpis = [dict(label="Trend regime", value=sm["trend"], tone="bear" if sm["trend"] == "Bearish" else ("bull" if sm["trend"] == "Bullish" else "neutral"),
                 subtext="200-DMA 20d slope: %+.1f pts" % sm["slope200_20d"]),
            dict(label="Tactical oscillator", value="%+.2f sigma" % sm["osc"], subtext=sm["tactical"] + " / SPX 20-DMA (5Y MAD)"),
            dict(label="vs. 50-DMA", value="%+.2f%%" % sm["vs50_pct"], subtext="50-DMA: {:,.2f}".format(sm["dma50"])),
            dict(label="vs. 200-DMA", value="%+.2f%%" % sm["vs200_pct"], subtext="200-DMA: {:,.2f}".format(sm["dma200"]))]
    cols = [("date", "Date"), ("side", "Crossing"), ("close", "SPX close"), ("osc", "Oscillator")]
    R.write_page(out / "index.html", TITLE, "%s | SPX %s on %s | replica of %s" % (sm["status_label"], "{:,.2f}".format(sm["close"]), sm["as_of"], SOURCE_URL),
                 [(None, R.kpi_html(kpis)), ("S&P 500 (2Y) WITH 50/200-DMA AND THE TACTICAL OSCILLATOR", R.fig_html(fig, "main")),
                  ("RECENT +/-3 SIGMA BOUND CROSSINGS (FULL HISTORY)", R.table_html(sm["bound_crossings"], cols, numeric={"close", "osc"}))], METHODOLOGY, verification)
    (out / "summary.json").write_text(json.dumps(sm, indent=1, default=str))
    return sm


METHODOLOGY = """Data: S&amp;P 500 daily OHLC from Yahoo (^GSPC), completed sessions only. 50-DMA and 200-DMA are simple moving averages of the close.
Trend is Bullish when close &gt; 200-DMA, 50-DMA &gt; 200-DMA and the 200-DMA is higher than 20 trading days earlier. Trend is Bearish when the close is
below both averages or the 50-DMA is below the 200-DMA. Otherwise it is Neutral / Transition. The default oscillator divides the percent distance from the
20-DMA by 1.4826 times its rolling 1260-day median absolute deviation, where the deviation is measured from the rolling 1260-day median (252-day minimum).
The alternative oscillator z-scores the 5-day rate of change on a 63-day mean and sample standard deviation. Readings at or below -3 are oversold and at or
above +3 are overbought. The live page lists no recent signals, so the bound-crossing table here is an addition of this replica."""


def _png(path, w, osc, m50, m200, sm):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(14, 7.5), dpi=120, sharex=True, gridspec_kw=dict(height_ratios=[1.4, 1]))
    a1.plot(w.index, w.close, color=R.COLORS["ink"], lw=1.2, label="S&P 500")
    a1.plot(w.index, m50.reindex(w.index), color=R.COLORS["accent"], lw=1.2, label="50-DMA")
    a1.plot(w.index, m200.reindex(w.index), color=R.COLORS["line"], lw=1.4, label="200-DMA")
    a1.legend(frameon=False, fontsize=9)
    a1.set_title("SPX trend regime %s | 20-DMA (5Y MAD) oscillator %+.2f on %s" % (sm["trend"], sm["osc"], sm["as_of"]), fontsize=11)
    o = osc.reindex(w.index)
    a2.plot(w.index, o, color=R.COLORS["line"], lw=1.3)
    for y, c in ((3, R.COLORS["bear"]), (-3, R.COLORS["bull"]), (0, R.COLORS["muted"])):
        a2.axhline(y, color=c, ls="--", lw=1)
    a2.set_ylabel("sigma")
    for a in (a1, a2):
        a.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def verify():
    res = {}
    px = load()
    c = px["close"]
    for osc_name, fn in (("dma20_5y", osc_dma20_5y), ("roc5_z", osc_roc5_z)):
        d = L.get("/api/indicator/spx-oscillator", range="MAX", oscillator=osc_name, price_style="line")
        T = {t["name"].split(" (")[0]: t for t in d["plotly_figure"]["data"]}
        po = pd.Series(T["Oscillator"]["y"], index=pd.to_datetime(T["Oscillator"]["x"]))
        m = fn(c)
        j = pd.concat([po.rename("p"), m.rename("m")], axis=1, sort=True).dropna()
        ok = (j.p - j.m).abs() < 0.0015
        bad = j.index[~ok]
        res[osc_name] = dict(match="%d of %d days within 0.0015" % (int(ok.sum()), len(j)), match_pct=L.pct(int(ok.sum()), len(j)),
                             last_mismatch=str(bad[-1].date()) if len(bad) else None, page_first=str(po.index[0].date()))
        if osc_name == "dma20_5y":
            for nm, ser in (("50-DMA", c.rolling(50).mean()), ("200-DMA", c.rolling(200).mean()), ("S&P 500", c)):
                p = pd.Series(T[nm]["y"], index=pd.to_datetime(T[nm]["x"]))
                jj = pd.concat([p.rename("p"), ser.rename("m")], axis=1, sort=True).dropna()
                res[nm] = "%d of %d days within 0.01" % (int(((jj.p - jj.m).abs() < 0.011).sum()), len(jj))
            kp = {k["label"]: (k["value"], k.get("subtext")) for k in d["kpis"]}
            res["page_kpis"] = kp
    _, _, _, _, _, sm = compute()
    res["replica_latest"] = dict(trend=sm["trend"], osc=sm["osc"], slope=sm["slope200_20d"], vs50=sm["vs50_pct"], vs200=sm["vs200_pct"], as_of=sm["as_of"])
    return res
