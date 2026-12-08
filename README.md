# Investor-Lens Daily Monitor

MIT 15.071 Project 2. Every weekday after the US close, an agent looks at 24 US stocks (8 each in chips, finance, and nuclear and new energy) through three investor lenses: Warren Buffett, Charlie Munger and Duan Yongping (段永平). For each lens it places every company in one tier: **fits the framework**, **worth watching** or **does not fit**. Each verdict gives its reasons: six subscores with evidence, the investor principles it cites, and any rule that was triggered.

## How it works

1. **Data.** GitHub Actions pull SEC filings and XBRL fundamentals, Form 4, 13F, Treasury, FX and EIA data, Tiingo prices and Finnhub news. Every row records when it became public (`as_of`), so nothing is used early.
2. **Knowledge base.** 262 dated principle cards, most distilled from 122 public documents by the three investors, retrieved by meaning (bge-m3). The investors' full texts (32,761 passages, kept outside git) are searched only when no card is close enough.
3. **Scoring.** Claude Haiku 5.5 reads each company's profile, five years of financials, management record, recent filings and headlines, and the retrieved cards. It scores four judgement subscores (moat, management, risk, understandability), 3 times, averaged. Code scores financial quality and valuation.
4. **Tiers.** Code applies each lens's weights and vetoes (`docs/value_lens.md`). Fit: score ≥ 3.75; watch: ≥ 3.0. A company changes tier only 0.25 past the line, so alerts are real changes, not noise.
5. **Product.** A daily report (`reports/`), a Streamlit app, and a chatbot that answers only from our tables and cards and gives no buy or sell advice.

It costs about $0.18 a day. An automatic audit checks every number and quote against the model's inputs.

## Results (`docs/eval_summary.md`)

The backtest covers 5 dates from July to October 2026, all after the model's training cutoff. Every input is cut at the scoring date.

- **Signal.** Rank correlation with the next 4 weeks' return, within sector: 0.18 to 0.21 for the lenses, against 0.11 for the formula alone. The signal is not significant (t 1.3 to 1.5), and much of it overlaps with plain low volatility.
- **Style.** The Buffett and Munger lenses rank their investors' real 13F holdings well (AUC 0.67, 0.77). The Duan lens does not (0.53).
- **Reliability.** Tier changes run under 1 a week. The audit found 0 invented card ids and 0 misquoted principles, in about 1,500 calls with none failed.
- **Limits.** The three lenses rank companies alike. In other years the link to returns changed sign.

## Run it

```
pip install -r requirements.txt
streamlit run app/Home.py                            # app; only the chatbot page calls the API
python -m src.report.daily_report --source real      # daily report, no API calls
python -m src.run_daily                              # full daily run, about $0.18
```

Keys go in `.env` (see `.env.example`) and are never committed. For setup, the daily workflows, the repository layout and the knowledge-base route, see `docs/technical_notes.md`.

## Rules and credits

Claude is used at inference only; nothing is trained on its outputs. Keys, the investors' full texts and the vector database never go into git. The persona structure and failure contract of our first agents (`src/agents/personas.py`, `score.py`) are adapted from [virattt/ai-hedge-fund](https://github.com/virattt/ai-hedge-fund) (MIT, Copyright (c) 2024 Virat Singh).

## Disclaimer

The lenses are AI simulations inspired by principles these investors have stated publicly. They are not the investors' views and have not been reviewed or endorsed by them. This is a course project for education only and is not investment advice.
