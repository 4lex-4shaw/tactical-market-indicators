"""252-Day VIX-OAS Residual (tabuladesk.com/indicator/vix-oas-residual).

Each trading day t, regress VIX on ICE BofA US High Yield OAS over the trailing 252 aligned trading days ending at t (OLS with intercept).
Residual r_t = VIX_t - (alpha_t + beta_t * OAS_t). Bull signal when r_t >= the 98th percentile, bear signal when r_t <= the 5th percentile
(2nd and 10th selectable). A new same-side signal needs at least 21 trading days since the previous one. Forward return = SPX 63 trading days later.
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

SLUG = "vix-oas-residual"
TITLE = "252-Day VIX-OAS Residual"
SOURCE_URL = "https://tabuladesk.com/indicator/vix-oas-residual"
WINDOW = 252
BULL_PCT = 98
BEAR_PCT = 5
COOLDOWN = 21
FWD = 63
HAC_LAGS = 63
EXP_MIN = 63
ROLL_5Y = 1260


def load():
    spx = D.completed_sessions(D.yahoo_daily("^GSPC"))["close"].rename("spx")
    vix = D.yahoo_daily("^VIX")["close"].rename("vix")
    oas = D.fred_series("BAMLH0A0HYM2").rename("oas")
    df = pd.concat([spx, vix.reindex(spx.index)], axis=1).dropna()
    df["oas"] = oas.reindex(df.index).ffill(limit=2)
    df.loc[df.index < oas.index[0], "oas"] = np.nan
    return df.dropna()


def rolling_residual(df, window=WINDOW):
    v, o = df["vix"].values, df["oas"].values
    res, beta = np.full(len(df), np.nan), np.full(len(df), np.nan)
    for i in range(window - 1, len(df)):
        y, x = v[i - window + 1:i + 1], o[i - window + 1:i + 1]
        b, a = np.polyfit(x, y, 1)
        res[i] = v[i] - (a + b * o[i])
        beta[i] = b
    return pd.Series(res, index=df.index), pd.Series(beta, index=df.index)


def bands(r, lookback="full_sample", bear_pct=BEAR_PCT):
    if lookback == "full_sample":
        up = pd.Series(np.percentile(r, BULL_PCT), index=r.index)
        lo = pd.Series(np.percentile(r, bear_pct), index=r.index)
        mean = pd.Series(r.mean(), index=r.index)
    else:
        roll = r.expanding(min_periods=EXP_MIN) if lookback == "expanding" else r.rolling(ROLL_5Y, min_periods=EXP_MIN)
        up, lo, mean = roll.quantile(BULL_PCT / 100), roll.quantile(bear_pct / 100), roll.mean()
    return up, lo, mean


def signals(r, up, lo, cooldown=COOLDOWN):
    last = {"bull": -10 ** 9, "bear": -10 ** 9}
    out = []
    for i, (v, u, l) in enumerate(zip(r.values, up.values, lo.values)):
        if np.isnan(u):
            continue
        for side, cond in (("bull", v >= u), ("bear", v <= l)):
            if cond and i - last[side] >= cooldown:
                out.append((i, side))
                last[side] = i
    return out


def hac_tstat(x, y, lags=HAC_LAGS):
    import statsmodels.api as sm
    m = sm.OLS(y, sm.add_constant(x)).fit(cov_type="HAC", cov_kwds={"maxlags": lags})
    return float(m.tvalues.iloc[1])


def compute(lookback="full_sample", bear_pct=BEAR_PCT):
    df = load()
    r, beta = rolling_residual(df)
    keep = r.notna()
    df, r, beta = df[keep], r[keep], beta[keep]
    up, lo, mean = bands(r, lookback, bear_pct)
    valid = up.notna()
    df, r, beta, up, lo, mean = df[valid], r[valid], beta[valid], up[valid], lo[valid], mean[valid]
    fwd = df.spx.shift(-FWD) / df.spx - 1
    sig = []
    for i, side in signals(r, up, lo):
        f = fwd.iloc[i]
        status = "pending" if np.isnan(f) else ("win" if (f > 0) == (side == "bull") else "loss")
        sig.append(dict(date=r.index[i].strftime("%Y-%m-%d"), side=side, spx_close=round(float(df.spx.iloc[i]), 2),
                        indicator_value=round(float(r.iloc[i]), 2), fwd_63d_return_pct=None if np.isnan(f) else round(float(f * 100), 2), status=status))
    pair = pd.concat([r.rename("r"), fwd.rename("f")], axis=1).dropna()
    t_full, corr_full = hac_tstat(pair.r, pair.f), float(pair.corr().iloc[0, 1])
    pct_rank = float((r < r.iloc[-1]).mean() * 100)
    def side_stats(side):
        m = [s["fwd_63d_return_pct"] for s in sig if s["side"] == side and s["fwd_63d_return_pct"] is not None]
        if not m:
            return None
        wins = [x for x in m if (x > 0) == (side == "bull")]
        losses = [x for x in m if x not in wins]
        return dict(n=len(m), avg=round(float(np.mean(m)), 2), wins=len(wins), losses=len(losses),
                    avg_win=round(float(np.mean(wins)), 2) if wins else None, avg_loss=round(float(np.mean(losses)), 2) if losses else None)
    last_sig = sig[-1] if sig else None
    days_since = None if not last_sig else int((r.index > pd.Timestamp(last_sig["date"])).sum())
    cur = float(r.iloc[-1])
    state = "BULL" if cur >= up.iloc[-1] else ("BEAR" if cur <= lo.iloc[-1] else "NEUTRAL")
    summary = dict(as_of=r.index[-1].strftime("%Y-%m-%d"), oas_as_of=D.fred_series("BAMLH0A0HYM2").index[-1].strftime("%Y-%m-%d"),
                   residual=round(cur, 3), beta=round(float(beta.iloc[-1]), 2), percentile=round(pct_rank, 1),
                   bull_band=round(float(up.iloc[-1]), 3), bear_band=round(float(lo.iloc[-1]), 3), mean=round(float(mean.iloc[-1]), 3),
                   state=state, status_label="%s%s" % (state, (" / LAST %s %dD" % (last_sig["side"].upper(), days_since)) if last_sig else ""),
                   hac_t_full=round(t_full, 2), corr_full_pct=round(corr_full * 100, 1), n_full=len(pair),
                   bull_stats=side_stats("bull"), bear_stats=side_stats("bear"), signals=sig[::-1], history_start=r.index[0].strftime("%Y-%m-%d"),
                   params=dict(window=WINDOW, bull_pct=BULL_PCT, bear_pct=bear_pct, lookback=lookback, cooldown=COOLDOWN, fwd=FWD))
    return df, r, up, lo, mean, summary


def build(out_dir, verification=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    df, r, up, lo, mean, sm = compute()
    fig = make_subplots(rows=2, cols=1, shared_xaxes=True, row_heights=[0.58, 0.42], vertical_spacing=0.05)
    fig.add_scatter(x=df.index, y=df.spx, name="S&P 500 (log)", line=dict(color=R.COLORS["ink"], width=1.5), row=1, col=1)
    for side, sym, col in (("bull", "triangle-up", R.COLORS["bull"]), ("bear", "triangle-down", R.COLORS["bear"])):
        ss = [s for s in sm["signals"] if s["side"] == side]
        fig.add_scatter(x=[s["date"] for s in ss], y=[s["spx_close"] for s in ss], mode="markers", name="%s signal" % side.title(),
                        marker=dict(symbol=sym, size=11, color=col), text=["%s %s resid %+.2f fwd63 %s" % (side, s["date"], s["indicator_value"], s["fwd_63d_return_pct"]) for s in ss], row=1, col=1)
    fig.add_scatter(x=r.index, y=r, name="252d VIX-OAS residual", line=dict(color=R.COLORS["line"], width=1.6), row=2, col=1)
    fig.add_scatter(x=up.index, y=up, name="98th pct (bull)", line=dict(color=R.COLORS["bull"], dash="dash", width=1.2), row=2, col=1)
    fig.add_scatter(x=lo.index, y=lo, name="5th pct (bear)", line=dict(color=R.COLORS["bear"], dash="dash", width=1.2), row=2, col=1)
    fig.add_scatter(x=mean.index, y=mean, name="Mean", line=dict(color=R.COLORS["muted"], dash="dot", width=1), row=2, col=1)
    fig.update_yaxes(type="log", row=1, col=1)
    fig.update_layout(height=640, template="plotly_white", hovermode="x unified", legend=dict(orientation="h", y=1.06), margin=dict(l=50, r=30, t=40, b=30))
    _png(out / "chart.png", df, r, up, lo, mean, sm)
    bs, be = sm["bull_stats"], sm["bear_stats"]
    kpis = [dict(label="Current residual", value="%+.2f" % sm["residual"], subtext="%.0fth pct / beta %.2f" % (sm["percentile"], sm["beta"])),
            dict(label="Bull (>=98th) 63d fwd", value=("%+.1f%%" % bs["avg"]) if bs else "N/A", tone="bull",
                 subtext=("W/L %d/%d" % (bs["wins"], bs["losses"])) if bs else "No mature signals"),
            dict(label="Bear (<=5th) 63d fwd", value=("%+.1f%%" % be["avg"]) if be else "N/A", tone="bear",
                 subtext=("W/L %d/%d" % (be["wins"], be["losses"])) if be else "No mature signals"),
            dict(label="Full-history HAC t-stat", value="%.2f" % sm["hac_t_full"], tone="accent", subtext="Corr %.1f%% (n=%d)" % (sm["corr_full_pct"], sm["n_full"])),
            dict(label="Bands", value="%.2f / %.2f" % (sm["bull_band"], sm["bear_band"]), subtext="98th / 5th, full sample")]
    cols = [("date", "Date"), ("side", "Side"), ("spx_close", "SPX close"), ("indicator_value", "Residual"), ("fwd_63d_return_pct", "63d fwd SPX %"), ("status", "Outcome")]
    R.write_page(out / "index.html", TITLE, "%s | residual %+.2f on %s (OAS as of %s) | replica of %s" % (sm["status_label"], sm["residual"], sm["as_of"], sm["oas_as_of"], SOURCE_URL),
                 [(None, R.kpi_html(kpis)), ("S&P 500 WITH SIGNALS AND THE 252D RESIDUAL", R.fig_html(fig, "main")),
                  ("SIGNALS", R.table_html(sm["signals"], cols, numeric={"spx_close", "indicator_value", "fwd_63d_return_pct"}))], METHODOLOGY, verification)
    (out / "summary.json").write_text(json.dumps(sm, indent=1, default=str))
    return sm


METHODOLOGY = """Data: VIX close (Yahoo ^VIX, which matches the page on days where it differs from the Cboe CSV), ICE BofA US High Yield OAS (FRED BAMLH0A0HYM2, keyless CSV) and S&amp;P 500 close (Yahoo ^GSPC),
aligned on S&amp;P 500 trading days. OAS is forward-filled for at most 2 trading days. For each day t an OLS fit VIX = alpha + beta * OAS runs on the 252
aligned days ending at t, and the residual is VIX_t - (alpha + beta * OAS_t). Bands are the 98th and 5th percentiles of the full residual history
(expanding and rolling 1260-day variants use 63 minimum observations). A bull signal fires when the residual is at or above the 98th percentile and a bear
signal when it is at or below the 5th percentile, with at least 21 trading days between same-side signals. Forward return is the S&amp;P 500 change over
63 trading days. A bull signal wins when that return is positive and a bear signal wins when it is negative. The HAC t-stat regresses the 63-day forward return
on the residual with Newey-West errors (63 lags). FRED now serves only the most recent 3 years of ICE BofA history, so the residual starts 252 days after
the first OAS observation FRED returns."""


def _png(path, df, r, up, lo, mean, sm):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, (a1, a2) = plt.subplots(2, 1, figsize=(14, 7.5), dpi=120, sharex=True, gridspec_kw=dict(height_ratios=[1.3, 1]))
    a1.semilogy(df.index, df.spx, color=R.COLORS["ink"], lw=1.3)
    for side, m, c in (("bull", "^", R.COLORS["bull"]), ("bear", "v", R.COLORS["bear"])):
        ss = [s for s in sm["signals"] if s["side"] == side]
        a1.scatter(pd.to_datetime([s["date"] for s in ss]), [s["spx_close"] for s in ss], marker=m, color=c, s=60, zorder=5, label="%s signal" % side)
    a1.legend(frameon=False, fontsize=9)
    a1.set_title("S&P 500 with VIX-OAS residual signals | residual %+.2f on %s | %s" % (sm["residual"], sm["as_of"], sm["status_label"]), fontsize=11)
    a2.plot(r.index, r, color=R.COLORS["line"], lw=1.4, label="252d residual")
    a2.plot(up.index, up, color=R.COLORS["bull"], ls="--", lw=1, label="98th pct")
    a2.plot(lo.index, lo, color=R.COLORS["bear"], ls="--", lw=1, label="5th pct")
    a2.plot(mean.index, mean, color=R.COLORS["muted"], ls=":", lw=1, label="mean")
    a2.legend(frameon=False, fontsize=9, ncol=4)
    for a in (a1, a2):
        a.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


def verify():
    res = {}
    d = L.get("/api/indicator/vix-oas-residual", range="MAX", lookback="full_sample", bear_pct="5")
    T = {t["name"]: t for t in d["plotly_figure"]["data"]}
    name = [k for k in T if "Residual" in k][0]
    pr = pd.Series(T[name]["y"], index=pd.to_datetime(T[name]["x"]))
    df = load()
    r, _ = rolling_residual(df)
    j = pd.concat([pr.rename("p"), r.rename("m")], axis=1, sort=True).dropna()
    ok = (j.p - j.m).abs() < 0.0015
    res["residual_series"] = "%d of %d common days within 0.0015 (page has %d days from %s, replica has %d from %s)" % (
        int(ok.sum()), len(j), len(pr), pr.index[0].date(), int(r.notna().sum()), r.dropna().index[0].date())
    res["residual_mismatch_days"] = [str(x.date()) for x in j.index[~ok]]
    up_p = [T[k]["y"][-1] for k in T if k.startswith("98th")][0]
    lo_p = [T[k]["y"][-1] for k in T if "Pct (Bear)" in k][0]
    rr = pr.loc[pr.index]
    bp = [np.percentile(pr, 98), np.percentile(pr, 5)]
    res["bands_on_page_series"] = dict(page=[up_p, lo_p], replica_formula=[round(bp[0], 3), round(bp[1], 3)])
    sig_page = {(x, "bull") for k in T if k.startswith("Bull") for x in T[k]["x"]} | {(x, "bear") for k in T if k.startswith("Bear") for x in T[k]["x"]}
    up = pd.Series(up_p, index=pr.index); lo = pd.Series(lo_p, index=pr.index)
    sig_alg = {(pr.index[i].strftime("%Y-%m-%d"), s) for i, s in signals(pr, up, lo)}
    res["signal_logic_on_page_series"] = "%d of %d signals identical" % (len(sig_page & sig_alg), len(sig_page | sig_alg))
    _, r2, up2, lo2, _, sm = compute()
    sig_rep = {(s["date"], s["side"]) for s in sm["signals"]}
    res["signals_on_replica_data"] = dict(page=sorted(sig_page), replica=sorted(sig_rep), common=len(sig_page & sig_rep),
                                          match_pct=L.pct(len(sig_page & sig_rep), len(sig_page | sig_rep)))
    kp = {k["label"]: k for k in d["kpis"]}
    res["kpis"] = dict(page={k: (v["value"], v.get("subtext")) for k, v in kp.items()},
                       replica=dict(residual=sm["residual"], percentile=sm["percentile"], beta=sm["beta"], hac_t=sm["hac_t_full"], corr=sm["corr_full_pct"], n=sm["n_full"],
                                    bull=sm["bull_stats"], bear=sm["bear_stats"], bands=[sm["bull_band"], sm["bear_band"]]))
    return res
