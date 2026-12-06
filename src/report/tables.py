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
MARKET_TABLES = [
    "prices", "news", "filings", "fundamentals", "events",
    "macro_treasury", "macro_eia_nuclear",
]

INVESTORS = ["buffett", "munger", "duan"]
INVESTOR_NAMES = {"buffett": "Buffett", "munger": "Munger", "duan": "Duan Yongping"}
SECTOR_LABELS = {"nuclear_energy": "Nuclear / new energy", "chips": "Chips", "finance": "Finance"}
BUFFETT_CUTOFF = "2025-12-31"  # locked rule: Buffett material only up to 2025 (Greg Abel is CEO from 2026)


def kb_before(investor: str, date: str | None) -> str | None:
    """before_date for knowledge-base lookups, with the Buffett <= 2025 rule applied."""
    if investor == "buffett":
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
    if SOURCE == "mock":
        return True
    if sc is not None and "model" in sc.columns:
        return sc["model"].astype(str).str.contains("mock", case=False).any()
    return False


def score_status(tables: dict) -> tuple[str, str]:
    """(level, text) for the banner: level is 'mock', 'stub' or 'live'."""
    if is_mock(tables):
        return "mock", "MOCK scores: placeholder agent output until the real investor agents are merged."
    sc = tables.get("scores")
    if sc is not None and "kb_version" in sc.columns and (sc["kb_version"].astype(str) == "stub").all():
        return "stub", "LIVE scores from the investor agents, using placeholder principles (knowledge base not connected yet)."
    note = " Ranking computed from scores (ranking file not found)." if tables.get("ranking_computed") else ""
    return "live", "LIVE scores from the investor agents." + note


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
            out = pd.DataFrame({"ticker": df[tcol].astype(str).str.upper().str.strip()})
            out["sector"] = df[scol].map(sector_label) if scol else "Unknown"
            out["name"] = df[ncol].astype(str) if ncol else ""
            return out
        except Exception as exc:  # noqa: BLE001
            print(f"[tables] universe.csv unreadable ({exc}); using fallback list")
    out = pd.DataFrame(FALLBACK_UNIVERSE, columns=["ticker", "sector"])
    out["sector"] = out["sector"].map(sector_label)
    out["name"] = ""
    return out


def select_scores(sc: pd.DataFrame) -> pd.DataFrame:
    """One Signal row per (ticker, date, investor).

    lulu's scores table can hold several runs per key (model / mode / kb_version).
    Keep: not abstained, mode 'live' over 'blind', real knowledge base over 'stub',
    then the most recently stored row.
    """
    sc = sc.copy()
    if "abstained" in sc.columns:
        sc = sc[~sc["abstained"].fillna(False).astype(bool)]
    if "mode" in sc.columns and (sc["mode"] == "live").any():
        sc = sc[sc["mode"] == "live"]
    sc["_stub"] = (sc["kb_version"].astype(str) == "stub").astype(int) if "kb_version" in sc.columns else 0
    order = ["ticker", "date", "investor", "_stub"] + (["ingested_at"] if "ingested_at" in sc.columns else [])
    asc = [True, True, True, True] + ([False] if "ingested_at" in sc.columns else [])
    sc = sc.sort_values(order, ascending=asc).drop_duplicates(["ticker", "date", "investor"])
    return sc.drop(columns="_stub").reset_index(drop=True)


def compute_ranking(scores: pd.DataFrame, universe: pd.DataFrame) -> pd.DataFrame:
    """The agreed ranking rule (same columns as Ninon's table).

    Per date: z-score each investor's score across tickers; composite = mean of the
    available z-scores; disagreement = max - min of the z-scores; rank 1 = strongest.
    """
    s = scores[["date", "ticker", "investor", "score"]].copy()
    s["score"] = pd.to_numeric(s["score"], errors="coerce")
    g = s.groupby(["date", "investor"])["score"]
    std = g.transform("std", ddof=0).replace(0, np.nan)
    s["z"] = ((s["score"] - g.transform("mean")) / std).fillna(0.0)
    z = s.pivot_table(index=["date", "ticker"], columns="investor", values="z").reindex(columns=INVESTORS)
    out = z.add_prefix("score_").reset_index()
    zcols = [f"score_{i}" for i in INVESTORS]
    out["composite"] = out[zcols].mean(axis=1, skipna=True)
    out["disagreement"] = out[zcols].max(axis=1) - out[zcols].min(axis=1)
    out["n_investors"] = out[zcols].notna().sum(axis=1)
    out = out.merge(universe[["ticker", "sector"]], on="ticker", how="left")
    out["rank_overall"] = out.groupby("date")["composite"].rank(ascending=False, method="min").astype(int)
    out["rank_sector"] = out.groupby(["date", "sector"])["composite"].rank(ascending=False, method="min").astype(int)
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
            df["ticker"] = df["ticker"].astype(str).str.upper().str.strip()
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

    rk = t.get("ranking")
    if (rk is None or rk.empty) and t.get("scores") is not None and len(t["scores"]):
        rk = compute_ranking(t["scores"], uni)
        t["ranking_computed"] = True
    if rk is not None and len(rk):
        if "sector" in rk.columns:
            rk["sector"] = rk["sector"].map(sector_label)
        else:
            rk = rk.merge(uni[["ticker", "sector"]], on="ticker", how="left")
        t["ranking"] = rk.sort_values(["date", "rank_overall"]).reset_index(drop=True)
    return t


def load_tables(source: str | None = None) -> dict:
    src = source or SOURCE
    t: dict = {"universe": load_universe()}
    for name in MARKET_TABLES:
        t[name] = _read(MARKET_DIR / f"{name}.parquet")
    t["scores"] = _read(SCORE_PATHS[src]["scores"])
    t["ranking"] = _read(SCORE_PATHS[src]["ranking"])
    return prepare(t)


def load_cards() -> dict:
    """card id -> {person, principle, quote, source}, for showing what a score cited.

    Reads Jack's committed card files (knowledge_base/cards/*.yaml) and lulu's
    placeholder principles (src/agents/kb_stub.py) when present.
    """
    cards: dict = {}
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
                    }
    except Exception as exc:  # noqa: BLE001
        print(f"[tables] could not read cards: {exc}")
    try:
        from src.agents.kb_stub import STUB

        for inv, rows in STUB.items():
            for cid, text in rows:
                cards.setdefault(cid, {"person": INVESTOR_NAMES.get(inv, inv), "principle": text,
                                       "quote": "", "source": "placeholder principle (kb_stub)",
                                       "lens": [inv], "date": "", "explanation": ""})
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
        raise SystemExit("No ranking rows found. Run scripts/make_fixture.py or check SOURCE in src/report/tables.py.")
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
    """ticker x investor raw scores (-100..100) for the day."""
    s = scores_on(t, date)
    if s.empty:
        return pd.DataFrame(columns=INVESTORS)
    pv = s.pivot_table(index="ticker", columns="investor", values="score", aggfunc="last")
    return pv.reindex(columns=INVESTORS)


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


def keyword_cards(cards: dict, investor: str, query: str, k: int = 5, before_date: str | None = None) -> list[dict]:
    """Offline fallback when the vector DB isn't built locally: keyword overlap over the cards."""
    q = set(_WORD.findall(query.lower()))
    person = _PERSON.get(investor, investor)
    before_date = kb_before(investor, before_date)
    hits = []
    for cid, c in cards.items():
        lens = c.get("lens") or []
        if investor not in lens and c.get("person") not in (person, INVESTOR_NAMES.get(investor)):
            continue
        if before_date and c.get("date") and str(c["date"])[:10] > before_date:
            continue
        text = " ".join(str(c.get(f, "")) for f in ("principle", "quote", "explanation")).lower()
        score = len(q & set(_WORD.findall(text)))
        if score:
            hits.append((score, cid, c))
    hits.sort(key=lambda h: (-h[0], h[1]))
    return [{"id": cid, "investor": investor, "source_id": c.get("source", ""), "date": c.get("date", ""),
             "type": "card", "text": (c.get("quote") or "") + " | " + c.get("principle", "")}
            for _, cid, c in hits[:k]]
