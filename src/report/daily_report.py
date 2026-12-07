"""Daily report: reports/YYYY-MM-DD.md from the ranking, scores and market tables.

Usage (from the repo root):
    python -m src.report.daily_report                  # latest ranking date
    python -m src.report.daily_report --date 2026-12-04
    python -m src.report.daily_report --stdout         # print instead of writing

Mock-score reports are written to reports/mock/ (gitignored), real ones to reports/.

Reads only the ranking/scores tables and the market DB (never calls the agent).
Every section degrades gracefully if a table is missing.
"""
from __future__ import annotations

import argparse
import re
from datetime import datetime, timedelta, timezone

import pandas as pd

from src.report import tables as T

INV = T.INVESTORS
NAMES = T.INVESTOR_NAMES
ITEM_LABELS = {
    "1.01": "material agreement", "1.02": "agreement ended", "2.01": "acquisition/disposal",
    "2.02": "earnings release", "2.03": "new debt", "5.02": "officer/director change",
    "5.07": "shareholder vote", "7.01": "Reg FD disclosure", "8.01": "other events",
}
MAIN_FORMS = {"8-K", "8-K/A", "10-Q", "10-Q/A", "10-K", "10-K/A", "6-K", "20-F", "40-F", "DEF 14A"}


# ---------------------------------------------------------------------------
# formatting
# ---------------------------------------------------------------------------
def _isna(v) -> bool:
    try:
        return v is None or bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def f_z(v) -> str:
    return "–" if _isna(v) else f"{float(v):+.2f}"


def f_pct(v) -> str:
    return "–" if _isna(v) else f"{float(v) * 100:+.1f}%"


def f_change(v) -> str:
    if _isna(v):
        return "–"
    v = int(v)
    return f"▲{v}" if v > 0 else (f"▼{-v}" if v < 0 else "=")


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


def _score_cols(t: dict, day: pd.DataFrame) -> tuple[list[str], list[str], dict, str]:
    """Raw lens scores if we have them (any scale), else the z-scores from the ranking."""
    raw = T.use_raw(day)
    scale = t.get("score_scale", "pm100")
    cols = [f"raw_{i}" if raw else f"score_{i}" for i in INV]
    heads = [T.LENS_SHORT[i] + ("" if raw else " (z)") for i in INV]
    fmt = {c: ((lambda v, s=scale: T.fmt_score(v, s)) if raw else f_z) for c in cols}
    note = (f"Lens scores {T.scale_text(scale)}, AI simulations; '{T.NO_SCORE}' = no usable score."
            if raw else "Lens columns are z-scores across the universe (raw scores not available).")
    return cols, heads, fmt, note


# ---------------------------------------------------------------------------
# sections
# ---------------------------------------------------------------------------
def sec_header(t, date, day) -> str:
    level, _ = T.score_status(t)
    badge = {"mock": "🟡 MOCK scores (placeholder agent)", "stub": "🟠 LIVE scores, placeholder principles",
             "live": "🟢 LIVE scores"}[level]
    px_date = day["px_date"].dropna().max() if "px_date" in day.columns else None
    gen = datetime.now(timezone.utc).strftime("%Y-%m-%d %H:%M UTC")
    kb = f" · knowledge base {t['kb_version']}" if t.get("kb_version") and level != "mock" else ""
    lines = [
        f"# Investor-Lens Daily Monitor · {date}",
        "",
        f"**{badge}**{kb} · prices through {px_date or 'n/a'} · {len(day)} stocks · generated {gen}",
        "",
        f"> {T.SHORT_DISCLAIMER}",
    ]
    return "\n".join(lines)


def sec_top_bottom(t, day) -> str:
    cols, heads, fmt, note = _score_cols(t, day)
    base = ["rank_overall", "ticker", "sector", *cols, "composite", "disagreement"]
    hdr = ["#", "Ticker", "Sector", *heads, "Composite (z)", "Disagreement"]
    fmt = {**fmt, "composite": f_z, "disagreement": lambda v: "–" if _isna(v) else f"{float(v):.2f}"}
    top = day.head(5)[base]
    bot = day.tail(5)[base]
    return "\n".join([
        "## Strongest and weakest through the three lenses",
        "",
        "Ranked by the composite of the three lens z-scores (rank 1 = strongest). A signal, not a buy list. " + note,
        "",
        "**Top 5**",
        "",
        md_table(top, hdr, fmt),
        "",
        "**Bottom 5**",
        "",
        md_table(bot, hdr, fmt),
    ])


def sec_sectors(t, day) -> str:
    cols, heads, fmt, _ = _score_cols(t, day)
    out = ["## By sector", ""]
    has_ret = "ret_1d" in day.columns
    for sector, g in day.groupby("sector", sort=True):
        g = g.sort_values("rank_sector")
        base = ["rank_sector", "ticker", *cols, "composite", "rank_overall", "rank_change"]
        hdr = ["#", "Ticker", *heads, "Composite (z)", "Overall", "vs prev"]
        f = {**fmt, "composite": f_z, "rank_change": f_change}
        if has_ret:
            base += ["ret_1d", "ret_1m"]
            hdr += ["1d", "1m"]
            f.update({"ret_1d": f_pct, "ret_1m": f_pct})
        out += [f"### {sector}", "", md_table(g[base], hdr, f), ""]
    return "\n".join(out).rstrip()


def sec_movers(day, prev) -> str:
    if prev is None or day["rank_change"].isna().all():
        return "## Movers\n\nNo earlier ranking to compare with yet."
    d = day.dropna(subset=["rank_change"])
    up = d[d["rank_change"] > 0].nlargest(3, "rank_change")
    down = d[d["rank_change"] < 0].nsmallest(3, "rank_change")
    lines = [f"## Movers since {prev}", ""]
    if up.empty and down.empty:
        return "\n".join(lines + ["No rank changes."])
    for _, r in up.iterrows():
        lines.append(f"- **{r['ticker']}** up {int(r['rank_change'])} to #{int(r['rank_overall'])}")
    for _, r in down.iterrows():
        lines.append(f"- **{r['ticker']}** down {int(-r['rank_change'])} to #{int(r['rank_overall'])}")
    return "\n".join(lines)


def _evidence(row, cards: dict) -> str:
    """' · cards: ... · data: ...' for one lens: the principle cards and data fields the score cited."""
    ids, fields = T.as_list(row.get("cited_chunk_ids")), T.as_list(row.get("cited_data_fields"))
    linked = [f"[`{c}`]({cards[c]['url']})" if cards.get(c, {}).get("url") else f"`{c}`" for c in ids]
    return (f" · cards: {', '.join(linked) or 'none'}"
            f" · data: {', '.join(f'`{f}`' for f in fields) or 'none'}")


def sec_disagreement(t, date, day) -> str:
    top = day.nlargest(3, "disagreement")
    s = T.scores_on(t, date)
    scale = t.get("score_scale", "pm100")
    cards = T.load_cards()
    lines = ["## Where the lenses disagree", "",
             "The three names with the widest spread between lens scores: each lens's reason, "
             "the principle cards it cited and the data fields it used.", ""]
    for _, r in top.iterrows():
        lines.append(f"**{r['ticker']}** ({r['sector']}, spread {r['disagreement']:.2f})")
        lines.append("")
        for inv in INV:
            row = s[(s["ticker"] == r["ticker"]) & (s["investor"] == inv)]
            if row.empty:
                lines.append(f"- {T.LENS_LABEL[inv]}: {T.NO_SCORE}")
                continue
            row = row.iloc[-1]
            reason = T.md_escape(T.first_sentence(row.get("reasoning")))
            lines.append(f"- {T.LENS_LABEL[inv]} {T.fmt_score(row.get('score'), scale)}{T.stance_label(row)}: "
                         f"{reason}{_evidence(row, cards)}")
        lines.append("")
    return "\n".join(lines).rstrip()


# ---------------------------------------------------------------------------
# tier sections (used when the scores table carries tiers)
# ---------------------------------------------------------------------------
def sec_tier_changes(t, date) -> str:
    prev = T.prev_scored_date(t, date)
    if prev is None:
        return "## Tier changes\n\nFirst scored date: no earlier tiers to compare with yet."
    ch = T.tier_changes(t, date)
    lines = [f"## Tier changes since {prev}", ""]
    if ch.empty:
        return "\n".join(lines + ["No tier changes. Every stock stayed in the same tier for every lens."])
    lines.append(f"{len(ch)} change{'s' if len(ch) != 1 else ''}. A stock changes tier only when its score passes "
                 f"the line by {T.TIER_BUFFER}, so each one is a real change, not run-to-run noise.")
    lines.append("")
    for _, r in ch.iterrows():
        lines.append(f"- **{r['ticker']}**" + T.md_escape(T.tier_change_text(r))[len(str(r["ticker"])):])
    return "\n".join(lines)


def _tier_cell(g) -> str:
    items = []
    for _, r in g.sort_values("ticker").iterrows():
        tag = (" (veto)" if _isna(r["score"]) else " †") if r["vetoes"] else ""
        sc = "" if _isna(r["score"]) else f" {float(r['score']):.1f}"
        items.append(f"{r['ticker']}{sc}{tag}")
    return ", ".join(items) or "–"


def sec_tier_board(t, date) -> str:
    b = T.tier_board(t, date)
    if b.empty:
        return ""
    rows = []
    for inv in INV:
        g = b[b["investor"] == inv]
        rows.append({"lens": T.LENS_SHORT[inv], **{k: _tier_cell(g[g["tier"] == k]) for k in T.TIERS},
                     **{f"n_{k}": int((g["tier"] == k).sum()) for k in T.TIERS}})
    df = pd.DataFrame(rows)
    return "\n".join([
        "## Tiers by lens",
        "",
        f"Lens scores 1.0 to 5.0, AI simulations. Fits: score ≥ {T.TIER_FIT} and no veto (Buffett lens also needs "
        f"valuation > 2); worth watching: ≥ {T.TIER_WATCH}; does not fit: lower, or a veto. Tickers A to Z.",
        "",
        md_table(df[["lens", *T.TIERS]], ["Lens"] + [T.TIER_LABEL[k].capitalize() for k in T.TIERS]),
        "",
        "Counts per tier (Buffett / Munger / Duan): " + " · ".join(
            f"{T.TIER_LABEL[k]} {'/'.join(str(n) for n in df[f'n_{k}'])}" for k in T.TIERS),
        "",
        "(veto) = a rule removed the score · † = a rule flagged the stock but its score still counts "
        "(e.g. Buffett lens: no margin of safety at today's price).",
    ])


def sec_sectors_tiers(t, date, day) -> str:
    b = T.tier_board(t, date)
    if b.empty:
        return ""
    cell = {(r["ticker"], r["investor"]): ("veto" if _isna(r["score"]) else T.fmt_score(r["score"], "lens5")
                                           + (" †" if r["vetoes"] else "")) + f" · {r['tier']}"
            for _, r in b.iterrows()}
    rets = day.set_index("ticker")[["ret_1d", "ret_1m"]] if {"ret_1d", "ret_1m"} <= set(day.columns) else None
    out = ["## By sector", "", "Each cell: lens score · tier (veto = a rule removed the score; † = flagged, score still counts).", ""]
    for sector, g in b.groupby("sector", sort=True):
        tks = sorted(g["ticker"].unique())
        df = pd.DataFrame({"ticker": tks, **{i: [cell.get((tk, i), "–") for tk in tks] for i in INV}})
        heads = ["Ticker", *[T.LENS_SHORT[i] for i in INV]]
        fmt = {}
        if rets is not None:
            df["ret_1d"] = [rets["ret_1d"].get(tk) for tk in tks]
            df["ret_1m"] = [rets["ret_1m"].get(tk) for tk in tks]
            heads += ["1d", "1m"]
            fmt = {"ret_1d": f_pct, "ret_1m": f_pct}
        out += [f"### {sector}", "", md_table(df, heads, fmt), ""]
    return "\n".join(out).rstrip()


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


def sec_context(t, date, day) -> str:
    lines = ["## Market context", ""]
    if "ret_1d" in day.columns:
        sec = day.groupby("sector")[["ret_1d", "ret_1m"]].mean().reset_index()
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


def sec_news_filings(t, date, day) -> str:
    lines = ["## Headlines and filings", ""]
    focus = day.head(5)["ticker"].tolist() + day.tail(5)["ticker"].tolist() + day.nlargest(3, "disagreement")["ticker"].tolist()
    order = {tk: i for i, tk in enumerate(dict.fromkeys(focus + day["ticker"].tolist()))}

    news = t.get("news")
    if news is not None and not news.empty:
        start = (pd.Timestamp(date) - timedelta(days=1)).strftime("%Y-%m-%d")
        n, _ = T.news_window(news, start, date)  # by as_of: only news public by the report date
        n = n.copy()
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
        f = fil[(fil[dcol] >= start) & (fil[dcol] <= date)]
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
    srcs = "prices from Tiingo (yfinance backup), news from Finnhub, filings and fundamentals from SEC EDGAR, yields from US Treasury, nuclear outages from EIA"
    return "\n".join(["---", "", f"Data sources: {srcs}.", "", f"*{T.DISCLAIMER}*"])


# ---------------------------------------------------------------------------
def render_report(t: dict, date: str | None = None) -> tuple[str, str]:
    date = T.pick_date(t, date)
    day = T.day_view(t, date)
    prev = T.prev_date(t, date)
    if T.has_tiers(t):  # value_lens scores: tiers instead of the 1-to-24 ranking
        parts = [
            sec_header(t, date, day),
            sec_tier_changes(t, date),
            sec_tier_board(t, date),
            sec_disagreement(t, date, day),
            sec_sectors_tiers(t, date, day),
            sec_context(t, date, day),
            sec_news_filings(t, date, day),
            sec_footer(t),
        ]
    else:  # older scores without tiers
        parts = [
            sec_header(t, date, day),
            sec_top_bottom(t, day),
            sec_movers(day, prev),
            sec_disagreement(t, date, day),
            sec_sectors(t, day),
            sec_context(t, date, day),
            sec_news_filings(t, date, day),
            sec_footer(t),
        ]
    parts = [p for p in parts if p]
    return date, "\n\n".join(parts) + "\n"


def main() -> None:
    ap = argparse.ArgumentParser(description=__doc__, formatter_class=argparse.RawDescriptionHelpFormatter)
    ap.add_argument("--date", help="YYYY-MM-DD (default: latest ranking date)")
    ap.add_argument("--source", choices=list(T.SCORE_PATHS), help="mock or real (default: tables.SOURCE)")
    ap.add_argument("--stdout", action="store_true")
    args = ap.parse_args()

    t = T.load_tables(args.source)
    date, md = render_report(t, args.date)
    if args.stdout:
        print(md)
        return
    out_dir = T.reports_dir(t)  # reports/mock/ for mock scores (gitignored), reports/ for real ones
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / f"{date}.md"
    path.write_text(md, encoding="utf-8")
    print(f"wrote {path}")


if __name__ == "__main__":
    main()
