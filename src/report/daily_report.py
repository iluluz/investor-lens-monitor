"""Daily report: reports/YYYY-MM-DD.md from the value_lens scores (tiers) and the market tables.

Usage (from the repo root):
    python -m src.report.daily_report                  # latest scoring date
    python -m src.report.daily_report --date 2026-12-04
    python -m src.report.daily_report --source real    # default: real if data/market/scores.parquet exists
    python -m src.report.daily_report --stdout         # print instead of writing

Real-score reports are written to reports/, mock ones to reports/mock/ (gitignored).
Reads only the scores table and the market tables (never calls the agents). Sections:
tier board, tier changes, where the lenses disagree, companies by lenses in fit, market
context, headlines and filings. Every section degrades gracefully if a table is missing.
"""
from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta, timezone

import pandas as pd

from src.report import tables as T

INV = T.INVESTORS
ITEM_LABELS = {
    "1.01": "material agreement", "1.02": "agreement ended", "2.01": "acquisition/disposal",
    "2.02": "earnings release", "2.03": "new debt", "5.02": "officer/director change",
    "5.07": "shareholder vote", "7.01": "Reg FD disclosure", "8.01": "other events",
}
MAIN_FORMS = {"8-K", "8-K/A", "10-Q", "10-Q/A", "10-K", "10-K/A", "6-K", "20-F", "40-F", "DEF 14A"}
GENERATED = re.compile(r" · generated \d{4}-\d{2}-\d{2} \d{2}:\d{2} UTC")


# ---------------------------------------------------------------------------
# formatting
# ---------------------------------------------------------------------------
def _isna(v) -> bool:
    try:
        return v is None or bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def f_pct(v) -> str:
    return "–" if _isna(v) else f"{float(v) * 100:+.1f}%"


def md_table(df: pd.DataFrame, headers: list[str], fmt: dict | None = None) -> str:
    fmt = fmt or {}
    cols = list(df.columns)
    lines = ["| " + " | ".join(headers) + " |", "|" + "|".join(["---"] * len(cols)) + "|"]
    for _, r in df.iterrows():
        cells = []
        for c in cols:
            v = r[c]
            s = fmt[c](v) if c in fmt else ("–" if _isna(v) else str(v))
            cells.append(s.replace("|", "\\|").replace("\n", " "))
        lines.append("| " + " | ".join(cells) + " |")
    return "\n".join(lines)


def _chip(r, scale: str) -> str:
    """'MCO 4.0', 'MCO 4.0 ↑' (moved up a tier today), 'OKLO veto' (blocking veto, no score)."""
    s = "veto" if _isna(r.get("score")) else T.fmt_score(r["score"], scale)
    arrow = ""
    if bool(r.get("tier_changed")) and r.get("tier") in T.TIERS and r.get("prev_tier") in T.TIERS:
        arrow = " ↑" if T.TIERS.index(r["tier"]) < T.TIERS.index(r["prev_tier"]) else " ↓"
    return f"{r['ticker']} {s}{arrow}"


def _cell(tier, score, scale: str) -> str:
    if _isna(tier):
        return "–"
    return f"{T.TIER_LABEL.get(tier, str(tier))} {'veto' if _isna(score) else T.fmt_score(score, scale)}"


# ---------------------------------------------------------------------------
# sections
# ---------------------------------------------------------------------------
def sec_header(t, date, day, cv) -> str:
    level, _ = T.score_status(t)
    badge = {"mock": "🟡 MOCK scores (placeholder data)", "stub": "🟠 Scores with placeholder principles",
             "live": "🟢 value_lens scores"}[level]
    px_date = cv["px_date"].dropna().max() if "px_date" in cv.columns else None
    gen = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    kb = f" · knowledge base {t['kb_version']}" if t.get("kb_version") and level != "mock" else ""
    mode = T.date_modes(t).get(date, "live")
    kind = "" if mode == "live" else f" ({mode} date)"
    lines = [
        f"# Investor-Lens Daily Monitor · {date}{kind}",
        "",
        f"**{badge}**{kb} · prices through {px_date or 'n/a'} · {day['ticker'].nunique()} companies · generated {gen}",
        "",
        f"> {T.SHORT_DISCLAIMER}",
    ]
    note = T.coverage_note(t, day)
    if note:
        lines += ["", f"> ⚠️ **{note}**"]
    return "\n".join(lines)


def sec_board(t, day, prev) -> str:
    scale = t.get("score_scale", "lens5")
    board = T.tier_board(day)
    rows = [{"lens": T.LENS_LABEL[i],
             **{k: ", ".join(_chip(r, scale) for _, r in board[i][k].iterrows()) or "–" for k in T.TIERS}}
            for i in INV]
    hdr = ["Lens", *[f"{T.TIER_LABEL[k]} ({T.TIER_TEXT[k]})" for k in T.TIERS]]
    arrows = f" ↑ / ↓ = moved up / down a tier since {prev}." if prev else ""
    return "\n".join([
        "## Tier board",
        "",
        f"Each lens sorts the companies into three tiers, A to Z within a tier, with the lens score "
        f"({T.scale_text(scale)}). 'veto' = a blocking veto, no score.{arrows} Tiers are verdicts, not a ranking, "
        "and not a buy list.",
        "",
        md_table(pd.DataFrame(rows), hdr),
        "",
        f"_{T.TIER_NOTE}_",
    ])


def sec_changes(t, day, prev) -> str:
    """Grouped by lens: 'TICKER prev → tier', with the veto (null score) or flag (score kept) in brackets."""
    title = f"## Tier changes since {prev}" if prev else "## Tier changes"
    # tier_changed comes from the scoring run, so it is listed even without an earlier date here
    if T.tier_changes(day).empty:
        return f"{title}\n\n" + ("None." if prev else "None: this is the first scoring date, there is no earlier tier to compare with.")
    lines = [title, ""]
    for inv, ch in T.changes_by_lens(day).items():
        lines += [f"**{T.LENS_LABEL[inv]}**", ""]
        lines += [f"- {T.md_escape(T.change_line(r))}" for _, r in ch.iterrows()] or ["- None."]
        lines.append("")
    return "\n".join(lines).rstrip()


MAX_CARDS = 5  # the lens's own cards come first in the export, then the subscores' cards


def _evidence(row, cards: dict) -> str:
    """' · cards: ... · data: ...' for one lens: the principle cards and data fields the score cited.
    A card id links to its source only when that source has a public url (load_cards drops Baidu shares)."""
    ids, fields = T.as_list(row.get("cited_chunk_ids")), T.as_list(row.get("cited_data_fields"))
    linked = [f"[`{c}`]({cards[c]['url']})" if T.is_public_url(cards.get(c, {}).get("url")) else f"`{c}`"
              for c in ids[:MAX_CARDS]]
    more = f" and {len(ids) - MAX_CARDS} more" if len(ids) > MAX_CARDS else ""
    out = f" · cards: {', '.join(linked) + more or 'none'}"
    return out + (f" · data: {', '.join(f'`{f}`' for f in fields)}" if fields else "")


def _score_or_veto(score, scale: str) -> str:
    return "no score (blocking veto)" if _isna(score) else T.fmt_score(score, scale)


def _vetoes(r) -> str:
    """' · veto: …' only when the lens score is null; otherwise ' · flag: …' (the score stays)."""
    vf = T.veto_flag(r)
    return f" · {T.md_escape(vf)}" if vf else ""


def sec_disagreement(t, day) -> str:
    scale = t.get("score_scale", "lens5")
    tickers = T.disagreements(day)
    lines = ["## Where the lenses disagree", "",
             "Companies that are **Fit** for one lens and **No** for another: each lens's tier, score, vetoes, "
             "conclusion and the principle cards it cited.", ""]
    if not tickers:
        return "\n".join(lines + ["None: no company is Fit for one lens and No for another today."])
    cards = T.load_cards()
    unlinked: set = set()  # sources of the shown cards that have no public link
    for tk in tickers:
        g = day[day["ticker"] == tk].set_index("investor")
        for i in INV:
            if i in g.index:
                for cid in T.as_list(g.loc[i].get("cited_chunk_ids"))[:MAX_CARDS]:
                    label = cards.get(cid, {}).get("source_label", "")
                    if label.endswith(T.NO_PUBLIC_LINK):
                        unlinked.add(label)
        fit = [T.LENS_SHORT[i] for i in INV if i in g.index and g.loc[i, "tier"] == "fit"]
        no = [T.LENS_SHORT[i] for i in INV if i in g.index and g.loc[i, "tier"] == "no"]
        sector = g["sector"].iloc[0]
        lines += [f"**{tk}** ({sector}): Fit for {', '.join(fit)}; No for {', '.join(no)}", ""]
        for i in INV:
            if i not in g.index:
                lines.append(f"- {T.LENS_LABEL[i]}: {T.NO_SCORE}")
                continue
            r = g.loc[i]
            reason = T.md_escape(T.first_sentence(r.get("reasoning"), 220))
            lines.append(f"- {T.LENS_LABEL[i]}: **{T.TIER_LABEL.get(r['tier'], r['tier'])}**, "
                         f"{_score_or_veto(r.get('score'), scale)}. {reason}{_vetoes(r)}{_evidence(r, cards)}")
        lines.append("")
    if unlinked:
        lines.append(f"_Card ids without a link come from: {T.md_escape('; '.join(sorted(unlinked)))}._")
    return "\n".join(lines).rstrip()


def sec_companies(t, cv) -> str:
    scale = t.get("score_scale", "lens5")
    if cv.empty:
        return "## Companies by lenses in fit\n\nNo scores for this date."
    df = pd.DataFrame({
        "ticker": cv["ticker"], "sector": cv["sector"],
        **{i: [_cell(a, b, scale) for a, b in zip(cv[f"tier_{i}"], cv[f"score_{i}"])] for i in INV},
        "n_fit": cv["n_fit"].astype(int).astype(str) + " of 3",
    })
    hdr = ["Ticker", "Sector", *[T.LENS_SHORT[i] for i in INV], "Lenses in fit"]
    fmt = {}
    if "ret_1d" in cv.columns:
        df["ret_1d"], df["ret_1m"] = cv["ret_1d"], cv["ret_1m"]
        hdr += ["1d", "1m"]
        fmt = {"ret_1d": f_pct, "ret_1m": f_pct}
    return "\n".join([
        "## Companies by lenses in fit",
        "",
        "One number per company: how many of the three lenses put it in Fit. Sorted by that number, then A to Z.",
        "",
        md_table(df, hdr, fmt),
    ])


def _tenor_years(x) -> float | None:
    if isinstance(x, (int, float)) and not _isna(x):
        return float(x)
    s = str(x).lower().replace(" ", "").replace("_", "")
    m = re.match(r"^(\d+(?:\.\d+)?)(y|yr|yrs|year|years)$", s)
    if m:
        return float(m.group(1))
    m = re.match(r"^(\d+(?:\.\d+)?)(m|mo|mos|month|months)$", s)
    if m:
        return float(m.group(1)) / 12
    return None


def sec_context(t, date, cv) -> str:
    lines = ["## Market context", ""]
    if "ret_1d" in cv.columns and cv["ret_1d"].notna().any():
        sec = cv.groupby("sector")[["ret_1d", "ret_1m"]].mean().reset_index()
        lines += [md_table(sec, ["Sector", "Avg 1d", "Avg 1m"], {"ret_1d": f_pct, "ret_1m": f_pct}), ""]

    mt = t.get("macro_treasury")
    if mt is not None and not mt.empty:
        mt = mt[mt["date"] <= date].copy()
        mt["yrs"] = mt["tenor"].map(_tenor_years)
        bits = []
        for yrs, label in ((2.0, "2y"), (10.0, "10y")):
            g = mt[mt["yrs"] == yrs].sort_values("date")
            if len(g):
                last = g.iloc[-1]
                chg = (last["yield_pct"] - g.iloc[-2]["yield_pct"]) * 100 if len(g) > 1 else None
                bits.append(f"{label} {last['yield_pct']:.2f}%" + (f" ({chg:+.0f} bp)" if chg is not None else ""))
        if bits:
            lines.append(f"- US Treasury ({mt['date'].max()}): " + ", ".join(bits))

    eia = t.get("macro_eia_nuclear")
    if eia is not None and not eia.empty:
        e = eia[eia["date"] <= date].sort_values("date")
        if len(e) and "percent_outage" in e.columns:
            last = e.iloc[-1]
            lines.append(f"- US nuclear outages ({last['date']}): {last['percent_outage']:.1f}% of capacity offline")

    if len(lines) == 2:
        lines.append("No market context tables available yet.")
    return "\n".join(lines).rstrip()


def sec_news_filings(t, date, day, cv) -> str:
    lines = ["## Headlines and filings", ""]
    # companies in today's story first: tier changes, disagreements, then Fit for any lens, then the rest
    focus = (T.tier_changes(day)["ticker"].tolist() + T.disagreements(day)
             + cv[cv["n_fit"] > 0]["ticker"].tolist() if len(cv) else [])
    order = {tk: i for i, tk in enumerate(dict.fromkeys(focus + cv.get("ticker", pd.Series(dtype=str)).tolist()))}

    news = t.get("news")
    if news is not None and not news.empty:
        start = (pd.Timestamp(date) - timedelta(days=1)).strftime("%Y-%m-%d")
        n, _ = T.news_window(news, start, date)  # by as_of: only news public by the report date
        n = n[n["ticker"].isin(order)].copy()
        if "headline" in n.columns:
            n = n.drop_duplicates("headline")
        n["_o"] = n["ticker"].map(order).fillna(999)
        sort_cols = ["_o"] + (["published_at"] if "published_at" in n.columns else [])
        n = n.sort_values(sort_cols, ascending=[True] + [False] * (len(sort_cols) - 1))
        n = n.groupby("ticker").head(2).head(12)
        if len(n):
            lines.append("**News** (headline and link only)")
            lines.append("")
            for _, r in n.iterrows():
                pub = f" · {T.md_escape(r['publisher'])}" if "publisher" in n.columns and not _isna(r.get("publisher")) else ""
                lines.append(f"- **{r['ticker']}** {T.md_link(r.get('headline', ''), r.get('url'))}{pub}")
            lines.append("")

    fil = t.get("filings")
    if fil is not None and not fil.empty:
        dcol = "as_of_date" if "as_of_date" in fil.columns else "date"
        start = (pd.Timestamp(date) - timedelta(days=3)).strftime("%Y-%m-%d")
        f = fil[(fil[dcol] >= start) & (fil[dcol] <= date) & fil["ticker"].isin(order)]
        main = f[f["form"].astype(str).str.upper().isin(MAIN_FORMS)].sort_values(dcol, ascending=False).head(12)
        if len(main):
            lines.append("**SEC filings, last 3 days**")
            lines.append("")
            for _, r in main.iterrows():
                items = ""
                if "items" in f.columns and not _isna(r.get("items")):
                    codes = re.findall(r"\d\.\d{2}", str(r["items"]))
                    labels = [ITEM_LABELS[c] for c in codes if c in ITEM_LABELS]
                    items = f" ({', '.join(labels)})" if labels else ""
                url = r.get("url")
                txt = f"{r['form']}{items}, {r[dcol]}"
                lines.append(f"- **{r['ticker']}** [{txt}]({url})" if url else f"- **{r['ticker']}** {txt}")
            lines.append("")
        f4 = f[f["form"].astype(str) == "4"]
        if len(f4):
            counts = f4["ticker"].value_counts()
            lines.append("Insider filings (Form 4): " + ", ".join(f"{k} {v}" for k, v in counts.items()))
            lines.append("")

    if len(lines) == 2:
        lines.append("No news or filings tables available yet.")
    return "\n".join(lines).rstrip()


def sec_footer(t) -> str:
    srcs = ("scores from the value_lens agents (Claude, 3 runs a company, principle cards from the knowledge base), "
            "prices from Tiingo (yfinance backup), news from Finnhub, filings and fundamentals from SEC EDGAR, "
            "yields from US Treasury, nuclear outages from EIA")
    return "\n".join(["---", "", f"Data sources: {srcs}.", "", f"*{T.DISCLAIMER}*"])


# ---------------------------------------------------------------------------
def render_report(t: dict, date: str | None = None) -> tuple[str, str]:
    date = T.pick_date(t, date)
    day = T.day_scores(t, date)
    cv = T.company_view(t, date, day)
    prev = T.prev_date(t, date)
    parts = [
        sec_header(t, date, day, cv),
        sec_changes(t, day, prev),  # the daily alert first
        sec_board(t, day, prev),
        sec_disagreement(t, day),
        sec_companies(t, cv),
        sec_context(t, date, cv),
        sec_news_filings(t, date, day, cv),
        sec_footer(t),
    ]
    return date, "\n\n".join(parts) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", help="YYYY-MM-DD (default: latest scoring date)")
    ap.add_argument("--source", choices=list(T.SCORE_PATHS), help=f"mock or real (default: {T.SOURCE})")
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()

    t = T.load_tables(args.source)
    date, md = render_report(t, args.date)
    if args.date and date != args.date:
        print(f"no scores on {args.date}; using the latest scoring date before it, {date}")
    if args.stdout:
        print(md)
        return
    out_dir = T.reports_dir(t)  # reports/mock/ for mock scores (gitignored), reports/ for real ones
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{date}.md"
    # a re-run that changes nothing but the 'generated' time leaves the file alone (no churn commits)
    if path.exists() and GENERATED.sub("", path.read_text(encoding="utf-8")) == GENERATED.sub("", md):
        print(f"unchanged {path}")
        return
    path.write_text(md, encoding="utf-8")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
