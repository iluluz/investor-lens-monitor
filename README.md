# Investor-Lens Daily Monitor

MIT 15.071 Project 2. A daily monitor of 24 US stocks (8 each in nuclear/new energy, chips, finance) ranked through three investor lenses — Warren Buffett (data up to 2025 Q4), Charlie Munger, Duan Yongping — with a daily report and a chatbot.

Team SOP: https://claude.ai/artifact/Gsbi6TbKN7QfkByjaU8YX2

## Layout
- `src/` — code (`ingest/`, `kb/`, `agents/`, `rank/`, `report/`)
- `data/universe.csv` — the 24 tickers (`universe_full48.csv` = the wider candidate list)
- `eval/` — evaluation
- `docs/` — research report, plan, sources
- `archive/` — earlier IPO-copilot step 0 (not used)

## Setup
```
python -m venv .venv
.venv/Scripts/python -m pip install -r requirements.txt   # Windows
cp .env.example .env   # fill in your own keys; never commit .env
```

## Rules
- Never train or fine-tune any model on Claude outputs.
- Never commit keys, raw investor texts/PDFs, vector DB files, raw vendor data, or `.duckdb`.

## Disclaimer
The "investor perspectives" shown here are AI simulations inspired by principles these individuals have stated publicly; they are not the views of those individuals and have not been reviewed, authorized, or endorsed by them or their firms. Scores and rationales may be wrong or out of date, and 13F holdings are used only for after-the-fact validation. This is an MIT 15.071 course project for educational purposes only and does not constitute investment advice or an offer to buy or sell any security.
