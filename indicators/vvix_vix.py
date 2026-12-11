"""VVIX/VIX Risk Reversal Signal (tabuladesk.com/vvix-vix).

Ratio = VVIX close / VIX close (Cboe daily history). Regime bands at 5.2, 6.2 and 7.2.
Causal alternating peak/trough pivots with pivot order N (default 2) and minimum swing (default 0.15).
Peak = Sell Equities (Short Stocks / Long VIX). Trough = Buy Equities (Long Stocks / Short VIX).
"""
import json
from pathlib import Path

import numpy as np
import pandas as pd
import plotly.graph_objects as go

from tmi import data as D
from tmi import live as L
from tmi import render as R

SLUG = "vvix-vix"
TITLE = "VVIX/VIX Risk Reversal Signal"
SOURCE_URL = "https://tabuladesk.com/vvix-vix"
BANDS = (5.2, 6.2, 7.2)
RANGES = {"3M": 92, "6M": 183, "1Y": 365, "2Y": 729}
PIVOT_ORDER = 2
MIN_SWING = 0.15
N_TABLE = 14
FWD_DAYS = 5
INTRADAY_ORDER = 3
INTRADAY_SWING = 0.15


def find_pivots(r, k, min_swing):
    """Candidate = strict max (peak) or min (trough) of r[i-k : i+k] (window truncated at the start).
    Confirmed once k later points exist. Same-type candidates keep the more extreme one.
    An opposite-type candidate needs |r - last pivot| >= min_swing."""
    n = len(r)
    piv = []
    for i in range(n - k):
        w = r[max(0, i - k): i + k + 1]
        if r[i] == w.max() and (w == r[i]).sum() == 1:
            kind = "peak"
        elif r[i] == w.min() and (w == r[i]).sum() == 1:
            kind = "trough"
        else:
            continue
        if not piv:
            piv.append([i, kind])
        elif piv[-1][1] == kind:
            if (kind == "peak" and r[i] > r[piv[-1][0]]) or (kind == "trough" and r[i] < r[piv[-1][0]]):
                piv[-1] = [i, kind]
        elif abs(r[i] - r[piv[-1][0]]) >= min_swing:
            piv.append([i, kind])
    return [(i, kd) for i, kd in piv]


def regime(x):
    if x <= BANDS[0]:
        return "Elevated Risk (<= 5.2)", "bear"
    if x < BANDS[1]:
        return "Tension (5.2 - 6.2)", "accent"
    if x < BANDS[2]:
        return "Normal (6.2 - 7.2)", "neutral"
    return "Risk-On (>= 7.2)", "bull"


def _rth(s):
    t = s.index.strftime("%H:%M")
    return s[(t >= "09:30") & (t <= "15:55")]


def load():
    vix, vvix = D.cboe_close("VIX"), D.cboe_close("VVIX")
    d = pd.concat([vix.rename("vix"), vvix.rename("vvix")], axis=1, sort=True).dropna()
    d["ratio"] = d.vvix / d.vix
    d["is_live"] = False
    v5, w5 = _rth(D.yahoo_5m("^VIX")), _rth(D.yahoo_5m("^VVIX"))
    both = pd.concat([v5.rename("vix"), w5.rename("vvix")], axis=1, sort=True).dropna()
    both["ratio"] = both.vvix / both.vix
    both["date"] = both.index.strftime("%Y-%m-%d")
    newer = both[pd.to_datetime(both["date"]) > d.index[-1]]
    live = None
    if len(newer):
        last = newer.iloc[-1]
        live = dict(date=last["date"], vix=float(last.vix), vvix=float(last.vvix), time=newer.index[-1].strftime("%Y-%m-%d %H:%M ET"))
        d.loc[pd.Timestamp(live["date"])] = [live["vix"], live["vvix"], live["vvix"] / live["vix"], True]
    sessions = sorted(both["date"].unique())[-2:]
    day = both[both["date"].isin(sessions)]
    return d.sort_index(), day, live


def pivot_rows(s, piv, start):
    rows = []
    for i, kd in piv:
        dt = s.index[i]
        if dt < start:
            continue
        fwd = (s.vix.iloc[i + FWD_DAYS] / s.vix.iloc[i] - 1) * 100 if i + FWD_DAYS < len(s) else None
        rows.append(dict(date=dt.strftime("%Y-%m-%d"), kind=kd, signal="Sell Equities (Ratio Peak)" if kd == "peak" else "Buy Equities (Ratio Trough)",
                         position_after="Short Stocks / Long VIX" if kd == "peak" else "Long Stocks / Short VIX",
                         ratio=round(float(s.ratio.iloc[i]), 4), vvix=round(float(s.vvix.iloc[i]), 2), vix=round(float(s.vix.iloc[i]), 2),
                         regime=regime(s.ratio.iloc[i])[0], fwd_5d_vix_chg_pct=None if fwd is None else round(float(fwd), 2)))
    return rows


def compute(order=PIVOT_ORDER, swing=MIN_SWING, rng="1Y"):
    s, day, live = load()
    today = pd.Timestamp(pd.Timestamp.now(tz="America/New_York").date())
    piv = find_pivots(s.ratio.values, order, swing)
    start = today - pd.Timedelta(days=RANGES[rng])
    rows = pivot_rows(s, piv, today - pd.Timedelta(days=RANGES["2Y"]))
    table = [r for r in rows if r["date"] >= start.strftime("%Y-%m-%d")][::-1][:N_TABLE]
    ipiv = find_pivots(day.ratio.values, INTRADAY_ORDER, INTRADAY_SWING)
    cur = s.iloc[-1]
    reg, tone = regime(cur.ratio)
    last = table[0] if table else None
    intr = dict(session=" to ".join(sorted(set(day["date"]))), bars=len(day), high=round(float(day.ratio.max()), 2), high_t=day.ratio.idxmax().strftime("%m-%d %H:%M"),
                low=round(float(day.ratio.min()), 2), low_t=day.ratio.idxmin().strftime("%m-%d %H:%M"),
                pivots=[dict(time=day.index[i].strftime("%m-%d %H:%M"), kind=k, ratio=round(float(day.ratio.iloc[i]), 4)) for i, k in ipiv])
    summary = dict(as_of=cur.name.strftime("%Y-%m-%d"), latest_is_live=bool(cur.is_live), ratio=round(float(cur.ratio), 4),
                   vix=round(float(cur.vix), 2), vvix=round(float(cur.vvix), 2), regime=reg, regime_tone=tone,
                   position=None if last is None else last["position_after"], last_pivot=last, intraday=intr, live_point=live,
                   params=dict(range=rng, pivot_order=order, min_swing=swing))
    return s, day, rows, table, summary


def build(out_dir, verification=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    s, day, rows, table, sm = compute()
    w2 = s[s.index >= s.index[-1] - pd.Timedelta(days=RANGES["2Y"])]
    fig = go.Figure()
    fig.add_scatter(x=w2.index, y=w2.ratio, mode="lines", name="VVIX/VIX Ratio", line=dict(color=R.COLORS["line"], width=2),
                    customdata=np.c_[w2.vvix, w2.vix], hovertemplate="%{y:.2f}<br>VVIX %{customdata[0]:.2f} / VIX %{customdata[1]:.2f}<extra></extra>")
    for kd, sym, col, nm in (("peak", "triangle-down", R.COLORS["bear"], "Sell Equities (Ratio Peak)"), ("trough", "triangle-up", R.COLORS["bull"], "Buy Equities (Ratio Trough)")):
        rr = [r for r in rows if r["kind"] == kd]
        fig.add_scatter(x=[r["date"] for r in rr], y=[r["ratio"] for r in rr], mode="markers", name=nm, marker=dict(symbol=sym, size=10, color=col))
    fig.add_scatter(x=[w2.index[-1]], y=[w2.ratio.iloc[-1]], mode="markers", name="Live" if sm["latest_is_live"] else "Latest close",
                    marker=dict(symbol="diamond-open", size=13, color=R.COLORS["accent"], line=dict(width=2.5)))
    for b, c in zip(BANDS, (R.COLORS["rust"], R.COLORS["amber"], R.COLORS["bull"])):
        fig.add_hline(y=b, line=dict(color=c, dash="dash", width=1.4), annotation_text="%.1f" % b, annotation_position="right")
    start1y = w2.index[-1] - pd.Timedelta(days=RANGES["1Y"])
    fig.update_layout(height=540, template="plotly_white", hovermode="x unified", legend=dict(orientation="h", y=-0.12),
                      xaxis=dict(range=[start1y, w2.index[-1] + pd.Timedelta(days=3)], rangebreaks=[dict(bounds=["sat", "mon"])],
                                 rangeselector=dict(buttons=[dict(count=3, label="3M", step="month", stepmode="backward"), dict(count=6, label="6M", step="month", stepmode="backward"),
                                                             dict(count=1, label="1Y", step="year", stepmode="backward"), dict(count=2, label="2Y", step="year", stepmode="backward")])),
                      yaxis=dict(title="VVIX / VIX Ratio"), margin=dict(l=50, r=40, t=30, b=40))
    ifig = go.Figure()
    ifig.add_scatter(x=day.index.strftime("%m-%d %H:%M"), y=day.ratio, mode="lines", name="VVIX/VIX (5m)", line=dict(color=R.COLORS["line"], width=2))
    for p in sm["intraday"]["pivots"]:
        ifig.add_scatter(x=[p["time"]], y=[p["ratio"]], mode="markers", name="Intraday " + p["kind"],
                         marker=dict(symbol="triangle-up" if p["kind"] == "trough" else "triangle-down", size=10, color=R.COLORS["bull"] if p["kind"] == "trough" else R.COLORS["bear"]))
    ifig.add_scatter(x=day.index.strftime("%m-%d %H:%M"), y=day.vix, mode="lines", name="VIX (5m)", yaxis="y2", line=dict(color=R.COLORS["bear"], width=1.5))
    ifig.update_layout(height=430, template="plotly_white", hovermode="x unified", yaxis=dict(domain=[0.42, 1], title="Ratio"),
                       yaxis2=dict(domain=[0, 0.36], title="VIX"), xaxis=dict(type="category", nticks=14), legend=dict(orientation="h", y=1.08))
    _png(out / "chart.png", w2[w2.index >= start1y], rows, sm)
    last = sm["last_pivot"]
    kpis = [dict(label="VVIX / VIX ratio", value="%.2f" % sm["ratio"], tone=sm["regime_tone"], subtext=sm["regime"]),
            dict(label="VIX", value="%.2f" % sm["vix"], subtext="live 5m" if sm["latest_is_live"] else "Cboe close " + sm["as_of"]),
            dict(label="VVIX", value="%.2f" % sm["vvix"], subtext="live 5m" if sm["latest_is_live"] else "Cboe close " + sm["as_of"]),
            dict(label="Intraday range " + sm["intraday"]["session"], value="%.2f - %.2f" % (sm["intraday"]["low"], sm["intraday"]["high"]), tone="accent",
                 subtext="High %s ET / Low %s ET" % (sm["intraday"]["high_t"], sm["intraday"]["low_t"])),
            dict(label="Last confirmed pivot", value=("Peak %.2f" if last["kind"] == "peak" else "Trough %.2f") % last["ratio"] if last else "none",
                 tone="bear" if last and last["kind"] == "peak" else "bull", subtext=(last["date"] + " / order 2D / min 0.15") if last else "")]
    cols = [("date", "Pivot date"), ("signal", "Signal"), ("ratio", "Ratio"), ("vvix", "VVIX"), ("vix", "VIX"), ("regime", "Regime band"),
            ("position_after", "Position after"), ("fwd_5d_vix_chg_pct", "5D fwd VIX chg %")]
    R.write_page(out / "index.html", TITLE, "Position: %s | ratio %.2f on %s | replica of %s" % (sm["position"], sm["ratio"], sm["as_of"], SOURCE_URL),
                 [(None, R.kpi_html(kpis)), ("01 VVIX/VIX RATIO WITH TRADING SIGNALS", R.fig_html(fig, "daily")),
                  ("02 INTRADAY 5-MIN VVIX/VIX TAPE (%s)" % sm["intraday"]["session"], R.fig_html(ifig, "intra")),
                  ("03 RECENT CONFIRMED RATIO PIVOTS", R.table_html(table, cols, numeric={"ratio", "vvix", "vix", "fwd_5d_vix_chg_pct"}))],
                 METHODOLOGY, verification)
    (out / "summary.json").write_text(json.dumps(sm, indent=1, default=str))
    return sm


METHODOLOGY = """Ratio = VVIX close / VIX close from the Cboe daily history CSVs. Regime bands: ratio &le; 5.2 Elevated Risk, 5.2 to 6.2 Tension,
6.2 to 7.2 Normal, &ge; 7.2 Risk-On. A day is a candidate peak (trough) when its ratio is the strict maximum (minimum) of the window of 2 trading days
on each side. A candidate is confirmed once 2 later days exist. Peaks and troughs alternate. An opposite pivot needs a swing of at least 0.15
from the last pivot, and consecutive same-type candidates keep the more extreme one. Pivots run on the full history and are cropped to the window.
A peak is Sell Equities (Short Stocks / Long VIX). A trough is Buy Equities (Long Stocks / Short VIX). 5D forward VIX change = VIX close 5 trading
days after the pivot / VIX close on the pivot day - 1. During the cash session the latest Yahoo 5-minute VIX and VVIX bar is appended as a live point.
The intraday panel uses Yahoo 5-minute ^VIX and ^VVIX bars for the latest regular session. The live page also estimates premarket VVIX from VIX option
quotes through IBKR. This replica does not, because no free keyless VIX option feed was reachable."""


def _png(path, w, rows, sm):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(14, 6), dpi=120)
    ax.plot(w.index, w.ratio, color=R.COLORS["line"], lw=1.8, label="VVIX/VIX ratio")
    for b, c in zip(BANDS, (R.COLORS["rust"], R.COLORS["amber"], R.COLORS["bull"])):
        ax.axhline(b, color=c, ls="--", lw=1.2)
    st = w.index[0].strftime("%Y-%m-%d")
    for kd, m, c, nm in (("peak", "v", R.COLORS["bear"], "Sell Equities (ratio peak)"), ("trough", "^", R.COLORS["bull"], "Buy Equities (ratio trough)")):
        rr = [r for r in rows if r["kind"] == kd and r["date"] >= st]
        ax.scatter(pd.to_datetime([r["date"] for r in rr]), [r["ratio"] for r in rr], marker=m, color=c, s=45, zorder=5, label=nm)
    ax.scatter([w.index[-1]], [w.ratio.iloc[-1]], marker="D", facecolors="none", edgecolors=R.COLORS["accent"], s=80, lw=2, zorder=6, label="Latest")
    ax.set_title("VVIX/VIX ratio with trading signals (1Y, order 2D, min swing 0.15) | %.2f on %s | %s" % (sm["ratio"], sm["as_of"], sm["regime"]), fontsize=11)
    ax.grid(alpha=0.25)
    ax.legend(loc="upper center", bbox_to_anchor=(0.5, -0.07), ncol=5, frameon=False, fontsize=9)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def verify():
    """Compare against the live page's JSON endpoint."""
    s, day, rows, table, sm = compute()
    cboe = s[~s.is_live]
    res = {}
    cases = [("1Y", 2, 0.15), ("3M", 2, 0.15), ("6M", 2, 0.15), ("2Y", 2, 0.15), ("1Y", 1, 0.08), ("1Y", 5, 0.25)]
    d2 = L.get("/api/vvix-vix", range="2Y", pivot_order=2, min_swing=0.15, prefer_cached="true")
    t2 = d2["daily_figure"]["data"][0]
    page2y = pd.Series(t2["y"], index=pd.to_datetime([str(x)[:10] for x in t2["x"]]))
    page2y = page2y[~page2y.index.duplicated(keep="last")]
    full = pd.concat([cboe.ratio[cboe.index < page2y.index[0]], page2y])
    algo_ok = 0
    data_match = []
    for rng, o, sw in cases:
        d = d2 if (rng, o, sw) == ("2Y", 2, 0.15) else L.get("/api/vvix-vix", range=rng, pivot_order=o, min_swing=sw, prefer_cached="true")
        t = d["daily_figure"]["data"]
        first = pd.to_datetime(t[0]["x"][0])
        last_day = str(t[0]["x"][-1])[:10]
        marks = {(str(x)[:10], "peak") for x in t[1]["x"] if str(x)[:10] < last_day} | {(str(x)[:10], "trough") for x in t[2]["x"] if str(x)[:10] < last_day}
        mine = {(full.index[i].strftime("%Y-%m-%d"), k) for i, k in find_pivots(full.values, o, sw) if full.index[i] >= first and full.index[i].strftime("%Y-%m-%d") < last_day}
        algo_ok += marks == mine
        mine2 = {(cboe.index[i].strftime("%Y-%m-%d"), k) for i, k in find_pivots(cboe.ratio.values, o, sw) if cboe.index[i] >= first and cboe.index[i].strftime("%Y-%m-%d") < last_day}
        data_match.append(dict(case="%s/%dD/%.2f" % (rng, o, sw), page=len(marks), replica=len(mine2), common=len(marks & mine2), match_pct=L.pct(len(marks & mine2), len(marks | mine2))))
    res["pivot_algorithm_on_page_series"] = "%d of %d parameter sets identical" % (algo_ok, len(cases))
    res["pivot_markers_on_cboe_data"] = data_match
    page = pd.DataFrame({"vvix": [c[0] for c in t2["customdata"]], "vix": [c[1] for c in t2["customdata"]]}, index=pd.to_datetime([str(x)[:10] for x in t2["x"]]))
    page = page[~page.index.duplicated(keep="last")]
    j = page.join(cboe[["vix", "vvix"]], rsuffix="_c", how="inner")
    res["daily_vvix_match"] = "%d of %d days" % (int(((j.vvix - j.vvix_c).abs() < 0.006).sum()), len(j))
    res["daily_vix_match"] = "%d of %d days" % (int(((j.vix - j.vix_c).abs() < 0.006).sum()), len(j))
    it = d2["intraday_figure"]["data"]
    vt = [t for t in it if t["name"].startswith("VIX")][0]
    pi = pd.DataFrame({"vix": vt["y"], "vvix": vt["customdata"]}, index=pd.to_datetime(vt["x"]).tz_localize("America/New_York"))
    res["intraday_markers"] = dict(page=[(t["name"], t["x"]) for t in it if "Intraday" in t["name"]], replica=sm["intraday"]["pivots"])
    v5, w5 = D.yahoo_5m("^VIX"), D.yahoo_5m("^VVIX")
    jj = pi.join(v5.rename("v"), how="left").join(w5.rename("w"), how="left").dropna()
    res["intraday_5m_match"] = "%d of %d bars (VIX and VVIX within 0.01)" % (int((((jj.vix - jj.v).abs() < 0.01) & ((jj.vvix - jj.w).abs() < 0.01)).sum()), len(pi))
    lv = d2["live"]
    res["latest_close"] = dict(page=dict(date=lv.get("prev_close_date"), vix=lv.get("prev_close_vix"), vvix=lv.get("prev_close_vvix")),
                               replica=dict(date=cboe.index[-1].strftime("%Y-%m-%d"), vix=float(cboe.vix.iloc[-1]), vvix=float(cboe.vvix.iloc[-1])))
    res["page_live_headline"] = dict(ratio=lv.get("ratio"), source=lv.get("source_label"), at=lv.get("timestamp_et"))
    return res
