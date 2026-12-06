# Product layer: daily report + Streamlit app

Reads only the `scores` / `ranking` tables and the market Parquet files in `data/market/`. It never calls the scoring agents.

## Setup
Everything is in `requirements.txt` (streamlit, duckdb, pyarrow, anthropic, python-dotenv, pyyaml).
The chatbot page also needs `ANTHROPIC_API_KEY` in `.env`; `CHAT_MODEL` is optional (default `claude-sonnet-5-5`).

## Run (from the repo root)
| What | Command | Output |
|---|---|---|
| Mock scores + ranking (until real scores exist) | `python scripts/make_fixture.py` | `data/mock/scores.parquet`, `data/mock/ranking.parquet` (gitignored) |
| Daily report | `python -m src.report.daily_report [--date YYYY-MM-DD] [--source real]` | `reports/YYYY-MM-DD.md` |
| App | `streamlit run app/Home.py` | Pages: Today, Ticker, Investors, Daily report, Ask |

## Mock vs real scores
`SOURCE` in `src/report/tables.py` (or the env var `LENS_SOURCE=real`) switches between:
- `mock`: `data/mock/*.parquet` from the script above;
- `real`: `data/market/scores.parquet` (lulu's `scores` table) and `data/market/ranking.parquet` (Ninon's ranking). If the ranking file is missing, the ranking is computed from the scores with the same rule.

When several scoring runs exist for one ticker/date/investor, the product shows one: not abstained, `mode = live`, real knowledge base over `stub`, most recently stored.

## Ranking rule
Per date, each investor's score is z-scored across the 24 tickers; `composite` = mean of the available z-scores; `rank_overall` 1 = strongest; `disagreement` = max minus min of the z-scores. Raw scores (-100..100) and reasoning come from `scores`.

## Chatbot
Claude at inference only, with two tools:
- `run_sql`: one read-only DuckDB SELECT over the loaded tables;
- `search_kb`: `src.kb.search` if present, else Jack's vector DB (`src.kb`), else keyword search over `knowledge_base/cards/*.yaml`.

It answers only from tool results and gives no buy/sell advice. Every page and report carries the project disclaimer.
