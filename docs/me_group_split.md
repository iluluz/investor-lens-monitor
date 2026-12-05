# ME group split: lulu vs Jack

**Rule that keeps it clean:** Jack owns everything **unstructured** (investor text and the knowledge base built from it). lulu owns everything **structured** that the PM group does not (filings, fundamentals, events, macro, 13F tables) plus the scoring layer that joins both.

| Area | Jack | lulu | PM group |
|---|---|---|---|
| Prices, company news | — | consumes | **owns** (`prices`, `news`) |
| Investor text: letters, transcripts, talks, interviews, quotes | **owns** | — | — |
| Source + licence log (`data/kb_sources.csv`), corpus policy | **owns** | — | — |
| Chunking, embeddings, vector DB, `search_kb()` | **owns** | consumes | — |
| Principle cards (Claude-extracted, retrieval only) | **owns** | — | — |
| SEC filings index, 8-K events (`filings`, `events`) | — | **owns** | consumes |
| Fundamentals from SEC XBRL (`fundamentals`) | — | **owns** | consumes |
| Macro / sector context: Treasury yields, EIA nuclear outages | — | **owns** | consumes |
| 13F holdings tables (Berkshire, Daily Journal, H&H) as structured rows | — | **owns** (`holdings_13f`) | — |
| 13F *actions written up as KB text* (≤2024, with the letter's reasoning) | **owns** (reads `holdings_13f`) | supplies table | — |
| Data contract (table schema, `as_of`), alignment with PM | — | **owns** (`src/common/schema.py`) | co-signs |
| Daily automation for structured data (GitHub Actions job) | — | **owns** | owns its own job |
| Feature layer for agents (ratios, TTM, momentum/vol windows) | — | **owns** | — |
| Three scoring agents + `score()` → `Signal` rows | prompt/persona input | **owns** | consumes |
| History batch scoring, benchmark (ai-hedge-fund, momentum) | — | **owns** | — |
| Evaluation: retrieval quality (does `search_kb` return the right principles) | **owns** | — | — |
| Evaluation: scoring (distinctiveness, benchmark, 13F overlap 2025+, IC) | — | **owns** | — |
| Optional: LoRA / reward-driven aggregation | **owns** if time | — | — |

## Hand-offs between lulu and Jack

1. Jack → lulu, Sat noon: `search_kb(investor, query, k, before_date) -> list[chunk]`, chunk = `{id, investor, source_id, date, type, text}`. A stub with 20 chunks per investor is enough to start.
2. lulu → Jack, Sat: `data/market/holdings_13f.parquet` (filer, period, cusip, issuer, shares, value) so Jack can write ≤2024 actions as KB text.
3. Jack → lulu: one persona paragraph per investor (style, what they avoid, what they reward) for the scoring prompt.

## Note on Jack's API-limits reference

The limits table is useful for the PM group's price source. For fundamentals we use SEC XBRL instead of FMP/Alpha Vantage: it is free, needs no key, has 10+ years of history (FMP free keeps only ~5 quarters) and is the primary source.
