"""Rebuild every indicator page under docs/ and, with --verify, compare each replica with the live tabuladesk.com endpoints.

Usage:
  python run_all.py                 # rebuild all indicators from public data
  python run_all.py --verify        # rebuild and record the match against the live page in docs/verification.json
  python run_all.py --only scanner  # rebuild one indicator (slug or module name)
"""
import argparse
import html
import importlib
import json
import traceback
from datetime import datetime
from pathlib import Path
from zoneinfo import ZoneInfo

from tmi.live import NotComparable

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "docs"

# slug, module, status on the live-page comparison (see README for the reasons)
INDICATORS = [
    ("vvix-vix", "indicators.vvix_vix", "replicated (live VIX source differs on some days; premarket synthetic VVIX not reproducible)"),
    ("vix-oas-residual", "indicators.vix_oas_residual", "replicated"),
    ("spx-oscillator", "indicators.spx_oscillator", "replicated (oscillator differs before 2006-11-22 because the page's price history starts later)"),
    ("momentum", "indicators.momentum_study", "replicated"),
    ("scanner", "indicators.momentum_scanner", "replicated for the two built-in universes; user-edited universes are account data"),
    ("cta", "indicators.cta_positioning", "replicated for positions; AI commentary needs a Gemini key"),
]


def headline(v):
    """Short match text from a verification dict: values shaped like "N of M ..." and keys ending in match_pct."""
    import re
    if not isinstance(v, dict):
        return ""
    out = []

    def walk(d, prefix=""):
        for k, x in d.items():
            if isinstance(x, dict):
                walk(x, prefix + k + " ")
            elif isinstance(x, str) and re.match(r"^\d+ of \d+", x):
                out.append("%s%s: %s" % (prefix, k, x))
            elif k.endswith("match_pct") and x is not None:
                out.append("%s%s: %s%%" % (prefix, k, x))

    walk(v)
    top = [o for o in out if o.split(":")[0].count(" ") == 0]
    return "; ".join((top + [o for o in out if o not in top])[:7])


def index_page(entries, stamp):
    cards = []
    for e in entries:
        cards.append(
            '<div class="card"><a href="%s/index.html"><img src="%s/chart.png" alt="%s chart"></a><h2><a href="%s/index.html">%s</a></h2>'
            '<p class="src">Replica of <a href="%s">%s</a></p><p><b>Status:</b> %s</p><p class="m">%s</p></div>'
            % (e["slug"], e["slug"], html.escape(e["title"]), e["slug"], html.escape(e["title"]), e["source"], e["source"],
               html.escape(e["status"]), html.escape(e["match"] or "Match figures are in README.md and on the indicator page.")))
    css = ("body{font-family:Inter,Arial,sans-serif;background:#F4F6F5;color:#171D1C;margin:24px auto;max-width:1180px;padding:0 16px}"
           "h1{font-size:22px}.grid{display:grid;grid-template-columns:repeat(auto-fill,minmax(340px,1fr));gap:16px}"
           ".card{background:#fff;border:1px solid #DDE3E0;border-radius:8px;padding:14px}.card img{width:100%;border:1px solid #E4E9E6}"
           ".card h2{font-size:16px;margin:10px 0 4px}.src,.m{font-size:12px;color:#646F6C}p{font-size:13px;margin:4px 0}a{color:#143A42}")
    return ('<!DOCTYPE html><html lang="en"><head><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1">'
            "<title>Tactical Market Indicators</title><style>%s</style></head><body><h1>Tactical Market Indicators</h1>"
            "<p>Open-source rebuilds of the indicators on tabuladesk.com from free public data. Last build %s. "
            '<a href="https://github.com/4lex-4shaw/tactical-market-indicators">Source and methodology</a>.</p>'
            '<div class="grid">%s</div></body></html>' % (css, stamp, "".join(cards)))


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--verify", action="store_true")
    ap.add_argument("--only")
    a = ap.parse_args()
    vfile = DOCS / "verification.json"
    ver = json.loads(vfile.read_text()) if vfile.exists() else {}
    entries, failed = [], []
    for slug, modname, status in INDICATORS:
        mod = importlib.import_module(modname)
        if a.only and a.only not in (slug, modname.split(".")[-1]):
            entries.append(dict(slug=slug, title=mod.TITLE, source=mod.SOURCE_URL, status=status, match=headline(ver.get(slug, {}).get("result"))))
            continue
        v = None
        if a.verify:
            try:
                v = mod.verify()
                ver[slug] = dict(checked_at=datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d %H:%M ET"), result=v)
            except NotComparable as e:
                print("kept the previous verification for %s: %s" % (slug, e))
                v = (ver.get(slug) or {}).get("result")
            except Exception as e:  # noqa: BLE001
                ver[slug] = dict(error=str(e)[:300])
                traceback.print_exc()
        elif slug in ver:
            v = ver[slug].get("result")
        try:
            mod.build(DOCS / slug, v)
            print("built", slug)
        except Exception:  # noqa: BLE001
            failed.append(slug)
            traceback.print_exc()
        entries.append(dict(slug=slug, title=mod.TITLE, source=mod.SOURCE_URL, status=status, match=headline((ver.get(slug) or {}).get("result"))))
    DOCS.mkdir(exist_ok=True)
    (DOCS / ".nojekyll").write_text("")
    if a.verify:
        vfile.write_text(json.dumps(ver, indent=1, default=str))
    stamp = datetime.now(ZoneInfo("America/New_York")).strftime("%Y-%m-%d %H:%M ET")
    (DOCS / "index.html").write_text(index_page(entries, stamp))
    if failed:
        raise SystemExit("failed: %s" % ", ".join(failed))


if __name__ == "__main__":
    main()
