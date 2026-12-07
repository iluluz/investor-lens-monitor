# Investor-Lens Daily Monitor

MIT 15.071 Project 2. Every weekday after the US close, we look at 24 US stocks through three investor lenses: Warren Buffett, Charlie Munger and Duan Yongping (段永平). The stocks are 8 each in nuclear and new energy, chips, and finance.

For each lens, a company is placed in one of three tiers:

| Tier | Meaning |
|---|---|
| fits the framework | The company fits this investor's framework |
| worth watching | Partly fits; worth following |
| does not fit | Does not fit, or is ruled out by one of the investor's rules |

The output is a daily report, a Streamlit app and a chatbot. Every result explains itself: six subscores with evidence, the investor principles cited, and the rules that were triggered.

Team SOP: https://claude.ai/artifact/Gsbi6TbKN7QfkByjaU8YX2

## How it works

```
SEC EDGAR, Treasury, FX, EIA, 13F ─┐
Tiingo prices, Finnhub news ───────┼─> data/market/*.parquet ─> features (point-in-time)
                                   │                               │
principle cards (knowledge_base/) ─┴─> card index (bge-m3) ──> retrieval
                                                                   │
                       Claude (3 runs a company, averaged) <───────┘
                                   │
          six subscores -> three lens scores -> tiers -> data/market/scores.parquet
                                   │
                 daily report (reports/) · Streamlit app (app/) · chatbot
```

1. **Data.** Prices, news, SEC filings and XBRL fundamentals, Form 4 insider trades, bank regulatory data (FR Y-9C), Treasury yields, FX and 13F holdings. Every table records when each fact became public (`as_of`), so nothing is used before that date.
2. **Knowledge base.** 262 principle cards drawn from the three investors' public writing (`knowledge_base/cards/`). Each card has the principle, a short quote, the source and the year. They are retrieved by meaning, using the bge-m3 embedding model.
3. **Scoring** (`src/agents/lens.py`, rules in `docs/value_lens.md`). There are six subscores, each from 1 to 5:

   | Subscore | Scored by |
   |---|---|
   | Moat | Claude |
   | Management | Claude |
   | Risk | Claude |
   | Understandability | Claude |
   | Financial quality | Code |
   | Valuation | Code |

   - Claude reads five things for each company: a profile (revenue mix), five years of financials, a management record, recent 8-K events and news headlines, and the retrieved cards.
   - Each lens weights the subscores its own way and applies its investor's rules. For example, Munger rules out a company outside the circle of competence, and Duan rules out a culture that does not fit *benfen* (本分).
   - Each company is scored 3 times and the subscores are averaged.
4. **Tiers** (`src/agents/tiers.py`):

   | Tier | Rule |
   |---|---|
   | fit | Score ≥ 3.75 and no veto. Buffett lens: also valuation > 2 (a margin of safety). |
   | watch | Score ≥ 3.0 |
   | no | Anything below, or a veto |

   A company changes tier only when its score passes the boundary by 0.25, so the daily alert is a real change, not noise. The reasons are in `docs/tier_display_proposal.md`.
5. **Product** (`app/`, `src/report/`). A daily Markdown report, a Streamlit app (Today, Ticker, Investors, Daily report, Ask), and a chatbot. The chatbot answers only from our tables (read-only SQL) and the knowledge base. It gives no buy or sell advice.

## Daily pipeline (GitHub Actions)

Three workflows run every weekday, one after another. They share one concurrency group, so only one writes data at a time.

| Workflow | Starts | Does |
|---|---|---|
| `ingest-structured` | 17:35 ET | SEC filings and fundamentals, Treasury, FX, EIA, 13F |
| `daily-market` | 17:45 ET | Tiingo prices and Finnhub news for the last 5 days; the daily report |
| `daily-score` | After `daily-market` | Builds the card index, scores the latest price date, then writes the tiers, `scores` table, audit and report, and commits them |

Each workflow also has a backup run two hours later. When `daily-score` finds the date already scored, it stops before calling the model, so the backup run costs nothing. Scoring costs about $0.18 a day (`claude-haiku-5-5`, 24 companies × 3 runs).

The workflows need these repository secrets:
- `ANTHROPIC_API_KEY`
- `TIINGO_API_KEY`
- `FINNHUB_API_KEY`
- `EIA_API_KEY`
- `EDGAR_IDENTITY`

## Run it locally

```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt -r kb_pipeline/requirements.txt   # Windows
cp .env.example .env              # add your own keys; never commit .env
python kb_pipeline/build_cards_index.py     # build the card index (first run downloads bge-m3, ~2 GB)
```

| What | Command | Billed |
|---|---|---|
| App | `streamlit run app/Home.py` | Only the chatbot page |
| Daily report for a date | `python -m src.report.daily_report --source real --date 2026-12-04` | No |
| Full daily run | `python -m src.run_daily` (`--skip-ingest` to reuse data on disk) | About $0.18 |
| Inputs Claude sees for one company | `python -m src.agents.lens show NVDA 2026-12-04` | No |
| Recent events for one company | `python -m src.features.recent_events NVDA 2026-12-04` | No |

On Windows, if the repository path has non-ASCII characters, set `KB_CHROMA_DIR` to an ASCII path (see `kb_pipeline/config.py`).

## Evaluation

The full summary is in `docs/eval_summary.md`; the version comparison is in `docs/eval/version_compare.csv`.

The test: 5 dates, 4 weeks apart (July to October 2026, after the model's training cutoff), 24 companies, 3 runs each. Every input is cut at the scoring date.

| Lens | Rank correlation with the next 4 weeks' return, within sector | Formula alone (no Claude judgement) |
|---|---|---|
| Munger | 0.23 | 0.11 |
| Duan | 0.22 | 0.12 |
| Buffett | 0.19 | 0.11 |

- **Where the signal comes from.** Claude's judgement roughly doubles the formula's signal. It comes from the risk, moat and management subscores.
- **What it means.** The scores lean towards steady, high-quality companies, so much of the signal overlaps with plain low volatility. With 5 periods (t < 2 within sector), this is directional evidence, not proof of excess returns.
- **Style.** The Buffett and Munger lenses rank their investors' actual 13F holdings well (AUC 0.66 and 0.74).
- **Limitation.** The three lenses still rank companies in a similar order.
- **Reliability.** Scoring the same input 3 times gives lens scores within 0.3. An automatic audit checks every result: 0 invented card ids and 0 misquoted principles.

Reproduce, with no model calls: `python -m src.eval.version_compare`, `python -m src.eval.tier_calibration`, `python -m src.eval.sample_backtest report`.

## Repository layout

| Path | Contents |
|---|---|
| `src/ingest/` | Data fetchers (SEC, Tiingo, Finnhub, Treasury, FX, EIA, 13F, Form 4) |
| `src/features/` | Point-in-time features: prices, fundamentals, financial quality and valuation, management record, revenue mix, recent events |
| `src/kb/`, `kb_pipeline/` | Knowledge-base build and retrieval (`search_kb`), by Jack |
| `src/agents/` | Scoring (`lens.py`), tiers, the `scores` table export |
| `src/eval/` | Backtests, calibration, version comparison, output audit, training-cutoff probe |
| `src/report/`, `app/` | Daily report, Streamlit app, chatbot, by Christella |
| `src/run_daily.py` | The daily run, used locally and by `daily-score` |
| `data/market/` | Shared tables (contract in `docs/data_contract.md`), including `scores.parquet` |
| `data/derived/` | Rebuilt locally; only the few tables the daily workflow needs are committed |
| `knowledge_base/cards/` | Principle cards |
| `reports/` | Daily reports |
| `docs/` | Design, rules, data contract, evaluation, handovers |

## Why scoring uses the principle cards only

The knowledge base has two parts: 262 principle cards, and about 33,000 raw-text chunks from the investors' full texts. Scoring retrieves **cards only**; the chatbot can search both. The raw chunks are left out of scoring for four reasons:

1. **No look-ahead.** Cards carry a date, so a backtest only sees cards dated before the scoring date. The raw chunks do not carry reliable dates yet.
2. **Checkable citations.** A card holds one principle, a short quote and its source. The audit can therefore check that every quote Claude uses appears word for word in a card it was given. Long raw passages could be quoted out of context, and that check would no longer work.
3. **Fewer moving parts.** A "fall back to raw text when no card is close enough" step needs a calibrated similarity cut-off. It would also add noise and prompt length. And the knowledge-base version (`KB_VERSION`) fingerprints the cards only.
4. **Copyright.** The full texts and the raw-text database never go into git, so the GitHub Actions workflow cannot use them. It rebuilds the card index from `knowledge_base/cards/` on every run.

This is a design choice, not a measured result: we have not compared cards-only scoring with cards plus raw text. Adding raw text to scoring is future work. It would need dated chunks, a calibrated cut-off, a version that covers the raw index, and a new backtest.

## Rules

- Claude is used for inference only. No model is trained or fine-tuned on Claude outputs.
- **Never committed:** keys, the investors' full texts or PDFs, and the raw-text vector database.
  - Prices and news are committed as the shared data store for the daily workflows. The repository is private.
- Lenses are always labelled as AI simulations, e.g. "under Buffett's framework", never as the person's view.

## Disclaimer

The "investor perspectives" shown here are AI simulations inspired by principles these individuals have stated publicly. They are not the views of those individuals and have not been reviewed, authorized or endorsed by them or their firms. Scores and rationales may be wrong or out of date. 13F holdings are used only for after-the-fact validation. This is an MIT 15.071 course project for educational purposes only. It does not constitute investment advice, or an offer to buy or sell any security.
