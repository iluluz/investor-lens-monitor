"""Single source of truth for every market-data table (the data contract).

Conventions for ALL tables (PM group and ME group):
- ticker: upper case exactly as in data/universe.csv (e.g. BRK-B).
- date: the event's own date, ISO YYYY-MM-DD (trading day, period end, filing day...).
- as_of: when the information became public (ISO date or UTC datetime). Backtests may
  only use rows with as_of <= the scoring date.
- source: where the row came from (e.g. "sec_xbrl", "tiingo").
- ingested_at: UTC time we stored it (added by store.append).
- Storage: data/market/<table>.parquet, append-only; the key decides duplicates and the
  first stored row wins.
"""

TABLES = {
    # ------------------------------------------------------------------ PM group (proposal)
    "prices": {
        "owner": "PM",
        "key": ["ticker", "date", "source"],
        "columns": ["ticker", "date", "open", "high", "low", "close", "adj_close", "volume",
                    "source", "as_of", "ingested_at"],
    },
    "news": {
        "owner": "PM",
        "key": ["news_id", "ticker"],
        "columns": ["news_id", "ticker", "date", "published_at", "headline", "summary", "url",
                    "publisher", "source", "as_of", "ingested_at"],
    },
    # ------------------------------------------------------------------ ME group, lulu
    "cik_map": {
        "owner": "ME-lulu",
        "key": ["ticker"],
        "columns": ["ticker", "cik", "sec_name", "source", "as_of", "ingested_at"],
    },
    "filings": {
        "owner": "ME-lulu",
        "key": ["ticker", "accession"],
        "columns": ["ticker", "cik", "accession", "form", "date", "report_date", "as_of",
                    "items", "primary_doc", "url", "source", "ingested_at"],
    },
    "filing_texts": {  # the narrative of late-filing notices (NT 10-Q / NT 10-K / NT 20-F, Part III)
        "owner": "ME-lulu",
        "key": ["ticker", "accession"],
        "columns": ["ticker", "accession", "form", "date", "as_of", "text", "url", "source", "ingested_at"],
    },
    "fundamentals": {
        "owner": "ME-lulu",
        "key": ["ticker", "taxonomy", "concept", "unit", "period_start", "date", "accession"],
        "columns": ["ticker", "cik", "metric", "taxonomy", "concept", "unit", "value",
                    "period_start", "date", "fy", "fp", "form", "accession", "as_of",
                    "source", "ingested_at"],
    },
    "events": {
        "owner": "ME-lulu",
        "key": ["ticker", "date", "event_type", "source"],
        "columns": ["ticker", "date", "event_type", "detail", "source", "as_of", "ingested_at"],
    },
    "macro_treasury": {
        "owner": "ME-lulu",
        "key": ["date", "tenor"],
        "columns": ["date", "tenor", "yield_pct", "source", "as_of", "ingested_at"],
    },
    "macro_eia_nuclear": {
        "owner": "ME-lulu",
        "key": ["date"],
        "columns": ["date", "capacity_mw", "outage_mw", "percent_outage", "source", "as_of",
                    "ingested_at"],
    },
    "macro_fx": {
        "owner": "ME-lulu",
        "key": ["date", "currency"],
        "columns": ["date", "currency", "per_usd", "source", "as_of", "ingested_at"],
    },
    "bank_y9c": {
        "owner": "ME-lulu",
        "key": ["rssd", "date"],
        "columns": ["rssd", "name", "ticker", "date", "total_assets", "loans", "chargeoffs_ytd", "recoveries_ytd",
                    "cet1_std_pct", "cet1_adv_pct", "source", "as_of", "ingested_at"],
    },
    "scores": {
        "owner": "ME-lulu",
        # kb_version: "stub" (placeholder principles) or Jack's KB version; stub and RAG runs coexist
        "key": ["ticker", "date", "investor", "model", "mode", "kb_version"],
        "columns": ["ticker", "date", "investor", "stance", "score", "confidence", "reasoning", "key_points",
                    "risks", "cited_chunk_ids", "cited_data_fields", "model", "mode", "kb_version", "abstained",
                    "prompt_key", "source", "as_of", "ingested_at"],
    },
    "holdings_13f": {
        "owner": "ME-lulu",
        "key": ["accession", "cusip", "put_call"],
        "columns": ["filer", "filer_cik", "accession", "form", "date", "as_of", "cusip", "issuer",
                    "title_class", "value_usd", "shares", "put_call", "ticker", "source",
                    "ingested_at"],
    },
}
