"""Momentum Studies (tabuladesk.com/momentum).

Panel 01: price with 20/65/200-DMA, PPO(12,26) with Signal(9) and histogram, PPO of the ratio to the S&P 500, PPO x Signal crosses.
Panel 02: momentum z-score = (PPO - mean) / sample std over the trailing 5-year window ("window sample"), or a rolling 1260-day z ("rolling 5y").
Prices are Yahoo adjusted closes. Ratios such as SMH/XLV divide two adjusted closes.
"""
import json
from pathlib import Path

import pandas as pd
import plotly.graph_objects as go
from plotly.subplots import make_subplots

from tmi import live as L
from tmi import momentum as M
from tmi import render as R

SLUG = "momentum"
TITLE = "Momentum Study"
SOURCE_URL = "https://tabuladesk.com/momentum"
QUERIES = ["SMH", "SMH/XLV"]


def page_for(query, out, verification=None):
    o, s = M.study(query)
    c, p, sig, hist, z = s["c"], s["ppo"], s["signal"], s["hist"], s["z"]
    w = c[c.index >= c.index[-1] - pd.DateOffset(years=1)]
    ix = w.index
    rows = [0.5, 0.18, 0.32] if s["rel"] is not None else [0.6, 0.0001, 0.4]
    fig = make_subplots(rows=3, cols=1, shared_xaxes=True, row_heights=rows, vertical_spacing=0.04)
    fig.add_scatter(x=ix, y=w, name=query, line=dict(color=R.COLORS["ink"], width=1.6), row=1, col=1)
    for n, col in ((20, R.COLORS["accent"]), (65, R.COLORS["amber"]), (200, R.COLORS["line"])):
        fig.add_scatter(x=ix, y=c.rolling(n).mean().reindex(ix), name="%d-DMA" % n, line=dict(color=col, width=1.2), row=1, col=1)
    if s["rel"] is not None:
        fig.add_scatter(x=ix, y=s["rel"].reindex(ix), name="Rel PPO vs SPX", line=dict(color=R.COLORS["muted"], width=1.3), row=2, col=1)
    fig.add_bar(x=ix, y=hist.reindex(ix), name="PPO hist", marker_color=[R.COLORS["bull"] if v > 0 else R.COLORS["bear"] for v in hist.reindex(ix)], row=3, col=1)
    fig.add_scatter(x=ix, y=p.reindex(ix), name="PPO (12,26)", line=dict(color=R.COLORS["line"], width=1.5), row=3, col=1)
    fig.add_scatter(x=ix, y=sig.reindex(ix), name="Signal (9)", line=dict(color=R.COLORS["accent"], width=1.2), row=3, col=1)
    cr = [d for d in s["crosses"] if d >= ix[0]]
    up = [d for d in cr if hist.loc[d] > 0]
    dn = [d for d in cr if hist.loc[d] <= 0]
    fig.add_scatter(x=up, y=[p.loc[d] for d in up], mode="markers", name="Bull cross", marker=dict(symbol="triangle-up", size=9, color=R.COLORS["bull"]), row=3, col=1)
    fig.add_scatter(x=dn, y=[p.loc[d] for d in dn], mode="markers", name="Bear cross", marker=dict(symbol="triangle-down", size=9, color=R.COLORS["bear"]), row=3, col=1)
    fig.update_layout(height=720, template="plotly_white", hovermode="x unified", legend=dict(orientation="h", y=1.05), margin=dict(l=50, r=30, t=40, b=30))
    zf = go.Figure()
    zf.add_scatter(x=z.index, y=z, name="Momentum z", line=dict(color=R.COLORS["line"], width=1.5))
    for y, col in ((2, R.COLORS["bear"]), (-2, R.COLORS["bull"]), (1, R.COLORS["grid"]), (-1, R.COLORS["grid"]), (0, R.COLORS["muted"])):
        zf.add_hline(y=y, line=dict(color=col, dash="dash", width=1))
    zf.update_layout(height=420, template="plotly_white", hovermode="x unified", title="%s z = %+.2f (PPO %.2f%%, 5Y window sample)" % (query, o["z"], o["ppo"]),
                     margin=dict(l=50, r=30, t=50, b=30))
    ext = M.extreme_stats(z, c)
    slug = query.replace("/", "_")
    d = out / slug
    d.mkdir(parents=True, exist_ok=True)
    _png(d / "chart.png", w, c, p, sig, hist, z, o)
    kpis = [dict(label="Trend regime", value=o["trend"], tone="bear" if o["trend"] == "Bearish" else "bull" if o["trend"] == "Bullish" else "neutral",
                 subtext="20D: %+.1f%% / 65D: %+.1f%% / 200D: %+.1f%%" % (o["vs20"], o["vs65"], o["vs200"])),
            dict(label="Momentum z (%s)" % query, value="%+.2f sigma" % o["z"], subtext="%s (%dd) / %.0fth pct / PPO %+.2f%%" % (o["quadrant"], o["days_since_cross"] or 0, o["z_pct"], o["ppo"])),
            dict(label="Rel. PPO vs SPX" if o["rel_spx_ppo"] is not None else "65D range position",
                 value=("%+.2f%%" % o["rel_spx_ppo"]) if o["rel_spx_ppo"] is not None else "%.0f%%" % o["range65_pos"], subtext="65D range pos: %.0f%%" % o["range65_pos"]),
            dict(label="1M / 3M return", value="%+.1f%% / %+.1f%%" % (o["ret21"], o["ret63"]), subtext="Latest: %.2f" % o["close"]),
            dict(label="Lifecycle stage", value=M.STAGE_LABEL[o["stage"]], tone="accent")]
    cols = [("label", "Event"), ("events", "Events"), ("mature_21d", "Mature 21d"), ("avg_21d_pct", "Avg 21d %"), ("median_21d_pct", "Median 21d %"),
            ("pos_rate_21d_pct", "Pos rate 21d %"), ("mature_63d", "Mature 63d"), ("avg_63d_pct", "Avg 63d %"), ("median_63d_pct", "Median 63d %"), ("pos_rate_63d_pct", "Pos rate 63d %")]
    R.write_page(d / "index.html", "%s: %s" % (TITLE, query), "%s | z %+.2f | %s trend | replica of %s?q=%s" % (M.STAGE_LABEL[o["stage"]], o["z"], o["trend"], SOURCE_URL, query),
                 [(None, R.kpi_html(kpis)), ("01 TREND AND RELATIVE MOMENTUM (1Y)", R.fig_html(fig, "renmac")), ("02 LONG-HORIZON MOMENTUM Z-SCORE (5Y)", R.fig_html(zf, "z")),
                  ("+/-2 SIGMA FORWARD RETURNS (21-DAY COOLDOWN)", R.table_html(ext, cols, numeric={c for c, _ in cols[1:]}))], METHODOLOGY, verification)
    o["extreme_stats"] = ext
    (d / "summary.json").write_text(json.dumps(o, indent=1, default=str))
    return o


def build(out_dir, verification=None):
    out = Path(out_dir)
    res = {q: page_for(q, out, (verification or {}).get(q)) for q in QUERIES}
    links = "".join('<li><a href="%s/index.html">%s</a>: z %+.2f, %s, %s trend</li>' % (q.replace("/", "_"), q, o["z"], M.STAGE_LABEL[o["stage"]], o["trend"]) for q, o in res.items())
    R.write_page(out / "index.html", TITLE, "Studies built by this replica. Edit QUERIES in indicators/momentum_study.py to add tickers or ratios.",
                 [("STUDIES", "<ul>%s</ul>" % links)], METHODOLOGY, verification)
    first = QUERIES[0].replace("/", "_")
    (out / "chart.png").write_bytes((out / first / "chart.png").read_bytes())
    return res


METHODOLOGY = """Prices are Yahoo adjusted closes over the last 12 years. PPO(12,26) = (EMA12 - EMA26) / EMA26 x 100 with EMAs seeded on the first close
(no bias adjustment). Signal is the 9-day EMA of PPO and the histogram is PPO minus Signal. A cross is a sign change of the histogram. Relative momentum is the
PPO of the ticker's adjusted close divided by the S&amp;P 500 close. The z-score standardizes PPO over the last 5 calendar years with the sample mean and
standard deviation of that window. Trend is Bullish when close &gt; 200-DMA, 65-DMA &gt; 200-DMA and the 200-DMA rose over 20 trading days, Bearish when close is
below both the 65-DMA and 200-DMA or the 65-DMA is below the 200-DMA, and Neutral / Transition otherwise. The quadrant uses the signs of PPO and the histogram:
Leading (+,+), Weakening (+,-), Improving (-,+), Lagging (-,-). +/-2 sigma events are days with z at or beyond 2 in absolute value, at least 21 trading days
after the previous same-side event. Forward returns use the adjusted close 21 and 63 trading days later."""


def _png(path, w, c, p, sig, hist, z, o):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a1, a2, a3) = plt.subplots(3, 1, figsize=(14, 9), dpi=110, gridspec_kw=dict(height_ratios=[1.4, 0.9, 1]))
    ix = w.index
    a1.plot(ix, w, color=R.COLORS["ink"], lw=1.3, label=o["query"])
    for n, col in ((20, R.COLORS["accent"]), (65, R.COLORS["amber"]), (200, R.COLORS["line"])):
        a1.plot(ix, c.rolling(n).mean().reindex(ix), color=col, lw=1, label="%d-DMA" % n)
    a1.legend(frameon=False, fontsize=8, ncol=4)
    a1.set_title("%s momentum study | z %+.2f | PPO %+.2f%% | %s trend | %s" % (o["query"], o["z"], o["ppo"], o["trend"], M.STAGE_LABEL[o["stage"]]), fontsize=11)
    hh = hist.reindex(ix)
    a2.bar(ix, hh, color=[R.COLORS["bull"] if v > 0 else R.COLORS["bear"] for v in hh], width=1)
    a2.plot(ix, p.reindex(ix), color=R.COLORS["line"], lw=1.2, label="PPO")
    a2.plot(ix, sig.reindex(ix), color=R.COLORS["accent"], lw=1, label="Signal")
    a2.legend(frameon=False, fontsize=8)
    a3.plot(z.index, z, color=R.COLORS["line"], lw=1.1)
    for y, col in ((2, R.COLORS["bear"]), (-2, R.COLORS["bull"]), (0, R.COLORS["muted"])):
        a3.axhline(y, color=col, ls="--", lw=0.9)
    a3.set_ylabel("5Y z")
    for a in (a1, a2, a3):
        a.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def verify():
    res = {}
    for q in QUERIES:
        d = L.get("/api/momentum/study", q=q)
        o, s = M.study(q)
        T = {t["name"]: t for t in d["renmac_figure"]["data"]}
        def cmp(name, ser, tol):
            p = pd.Series(T[name]["y"], index=pd.to_datetime(T[name]["x"]))
            j = pd.concat([p.rename("p"), ser.rename("m")], axis=1, sort=True).dropna()
            return "%d of %d" % (int(((j.p - j.m).abs() <= tol).sum()), len(p))
        r = {q: cmp(q, s["c"], 0.006 if "/" not in q else 0.0006), "PPO (12,26)": cmp("PPO (12,26)", s["ppo"], 0.0015), "Signal (9)": cmp("Signal (9)", s["signal"], 0.0015)}
        for n in (20, 65, 200):
            if "%d-DMA" % n in T:
                r["%d-DMA" % n] = cmp("%d-DMA" % n, s["c"].rolling(n).mean(), 0.006 if "/" not in q else 0.0006)
        if s["rel"] is not None and "Rel PPO vs SPX" in T:
            r["Rel PPO vs SPX"] = cmp("Rel PPO vs SPX", s["rel"], 0.006)
        zt = d["zscore_figure"]["data"][0]
        zp = pd.Series(zt["y"], index=pd.to_datetime(zt["x"]))
        j = pd.concat([zp.rename("p"), s["z"].rename("m")], axis=1, sort=True).dropna()
        r["z-score"] = "%d of %d within 0.0015" % (int(((j.p - j.m).abs() <= 0.0015).sum()), len(zp))
        r["page_kpis"] = [(k["label"], k["value"], k.get("subtext")) for k in d["kpis"]]
        r["replica_latest"] = dict(z=round(o["z"], 2), ppo=round(o["ppo"], 2), trend=o["trend"], quadrant=o["quadrant"], days=o["days_since_cross"],
                                   rel=None if o["rel_spx_ppo"] is None else round(o["rel_spx_ppo"], 2), range65=round(o["range65_pos"]), ret21=round(o["ret21"], 1), ret63=round(o["ret63"], 1))
        ext = M.extreme_stats(s["z"], s["c"])
        r["extreme_stats"] = dict(page=[{k: (round(v, 2) if isinstance(v, float) else v) for k, v in e.items()} for e in d.get("zscore_extreme_stats", [])],
                                  replica=[{k: v for k, v in e.items() if k != "dates"} for e in ext])
        res[q] = r
    return res
