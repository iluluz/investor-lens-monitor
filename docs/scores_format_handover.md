# `scores` table: new format for value_lens results (please confirm)

For: Ninon, Christella | From: lulu | 2026-12-06

## What changes, in one paragraph

Real scores replace the mock ones. Each lens now gives a **score from 1.0 to 5.0** and a **tier**: `fit` (fits the framework), `watch` (worth watching) or `no` (does not fit). The key and every column the app reads today stay, so the app runs on real scores without code changes. We propose that the product **shows tiers instead of a 1-to-24 ranking**, and that the daily alert is a **tier change**.

## Why tiers, not a ranking

- **Ties are common.** Each lens score is a weighted mean of six 1-to-5 subscores, so there are few distinct values. On 2026-12-04, the 24 companies had only 13 to 16 distinct scores per lens.
- **Small gaps are noise.** The same input, scored 3 times, gives lens scores up to 0.3 apart. Ranks 5 and 8 can swap from one run to the next.
- **The frameworks give verdicts, not ranks.** Inside or outside the circle of competence; a good business or not; a margin of safety or not.

## Tier rules

| Tier | Rule |
|---|---|
| `fit` | Score ≥ 3.75 and no veto. Buffett lens: also needs valuation > 2 (a margin of safety). |
| `watch` | Score 3.0 to 3.75, or a Buffett score high enough but valuation ≤ 2. |
| `no` | Score < 3.0, or a blocking veto (the score is then null). |

- Each company is scored 3 times a day and the subscores are averaged.
- A company changes tier only when its score passes the boundary by 0.25. This keeps tier changes to about 1 a week across all 24 companies and 3 lenses.
- The thresholds and the buffer come from our backtest and a noise simulation (see `docs/tier_display_proposal.md`, in Chinese).

## Columns

The key is unchanged: one row per `ticker` × `date` × `investor` (plus `model`, `mode`, `kb_version`).

**Columns the app reads today (kept; some have a new meaning):**

| Column | Type | Content now |
|---|---|---|
| `ticker`, `date`, `investor` | text | Unchanged. `investor` is `buffett` / `munger` / `duan`. |
| `score` | float | **1.0 to 5.0**, one decimal (mean of 3 runs). Null on a blocking veto. The app already detects this scale (`lens5`). |
| `reasoning` | text | The lens's conclusion, 2 to 4 sentences. |
| `key_points` | JSON list | One line per subscore, e.g. `"Moat 4/5: operating margin 61%, ROE above 40% in every year…"`. |
| `risks` | JSON list | Failure paths, e.g. `"Regulation cuts fees (likelihood medium, bearable loss)"`. |
| `cited_chunk_ids` | JSON list | Knowledge-base card ids, e.g. `["mg-407133b5", "bf-fdd69feb"]`. |
| `cited_data_fields` | JSON list | Always empty: the numbers are quoted in `key_points` instead. |
| `stance`, `confidence` | text, float | Null. Use `tier` instead. Each subscore's confidence is in `subscore_detail`. |
| `model`, `mode`, `kb_version`, `prompt_key`, `abstained`, `source`, `as_of`, `ingested_at` | | Unchanged, except `mode`: `live` for daily runs, `backtest` for the 5 backtest dates. Not `blind`: company names are shown in both. `source` = `value_lens`. |

**New columns:**

| Column | Type | Example (V, 2026-12-04, Munger lens) | Meaning |
|---|---|---|---|
| `tier` | text | `fit` | `fit` / `watch` / `no` |
| `prev_tier` | text | `fit` | Tier at the previous run; null the first time |
| `tier_changed` | bool | `false` | True when the tier moved: use this for alerts |
| `vetoes` | JSON list | `[]` | Rules triggered, e.g. `["Outside the circle of competence"]` |
| `moat`, `management`, `financials`, `valuation`, `risk`, `understandability` | float | `4.0`, `4.0`, `5.0`, `1.0`, `4.0`, `4.0` | The six subscores (mean of 3 runs), the same for all three lenses |
| `subscore_detail` | JSON object | `{"moat": {"score": 4.0, "evidence": "…", "cards": ["mg-407133b5"], "confidence": "medium"}, …}` | Full evidence per subscore, for an expandable panel |
| `missing_inputs` | JSON list | `["eps_growth_yoy not available", …]` | Data the model did not have |
| `runs` | int | `3` | Runs averaged |
| `score_spread` | float | `0.1` | Largest gap in lens score between the 3 runs (lower = steadier) |

Text comes from the run whose score is closest to the mean, so sentences from different runs are never mixed.

## What we ask the app to change

1. **Home page:** replace the ranking table and `rank_change` with three groups per lens (`fit` / `watch` / `no`), sorted A to Z within each group. Keep the score next to each ticker.
2. **Alerts:** show rows where `tier_changed` is true, e.g. "MU, Munger lens: watch → fit (3.9 → 4.1)".
3. **Ranking file:** `data/market/ranking.parquet` is no longer needed for display. If the deck needs one number per company, use the count of lenses in `fit`.
4. **Ticker page:** add `tier`, `vetoes` and the six subscores; `subscore_detail` can go in an expander.

## Timing

- **By Monday 12/7:** real scores in this format in `data/market/scores.parquet`. That covers 2026-12-04, plus 5 backtest dates (2026-07-03 to 2026-10-23) with `mode = backtest`.
- **Eval numbers for the deck:** I will send a short table next.

## Please confirm

1. Tiers instead of a ranking on the Home page. (Ninon, Christella)
2. The column list above. (Christella)
