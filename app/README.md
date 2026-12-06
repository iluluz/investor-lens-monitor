# Product layer: daily report + Streamlit app

Reads only the `scores` / `ranking` tables and the market Parquet files in `data/market/`. It never calls the scoring agents.

## Setup
Everything is in `requirements.txt` (streamlit, duckdb, pyarrow, anthropic, python-dotenv, pyyaml).
The chatbot page also needs `ANTHROPIC_API_KEY` in `.env`; `CHAT_MODEL` is optional (default `claude-sonnet-5-5`).

## Run (from the repo root)
| What | Command | Output |
|---|---|---|
| Mock scores + ranking (until real scores exist) | `python scripts/make_fixture.py` | `data/mock/scores.parquet`, `data/mock/ranking.parquet` (gitignored) |
| Daily report | `python -m src.report.daily_report [--date YYYY-MM-DD] [--source real]` | `reports/YYYY-MM-DD.md` (real scores); `reports/mock/YYYY-MM-DD.md` (mock, gitignored) |
| App | `streamlit run app/Home.py` | Pages: Today, Ticker, Investors, Daily report, Ask. `.streamlit/config.toml` serves it on localhost only |

## Mock vs real scores
`SOURCE` in `src/report/tables.py` (or the env var `LENS_SOURCE=real`) switches between:
- `mock`: `data/mock/*.parquet` from the script above;
- `real`: `data/market/scores.parquet` (lulu's `scores` table) and `data/market/ranking.parquet` (Ninon's ranking). If the ranking file is missing, the ranking is computed from the scores with the same rule.

Following the data contract, the product reads ONE `kb_version`: the newest real knowledge-base version, or `stub` if none exists yet (override with `LENS_KB_VERSION`). Within it, per ticker/date/investor it keeps one row: not abstained, `live` over `blind` (history is scored blind, daily runs live), most recently stored.

## Ranking rule
Per date, each investor's score is z-scored across the 24 tickers; `composite` = mean of the available z-scores (a null score, e.g. a value_lens veto, is not available and stays out); `rank_overall` 1 = strongest; `disagreement` = max minus min of the z-scores. Tickers are normalised to the contract form (`BRK.B` -> `BRK-B`); a scored ticker missing from `data/universe.csv` gets sector `Other`.

Raw scores and reasoning come from `scores`. Display is scale-agnostic: -100..+100 today, 1.0-5.0 once scoring follows `docs/value_lens.md` (detected from the data, or set `LENS_SCORE_SCALE=pm100|lens5`). A null score shows as "veto / no score". Lenses are always labelled "Buffett lens (AI simulation)" etc., never as the person.

## No look-ahead
News is filtered by `as_of` (when it became public), filings by their `as_of` acceptance date, prices and macro tables by `date` (their `as_of` equals `date`). Knowledge-base cards are never newer than the scoring date; Buffett's own cards also never after 2025-12-31, by card author (any lens), and undated cards are skipped when a date limit applies.

## Chatbot
Claude at inference only, with two tools:
- `run_sql`: exactly one SELECT (DuckDB's parser checks it) over in-memory copies of the tables. File and network access is switched off and locked after loading, so no query can read `.env` or any file. Demo-safe: a derived `returns` view (`ticker, date, ret_1d, index_100`) instead of raw prices, and `news` without the summary column;
- `search_kb`: `src.kb.search` if present, else Jack's vector DB (`src.kb`), else keyword search over `knowledge_base/cards/*.yaml`.

Tool errors go back to the model as `is_error` results. Refusals (with server-side fallback on Sonnet/Opus 5.5) and the 4,000-token output limit are reported in the chat instead of failing silently. It answers only from tool results and gives no buy/sell advice. Every page (including the no-data and no-key screens) and every report carries the project disclaimer; the Ticker page shows cumulative return %, not raw prices.
