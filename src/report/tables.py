"""Shared config and loaders for the daily report and the Streamlit app.

Everything the product layer reads goes through load_tables(), so the
Monday swap from mock to real scores is one line: set SOURCE below to
"real" (or set the environment variable LENS_SOURCE=real).

Real scores follow lulu's `scores` table in src/common/schema.py
(key: ticker, date, investor, model, mode, kb_version). If Ninon's ranking
file is not there yet, the ranking is computed here from the scores with
the agreed rule, so the product works as soon as real scores exist.
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

# --- Monday swap point -------------------------------------------------------
SOURCE = os.getenv("LENS_SOURCE", "mock")
SCORE_PATHS = {
    "mock": {
        "scores": ROOT / "data" / "mock" / "scores.parquet",
        "ranking": ROOT / "data" / "mock" / "ranking.parquet",
    },
    "real": {
        "scores": ROOT / "data" / "market" / "scores.parquet",    # lulu: store.append("scores")
        "ranking": ROOT / "data" / "market" / "ranking.parquet",  # Ninon: confirm path
    },
}
# -----------------------------------------------------------------------------

MARKET_DIR = ROOT / "data" / "market"
UNIVERSE_CSV = ROOT / "data" / "universe.csv"
REPORTS_DIR = ROOT / "reports"
CARDS_DIR = ROOT / "knowledge_base" / "cards"
SOURCES_CSV = ROOT / "data" / "sources.csv"  # Jack's source list; source_url gives citation links
MARKET_TABLES = [
    "prices", "news", "filings", "fundamentals", "events",
    "macro_treasury", "macro_eia_nuclear",
]

INVESTORS = ["buffett", "munger", "duan"]
INVESTOR_NAMES = {"buffett": "Buffett", "munger": "Munger", "duan": "Duan Yongping"}
# value_lens.md §1: never present a lens as the person's own view.
LENS_LABEL = {i: f"{INVESTOR_NAMES[i]} lens (AI simulation)" for i in INVESTORS}   # headings, prose, legends
LENS_SHORT = {i: f"{INVESTOR_NAMES[i].split()[0]} lens" for i in INVESTORS}          # table headers, chart axes
SECTOR_LABELS = {"nuclear_energy": "Nuclear / new energy", "chips": "Chips", "finance": "Finance"}
OTHER_SECTOR = "Other"  # tickers that are scored but missing from data/universe.csv

# Score scale: -100..+100 today (stance x confidence); 1.0-5.0 lens scores once score.py follows
# value_lens.md. Detected from the data; force with env LENS_SCORE_SCALE=pm100 or lens5.
SCALES = {"pm100": (-100.0, 100.0), "lens5": (1.0, 5.0)}
NO_SCORE = "veto / no score"
# Dec 4 brief: Buffett material only up to 2025 (Greg Abel is CEO from 2026).
# If the team drops the rule, set this to None (or env BUFFETT_CUTOFF=""); nothing else changes.
BUFFETT_CUTOFF = os.getenv("BUFFETT_CUTOFF", "2025-12-31") or None


def kb_before(investor: str, date: str | None) -> str | None:
    """before_date for knowledge-base lookups: never after the scoring date, plus the Buffett cutoff."""
    if investor == "buffett" and BUFFETT_CUTOFF:
        return min(date, BUFFETT_CUTOFF) if date else BUFFETT_CUTOFF
    return date

DISCLAIMER = (
    'The "investor perspectives" shown here are AI simulations inspired by '
    "principles these individuals have stated publicly; they are not the views "
    "of those individuals and have not been reviewed, authorized, or endorsed by "
    "them or their firms. Scores and rationales may be wrong or out of date, and "
    "13F holdings are used only for after-the-fact validation. This is an MIT "
    "15.071 course project for educational purposes only and does not constitute "
    "investment advice or an offer to buy or sell any security."
)
SHORT_DISCLAIMER = (
    "AI simulations inspired by these investors' public principles, not their views. "
    "A signal, not a buy list. Educational project, not investment advice."
)

# Used only if data/universe.csv is missing or unreadable.
FALLBACK_UNIVERSE = (
    [(t, "nuclear_energy") for t in ["CCJ", "LEU", "CEG", "VST", "NEE", "GEV", "OKLO", "FSLR"]]
    + [(t, "chips") for t in ["NVDA", "AMD", "AVGO", "CRDO", "TSM", "INTC", "ASML", "MU"]]
    + [(t, "finance") for t in ["JPM", "BAC", "GS", "V", "AXP", "MCO", "CB", "BRK-B"]]
)


# ---------------------------------------------------------------------------
# small helpers
# ---------------------------------------------------------------------------
def sector_label(s) -> str:
    s = str(s)
    return SECTOR_LABELS.get(s, s if (" " in s or "/" in s) else s.replace("_", " ").capitalize())


def to_date_str(s: pd.Series) -> pd.Series:
    """Any date-like column -> 'YYYY-MM-DD' strings (keeps the stored calendar day)."""
    if pd.api.types.is_datetime64_any_dtype(s):
        return s.dt.strftime("%Y-%m-%d")
    return s.astype(str).str.slice(0, 10)


def norm_tickers(s: pd.Series) -> pd.Series:
    """Contract form (data/universe.csv): upper case, class shares with a hyphen (BRK.B / BRK/B -> BRK-B)."""
    return s.astype(str).str.upper().str.strip().str.replace(r"[./]", "-", regex=True)


def _na(v) -> bool:
    try:
        return v is None or bool(pd.isna(v))
    except (TypeError, ValueError):
        return False


def detect_scale(scores: pd.DataFrame | None) -> str:
    forced = os.getenv("LENS_SCORE_SCALE")
    if forced in SCALES:
        return forced
    if scores is None or "score" not in scores.columns:
        return "pm100"
    s = pd.to_numeric(scores["score"], errors="coerce").dropna()
    return "lens5" if len(s) and s.min() >= 1 and s.max() <= 5 else "pm100"


def scale_text(scale: str) -> str:
    return "1.0 to 5.0" if scale == "lens5" else "-100 to +100"


def fmt_score(v, scale: str = "pm100") -> str:
    """One raw lens score for display; a null score (value_lens veto, or not scored) is 'veto / no score'."""
    if _na(v):
        return NO_SCORE
    return f"{float(v):.1f}" if scale == "lens5" else f"{int(round(float(v))):+d}"


_CODE = re.compile(r"(```.*?```|`[^`\n]*`)", re.S)


def md_escape(text) -> str:
    """Escape $ outside code spans: Streamlit and GitHub render $...$ as math."""
    if _na(text):
        return ""
    parts = _CODE.split(str(text))
    return "".join(p if i % 2 else re.sub(r"(?<!\\)\$", r"\\$", p) for i, p in enumerate(parts))


def md_link(text, url) -> str:
    """Markdown link with escaped text; brackets in the text would break the link."""
    label = md_escape(text).replace("[", "(").replace("]", ")").strip()
    return f"[{label}]({url})" if isinstance(url, str) and url.startswith("http") else label


def norm_investor(x) -> str:
    s = str(x).lower()
    for k in INVESTORS:
        if k in s:
            return k
    return s


def as_list(x) -> list:
    """cited_chunk_ids / key_points / risks arrive as JSON strings, lists or arrays."""
    if x is None:
        return []
    if isinstance(x, float) and pd.isna(x):
        return []
    if isinstance(x, str):
        s = x.strip()
        if not s:
            return []
        try:
            v = json.loads(s)
            return [str(i) for i in v] if isinstance(v, list) else [str(v)]
        except ValueError:
            s = s.strip("[]")
            return [p.strip().strip("'\"") for p in s.split(",") if p.strip()]
    try:
        return [str(v) for v in list(x)]
    except TypeError:
        return [str(x)]


def is_mock(tables: dict) -> bool:
    sc = tables.get("scores")
    if tables.get("source", SOURCE) == "mock":
        return True
    if sc is not None and "model" in sc.columns:
        return sc["model"].astype(str).str.contains("mock", case=False).any()
    return False


def score_status(tables: dict) -> tuple[str, str]:
    """(level, text) for the banner: level is 'mock', 'stub' or 'live'."""
    if is_mock(tables):
        return "mock", "MOCK scores: placeholder agent output until the real investor agents are merged."
    if tables.get("kb_version") == "stub":
        return "stub", "LIVE scores from the investor agents, using placeholder principles (knowledge base not connected yet)."
    note = " Ranking computed from scores (ranking file not found)." if tables.get("ranking_computed") else ""
    return "live", "LIVE scores from the investor agents." + note


def reports_dir(tables: dict) -> Path:
    """Mock reports go to reports/mock/ (gitignored); real ones to reports/."""
    return REPORTS_DIR / "mock" if is_mock(tables) else REPORTS_DIR


def _read(path: Path) -> pd.DataFrame | None:
    path = Path(path)
    if not path.exists():
        return None
    try:
        return pd.read_parquet(path)
    except Exception as exc:  # noqa: BLE001 - surface but don't crash the app
        print(f"[tables] could not read {path}: {exc}")
        return None


# ---------------------------------------------------------------------------
# loaders
# ---------------------------------------------------------------------------
def load_universe() -> pd.DataFrame:
    if UNIVERSE_CSV.exists():
        try:
            df = pd.read_csv(UNIVERSE_CSV)
            df.columns = [c.strip().lower() for c in df.columns]
            tcol = next(c for c in df.columns if c in ("ticker", "symbol"))
            scol = next((c for c in df.columns if c == "sector"), None) or next((c for c in df.columns if "sector" in c), None)
            ncol = next((c for c in df.columns if c in ("name", "company", "company_name")), None)
            out = pd.DataFrame({"ticker": norm_tickers(df[tcol])})
            out["sector"] = df[scol].fillna(OTHER_SECTOR).map(sector_label) if scol else OTHER_SECTOR
            out["name"] = df[ncol].astype(str) if ncol else ""
            return out
        except Exception as exc:  # noqa: BLE001
            print(f"[tables] universe.csv unreadable ({exc}); using fallback list")
    out = pd.DataFrame(FALLBACK_UNIVERSE, columns=["ticker", "sector"])
    out["sector"] = out["sector"].map(sector_label)
    out["name"] = ""
    return out


def pick_kb_version(sc: pd.DataFrame) -> str:
    """The data contract says rankings and the frontend filter on ONE kb_version.

    LENS_KB_VERSION wins if set. Otherwise the newest real knowledge-base version
    (the one with the latest scoring date, then the latest stored row); 'stub' only
    when no real version exists yet.
    """
    forced = os.getenv("LENS_KB_VERSION")
    if forced:
        return forced
    v = sc.assign(_v=sc["kb_version"].astype(str))
    real = v[v["_v"] != "stub"]
    pool = real if len(real) else v
    sort_cols = ["date"] + (["ingested_at"] if "ingested_at" in pool.columns else [])
    return str(pool.sort_values(sort_cols).iloc[-1]["_v"])


def select_scores(sc: pd.DataFrame) -> pd.DataFrame:
    """One Signal row per (ticker, date, investor), from one kb_version.

    lulu's scores table can hold several runs per key (model / mode / kb_version).
    Keep: not abstained; one kb_version (see pick_kb_version); per key 'live' over
    'blind' (history is scored blind, daily runs live, so both are kept across dates);
    then the most recently stored row.
    """
    sc = sc.copy()
    if "abstained" in sc.columns:
        sc = sc[~sc["abstained"].fillna(False).astype(bool)]
    if "kb_version" in sc.columns and len(sc):
        sc = sc[sc["kb_version"].astype(str) == pick_kb_version(sc)]
    sc["_blind"] = (sc["mode"].astype(str) == "blind").astype(int) if "mode" in sc.columns else 0
    order = ["ticker", "date", "investor", "_blind"] + (["ingested_at"] if "ingested_at" in sc.columns else [])
    asc = [True, True, True, True] + ([False] if "ingested_at" in sc.columns else [])
    sc = sc.sort_values(order, ascending=asc).drop_duplicates(["ticker", "date", "investor"])
    return sc.drop(columns="_blind").reset_index(drop=True)


def compute_ranking(scores: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """The agreed ranking rule (same columns as Ninon's table).

    Per date: z-score each investor's score across tickers; composite = mean of the
    available z-scores; disagreement = max - min of the z-scores; rank 1 = strongest.
    A null score (veto / abstain) is not available: it stays out of the composite
    instead of counting as an average view. Tickers missing from the universe get
    sector 'Other'; a ticker with no available score ranks last.
    """
    s = scores[["date", "ticker", "investor", "score"]].copy()
    s["score"] = pd.to_numeric(s["score"], errors="coerce")
    g = s.groupby(["date", "investor"])["score"]
    std = g.transform("std", ddof=0).replace(0, np.nan)
    z = (s["score"] - g.transform("mean")) / std
    s["z"] = z.where(s["score"].isna(), z.fillna(0.0))  # all-equal scores -> 0; null scores stay null
    # groupby/unstack keeps a (date, ticker) row even when every lens is null (pivot_table would drop it)
    z = s.groupby(["date", "ticker", "investor"])["z"].mean().unstack("investor").reindex(columns=INVESTORS)
    out = z.add_prefix("score_").reset_index()
    zcols = [f"score_{i}" for i in INVESTORS]
    out["composite"] = out[zcols].mean(axis=1, skipna=True)
    out["disagreement"] = out[zcols].max(axis=1) - out[zcols].min(axis=1)
    out["n_investors"] = out[zcols].notna().sum(axis=1)
    out = out.merge(universe[["ticker", "sector"]], on="ticker", how="left")
    out["sector"] = out["sector"].fillna(OTHER_SECTOR)
    rank = dict(ascending=False, method="min", na_option="bottom")
    out["rank_overall"] = out.groupby("date")["composite"].rank(**rank).astype(int)
    out["rank_sector"] = out.groupby(["date", "sector"])["composite"].rank(**rank).astype(int)
    cols = ["date", "ticker", "sector", *zcols, "composite", "rank_overall", "rank_sector",
            "disagreement", "n_investors"]
    return out[cols].sort_values(["date", "rank_overall"]).reset_index(drop=True)


def prepare(t: dict) -> dict:
    """Normalise types so the report and app never worry about formats."""
    uni = t["universe"]
    for name, df in list(t.items()):
        if not isinstance(df, pd.DataFrame) or name == "universe":
            continue
        df = df.copy()
        if "ticker" in df.columns:
            df["ticker"] = norm_tickers(df["ticker"])
        if "date" in df.columns:
            df["date"] = to_date_str(df["date"])
        if "as_of" in df.columns:
            df["as_of_date"] = to_date_str(df["as_of"])
        t[name] = df

    p = t.get("prices")
    if p is not None and len(p):
        # prefer Tiingo when both Tiingo and yfinance rows exist for a day
        if "source" in p.columns:
            p = p.assign(_pri=(p["source"].astype(str).str.lower() != "tiingo").astype(int))
            p = p.sort_values(["ticker", "date", "_pri"]).drop_duplicates(["ticker", "date"]).drop(columns="_pri")
        px = p["adj_close"] if "adj_close" in p.columns else p["close"]
        p["px"] = px.fillna(p["close"]) if "close" in p.columns else px
        t["prices"] = p.sort_values(["ticker", "date"]).reset_index(drop=True)

    sc = t.get("scores")
    if sc is not None and len(sc):
        sc["investor"] = sc["investor"].map(norm_investor)
        t["scores"] = select_scores(sc)
        if "kb_version" in t["scores"].columns and len(t["scores"]):
            t["kb_version"] = str(t["scores"]["kb_version"].iloc[0])
    t["score_scale"] = detect_scale(t.get("scores"))

    rk = t.get("ranking")
    if (rk is None or rk.empty) and t.get("scores") is not None and len(t["scores"]):
        rk = compute_ranking(t["scores"], uni)
        t["ranking_computed"] = True
    if rk is not None and len(rk):
        if "sector" not in rk.columns:
            rk = rk.merge(uni[["ticker", "sector"]], on="ticker", how="left")
        rk["sector"] = rk["sector"].fillna(OTHER_SECTOR).map(sector_label)
        t["ranking"] = rk.sort_values(["date", "rank_overall"]).reset_index(drop=True)
    return t


def load_tables(source: str | None = None) -> dict:
    src = source or SOURCE
    t: dict = {"universe": load_universe(), "source": src}
    for name in MARKET_TABLES:
        t[name] = _read(MARKET_DIR / f"{name}.parquet")
    t["scores"] = _read(SCORE_PATHS[src]["scores"])
    t["ranking"] = _read(SCORE_PATHS[src]["ranking"])
    return prepare(t)


def _norm_doc(s) -> str:
    """'duan__段永平博客文章合集_2006-2018_' and '段永平/段永平博客文章合集（2006-2018）.md' -> same key."""
    s = str(s)
    s = s.split("__", 1)[1] if "__" in s else s
    s = s.split("/", 1)[1] if "/" in s else s
    s = re.sub(r"\.md$", "", s)
    return re.sub(r"[\s_()（）\[\]]+", "_", s).strip("_").lower()


def source_urls() -> dict:
    """normalised source_doc -> source_url, from data/sources.csv (empty if no urls yet)."""
    if not SOURCES_CSV.exists():
        return {}
    try:
        df = pd.read_csv(SOURCES_CSV, encoding="utf-8-sig", dtype=str).fillna("")
        if "source_url" not in df.columns or "file" not in df.columns:
            return {}
        return {_norm_doc(f): u for f, u in zip(df["file"], df["source_url"]) if u.startswith("http")}
    except Exception as exc:  # noqa: BLE001
        print(f"[tables] could not read sources.csv: {exc}")
        return {}


def load_cards() -> dict:
    """card id -> {person, principle, quote, source, url}, for showing what a score cited.

    Reads Jack's committed card files (knowledge_base/cards/*.yaml), links each card to
    its source via data/sources.csv, and adds lulu's placeholder principles
    (src/agents/kb_stub.py) when present.
    """
    cards: dict = {}
    urls = source_urls()
    try:
        import yaml

        for f in sorted(CARDS_DIR.glob("*.yaml")):
            for c in yaml.safe_load(f.read_text(encoding="utf-8")) or []:
                if isinstance(c, dict) and c.get("card_id"):
                    cards[c["card_id"]] = {
                        "person": c.get("person", ""), "principle": c.get("principle", ""),
                        "quote": c.get("quote", ""), "source": c.get("source", ""),
                        "lens": c.get("lens", []), "date": str(c.get("date", "")),
                        "explanation": c.get("explanation", ""),
                        "url": urls.get(_norm_doc(c.get("source_doc", "")), ""),
                    }
    except Exception as exc:  # noqa: BLE001
        print(f"[tables] could not read cards: {exc}")
    try:
        from src.agents.kb_stub import STUB

        for inv, rows in STUB.items():
            for cid, text in rows:
                cards.setdefault(cid, {"person": INVESTOR_NAMES.get(inv, inv), "principle": text,
                                       "quote": "", "source": "placeholder principle (kb_stub)",
                                       "lens": [inv], "date": "", "explanation": "", "url": ""})
    except Exception:  # noqa: BLE001 - stub not merged yet
        pass
    return cards


# ---------------------------------------------------------------------------
# derived views used by both report and app
# ---------------------------------------------------------------------------
def ranking_dates(t: dict) -> list[str]:
    rk = t.get("ranking")
    if rk is None or rk.empty:
        return []
    return sorted(rk["date"].unique().tolist())


def pick_date(t: dict, date: str | None) -> str:
    dates = ranking_dates(t)
    if not dates:
        src = t.get("source", SOURCE)
        paths = SCORE_PATHS.get(src, {})
        hint = ("run python scripts/make_fixture.py" if src == "mock"
                else f"expected {paths.get('scores')} and/or {paths.get('ranking')}")
        raise SystemExit(f"No ranking rows found for source '{src}': {hint}.")
    if date is None:
        return dates[-1]
    eligible = [d for d in dates if d <= date]
    if not eligible:
        raise SystemExit(f"No ranking on or before {date}. First ranking date is {dates[0]}.")
    return eligible[-1]


def prev_date(t: dict, date: str) -> str | None:
    earlier = [d for d in ranking_dates(t) if d < date]
    return earlier[-1] if earlier else None


def scores_on(t: dict, date: str) -> pd.DataFrame:
    """Latest Signal row per (ticker, investor) with date <= `date`."""
    sc = t.get("scores")
    if sc is None or sc.empty:
        return pd.DataFrame(columns=["ticker", "investor", "score", "confidence", "reasoning"])
    sc = sc[sc["date"] <= date]
    return sc.sort_values("date").groupby(["ticker", "investor"], as_index=False).tail(1)


def raw_pivot(t: dict, date: str) -> pd.DataFrame:
    """ticker x investor raw scores for the day (index named 'ticker', null = veto / no score)."""
    s = scores_on(t, date)
    if s.empty:  # e.g. a ranking file but no scores file yet
        return pd.DataFrame(columns=INVESTORS, index=pd.Index([], name="ticker"), dtype=float)
    s = s.assign(score=pd.to_numeric(s["score"], errors="coerce"))
    pv = s.groupby(["ticker", "investor"])["score"].last().unstack("investor")
    return pv.reindex(columns=INVESTORS)


def use_raw(day: pd.DataFrame) -> bool:
    """Show raw lens scores when there are any for the day, else the ranking's z-scores."""
    cols = [f"raw_{i}" for i in INVESTORS]
    return all(c in day.columns for c in cols) and bool(day[cols].notna().any().any())


def news_window(news: pd.DataFrame, start: str, end: str) -> tuple[pd.DataFrame, str]:
    """News public between start and end (inclusive), by as_of (contract: no look-ahead)."""
    col = "as_of_date" if "as_of_date" in news.columns else "date"
    return news[(news[col] >= start) & (news[col] <= end)], col


def returns_view(prices: pd.DataFrame | None) -> pd.DataFrame | None:
    """Derived returns instead of raw vendor prices (R8: no raw Tiingo data on screen or to the chatbot)."""
    if prices is None or prices.empty or "px" not in prices.columns:
        return None
    p = prices[["ticker", "date", "px"]].dropna(subset=["px"]).sort_values(["ticker", "date"])
    g = p.groupby("ticker")["px"]
    out = p[["ticker", "date"]].copy()
    out["ret_1d"] = g.pct_change().round(6)
    out["index_100"] = (p["px"] / g.transform("first") * 100).round(4)
    return out.reset_index(drop=True)


def day_view(t: dict, date: str) -> pd.DataFrame:
    """One row per ticker for `date`: ranking columns + raw scores + rank change + 1d/1m return."""
    rk = t["ranking"]
    day = rk[rk["date"] == date].copy()
    raw = raw_pivot(t, date).add_prefix("raw_").reset_index()
    day = day.merge(raw, on="ticker", how="left")

    pd_ = prev_date(t, date)
    if pd_ is not None:
        prev = rk[rk["date"] == pd_][["ticker", "rank_overall"]].rename(columns={"rank_overall": "rank_prev"})
        day = day.merge(prev, on="ticker", how="left")
        day["rank_change"] = day["rank_prev"] - day["rank_overall"]  # + = moved up
    else:
        day["rank_prev"] = float("nan")
        day["rank_change"] = float("nan")

    rets = returns_on(t, date)
    if rets is not None:
        day = day.merge(rets, on="ticker", how="left")
    return day.sort_values("rank_overall").reset_index(drop=True)


def returns_on(t: dict, date: str) -> pd.DataFrame | None:
    p = t.get("prices")
    if p is None or p.empty:
        return None
    p = p[p["date"] <= date]
    rows = []
    for tk, g in p.groupby("ticker"):
        px = g["px"].dropna().to_numpy()
        if len(px) < 2:
            continue
        r1 = px[-1] / px[-2] - 1
        r21 = px[-1] / px[-22] - 1 if len(px) >= 22 else float("nan")
        rows.append({"ticker": tk, "ret_1d": r1, "ret_1m": r21, "px_date": g["date"].iloc[-1]})
    return pd.DataFrame(rows) if rows else None


def first_sentence(text, limit: int = 180) -> str:
    if text is None or (isinstance(text, float) and pd.isna(text)):
        return ""
    s = " ".join(str(text).split())
    for sep in (". ", "; "):
        if sep in s[: limit + 40]:
            s = s.split(sep)[0] + "."
            break
    return s if len(s) <= limit else s[: limit - 1].rstrip() + "…"


def stance_label(row) -> str:
    st = row.get("stance") if hasattr(row, "get") else None
    return f" ({st})" if isinstance(st, str) and st else ""


_WORD = re.compile(r"[a-z]{3,}|[一-鿿]")
_PERSON = {"buffett": "巴菲特", "munger": "芒格", "duan": "段永平"}
_BUFFETT_AUTHOR = {"巴菲特", "buffett", "warren buffett"}
_ISO_DATE = re.compile(r"\d{4}-\d{2}-\d{2}$")


def card_allowed(person, date, before_date: str | None) -> bool:
    """Date rule for ONE card, by its author (not by the lens asking):
    never published after before_date; Buffett's own material also never after BUFFETT_CUTOFF,
    whichever lens it is tagged for; an undated card is skipped whenever a date limit applies."""
    limit = before_date
    if BUFFETT_CUTOFF and str(person).strip().lower() in _BUFFETT_AUTHOR:
        limit = min(limit, BUFFETT_CUTOFF) if limit else BUFFETT_CUTOFF
    if not limit:
        return True
    d = "" if _na(date) else str(date)[:10]
    return bool(_ISO_DATE.match(d)) and d <= limit


def keyword_cards(cards: dict, investor: str, query: str, k: int = 5, before_date: str | None = None) -> list[dict]:
    """Offline fallback when the vector DB isn't built locally: keyword overlap over the cards.

    before_date is the scoring date; the Buffett cutoff is applied per card author (card_allowed).
    """
    q = set(_WORD.findall(query.lower()))
    person = _PERSON.get(investor, investor)
    hits = []
    for cid, c in cards.items():
        lens = c.get("lens") or []
        if investor not in lens and c.get("person") not in (person, INVESTOR_NAMES.get(investor)):
            continue
        if not card_allowed(c.get("person"), c.get("date"), before_date):
            continue
        text = " ".join(str(c.get(f, "")) for f in ("principle", "quote", "explanation")).lower()
        score = len(q & set(_WORD.findall(text)))
        if score:
            hits.append((score, cid, c))
    hits.sort(key=lambda h: (-h[0], h[1]))
    return [{"id": cid, "investor": investor, "source_id": c.get("source", ""), "date": c.get("date", ""),
             "type": "card", "url": c.get("url", ""), "text": (c.get("quote") or "") + " | " + c.get("principle", "")}
            for _, cid, c in hits[:k]]


# ---------------------------------------------------------------------------
# tiers (docs/scores_format_handover.md, docs/tier_display_proposal.md)
# Each lens puts a stock in one tier: fit / watch / no. A stock changes tier only when its
# score passes the line by TIER_BUFFER (src/agents/tiers.py), so tier changes are real alerts.
# ---------------------------------------------------------------------------
TIERS = ["fit", "watch", "no"]
TIER_LABEL = {"fit": "fits the framework", "watch": "worth watching", "no": "does not fit"}
TIER_FIT, TIER_WATCH, TIER_BUFFER = 3.75, 3.0, 0.25  # same values as src/agents/tiers.py


def has_tiers(t: dict) -> bool:
    """True when the scores table carries the tier columns (value_lens format)."""
    sc = t.get("scores")
    return sc is not None and "tier" in sc.columns and bool(sc["tier"].notna().any())


def _as_bool(v) -> bool:
    if _na(v):
        return False
    if isinstance(v, str):
        return v.strip().lower() in ("true", "1", "yes")
    return bool(v)


def veto_list(v) -> list[str]:
    """vetoes arrive as a JSON list of strings or of small dicts; return readable strings."""
    if _na(v):
        return []
    items = v
    if isinstance(v, str):
        try:
            items = json.loads(v)
        except ValueError:
            return [v] if v.strip() not in ("", "[]") else []
    if isinstance(items, dict):
        items = [items]
    out = []
    for x in items if isinstance(items, (list, tuple)) else list(items):
        if isinstance(x, dict):
            key = next((k for k in ("label", "rule", "name", "reason", "text", "veto") if x.get(k)), None)
            out.append(str(x[key]) if key else ", ".join(str(y) for y in x.values()))
        elif not _na(x) and str(x).strip():
            out.append(str(x))
    return out


def scored_dates(t: dict) -> list[str]:
    sc = t.get("scores")
    return [] if sc is None or sc.empty else sorted(sc["date"].unique().tolist())


def prev_scored_date(t: dict, date: str) -> str | None:
    earlier = [d for d in scored_dates(t) if d < date]
    return earlier[-1] if earlier else None


def tier_board(t: dict, date: str) -> pd.DataFrame:
    """One row per (ticker, investor) scored on `date`: tier, score, prev_tier, tier_changed, vetoes,
    prev_score (the lens score on the previous scored date) and sector. Sorted lens, tier, ticker A-Z."""
    cols = ["ticker", "investor", "tier", "score", "prev_tier", "tier_changed", "vetoes", "prev_score", "sector"]
    if not has_tiers(t):
        return pd.DataFrame(columns=cols)
    sc = t["scores"]
    d = sc[sc["date"] == date].copy()
    for c in ("prev_tier", "tier_changed", "vetoes", "valuation"):
        if c not in d.columns:
            d[c] = None
    d["score"] = pd.to_numeric(d["score"], errors="coerce")
    d["tier_changed"] = d["tier_changed"].map(_as_bool)
    d["vetoes"] = d["vetoes"].map(veto_list)
    prev = prev_scored_date(t, date)
    if prev is not None:
        p = sc[sc["date"] == prev][["ticker", "investor", "score"]].rename(columns={"score": "prev_score"})
        p["prev_score"] = pd.to_numeric(p["prev_score"], errors="coerce")
        d = d.merge(p, on=["ticker", "investor"], how="left")
    else:
        d["prev_score"] = float("nan")
    d = d.merge(t["universe"][["ticker", "sector"]], on="ticker", how="left")
    d["sector"] = d["sector"].fillna(OTHER_SECTOR)
    d["_i"] = d["investor"].map({k: n for n, k in enumerate(INVESTORS)})
    d["_t"] = d["tier"].map({k: n for n, k in enumerate(TIERS)})
    d = d.sort_values(["_i", "_t", "ticker"]).drop(columns=["_i", "_t"]).reset_index(drop=True)
    return d[cols + [c for c in d.columns if c not in cols]]


def tier_changes(t: dict, date: str) -> pd.DataFrame:
    """Rows of tier_board where tier_changed is true (the daily alerts)."""
    b = tier_board(t, date)
    return b[b["tier_changed"]].reset_index(drop=True) if len(b) else b


def tier_change_text(r) -> str:
    """'MU, Munger lens: watch → fit (3.9 → 4.1)'; a veto is named after the scores."""
    prev = r.get("prev_tier") if not _na(r.get("prev_tier")) else "new"
    s = f"{r['ticker']}, {LENS_SHORT.get(r['investor'], r['investor'])}: {prev} → {r['tier']}"
    s += f" ({fmt_score(r.get('prev_score'), 'lens5')} → {fmt_score(r.get('score'), 'lens5')})"
    v = r.get("vetoes") or []
    if not v:
        return s
    kind = "veto" if _na(r.get("score")) else "flag"  # a veto removes the score; a flag keeps it
    return s + f"; {kind}: {'; '.join(v)}"


def tier_from_score(score, investor: str, valuation=None) -> str:
    """Tier the score alone would give (no buffer); mirrors src/agents/tiers.raw_tier."""
    if _na(score):
        return "no"
    no_margin = investor == "buffett" and not _na(valuation) and float(valuation) <= 2
    if float(score) >= TIER_FIT and not no_margin:
        return "fit"
    return "watch" if float(score) >= TIER_WATCH else "no"


def held_by_buffer(r) -> bool:
    """True when the score alone points to another tier but the 0.25 buffer kept last period's tier
    (e.g. a 3.9 that stays in watch). Use it for the note 'held in tier by the 0.25 buffer'."""
    if _na(r.get("tier")) or _na(r.get("score")):
        return False
    return tier_from_score(r.get("score"), r.get("investor"), r.get("valuation")) != r.get("tier")
