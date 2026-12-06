# Data contract (PM group ↔ ME group)

The code version is `src/common/schema.py`; this page explains it. Change the schema only by PR, with one person from each group approving.

## Rules for every table

| Field | Rule |
|---|---|
| `ticker` | Upper case exactly as in `data/universe.csv` (`BRK-B`, not `BRK.B`) |
| `date` | The event's own date, `YYYY-MM-DD` (trading day, period end, filing day) |
| `as_of` | When the information became public. Backtests and history scoring may only use rows with `as_of <=` the scoring date |
| `source` | Where the row came from (`tiingo`, `finnhub`, `sec_xbrl`, ...) |
| `ingested_at` | UTC time we stored it; added automatically by `store.append` |

- Storage: `data/market/<table>.parquet`, append-only. The table key decides duplicates; the first stored row wins, so re-running a job is always safe.
- Write through `src.common.store.append(table, df)`; it checks columns and keys.
- DuckDB is only a query layer over the Parquet files and is never committed: `duckdb.sql("select * from 'data/market/prices.parquet'")`.
- Workflows: every workflow that commits data uses `concurrency: group: data-writer`, so only one writer runs at a time.

## Tables

| Table | Owner | Key | Main columns |
|---|---|---|---|
| `prices` | PM | ticker, date, source | open, high, low, close, adj_close, volume |
| `news` | PM | news_id, ticker | date, published_at, headline, summary, url, publisher |
| `cik_map` | ME (lulu) | ticker | cik, sec_name |
| `filings` | ME (lulu) | ticker, accession | form, date, report_date, as_of (SEC acceptance time), items, url |
| `fundamentals` | ME (lulu) | ticker, taxonomy, concept, unit, period_start, date, accession | metric, value, fy, fp, form, as_of (filed) |
| `events` | ME (lulu) | ticker, date, event_type, source | detail (earnings release = 8-K item 2.02) |
| `macro_treasury` | ME (lulu) | date, tenor | yield_pct |
| `macro_eia_nuclear` | ME (lulu) | date | capacity_mw, outage_mw, percent_outage |
| `holdings_13f` | ME (lulu) | accession, cusip, put_call | filer, form, date (period), as_of (filed), issuer, shares, value_usd, ticker |

`prices` and `news` are the PM group's proposal to confirm: if you need other columns, add them in `schema.py` by PR.

## What is not committed

Raw vendor responses, news full text beyond headline/summary/url, investor texts, vector DB files and `.duckdb` stay local (see `.gitignore`). SEC, Treasury and EIA data are public and may be committed.
