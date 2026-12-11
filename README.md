# Tactical Market Indicators

Open-source rebuilds of every indicator on [tabuladesk.com](https://tabuladesk.com/), computed from free, keyless public data.
Each indicator has a Python module, a static chart (chart.png) and an interactive Plotly page under docs/.
The interactive pages are published with GitHub Pages at https://4lex-4shaw.github.io/tactical-market-indicators/.

The formulas were reverse engineered from the site's public JSON endpoints (FastAPI, schema at https://tabuladesk.com/openapi.json) and checked number by number against them.
Only read-only GET endpoints were called. Captures of the site's HTML, JavaScript and API payloads stay in a local, gitignored folder and are not part of this repo.

## Indicator list and status

| Live page | Module | Status | Match against the live page |
|---|---|---|---|
| [/vvix-vix](https://tabuladesk.com/vvix-vix) | indicators/vvix_vix.py | Replicated, with two documented gaps | Pivot algorithm identical on the page's own series in 6 of 6 parameter sets. VVIX daily 500 of 500 days, VIX daily 482 of 500 days, 5-minute bars 89 of 93. Pivot markers on Cboe data 83% to 94%. |
| [/indicator/vix-oas-residual](https://tabuladesk.com/indicator/vix-oas-residual) | indicators/vix_oas_residual.py | Replicated | Residual 500 of 501 days. Signals 8 of 8 (100%). Bull-signal statistics identical. |
| [/indicator/spx-oscillator](https://tabuladesk.com/indicator/spx-oscillator) | indicators/spx_oscillator.py | Replicated | 5-day ROC z 7314 of 7314 days. 20-DMA MAD oscillator 5499 of 7012 days (78.4%), every day after 2006-11-22. DMAs 7012 of 7012. KPIs identical. |
| [/momentum](https://tabuladesk.com/momentum) | indicators/momentum_study.py | Replicated | SMH and SMH/XLV: price, DMAs, PPO, signal and relative PPO 252 of 252 days, z-score 1255 of 1255. KPIs identical. Extreme-event table 3 of 4 rows identical. |
| [/scanner](https://tabuladesk.com/scanner) | indicators/momentum_scanner.py | Replicated for the two built-in universes | Macro and sector ETFs 48 of 49 rows (99.85% of fields). Key ratios 15 of 16 rows (95.19% of fields). |
| [/cta](https://tabuladesk.com/cta) | indicators/cta_positioning.py | Replicated for positions, AI commentary not reproduced | Current positions 152 of 152 fund and asset pairs (100%). Stored history 323 of 349 points (92.55%). |

The overview page at https://tabuladesk.com/ summarizes these modules and has no calculation of its own.
The alerts endpoints and /settings belong to the site owner's account (alert rules, notification channels and the editable Nasdaq-100 and watchlist universes) and are not indicators, so they are not replicated.
The full verification output from the last run is in docs/verification.json and at the bottom of each indicator page.

## Layout

- tmi/data.py: shared data layer. Downloads Cboe index CSVs, Yahoo Finance chart API bars and FRED graph CSVs, with retries and a local cache in data/cache/ (gitignored). Drops today's bar before 16:15 New York time so builds use completed sessions.
- tmi/momentum.py: PPO, z-score, trend, quadrant and stage logic shared by the Momentum Study and the Momentum Scanner.
- tmi/render.py: HTML page template and Plotly helpers.
- tmi/live.py: read-only client for the tabuladesk.com JSON endpoints, used only by verify().
- indicators/<name>.py: one module per indicator with compute(), build(out_dir) and verify().
- run_all.py: rebuilds every page into docs/<slug>/ and writes docs/index.html.
- data/cta_history.csv: daily CTA positioning history, appended on every build.
- .github/workflows/rebuild.yml: rebuilds and commits docs/ after the US close on weekdays.

## Usage

    pip install -r requirements.txt
    python run_all.py                  # rebuild every indicator
    python run_all.py --verify         # rebuild and compare every replica with the live page
    python run_all.py --only scanner   # rebuild one indicator

## Data sources

All sources are free and need no API key, so the workflow needs no repository secrets.

- Cboe daily history CSVs for VIX and VVIX: https://cdn.cboe.com/api/global/us_indices/daily_prices/VIX_History.csv and VVIX_History.csv.
- Yahoo Finance chart API for daily OHLC, adjusted closes and 5-minute bars: https://query1.finance.yahoo.com/v8/finance/chart/.
- FRED graph CSV for the ICE BofA US High Yield OAS (BAMLH0A0HYM2): https://fred.stlouisfed.org/graph/fredgraph.csv?id=BAMLH0A0HYM2.
- ETF issuer holdings files for the CTA module, listed in that section.

Yahoo rate limits some cloud IP ranges. When a scheduled run fails on HTTP 429, rerun it from the Actions tab.

## VVIX/VIX Risk Reversal Signal

What it is: the ratio of VVIX to VIX, with confirmed peaks as equity sell signals and confirmed troughs as equity buy signals.

Formula and parameters:
- Ratio = VVIX close / VIX close.
- Regime bands: ratio at or below 5.2 is Elevated Risk, 5.2 to 6.2 is Tension, 6.2 to 7.2 is Normal, 7.2 and above is Risk-On.
- A day is a candidate peak (trough) when its ratio is the strict maximum (minimum) of the window of 2 trading days on each side, truncated at the start of the series. It is confirmed once 2 later days exist.
- Peaks and troughs alternate. An opposite pivot needs a move of at least 0.15 from the last pivot. Consecutive same-type candidates keep the more extreme one.
- Pivots run on the full history and are then cropped to the selected window (3M, 6M, 1Y or 2Y).
- A peak reads Sell Equities (Short Stocks / Long VIX). A trough reads Buy Equities (Long Stocks / Short VIX).
- 5D forward VIX change = VIX close 5 trading days after the pivot / VIX close on the pivot day minus 1.
- Intraday panel: 5-minute ^VIX and ^VVIX bars for the last 2 sessions, with pivots at 3 bars on each side and a 0.15 minimum swing.

Data: Cboe VIX and VVIX daily CSVs. Yahoo 5-minute bars for the live point and the intraday panel.

Match: the pivot algorithm returns the page's markers exactly on the page's own ratio series for all 6 parameter sets tested. VVIX closes match on 500 of 500 days. VIX closes match on 482 of 500 days because the page takes VIX from Interactive Brokers, and those 18 days move some markers, so markers on Cboe data match 83% to 94% depending on window and parameters. The page's 5-minute bars equal Yahoo's on 89 of 93 bars. The inferred intraday pivot parameters reproduced all 3 intraday markers on the page in the 2026-12-11 check. They are inferred, not confirmed, because an earlier check showed one page trough the replica did not mark.

Gaps: the live page estimates premarket VVIX from VIX option quotes through Interactive Brokers. No free, keyless VIX option feed was reachable (Cboe's delayed quote endpoints returned HTTP 403), so the replica has no premarket VVIX.

## 252-Day VIX-OAS Residual

What it is: the part of VIX that high yield credit spreads do not explain. A very high residual (equity fear beyond credit stress) is a bull signal and a very low one is a bear signal.

Formula and parameters:
- Series are aligned on S&P 500 trading days. OAS is forward filled for at most 2 days.
- For each day t, OLS of VIX on OAS over the 252 aligned days ending at t gives alpha and beta. Residual = VIX_t - (alpha + beta x OAS_t).
- Bands are the 98th and 5th percentiles of the full residual history. Expanding and rolling 1260-day band variants use 63 minimum observations.
- Bull signal: residual at or above the 98th percentile. Bear signal: residual at or below the 5th percentile. Same-side signals need at least 21 trading days between them.
- Forward return: S&P 500 change over the next 63 trading days. A bull signal wins on a positive return and a bear signal on a negative one.
- HAC t-stat: OLS of the 63-day forward return on the residual with Newey-West errors and 63 lags.

Data: Yahoo ^VIX, FRED BAMLH0A0HYM2 and Yahoo ^GSPC.

Match: the residual matches on 500 of 501 common days (within 0.0015). All 8 signals in the page's window are identical in date and side. The bull-signal statistics are identical (average 63-day return +8.49%, 3 wins and 1 loss, average win +11.91%, average loss -1.78%). The band formula applied to the page's own series returns 8.652 and -4.24 against the page's 8.653 and -4.24. The one differing day is the latest, where the live page uses an intraday VIX.

Gap: FRED now serves only the last 3 years of ICE BofA index history (from 2023-12-12), so the replica's full-history statistics use a shorter sample. Its HAC t-stat is 3.20 (n=438) against the page's 3.56 (n=448). Applied to the page's own series, the code reproduces 3.56 and the 39.3% correlation.

## SPX Trend Regime and Tactical Oscillator

What it is: an S&P 500 trend regime from moving averages plus a mean-reversion oscillator with plus or minus 3 sigma bounds.

Formula and parameters:
- Trend is Bullish when close > 200-DMA, 50-DMA > 200-DMA and the 200-DMA is higher than 20 trading days earlier. Trend is Bearish when the close is below both averages or the 50-DMA is below the 200-DMA. Otherwise it is Neutral / Transition.
- Default oscillator (20-DMA, 5Y MAD): d = close / SMA20 - 1, divided by 1.4826 x the rolling 1260-day median of |d - rolling 1260-day median of d|, with 252 minimum observations.
- Alternative oscillator (5-day ROC z): (ROC5 - 63-day mean) / 63-day sample standard deviation.
- Readings at or below -3 are oversold and at or above +3 are overbought.

Data: Yahoo ^GSPC daily OHLC.

Match: the 5-day ROC z matches on 7314 of 7314 days. The 50-DMA, 200-DMA and index level match on 7012 of 7012 days. The default oscillator matches on 5499 of 7012 days (78.4%), and every mismatch falls on or before 2006-11-22. The page's price history starts on 1997-08-08, so its 1260-day window is shorter than the replica's until 2006-11-22. The KPIs are identical (Bearish, -1.69 sigma, 200-DMA slope +39.0 points, -6.32% from the 50-DMA, -4.43% from the 200-DMA on the 2026-12-10 close).

## Momentum Study

What it is: a PPO momentum study for one ticker or a ratio of two tickers, with a z-score, trend regime, quadrant and historical stretched-event returns.

Formula and parameters:
- Prices: Yahoo adjusted closes over the last 12 years. A ratio such as SMH/XLV divides the two adjusted closes. RTY maps to ^RUT, NDX to ^NDX and SPX to ^GSPC.
- PPO(12,26) = (EMA12 - EMA26) / EMA26 x 100 with EMAs seeded on the first close and no bias adjustment. Signal = 9-day EMA of PPO. Histogram = PPO - Signal.
- z-score: PPO standardized by the mean and sample standard deviation of the last 5 calendar years. A rolling mode uses a 1260-day rolling window.
- Trend: the SPX rule with the 65-DMA in place of the 50-DMA.
- Quadrant from the signs of PPO and the histogram: Leading (+,+), Weakening (+,-), Improving (-,+), Lagging (-,-).
- Relative PPO: PPO of the adjusted close divided by the S&P 500 close. 65-day range position uses closes.
- Stretched events: days with |z| at or above 2, at least 21 trading days after the previous same-side event, with 21-day and 63-day forward returns.

Data: Yahoo adjusted closes.

Match: for SMH and SMH/XLV every plotted series matches (price, DMAs, PPO, signal and relative PPO on 252 of 252 days, z-score on 1255 of 1255 days) and the KPIs are identical. The stretched-event table matches on 3 of 4 rows. On the SMH low side the replica finds 5 events and the page lists 6.

## Momentum Scanner

What it is: the Momentum Study run over a universe, with each symbol placed in a stage.

Formula and parameters:
- Each symbol uses the Momentum Study core above.
- Stage order: Peaked / Rolling when the 10-day max z is at least +2 and the quadrant is Weakening. Bottoming / Turning when the 10-day min z is at most -2 and the quadrant is Improving. Stretched High when z is at least 2. Stretched Low when z is at most -2. Fresh Turn when the last histogram sign change is within 7 trading days. Mid-Move otherwise. Direction comes from the histogram sign.
- Universes: Macro and Sector ETFs (49 symbols) and Key Ratios (16 ratios), listed in indicators/momentum_scanner.py.

Data: Yahoo adjusted closes.

Match: on the 2026-12-10 close, 48 of 49 ETF rows match on every field (99.85% of fields) and 15 of 16 ratio rows match (95.19% of fields). The differing ratio row, RTY/NDX, was the one row the live page had already updated with the 2026-12-11 intraday index level.

Gap: the Nasdaq-100 and watchlist universes on the live page are edited by the account owner, so they are account data and are not replicated.

## CTA / Managed Futures ETF Positioning

What it is: trend-follower positioning read from the daily holdings of seven managed futures ETFs, split into replicators (DBMF, HFMF, RSST) and direct trend funds (AHLT, ASMF, CTA, KMLM).

Formula and parameters:
- Each futures leg is mapped to an asset root (for example ZN, 6E, CL) from its contract description. DBMF maps by ticker prefix because its holdings page mislabels some contracts.
- Position = sum of signed futures notional for the root / fund net assets x 100.
- HFMF positions are multiplied by 0.5 (vol scale), as on the live page.
- RSST holds a 100% US equity stack. Its S&P 500 ETF and ES futures are netted against 100% of NAV, so ES shows only the trend sleeve's tilt.
- DBMF weights are whole percent on the source page. A weight beyond 300% of NAV is a source error and is rebuilt as units x the Yahoo close of the matching FX rate or future, rounded to a whole percent.
- Divergences compare the replicator average with the direct trend average for each root.
- History: each build appends to data/cta_history.csv. KMLM, AHLT and CTA publish dated file URLs, so missing past sessions are backfilled for them.

Data, all free and keyless:
- DBMF: https://stockanalysis.com/etf/dbmf/holdings/ and the AUM on https://stockanalysis.com/etf/dbmf/.
- HFMF: https://unlimitedetfs.com/wp-content/uploads/data/TidalFG_Holdings_HFMF.csv.
- RSST: https://static.returnstackedetfs.com/data/TidalFG_Holdings_RSST.csv.
- AHLT: https://americanbeaconfunds.com/downloads/holdings/MMDDYYYY_AHLT_Holdings.csv.
- ASMF: https://www.virtus.com/assets/files/7zm/positions_asmf.xls.
- CTA: https://www.simplify.us/sites/default/files/excel_holdings/YYYY_MM_DD_Simplify_Portfolio_EOD_Tracker.xlsx.
- KMLM: https://kraneshares.com/csv/MM_DD_YYYY_kmlm_holdings.csv.

Match: current positions match on 152 of 152 fund and asset pairs, and every fund's net assets match the page. The page's stored history matches on 323 of 349 points that both sides hold. Most of the differing points are AHLT on 2026-12-08, where every page value is 4.5 times the value implied by that day's AHLT file.

Gaps: the live page writes its headline and bullet commentary with Google Gemini, which needs a paid API key, so this replica shows the computed tables and charts without commentary. The page's 1D to 10D deltas use the dates in its own stored history, which has gaps, so the replica computes deltas from its own history file instead.
