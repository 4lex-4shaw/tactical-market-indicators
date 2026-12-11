"""HTML page rendering shared by every indicator. Pages load Plotly from its CDN."""
import html
import json
from pathlib import Path

import plotly.io as pio

PLOTLY_CDN = "https://cdn.plot.ly/plotly-2.35.2.min.js"
COLORS = dict(ink="#171D1C", line="#143A42", bear="#A6382E", bull="#196B52", accent="#D9822B", amber="#B07D2B",
              rust="#8C3B32", grid="#E4E9E6", muted="#646F6C", bg="#FAFAFA")

CSS = """
body{font-family:Inter,Arial,sans-serif;background:#FAFAFA;color:#171D1C;margin:0;padding:18px 28px;max-width:1500px}
a{color:#143A42}h1{margin:4px 0;font-size:22px}.sub{color:#646F6C;font-size:13px;margin-bottom:10px}
.kpis{display:grid;grid-template-columns:repeat(auto-fit,minmax(200px,1fr));gap:10px;margin:12px 0}
.kpi{background:#fff;border:1px solid #D2D8D4;padding:10px}.kpi .l{font-size:10.5px;color:#646F6C;text-transform:uppercase}
.kpi .v{font-size:20px;font-weight:600;font-family:monospace}.kpi .s{font-size:11px;color:#646F6C}
.bear{color:#A6382E}.bull{color:#196B52}.accent{color:#D9822B}.neutral{color:#171D1C}
.panel{background:#fff;border:1px solid #D2D8D4;margin:14px 0;padding:10px}.panel h3{margin:2px 0 8px;font-size:13px;letter-spacing:.04em}
table{border-collapse:collapse;width:100%;font-size:12px;font-family:monospace}th,td{padding:4px 8px;border-bottom:1px solid #E4E9E6;text-align:left}
th{color:#646F6C}td.n,th.n{text-align:right}.meth{font-size:12.5px;line-height:1.55;color:#343C3B}
.nav{font-size:12px;margin-bottom:6px}
"""


def kpi_html(kpis):
    out = []
    for k in kpis:
        out.append('<div class="kpi"><div class="l">%s</div><div class="v %s">%s</div><div class="s">%s</div></div>' % (
            html.escape(str(k["label"])), html.escape(k.get("tone", "neutral")), html.escape(str(k["value"])), html.escape(str(k.get("subtext", "")))))
    return '<div class="kpis">%s</div>' % "".join(out)


def table_html(rows, columns, numeric=()):
    """rows: list of dicts. columns: list of (key, header)."""
    if not rows:
        return "<p>No rows.</p>"
    head = "".join('<th class="%s">%s</th>' % ("n" if k in numeric else "", html.escape(h)) for k, h in columns)
    body = []
    for r in rows:
        tds = []
        for k, _ in columns:
            v = r.get(k)
            if isinstance(v, float):
                v = "%.2f" % v
            tds.append('<td class="%s">%s</td>' % ("n" if k in numeric else "", html.escape("" if v is None else str(v))))
        body.append("<tr>%s</tr>" % "".join(tds))
    return "<table><thead><tr>%s</tr></thead><tbody>%s</tbody></table>" % (head, "".join(body))


def fig_html(fig, div_id):
    return pio.to_html(fig, include_plotlyjs=False, full_html=False, div_id=div_id, config={"displaylogo": False, "responsive": True})


def write_page(path, title, subtitle, sections, methodology, verification=None):
    """sections: list of (heading, html_fragment)."""
    parts = ['<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">',
             "<title>%s</title><style>%s</style>" % (html.escape(title), CSS),
             '<script src="%s"></script></head><body>' % PLOTLY_CDN,
             '<div class="nav"><a href="../index.html">All indicators</a></div>',
             "<h1>%s</h1><div class=\"sub\">%s</div>" % (html.escape(title), html.escape(subtitle))]
    for head, frag in sections:
        parts.append('<div class="panel"><h3>%s</h3>%s</div>' % (html.escape(head), frag) if head else frag)
    parts.append('<div class="panel"><h3>METHODOLOGY</h3><div class="meth">%s</div></div>' % methodology)
    if verification:
        parts.append('<div class="panel"><h3>MATCH AGAINST THE LIVE PAGE</h3><pre style="font-size:11.5px;white-space:pre-wrap">%s</pre></div>'
                     % html.escape(json.dumps(verification, indent=1, default=str)))
    parts.append("</body></html>")
    Path(path).parent.mkdir(parents=True, exist_ok=True)
    Path(path).write_text("\n".join(parts))
