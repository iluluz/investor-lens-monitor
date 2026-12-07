# Evaluation summary: investor-lens scores

For: the team and the deck | From: lulu | 2026-12-07

## Headline

- **Claude's qualitative judgement adds information.** Within each sector, the lens scores relate to the next 4 weeks' returns about twice as well as the formula alone (IC about 0.21 vs 0.11).
- **The signal comes from the judgement-heavy subscores:** risk, moat and management. Valuation adds almost nothing over 4 weeks.
- **The lenses lean towards steady, high-quality companies.** Low volatility explains much of the return link, which fits these investors' style. With only 5 periods, this is directional evidence, not proof of excess returns.
- **The daily monitor reads the news.**
  - Each run sees the last 90 days of 8-K events and the last 30 days of headlines that name the company.
  - Example, 2026-12-04: NVIDIA delayed its quarterly report during a probe of its CEO. The management subscore fell to 2, so the Duan lens now gives NVDA no score (the *benfen* veto).
- **The output can be trusted operationally:**
  - every result is checked against its inputs: 0 invented card ids, 0 misquoted principles;
  - scoring with 3 runs keeps tier changes to about 1 a week.

## Setup

- **Universe:** 24 US stocks in 3 sectors (chips, finance, nuclear and new energy).
- **Dates:** 5 scoring dates, 4 weeks apart: 2026-07-03, 07-31, 08-28, 09-25, 10-23. Each forward return covers a separate period.
- **Model:** `claude-haiku-5-5`, inference only, nothing trained on its outputs. Each company is scored 3 times and the subscores are averaged.
- **Knowledge base:** `kb-2026-12-06-f932a330`, 262 principle cards.
- **Inputs per company:** a profile (revenue mix), 5 years of financials, code-computed financial and valuation scores, a management record (capital allocation, 8-K items, insider trades), principle cards, and recent events (8-K filings and news headlines).
- **No look-ahead:**
  - every input is cut at the scoring date: prices, filings, insider trades, news, cards (by their date);
  - all 5 dates are after the model's training cutoff (checked with a probe).
- **Measure:** Spearman rank correlation (IC) between the score and the next 4 weeks' excess return.
  - *All 24* compares against the mean of all 24 stocks.
  - *Within sector* compares each stock against its own sector's mean. This removes sector bets (finance outperformed in this window).
- **Cost:** about $0.0025 per call, so $0.18 a day for 24 companies × 3 runs. All backtests together cost about $2.

## 1. Return signal (IC, 4 weeks)

| Signal | All 24 | Within sector |
|---|---|---|
| **Munger lens** | **0.32** | **0.23** |
| **Duan lens** | **0.32** | **0.22** |
| **Buffett lens** | **0.26** | **0.19** |
| Formula only (financials + valuation; qualitative subscores held at 3) | 0.17 – 0.20 | 0.11 – 0.12 |
| First agents (placeholder cards, score −100..+100) | 0.13 – 0.25 | 0.02 – 0.11 |
| Momentum, 12-1 months | −0.17 | −0.10 |
| Momentum, 3 months | 0.02 | −0.06 |
| Low volatility (60 days) | 0.38 | 0.31 |

- **t-statistics:** within sector, t is 1.2 to 1.5 for the three lenses, so the results are not statistically significant. Over all 24, t is 2.7 to 3.9.
- **Low volatility:** across dates, the lens scores have a rank correlation of 0.45 to 0.60 with low volatility. Removing low volatility leaves a within-sector IC of 0.06 to 0.10.

**By subscore (within sector):**

| Subscore | Scored by | IC |
|---|---|---|
| Risk | Claude | 0.31 |
| Moat | Claude | 0.25 |
| Management | Claude | 0.23 |
| Understandability | Claude | 0.13 |
| Financials | code | 0.11 |
| Valuation | code | 0.08 |

## 2. Tiers and returns

Mean 4-week excess return by tier. Tiers are recomputed date by date with the 0.25 change buffer; n = company-dates.

| Lens | Fits the framework | Worth watching | Does not fit |
|---|---|---|---|
| Munger | **+3.6%** (n 20) | +1.9% (n 50) | −3.3% (n 50) |
| Duan | **+3.8%** (n 15) | +2.5% (n 57) | −4.1% (n 48) |
| Buffett | −1.1% (n 5) | +3.0% (n 39) | −1.4% (n 76) |

- For Munger and Duan the tiers are in order: fit > watch > does not fit.
- The Buffett lens puts 30% weight on valuation, which has no 4-week signal. That is in keeping with Buffett's long horizon. Its "fits" tier has only 5 observations.

## 3. News and events: with and without

The same 5 dates × 24 companies × 3 runs were scored again with recent events added to the input.

| | Without events | With events (live) |
|---|---|---|
| Within-sector IC: Munger / Duan / Buffett | 0.23 / 0.24 / 0.20 | 0.23 / 0.22 / 0.19 |
| Conclusions that cite a dated news item | 0% | 21% |

- **Returns:** no better and no worse; the differences are within noise.
- **What changes:** the reasoning now refers to what happened, e.g. "news of 2026-10-21 reports the CFO fighting China curbs". Material events can now move a score; the NVDA governance case is the clearest.
- **Filtering:** Finnhub tags many articles with tickers they are not about.
  - We keep only headlines that name the company.
  - We drop price moves, ratings, price targets and stock picks.
  - The prompt tells the model that headlines are press reports, not facts.

## 4. Investor style

**Do the lenses favour what the investors actually hold?** We used the 13F filings as of 2026-09-30, limited to our 24 stocks:
- Berkshire Hathaway: AXP, BAC, CB, MCO.
- Duan's H&H International: BRK-B, CRDO, NVDA.

AUC is the chance that a held company scores above a company not held; 0.5 means no relation.

| Lens | Formula only | First agents | Lens scores now |
|---|---|---|---|
| Buffett (Berkshire holdings) | 0.54 | 0.71 | **0.66** |
| Munger (Berkshire + Daily Journal) | 0.63 | 0.56 | **0.74** |
| Duan (H&H holdings) | 0.63 | 0.56 | 0.58 |

- The Buffett and Munger lenses rank their investors' holdings well.
- The Duan lens does not, because Duan holds fast-growing tech (NVDA, CRDO) that the lens marks as hard to understand.
- **Caveats:** only 3 or 4 holdings per investor are in our universe, and the model may know these holdings.

**Limitation: the three lenses are similar.** Across dates, the rank correlation between lenses is 0.91 (Buffett vs Munger or Duan) and 0.98 (Munger vs Duan). The first agents were 0.48 to 0.78. The lenses share the same six subscores and their weights differ only a little. Lens-specific weights or subscores are future work.

## 5. Stability and reliability

| Check | Result |
|---|---|
| Same input scored 3 times | Lens scores within 0.3; typical spread 0.1 (sd 0.10 for one run, 0.06 for the mean of 3) |
| Tier changes per week | About 1 across 24 companies × 3 lenses, simulated with daily runs, mean of 3 and a 0.25 buffer. One run and a 0.1 buffer would give about 13. |
| Failed or refused calls | 0 in about 880 calls |
| Automatic output audit (2026-12-04) | Numbers not found in the input: 10, all weights or unit conversions (e.g. equity/assets 0.58 written as 58%). Quotes not in the cards: 0. Invented card ids: 0. Treasury-rule violations: 0. |
| Daily pipeline | Three GitHub Actions workflows run every weekday: SEC and macro data, then prices and news, then scoring and the report. All three were tested end to end on 2026-12-07. |

## Limitations

- **Small sample.** 5 periods of 4 weeks in one market regime, and within-sector t < 2. The scores change little between dates, so this mostly tests one quality ranking over 5 months.
- **Overlap with low volatility.** Much of the return link is shared with a plain low-volatility ranking.
- **13F style check.** Only a few holdings per investor are in our universe, and the model may already know them.
- **Lens diversity.** The three lenses rank companies almost the same way.
- **Headlines.** Opinion headlines can still nudge a subscore.
- **Not investment advice.** The lenses are AI simulations of public frameworks, not the investors' views.

## Reproduce

| What | Command | Billed |
|---|---|---|
| Sampled backtest (IC, tier returns) | `python -m src.eval.sample_backtest report` | Yes for `run`; `report` only reads stored scores |
| Versions, 13F style, price benchmarks, low-volatility check | `python -m src.eval.version_compare` (also writes `docs/eval/version_compare.csv`) | No |
| Thresholds and buffer | `python -m src.eval.tier_calibration` | No |
| Output audit | Run inside `python -m src.run_daily` | No |
| Recent events for one company and date | `python -m src.features.recent_events NVDA 2026-12-04` | No |
