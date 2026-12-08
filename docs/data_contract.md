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
| `filing_texts` | ME (lulu) | ticker, accession | form, date, as_of, text (Part III narrative of a late-filing notice, NT 10-Q / NT 10-K / NT 20-F; at most 4,000 characters), url |
| `fundamentals` | ME (lulu) | ticker, taxonomy, concept, unit, period_start, date, accession | metric, value, fy, fp, form, as_of (filed) |
| `events` | ME (lulu) | ticker, date, event_type, source | detail (earnings release = 8-K item 2.02) |
| `macro_treasury` | ME (lulu) | date, tenor | yield_pct |
| `macro_eia_nuclear` | ME (lulu) | date | capacity_mw, outage_mw, percent_outage |
| `macro_fx` | ME (lulu) | date, currency | per_usd (units of currency per 1 USD; Fed H.10 daily, from 2015). Used to convert TSM (TWD) and other foreign filers. |
| `bank_y9c` | ME (lulu) | rssd, date | name, ticker (JPM / BAC / GS, else empty), total_assets, loans, chargeoffs_ytd, recoveries_ytd (USD), cet1_std_pct, cet1_adv_pct. Every holding company with assets ≥ $100B is kept as the peer group. `as_of` = quarter end + 40 days (+45 for Q4). **Source zips are downloaded by hand** from the FFIEC NIC site into `data/raw/ffiec/` (the site blocks scripts); the job is skipped when none are there. |
| `scores` | ME (lulu) | ticker, date, investor, model, mode, kb_version | Format: `docs/scores_format_handover.md`. tier (`fit`/`watch`/`no`), score (1.0..5.0, null on a blocking veto), prev_tier, tier_changed, vetoes, reasoning, key_points, risks, cited_chunk_ids (card ids), six subscores, subscore_detail, missing_inputs, runs, score_spread, abstained, prompt_key. stance / confidence are null. `mode`: `live` (daily) or `backtest`. Written by `src/agents/export_scores.py`. **The frontend should filter on one `kb_version`.** |
| `holdings_13f` | ME (lulu) | accession, cusip, put_call | filer, form, date (period), as_of (filed), issuer, shares, value_usd, ticker |

`prices` and `news` are the PM group's proposal to confirm: if you need other columns, add them in `schema.py` by PR.

## What is not committed

Raw vendor responses, news full text beyond headline/summary/url, investor texts, vector DB files and `.duckdb` stay local (see `.gitignore`). SEC, Treasury and EIA data are public and may be committed.
