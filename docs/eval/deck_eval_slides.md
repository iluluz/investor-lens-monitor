# Evaluation slides for the deck

For: Christella and Ninon (deck), and whoever presents the evaluation | From: lulu | 2026-12-08 (numbers after the 12-08 rescore)

Four slides, about 3 minutes. Charts are in `docs/eval/figures/` (PNG, 200 dpi); rebuild them with `python -m src.eval.deck_figures`. Full numbers are in `docs/eval_summary.md`.

## Slide 1. Does Claude's judgement carry information?

**Chart:** `ic_within_sector.png`

**Title:** Claude's judgement lifts the signal from 0.11 to about 0.20

**Say:**
- We scored all 24 stocks on 5 dates, 4 weeks apart, July to October 2026. That is after the model's training cutoff, and every input is cut at the scoring date.
- The measure is the rank correlation between the score and the next 4 weeks' return, within each sector.
- The three lenses reach 0.18 to 0.21. The formula alone, with no Claude judgement, reaches 0.11.
- Be honest about two things:
  - it is not statistically significant (5 periods);
  - plain low volatility does about as well, because these frameworks favour steady, high-quality companies.

## Slide 2. Do the tiers mean something?

**Chart:** `tier_returns.png`

**Title:** Munger and Duan tiers are in order: fit > watch > does not fit

**Say:**
- "Fits the framework" companies beat the average of the 24 stocks by 3.7% (Munger) and 2.7% (Duan) over the next 4 weeks. "Does not fit" companies lagged it by 3 to 4%. For Duan, the clear gap is between "does not fit" and the other two tiers.
- Buffett is the exception, by design: 30% of his lens is valuation, which says nothing about the next 4 weeks. Its "fits" tier has only 8 cases.
- We show tiers, not a 1-to-24 ranking. Scores near each other are within noise, and a tier changes only when the score crosses a boundary by 0.25 (about 0.6 changes a week across the whole board, simulated).

## Slide 3. What does the knowledge base add?

**Chart:** `cards_effect.png`

**Title:** The principle cards make scores more faithful to the framework, not more profitable

**Say:**
- Jack tested the cards on their own. He scored the same companies with and without them in two opposite markets: 2022-23, when value stocks did well, and 2025-26, when cyclical and speculative stocks led. Inputs were anonymised.
- Returns: no difference in either period (left panel shows 2025-26).
- Scores: a consistent shift in each investor's direction, in both periods (right panel). With cards:
  - moat falls for commodity businesses such as uranium and memory chips;
  - management rises for strong capital allocators such as NVIDIA, TSMC and Moody's;
  - "too hard" vetoes rise by about 60%.
  - For moat and management, this shift is 2 to 5 times the model's own run-to-run noise.
- When asked to state how each card applies, the model's stances matched its score changes (correlation +0.61 for management). Every judgement cites a card or a dated source passage, so a reader can trace it to the investor's own words.

## Slide 4. The return link depends on the market, not on us

**No chart.** A table works best:

| | Jack: 2022-23 | Jack: 2025-26 | Ours: Jul to Oct 2026 |
|---|---|---|---|
| Market | Value did well | Cyclical, speculative led | Steady quality did well |
| Horizon | 3 to 6 months | 3 to 6 months | 4 weeks |
| Framework IC | about +0.05 | about −0.05 | +0.18 to +0.21 (within sector) |
| Cards change it? | No | No | (not tested; cards always on) |

**Say:**
- The same framework had a positive link to returns in one period and a negative one in another. Even the purely mechanical valuation score flipped sign.
- In both of Jack's periods, "fits the framework" companies trailed "does not fit" over 6 months. Our positive 4-week result is one 5-month window. We do not claim a lasting edge.
- That is expected: these investors never tried to win the next quarter. What the product reliably delivers:
  - tiers faithful to each investor's framework;
  - a reason for every tier, traceable to the investor's words;
  - a daily alert when something material changes.

## Likely questions

| Question | Short answer |
|---|---|
| Is this a trading signal? | No. It is a monitor of fit with three public frameworks. Across three test periods the link to returns changed sign, so we do not sell it as one. |
| Could the model know the future? | All 5 dates are after its training cutoff (we probed it). Every input, including news and cards, is cut at the scoring date. |
| Why are the three lenses so similar? | They share six subscores and differ mainly in weights (rank correlation 0.91 to 0.99). Lens-specific subscores are future work. |
| Does Claude make things up? | An automatic audit checks every result: 0 invented card ids, 0 misquoted principles. |
