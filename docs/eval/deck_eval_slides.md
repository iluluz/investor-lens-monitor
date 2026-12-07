# Evaluation slides for the deck

For: Christella and Ninon (deck), and whoever presents the evaluation | From: lulu | 2026-12-07

Four slides, about 3 minutes. Charts are in `docs/eval/figures/` (PNG, 200 dpi); rebuild them with `python -m src.eval.deck_figures`. Full numbers are in `docs/eval_summary.md`.

## Slide 1. Does Claude's judgement carry information?

**Chart:** `ic_within_sector.png`

**Title:** Claude's judgement doubles the formula's signal

**Say:**
- We scored all 24 stocks on 5 dates, 4 weeks apart, July to October 2026. That is after the model's training cutoff, and every input is cut at the scoring date.
- The measure is the rank correlation between the score and the next 4 weeks' return, within each sector.
- The three lenses reach 0.19 to 0.23. The formula alone, with no Claude judgement, reaches 0.11.
- Be honest about two things:
  - it is not statistically significant (5 periods);
  - plain low volatility does about as well, because these frameworks favour steady, high-quality companies.

## Slide 2. Do the tiers mean something?

**Chart:** `tier_returns.png`

**Title:** Munger and Duan tiers are in order: fit > watch > does not fit

**Say:**
- "Fits the framework" companies beat their sector by 3.6% (Munger) and 3.8% (Duan) over the next 4 weeks. "Does not fit" companies lagged by 3 to 4%.
- Buffett is the exception, by design: 30% of his lens is valuation, which says nothing about the next 4 weeks. Its "fits" tier has only 5 cases.
- We show tiers, not a 1-to-24 ranking. Scores near each other are within noise, and a tier changes only when the score crosses a boundary by 0.25 (about one change a week across the whole board).

## Slide 3. What does the knowledge base add?

**Chart:** `cards_effect.png`

**Title:** The principle cards make scores more faithful to the framework, not more profitable

**Say:**
- Jack tested the cards on their own. He scored the same companies with and without them: 7 dates in 2025 to 2026, anonymised inputs.
- Returns: no difference (left panel).
- Scores: a consistent shift in each investor's direction (right panel). With cards:
  - moat falls for commodity businesses such as uranium and memory chips;
  - management rises for strong capital allocators such as NVIDIA, TSMC and Moody's;
  - "too hard" vetoes rise by about 60%.
  - For moat and management, this shift is 2 to 5 times the model's own run-to-run noise.
- Every judgement cites a card or a dated source passage, so a reader can trace it to the investor's own words.

## Slide 4. Two backtests, two signs: why both hold

**No chart.** A two-column table works best:

| | Jack's card test | Our backtest |
|---|---|---|
| Question | Do cards add to returns? | Does the whole scoring carry information? |
| Period | 2025-03 to 2026-08 | 2026-07 to 2026-10 |
| Horizon | 3 and 6 months | 4 weeks |
| Result | IC slightly negative, with or without cards | IC +0.19 to +0.23 |

**Say:**
- In 2025 to mid-2026 the market rewarded what these frameworks avoid: cyclical, loss-making and turnaround stocks. Even the purely mechanical valuation score had a negative IC then.
- In our window, steady quality companies did well.
- So the sign depends on the market regime. A value framework never promised to win every quarter.
- What the product reliably delivers:
  - tiers faithful to each investor's framework;
  - a reason for every tier;
  - a daily alert when something material changes.

## Likely questions

| Question | Short answer |
|---|---|
| Is this a trading signal? | No. It is a monitor of fit with three public frameworks. The return tests check that it is not noise, not that it beats the market. |
| Could the model know the future? | All 5 dates are after its training cutoff (we probed it). Every input, including news and cards, is cut at the scoring date. |
| Why are the three lenses so similar? | They share six subscores and differ mainly in weights (rank correlation 0.91 to 0.98). Lens-specific subscores are future work. |
| Does Claude make things up? | An automatic audit checks every result: 0 invented card ids, 0 misquoted principles. |
