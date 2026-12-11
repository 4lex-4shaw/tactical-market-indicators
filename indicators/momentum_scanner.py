"""Momentum Scanner (tabuladesk.com/scanner).

Runs the Momentum Study core on every ticker or ratio in a universe and classifies each into a lifecycle stage:
Peaked / Rolling (z hit >= +2 in the last 10 days and quadrant Weakening), Bottoming / Turning (z hit <= -2 in the last 10 days and quadrant Improving),
Stretched High or Low (|z| >= 2), Fresh Turn (PPO x Signal cross within 7 trading days) and Mid-Move (direction from the PPO histogram sign).
Map: x = momentum z-score, y = 5-day change in z.
"""
import json
from pathlib import Path

import plotly.graph_objects as go

from tmi import live as L
from tmi import momentum as M
from tmi import render as R

SLUG = "scanner"
TITLE = "Momentum Scanner"
SOURCE_URL = "https://tabuladesk.com/scanner"
# Universe definitions as listed by the live page's /api/scanner endpoint (configuration, not market data).
UNIVERSES = {
    "macro_etfs": ("Macro & Sector ETFs", ["SPY", "QQQ", "IWM", "DIA", "RSP", "XLK", "XLF", "XLV", "XLE", "XLI", "XLY", "XLP", "XLU", "XLB", "XLRE", "XLC", "SMH", "IGV",
                                          "XBI", "KRE", "XOP", "OIH", "ITA", "GDX", "XHB", "XRT", "TAN", "URA", "COPX", "CIBR", "IHI", "TLT", "IEF", "HYG", "LQD", "TIP",
                                          "GLD", "SLV", "USO", "UUP", "EEM", "EFA", "FXI", "EWJ", "EWZ", "IBIT", "SPLV", "SPHB", "RSPS"]),
    "ratios": ("Key Ratios", ["SMH/XLV", "RTY/NDX", "XLY/XLP", "RSP/SPY", "IWM/QQQ", "XLK/XLP", "HYG/TLT", "GLD/SPY", "EEM/SPY", "IGV/SMH", "XBI/XLV",
                              "KRE/XLF", "COPX/GLD", "IBIT/GLD", "SPLV/SPHB", "RSPS/RSP"]),
}


def scan(universe):
    rows, skipped = [], []
    for q in UNIVERSES[universe][1]:
        try:
            o, _ = M.study(q)
        except Exception as e:  # noqa: BLE001
            skipped.append(dict(query=q, error=str(e)[:120]))
            continue
        rows.append(o)
    return rows, skipped


def build(out_dir, verification=None):
    out = Path(out_dir)
    out.mkdir(parents=True, exist_ok=True)
    sections, summary = [], {}
    for key, (label, _) in UNIVERSES.items():
        rows, skipped = scan(key)
        fig = go.Figure()
        for tr, col in (("Bullish", R.COLORS["bull"]), ("Neutral / Transition", R.COLORS["amber"]), ("Bearish", R.COLORS["bear"])):
            rr = [r for r in rows if r["trend"] == tr]
            fig.add_scatter(x=[r["z"] for r in rr], y=[r["dz5"] for r in rr], mode="markers+text", text=[r["query"] for r in rr], textposition="top center",
                            name="%s trend" % tr, marker=dict(size=10, color=col))
        fig.add_vline(x=0, line=dict(color=R.COLORS["muted"], width=1))
        fig.add_hline(y=0, line=dict(color=R.COLORS["muted"], width=1))
        fig.update_layout(height=520, template="plotly_white", xaxis_title="Momentum z-score (5Y window sample)", yaxis_title="5-day impulse (change in z)",
                          legend=dict(orientation="h", y=1.06), margin=dict(l=50, r=30, t=40, b=40))
        table = [dict(query=r["query"], stage=M.STAGE_LABEL[r["stage"]], trend=r["trend"], quadrant="%s (%dd)" % (r["quadrant"], r["days_since_cross"] or 0),
                      z=round(r["z"], 2), dz5=round(r["dz5"], 2), zpk10=round(r["zpk10"], 2), ztr10=round(r["ztr10"], 2), ppo=round(r["ppo"], 2),
                      hist=round(r["hist"], 2), rel=None if r["rel_spx_ppo"] is None else round(r["rel_spx_ppo"], 2), r5=round(r["ret5"], 2),
                      r21=round(r["ret21"], 2), r63=round(r["ret63"], 2), close=round(r["close"], 4)) for r in rows]
        table.sort(key=lambda r: r["z"])
        cols = [("query", "Symbol"), ("stage", "Stage"), ("trend", "Trend"), ("quadrant", "Quadrant"), ("z", "Z"), ("dz5", "5D dZ"), ("zpk10", "10D max Z"),
                ("ztr10", "10D min Z"), ("ppo", "PPO %"), ("hist", "Hist %"), ("rel", "Rel PPO vs SPX"), ("r5", "5D %"), ("r21", "21D %"), ("r63", "63D %"), ("close", "Close")]
        counts = {}
        for r in rows:
            counts[r["stage"]] = counts.get(r["stage"], 0) + 1
        sections += [("%s MAP (%d symbols)" % (label.upper(), len(rows)), R.fig_html(fig, "map_" + key)),
                     ("%s TABLE / stage counts %s" % (label.upper(), json.dumps(counts)), R.table_html(table, cols, numeric={"z", "dz5", "zpk10", "ztr10", "ppo", "hist", "rel", "r5", "r21", "r63", "close"}))]
        summary[key] = dict(as_of=rows[0]["as_of"] if rows else None, counts=counts, rows=table, skipped=skipped)
        if key == "macro_etfs":
            _png(out / "chart.png", rows, label)
    R.write_page(out / "index.html", TITLE, "Lifecycle stage map for each universe | replica of %s" % SOURCE_URL, sections, METHODOLOGY, verification)
    (out / "summary.json").write_text(json.dumps(summary, indent=1, default=str))
    return {k: v["counts"] for k, v in summary.items()}


METHODOLOGY = """Every symbol runs through the same core as the Momentum Study: Yahoo adjusted closes, PPO(12,26,9), 5-year window-sample z-score of PPO,
65/200-DMA trend and the PPO quadrant. Stage order: Peaked / Rolling if the 10-day max z is at least +2 and the quadrant is Weakening; Bottoming / Turning
if the 10-day min z is at most -2 and the quadrant is Improving; Stretched High if z &ge; 2; Stretched Low if z &le; -2; Fresh Turn if the last histogram
sign change was within 7 trading days (up when the histogram is positive); otherwise Mid-Move (bull when the histogram is positive). RTY maps to ^RUT, NDX to
^NDX and SPX to ^GSPC. The live site also offers user-edited universes (Nasdaq-100 and a personal watchlist), which are not replicated."""


def _png(path, rows, label):
    import matplotlib
    matplotlib.use("Agg")
    import matplotlib.pyplot as plt
    fig, ax = plt.subplots(figsize=(13, 8), dpi=110)
    for tr, col in (("Bullish", R.COLORS["bull"]), ("Neutral / Transition", R.COLORS["amber"]), ("Bearish", R.COLORS["bear"])):
        rr = [r for r in rows if r["trend"] == tr]
        ax.scatter([r["z"] for r in rr], [r["dz5"] for r in rr], color=col, s=40, label="%s trend" % tr)
        for r in rr:
            ax.annotate(r["query"], (r["z"], r["dz5"]), fontsize=7.5, xytext=(3, 3), textcoords="offset points")
    ax.axhline(0, color=R.COLORS["muted"], lw=0.8)
    ax.axvline(0, color=R.COLORS["muted"], lw=0.8)
    ax.set_xlabel("Momentum z-score (5Y window sample)")
    ax.set_ylabel("5-day impulse (change in z)")
    ax.set_title("Momentum scanner: %s (%s)" % (label, rows[0]["as_of"] if rows else ""), fontsize=11)
    ax.legend(frameon=False)
    ax.grid(alpha=0.25)
    fig.tight_layout()
    fig.savefig(path)
    plt.close(fig)


FIELDS = [("z_score", "z", 2), ("delta_5d_z", "dz5", 2), ("z_peak_10d", "zpk10", 2), ("z_trough_10d", "ztr10", 2), ("ppo_pct", "ppo", 2), ("hist_pct", "hist", 2),
          ("rel_spx_ppo", "rel_spx_ppo", 2), ("ret_5d_pct", "ret5", 2), ("ret_21d_pct", "ret21", 2), ("ret_63d_pct", "ret63", 2), ("days_since_cross", "days_since_cross", 0)]


def verify():
    res = {}
    for key in UNIVERSES:
        from tmi import data as D
        d = L.get("/api/scanner", universe=key)
        last_close = D.completed_sessions(D.yahoo_daily("SPY")).index[-1].strftime("%Y-%m-%d")
        source = "live endpoint"
        rows_asof = lambda x: __import__("collections").Counter(r["as_of_date"] for r in x["rows"]).most_common(1)[0][0]
        if rows_asof(d) != last_close:
            snap = L.snapshot("scanner_%s" % key, last_close)
            if snap and rows_asof(snap) == last_close:
                d, source = snap, "local snapshot of the live endpoint taken while it showed the %s close" % last_close
            else:
                raise L.NotComparable("live scanner shows %s and the replica uses the %s close; rerun after the close" % (rows_asof(d), last_close))
        L.save_snapshot("scanner_%s_%s" % (key, rows_asof(d)), d)
        page = {r["query"]: r for r in d["rows"]}
        rows, _ = scan(key)
        mine = {r["query"]: r for r in rows}
        full, cells, cells_ok, misses = 0, 0, 0, []
        for q, p in page.items():
            if q not in mine:
                misses.append((q, "missing"))
                continue
            m = mine[q]
            ok_row = True
            for pk, mk, nd in FIELDS:
                if p.get(pk) is None and m.get(mk) is None:
                    continue
                cells += 1
                good = p.get(pk) is not None and m.get(mk) is not None and abs(round(m[mk], nd) - p[pk]) <= (0.011 if nd else 0)
                cells_ok += good
                ok_row &= good
            for pk, val in (("stage", m["stage"]), ("trend_label", m["trend"]), ("quadrant", m["quadrant"])):
                cells += 1
                good = p[pk] == val
                cells_ok += good
                ok_row &= good
            full += ok_row
            if not ok_row:
                misses.append((q, {pk: (p.get(pk), round(m[mk], 2) if isinstance(m.get(mk), float) else m.get(mk)) for pk, mk, _ in FIELDS[:1] + FIELDS[-1:]}))
        res[key] = dict(page_as_of=rows_asof(d), compared_with=source, rows_fully_matching="%d of %d" % (full, len(page)), field_match_pct=L.pct(cells_ok, cells), mismatched_rows=misses,
                        page_counts=d.get("counts"))
    return res
