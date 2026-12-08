# Evaluation summary: investor-lens scores

For: the team and the deck | From: lulu | 2026-12-08 (rescored with the news fix of 12-08)

## Headline

- **Claude's qualitative judgement adds information.** Within each sector, the lens scores relate to the next 4 weeks' returns better than the formula alone: IC 0.18 to 0.21 vs 0.11 to 0.12, about 1.6 to 1.9 times.
- **The signal comes from the judgement-heavy subscores:** risk, moat and management. Valuation adds almost nothing over 4 weeks.
- **The lenses lean towards steady, high-quality companies.** Low volatility explains much of the return link, which fits these investors' style. With only 5 periods, this is directional evidence, not proof of excess returns.
- **The daily monitor reads the news.**
  - Each run sees the last 90 days of 8-K events and late-filing notices, and the last 30 days of headlines that name the company. Governance and legal headlines stay for the whole 30 days.
  - Example, 2026-12-04: NVIDIA filed a late-filing notice for its quarterly report. In it, the company itself says senior management "failed to set an appropriate tone at the top" while the board investigates the CEO. The management subscore fell to 2, so the Duan lens gives NVDA no score (the *benfen* veto), and it stays that way on 12-07.
- **The knowledge base makes the scores more faithful to each framework, not more profitable.** Jack's separate tests (section 6) scored the same companies with and without the principle cards, in 2022-23 and 2025-26. In both periods the cards moved the scores in the framework's direction (lower moat for commodity businesses, more "too hard" vetoes), and the model's stated use of each card matched its scores. The return signal did not change in either period.
- **The output can be trusted operationally:**
  - every result is checked against its inputs: 0 invented card ids, 0 misquoted principles;
  - scoring with 3 runs and a 0.25 buffer keeps tier changes to about 0.6 a week (simulated).

## Setup

- **Universe:** 24 US stocks in 3 sectors (chips, finance, nuclear and new energy).
- **Dates:** 5 scoring dates, 4 weeks apart: 2026-07-03, 07-31, 08-28, 09-25, 10-23. Each forward return covers a separate period.
- **Model:** `claude-haiku-5-5`, inference only, nothing trained on its outputs. Each company is scored 3 times and the subscores are averaged.
- **Knowledge base:** 262 principle cards, plus about 33,000 dated raw-text passages used when no card is within distance 0.52 (Jack's route). On all 7 dates no card was further than that, so every prompt used cards only. Version `kb-2026-12-06-f932a330+raw32761-fdd509`.
- **Inputs per company:** a profile (revenue mix), 5 years of financials, code-computed financial and valuation scores, a management record (capital allocation, 8-K items, insider trades), principle cards, and recent events (8-K filings, late-filing notices with the company's stated reason, and news headlines).
- **No look-ahead:**
  - every input is cut at the scoring date: prices, filings, insider trades, news, cards (by their date);
  - all 5 dates are after the model's training cutoff (checked with a probe).
- **Measure:** Spearman rank correlation (IC) between the score and the next 4 weeks' excess return.
  - *All 24* compares against the mean of all 24 stocks.
  - *Within sector* compares each stock against its own sector's mean. This removes sector bets (finance outperformed in this window).
- **Cost:** about $0.0025 per call, so $0.18 a day for 24 companies × 3 runs. Model calls so far cost about $4 in all; about $3 of that is the current lens version (backtests and daily runs).

## 1. Return signal (IC, 4 weeks)

| Signal | All 24 | Within sector |
|---|---|---|
| **Munger lens** | **0.27** | **0.21** |
| **Duan lens** | **0.27** | **0.20** |
| **Buffett lens** | **0.26** | **0.18** |
| Formula only (financials + valuation; qualitative subscores held at 3) | 0.17 – 0.20 | 0.11 – 0.12 |
| First agents (placeholder cards, score −100..+100) | 0.13 – 0.25 | 0.02 – 0.11 |
| Momentum, 12-1 months | −0.17 | −0.10 |
| Momentum, 3 months | 0.02 | −0.06 |
| Low volatility (60 days) | 0.38 | 0.31 |

- **t-statistics:** within sector, t is 1.3 to 1.5 for the three lenses, so the results are not statistically significant. Over all 24, t is 2.6 to 3.1.
- **Low volatility:** across dates, the lens scores have a rank correlation of 0.44 to 0.58 with low volatility. Removing low volatility leaves a within-sector IC of 0.03 to 0.12.

**By subscore (within sector):**

| Subscore | Scored by | IC |
|---|---|---|
| Risk | Claude | 0.25 |
| Management | Claude | 0.23 |
| Moat | Claude | 0.22 |
| Understandability | Claude | 0.17 |
| Financials | code | 0.11 |
| Valuation | code | 0.08 |

## 2. Tiers and returns

Mean 4-week excess return by tier, against the average of all 24 stocks (not within sector). Tiers are recomputed date by date with the 0.25 change buffer; n = company-dates.

| Lens | Fits the framework | Worth watching | Does not fit |
|---|---|---|---|
| Munger | **+3.7%** (n 13) | +2.0% (n 57) | −3.3% (n 50) |
| Duan | **+2.7%** (n 18) | +2.4% (n 57) | −4.2% (n 45) |
| Buffett | +1.1% (n 8) | +2.8% (n 36) | −1.4% (n 76) |

- For Munger and Duan the tiers are in order: fit > watch > does not fit. For Duan, fit and watch are close; the clear gap is between those two and "does not fit".
- The Buffett lens puts 30% weight on valuation, which has no 4-week signal. That is in keeping with Buffett's long horizon. Its "fits" tier has only 8 observations.

## 3. News and events: three versions

The same 5 dates × 24 companies × 3 runs were scored three times:

| | No events | Events v1 (12-07) | Events v2 (live, 12-08) |
|---|---|---|---|
| What the model sees | none | 8-K filings; newest 10 headlines | v1, plus governance and legal headlines kept for 30 days and late-filing notices with the company's stated reason |
| Within-sector IC: Munger / Duan / Buffett | 0.23 / 0.24 / 0.20 | 0.23 / 0.22 / 0.19 | 0.21 / 0.20 / 0.18 |
| Results citing a dated news item or filing (any field) | 0% | 73% | 70% |

- **Returns:** no better and no worse; the differences are within noise.
- **What changes:** the reasoning now refers to what happened, e.g. "news of 2026-10-21 reports the CFO fighting China curbs". Material events can now move a score; the NVDA governance case is the clearest.
- **Why v2.** In v1, a heavily covered event could drop out of the input after one busy news day. On 2026-12-07, nine new NVIDIA headlines pushed out the 12-04 ones on the delayed 10-Q. The management score went back to 3, and the Duan tier flipped from "does not fit" to "watch" for no real reason. v2 keeps governance and legal headlines (probes, delayed filings, material weaknesses, lawsuits, fines, executive departures) for the full 30 days, up to 6. It also adds the late-filing notice itself (NT 10-Q / NT 10-K / NT 20-F), with the start of the company's own explanation. With v2, NVDA stays vetoed on 12-07.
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
| Buffett (Berkshire holdings) | 0.54 | 0.71 | **0.67** |
| Munger (Berkshire + Daily Journal) | 0.63 | 0.56 | **0.77** |
| Duan (H&H holdings) | 0.63 | 0.56 | 0.53 |

- The Buffett and Munger lenses rank their investors' holdings well.
- The Duan lens does not, because Duan holds fast-growing tech (NVDA, CRDO) that the lens marks as hard to understand.
- **Caveats:** only 3 or 4 holdings per investor are in our universe, and the model may know these holdings.

**Limitation: the three lenses are similar.** Across dates, the rank correlation between lenses is 0.91 to 0.92 (Buffett vs Munger or Duan) and 0.99 (Munger vs Duan). The first agents were 0.48 to 0.78. The lenses share the same six subscores and their weights differ only a little. Lens-specific weights or subscores are future work.

## 5. Stability and reliability

| Check | Result |
|---|---|
| Same input scored 3 times | Lens scores within 0.3; typical spread 0.1 (sd 0.10 for one run, 0.06 for the mean of 3) |
| Tier changes per week | About 0.6 across 24 companies × 3 lenses, simulated with daily runs, mean of 3 and a 0.25 buffer. One run and a 0.1 buffer would give about 13. |
| Failed or refused calls | 0 in about 1,500 calls |
| Automatic output audit (2026-12-04) | Numbers not found in the input: 3, all weights or unit conversions (e.g. equity/assets 0.26 written as 26%). Quotes not in the cards: 0. Invented card ids: 0. Treasury-rule violations: 0. |
| Daily pipeline | Three GitHub Actions workflows run every weekday: SEC and macro data, then prices and news, then scoring and the report. All three were tested end to end on 2026-12-07. GitHub skipped the first scheduled runs that night, so `daily-score` now also has its own schedule (23:30 and 01:30 UTC): it fetches the data itself, and stops before any model call when the date is already scored. |

## 6. What the knowledge base adds (Jack's card tests)

Jack tested the cards on their own, in three rounds over two market periods (code in `eval/`; full results in `docs/card_backtest_results.md`, in Chinese):

- **Setup:** the same companies, anonymised inputs (ratios and a generic business description; no name, ticker or date), `claude-sonnet-5-5`. Only the four qualitative subscores were scored by the model.
- **Rounds:**
  - v1, 2025-03 to 2026-08: 7 dates, with and without cards;
  - v2: 3 of those dates, adding code-detected company facts and asking the model to state how each card applies;
  - 2022-23: 8 dates, a period when value stocks did relatively well.
- **Cost:** about $18 in all.

**Returns: no measurable difference in either period.**

| Period | Qualitative IC without cards, 3 / 6 months | Effect of cards on IC, 3 / 6 months (95% intervals include 0) |
|---|---|---|
| 2025-26 (v1) | −0.065 / −0.036 | −0.002 / −0.025 |
| 2022-23 | +0.072 / +0.044 | −0.052 / −0.012 |

**Scores: a consistent shift towards each framework, in both periods.** On average each subscore moved about 0.2 points, and 25% to 30% of cells differed by a full point. For moat and management the shift is 2 to 5 times the model's own run-to-run noise.

| Change with cards (2025-26, v1) | Examples |
|---|---|
| Moat −0.17 on average | Largest cuts for commodity and cyclical businesses: LEU −0.86, CCJ −0.71, MU −0.57 |
| Management +0.14 on average | Largest rises for strong capital allocators: NVDA and TSM +0.71, MCO +0.64, JPM +0.57 |
| Vetoes up about 60% | Munger "outside the circle" 29 → 50; Duan "too hard / not *benfen*" 39 → 62 |

In 2022-23 the shift had the same direction: understandability −0.24 and moat −0.09.

**Traceable reasons.** In v2 the model stated, for every card, whether it applied and in which direction. Those stances matched the score changes; for management the correlation was +0.61. In a one-day comparison on 2026-12-04 (Opus 5.5), each result with cards cited 10.4 distinct cards, and neither group invented a quotation.

**Company facts matter as much as cards.** Code-detected facts, such as large buybacks at a high valuation or a big acquisition paid in stock, moved the scores as much as the cards did. Our daily scoring already gives the model a code-built management record (capital allocation, 8-K items, insider trades) of this kind.

**Why Jack's results and ours differ.** The tests ask different questions, and both results can stand:

| | Jack's card tests | Our backtest (sections 1 to 2) |
|---|---|---|
| Question | Do the cards add to returns? | Does the whole scoring carry information? |
| Periods | 2022-23 and 2025-03 to 2026-08 | 2026-07 to 2026-10 |
| Horizon | 3 and 6 months | 4 weeks |
| Inputs | Anonymised ratios | Real companies, profile, management record, news |
| Model | Sonnet 5.5 | Haiku 5.5, 3 runs |

- **The market regime decides the sign.** The same framework had a positive IC in 2022-23 and a negative one in 2025-26. In 2025-26 the market rewarded what these frameworks avoid: cyclical, loss-making and turnaround stocks (MU, LEU, OKLO, INTC). Even the code-only valuation score flipped, from +0.06 to −0.07 at 6 months. In our window, steady quality companies did well; plain low volatility had a within-sector IC of 0.31.
- **Tiers do not reliably outperform.** In both of Jack's periods, companies in "fits the framework" trailed those in "does not fit" over 6 months: by 6 to 9 points in 2022-23 and 16 to 20 points in 2025-26. Our 4-week result (fit above does not fit for Munger and Duan, section 2) is one 5-month window and should not be read as a lasting edge.
- **What this means for the product.** A value framework does not promise short-term outperformance. What the knowledge base reliably adds is fidelity to each investor's framework and a traceable reason for every score. That is the product's goal: a master-style tiering and daily monitor, not a stock-picking signal.

## Limitations

- **Small sample.** 5 periods of 4 weeks in one market regime, and within-sector t < 2. The scores change little between dates, so this mostly tests one quality ranking over 5 months.
- **Overlap with low volatility.** Much of the return link is shared with a plain low-volatility ranking.
- **13F style check.** Only a few holdings per investor are in our universe, and the model may already know them.
- **Lens diversity.** The three lenses rank companies almost the same way.
- **Headlines.** Opinion headlines can still nudge a subscore.
- **Card dates.** A card is dated by its earliest source, but its explanation can merge later material (33 of 268 cards draw on material from 2024 or later, per Jack). The team judged this minor because the cards state lasting principles, not facts about companies.
- **Regime dependence.** Jack's tests found a positive IC in 2022-23 and a negative one in 2025-26, and "fits" tiers trailing "does not fit" in both. The positive IC and tier order in our window should not be read as a lasting edge.
- **Not investment advice.** The lenses are AI simulations of public frameworks, not the investors' views.

## Reproduce

| What | Command | Billed |
|---|---|---|
| Sampled backtest (IC, tier returns) | `python -m src.eval.sample_backtest report` | Yes for `run`; `report` only reads stored scores |
| Versions, 13F style, price benchmarks, low-volatility check | `python -m src.eval.version_compare` (also writes `docs/eval/version_compare.csv`) | No |
| Thresholds and buffer | `python -m src.eval.tier_calibration` | No |
| Output audit | Run inside `python -m src.run_daily` | No |
| Recent events for one company and date | `python -m src.features.recent_events NVDA 2026-12-04` | No |
