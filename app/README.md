# Product layer: daily report + Streamlit app

Reads only the `scores` table (value_lens results, `docs/scores_format_handover.md`) and the market Parquet files in `data/market/`. It never calls the scoring agents. It shows **tiers, not a ranking**: each lens puts every company in Fit / Watch / No.

## Setup
Everything is in `requirements.txt` (streamlit, duckdb, pyarrow, anthropic, python-dotenv, pyyaml). The report alone needs only pandas, pyarrow and pyyaml.
The chatbot page also needs `ANTHROPIC_API_KEY` in `.env`; `CHAT_MODEL` is optional (default `claude-sonnet-5-5`).

## Run (from the repo root)
| What | Command | Output |
|---|---|---|
| Mock scores in the value_lens format (testing without real scores) | `python scripts/make_fixture.py [--days 20] [--backtest 5]` | `data/mock/scores.parquet` (gitignored) |
| Daily report | `python -m src.report.daily_report [--date YYYY-MM-DD] [--source real\|mock]` | `reports/YYYY-MM-DD.md` (real); `reports/mock/YYYY-MM-DD.md` (mock, gitignored). A re-run that changes only the "generated" time leaves the file alone |
| App | `streamlit run app/Home.py` | Pages: Today, Ticker, Investors, Daily report, Ask. `.streamlit/config.toml` serves it on localhost only |

## Mock vs real scores
Automatic: `real` (`data/market/scores.parquet`, written by lulu's `daily-score` workflow) when that file exists, otherwise `mock` (`data/mock/scores.parquet` from the script above). `LENS_SOURCE=real|mock` overrides. Dates come from the scores; no ranking file is needed. Backtest dates (`mode = backtest`) are shown and labelled as such.

Following the data contract, the product reads ONE `kb_version`: the newest real knowledge-base version, or `stub` if none exists yet (override with `LENS_KB_VERSION`). Within it, per ticker/date/investor it keeps one row: not abstained, `live` over any other mode (`backtest`, `blind`, ...), most recently stored.

**Vetoes and flags:** an entry in `vetoes` is a blocking **veto** only when that lens's score is null; otherwise it is a **flag** and the score stays (e.g. the Buffett lens's "no margin of safety"). Every page and the report use this rule (`tables.veto_split`).

## What each page shows
- **Today (Home):** "Tier changes" from `tier_changed`, grouped by lens ("FSLR watch → no (flag: …)"); a tier board per lens (Fit / Watch / No, A to Z, score next to each ticker, ↑/↓ for a tier change); "Where the lenses disagree" = Fit for one lens and No for another; one number per company = lenses in Fit (grid and table).
- **Ticker:** per lens the stored tier (never recomputed), score, previous tier, a veto (warning, no score) or flag (info, score kept), and a one-line note when the change buffer or the Buffett margin-of-safety rule explains the tier (e.g. "Held in Watch by the 0.25 buffer (moves to Fit at 4.0)"); `key_points` once above the six subscores when every lens has the same list, else under each conclusion; a subscore-detail expander (evidence, cited cards with source links, confidence); failure paths; missing inputs; stability (runs, score spread); score and tier history; news and filings.
- **Investors:** tier lists per lens, "Vetoes (no score)" and "Flags (score kept)"; agreement = share of companies two lenses put in the same tier; Fit for only one lens.
- **Daily report:** the saved report for a date, or one rendered from current data.
- **Report:** tier changes first (grouped by lens, "None." when empty), then the tier board, disagreements with each lens's conclusion, veto or flag and cited cards, companies by lenses in Fit, market context, headlines and filings. A date with fewer companies than the universe is flagged as incomplete.

Tiers and their thresholds come from lulu's `src/agents/tiers.py` (Fit ≥ 3.75 and no veto, Buffett also valuation > 2; Watch 3.0 to 3.75; change buffer 0.25); the product only displays the stored tier and explains a held tier with numbers built from `TIER_FIT`, `TIER_WATCH` and `TIER_BUFFER`. A null score (blocking veto) shows as "veto / no score". Lenses are always labelled "Buffett lens (AI simulation)" etc., never as the person. Tickers are normalised to the contract form (`BRK.B` -> `BRK-B`); a scored ticker missing from `data/universe.csv` gets sector `Other`. Chart colours follow the dataviz method: tiers use one validated blue ramp (darker = closer to Fit; flipped on the dark theme), lenses fixed categorical colours, both checked for colour-blind separation and contrast.

## No look-ahead
News is filtered by `as_of` (when it became public), filings by their `as_of` acceptance date, prices and macro tables by `date` (their `as_of` equals `date`). Knowledge-base cards are never newer than the scoring date; Buffett's own cards also never after 2025-12-31, by card author (any lens), and undated cards are skipped when a date limit applies.

## Chatbot
Claude at inference only, with two tools:
- `run_sql`: exactly one SELECT (DuckDB's parser checks it) over in-memory copies of the tables. File and network access is switched off and locked after loading, so no query can read `.env` or any file. Demo-safe: a derived `returns` view (`ticker, date, ret_1d, index_100`) instead of raw prices, and `news` without the summary column. The system prompt explains the tier columns (`tier`, `prev_tier`, `tier_changed`, `vetoes`, the six subscores, `subscore_detail` as JSON, `missing_inputs`, `runs`, `score_spread`, `mode`);
- `search_kb`: `src.kb.search` if present, else Jack's vector DB (`src.kb`), else keyword search over `knowledge_base/cards/*.yaml`.

Without `ANTHROPIC_API_KEY`, or after a failed API call, the Ask page switches to "No AI right now: direct lookups": four fixed read-only SQL questions for the selected date (tier changes by lens with reasons; Fit for all three / two lenses; vetoes vs flags; Fit-vs-No disagreements) and a keyword search of the principle cards (English terms are matched to the Chinese card text through a small glossary; the lens's own investor's cards first). Every result is labelled "Direct lookup, not an AI answer". `run_sql` reports an empty result as "(0 rows)".

Tool errors go back to the model as `is_error` results. Refusals (with server-side fallback on Sonnet/Opus 5.5) and the 4,000-token output limit are reported in the chat instead of failing silently. It answers only from tool results and gives no buy/sell advice. Every page (including the no-data and no-key screens) and every report carries the project disclaimer; the Ticker page shows cumulative return %, not raw prices.
