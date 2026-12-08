"""Shared config and loaders for the daily report and the Streamlit app.

Everything the product layer reads goes through load_tables(). The score source is
automatic: "real" when data/market/scores.parquet exists (lulu's value_lens export),
otherwise "mock" (python scripts/make_fixture.py). LENS_SOURCE=real|mock overrides.

Scores follow docs/scores_format_handover.md: one row per ticker x date x investor
(key also model, mode, kb_version) with a 1.0-5.0 lens score and a tier
(fit / watch / no, with prev_tier and tier_changed), vetoes, the six subscores,
subscore_detail, missing_inputs, runs and score_spread. The product shows tiers,
not a 1-24 ranking; dates come from the scores (no ranking file is needed).
"""
from __future__ import annotations

import json
import os
import re
from pathlib import Path
from urllib.parse import urlparse

import pandas as pd

ROOT = Path(__file__).resolve().parents[2]

# --- score source ------------------------------------------------------------
REAL_SCORES = ROOT / "data" / "market" / "scores.parquet"  # lulu: src/agents/export_scores.py (daily-score workflow)
MOCK_SCORES = ROOT / "data" / "mock" / "scores.parquet"    # python scripts/make_fixture.py (gitignored)
SCORE_PATHS = {"mock": {"scores": MOCK_SCORES}, "real": {"scores": REAL_SCORES}}
SOURCE = os.getenv("LENS_SOURCE") or ("real" if REAL_SCORES.exists() else "mock")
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

# Tiers (docs/tier_display_proposal.md). The rules live in lulu's src/agents/tiers.py; the product
# only displays the stored tier and quotes the thresholds in its notes.
TIERS = ["fit", "watch", "no"]
TIER_LABEL = {"fit": "Fit", "watch": "Watch", "no": "No"}
TIER_TEXT = {"fit": "fits the framework", "watch": "worth watching", "no": "does not fit"}
try:
    from src.agents.tiers import BUFFER as TIER_BUFFER, FIT as TIER_FIT, WATCH as TIER_WATCH
except Exception:  # noqa: BLE001 - keep the product running if the scoring package moves
    TIER_FIT, TIER_WATCH, TIER_BUFFER = 3.75, 3.0, 0.25
TIER_NOTE = (f"Tiers: Fit = score ≥ {TIER_FIT} and no veto (the Buffett lens also needs valuation above 2); "
             f"Watch = {TIER_WATCH} to {TIER_FIT}; No = below {TIER_WATCH} or a blocking veto. A company only changes "
             f"tier when its score clears the boundary by {TIER_BUFFER}, so a score just past a line can keep "
             "last period's tier.")
SUBSCORES = ["moat", "management", "financials", "valuation", "risk", "understandability"]
SUBSCORE_LABEL = {"moat": "Moat", "management": "Management", "financials": "Financials",
                  "valuation": "Valuation", "risk": "Risk", "understandability": "Understandability"}

# Score scale: 1.0-5.0 lens scores (value_lens); -100..+100 for the old stance x confidence format.
# Detected from the data; force with env LENS_SCORE_SCALE=pm100 or lens5.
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


def _bools(s: pd.Series) -> pd.Series:
    """tier_changed / abstained as real booleans (they may arrive as bool, 0/1 or 'True'/'False')."""
    if s.dtype == bool:
        return s
    m = {"true": True, "1": True, "yes": True, "false": False, "0": False, "no": False}
    return s.map(lambda v: False if _na(v) else (bool(v) if isinstance(v, (bool, int, float)) else m.get(str(v).strip().lower(), False)))


def detect_scale(scores: pd.DataFrame | None) -> str:
    forced = os.getenv("LENS_SCORE_SCALE")
    if forced in SCALES:
        return forced
    if scores is None or "score" not in scores.columns:
        return "lens5"
    s = pd.to_numeric(scores["score"], errors="coerce").dropna()
    return "lens5" if len(s) == 0 or (s.min() >= 1 and s.max() <= 5) else "pm100"


def scale_text(scale: str) -> str:
    return "1.0 to 5.0" if scale == "lens5" else "-100 to +100"


def fmt_score(v, scale: str = "lens5") -> str:
    """One lens score for display; a null score (blocking veto, or not scored) is 'veto / no score'."""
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
    """cited_chunk_ids / key_points / risks / vetoes / missing_inputs arrive as JSON strings, lists or arrays."""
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


def as_dict(x) -> dict:
    """subscore_detail arrives as a JSON object string (or already a dict)."""
    if isinstance(x, dict):
        return x
    if _na(x) or not str(x).strip():
        return {}
    try:
        v = json.loads(str(x))
        return v if isinstance(v, dict) else {}
    except ValueError:
        return {}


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
        return "mock", "MOCK scores: placeholder data in the value_lens format (scripts/make_fixture.py), not real results."
    if tables.get("kb_version") == "stub":
        return "stub", "Scores from the investor agents, using placeholder principles (knowledge base not connected yet)."
    return "live", f"Scores from the value_lens agents (knowledge base {tables.get('kb_version', 'n/a')})."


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
    any other mode ('backtest', 'blind', ...), so the daily run wins on a date that
    was also scored another way while other dates keep their only rows; then the
    most recently stored row.
    """
    sc = sc.copy()
    if "abstained" in sc.columns:
        sc = sc[~sc["abstained"].fillna(False).astype(bool)]
    if "kb_version" in sc.columns and len(sc):
        sc = sc[sc["kb_version"].astype(str) == pick_kb_version(sc)]
    sc["_not_live"] = (sc["mode"].astype(str) != "live").astype(int) if "mode" in sc.columns else 0
    order = ["ticker", "date", "investor", "_not_live"] + (["ingested_at"] if "ingested_at" in sc.columns else [])
    asc = [True, True, True, True] + ([False] if "ingested_at" in sc.columns else [])
    sc = sc.sort_values(order, ascending=asc).drop_duplicates(["ticker", "date", "investor"])
    return sc.drop(columns="_not_live").reset_index(drop=True)


def _tidy_scores(sc: pd.DataFrame, uni: pd.DataFrame) -> pd.DataFrame:
    """Types the views rely on: numeric score and subscores, lower-case tiers, boolean tier_changed, sector."""
    sc = sc.copy()
    for c in ["score", "score_spread", *SUBSCORES]:
        if c in sc.columns:
            sc[c] = pd.to_numeric(sc[c], errors="coerce")
    for c in ("tier", "prev_tier"):
        if c in sc.columns:
            sc[c] = sc[c].map(lambda v: None if _na(v) else str(v).strip().lower())
    sc["tier_changed"] = _bools(sc["tier_changed"]) if "tier_changed" in sc.columns else False
    if "runs" in sc.columns:
        sc["runs"] = pd.to_numeric(sc["runs"], errors="coerce")
    sc = sc.drop(columns=[c for c in ("sector", "name") if c in sc.columns])
    sc = sc.merge(uni[["ticker", "sector", "name"]], on="ticker", how="left")
    sc["sector"] = sc["sector"].fillna(OTHER_SECTOR)
    sc["name"] = sc["name"].fillna("")
    return sc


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
        if "tier" not in sc.columns:  # the pre-value_lens format (stance x confidence, no tiers)
            t["format_error"] = ("The scores table has no `tier` column (old format). Real scores follow "
                                 "docs/scores_format_handover.md; for mock data run python scripts/make_fixture.py.")
            t["scores"] = None
        else:
            sc["investor"] = sc["investor"].map(norm_investor)
            sc = _tidy_scores(select_scores(sc), uni)
            t["scores"] = sc
            if "kb_version" in sc.columns and len(sc):
                t["kb_version"] = str(sc["kb_version"].iloc[0])
    t["score_scale"] = detect_scale(t.get("scores"))
    return t


def load_tables(source: str | None = None) -> dict:
    src = source or SOURCE
    t: dict = {"universe": load_universe(), "source": src}
    for name in MARKET_TABLES:
        t[name] = _read(MARKET_DIR / f"{name}.parquet")
    t["scores"] = _read(SCORE_PATHS[src]["scores"])
    return prepare(t)


def _norm_doc(s) -> str:
    """'duan__段永平博客文章合集_2006-2018_' and '段永平/段永平博客文章合集（2006-2018）.md' -> same key."""
    s = str(s)
    s = s.split("__", 1)[1] if "__" in s else s
    s = s.split("/", 1)[1] if "/" in s else s
    s = re.sub(r"\.md$", "", s)
    return re.sub(r"[\s_()（）\[\]]+", "_", s).strip("_").lower()


NON_PUBLIC_HOSTS = ("pan.baidu.com", "yun.baidu.com")  # cloud-drive shares: a login page asking for a code
NO_PUBLIC_LINK = "(no public link)"


def is_public_url(url) -> bool:
    """A source link a viewer can open: http(s), not a Baidu cloud share, no extraction code (pwd=)."""
    if not isinstance(url, str) or not url.startswith("http"):
        return False
    host = (urlparse(url).hostname or "").lower()
    if any(host == h or host.endswith("." + h) for h in NON_PUBLIC_HOSTS):
        return False
    return "pwd=" not in url.lower()


def public_url(url) -> str:
    return url if is_public_url(url) else ""


def source_index() -> dict:
    """normalised source_doc -> {title, url (public only, else ''), has_link (any http url on file)} from data/sources.csv.

    When a document's own url is not public, another row for the same document (same normalised file
    name or same title) with a public url is used instead.
    """
    if not SOURCES_CSV.exists():
        return {}
    try:
        df = pd.read_csv(SOURCES_CSV, encoding="utf-8-sig", dtype=str).fillna("")
        if "source_url" not in df.columns or "file" not in df.columns:
            return {}
        if "title" not in df.columns:
            df["title"] = ""
        df["nkey"] = df["file"].map(_norm_doc)
        df["ntitle"] = df["title"].map(_norm_doc)
        df["public"] = df["source_url"].map(public_url)
        alt_by_key = df[df["public"] != ""].groupby("nkey")["public"].first().to_dict()
        alt_by_title = df[(df["public"] != "") & (df["ntitle"] != "")].groupby("ntitle")["public"].first().to_dict()
        out = {}
        for r in df.itertuples(index=False):
            url = r.public or alt_by_key.get(r.nkey, "") or alt_by_title.get(r.ntitle, "")
            out[r.nkey] = {"title": r.title or r.file, "url": url, "has_link": r.source_url.startswith("http")}
        return out
    except Exception as exc:  # noqa: BLE001
        print(f"[tables] could not read sources.csv: {exc}")
        return {}


def source_urls() -> dict:
    """normalised source_doc -> public source_url, from data/sources.csv (non-public links left out)."""
    return {k: v["url"] for k, v in source_index().items() if v["url"]}


def load_cards() -> dict:
    """card id -> {person, principle, quote, source, url}, for showing what a score cited.

    Reads Jack's committed card files (knowledge_base/cards/*.yaml), links each card to
    its source via data/sources.csv, and adds lulu's placeholder principles
    (src/agents/kb_stub.py) when present.
    """
    cards: dict = {}
    index = source_index()
    try:
        import yaml

        for f in sorted(CARDS_DIR.glob("*.yaml")):
            for c in yaml.safe_load(f.read_text(encoding="utf-8")) or []:
                if isinstance(c, dict) and c.get("card_id"):
                    s = index.get(_norm_doc(c.get("source_doc", "")))
                    url = s["url"] if s else ""
                    label = c.get("source", "")
                    if s and not url and s["has_link"]:  # only a non-public link on file (e.g. a Baidu share)
                        label = f"{s['title'] or label} {NO_PUBLIC_LINK}"
                    cards[c["card_id"]] = {
                        "person": c.get("person", ""), "principle": c.get("principle", ""),
                        "quote": c.get("quote", ""), "source": c.get("source", ""),
                        "lens": c.get("lens", []), "date": str(c.get("date", "")),
                        "explanation": c.get("explanation", ""), "when_to_use": c.get("when_to_use", ""),
                        "url": url, "source_label": label,
                    }
    except Exception as exc:  # noqa: BLE001
        print(f"[tables] could not read cards: {exc}")
    try:
        from src.agents.kb_stub import STUB

        for inv, rows in STUB.items():
            for cid, text in rows:
                cards.setdefault(cid, {"person": INVESTOR_NAMES.get(inv, inv), "principle": text,
                                       "quote": "", "source": "placeholder principle (kb_stub)",
                                       "lens": [inv], "date": "", "explanation": "", "url": "",
                                       "source_label": "placeholder principle (kb_stub)"})
    except Exception:  # noqa: BLE001 - stub not merged yet
        pass
    return cards


def card_source_md(card: dict) -> str:
    """The source of one card as markdown: a link when it has a public url, else its label as text
    (a source whose only link is not public reads '<title> (no public link)')."""
    return md_link(card.get("source_label") or card.get("source") or "source", card.get("url"))


def card_link_fields(cid, url, source_id, cards: dict) -> tuple[str, str]:
    """(url, source_id) for a knowledge-base chunk: from the card registry when the id is known
    (public links only), else the chunk's own url if it is public."""
    c = cards.get(cid)
    if c:
        return c.get("url", ""), c.get("source_label") or c.get("source") or source_id
    return public_url(url), source_id


# ---------------------------------------------------------------------------
# dates
# ---------------------------------------------------------------------------
def score_dates(t: dict) -> list[str]:
    sc = t.get("scores")
    if sc is None or sc.empty:
        return []
    return sorted(sc["date"].dropna().unique().tolist())


def date_modes(t: dict) -> dict:
    """date -> 'live' / 'backtest' / ... (the mode of that date's rows), for labelling dates."""
    sc = t.get("scores")
    if sc is None or sc.empty or "mode" not in sc.columns:
        return {}
    return sc.groupby("date")["mode"].agg(lambda m: "live" if (m == "live").any() else str(m.iloc[0])).to_dict()


def dates_note(t: dict) -> str:
    """One line under a date picker: why the scoring dates are not continuous (daily live run vs a sparse backtest)."""
    modes = date_modes(t)
    live = sorted(d for d, m in modes.items() if m == "live")
    bt = sorted(d for d, m in modes.items() if m == "backtest")
    parts = []
    if live:
        parts.append(f"Daily scoring started on {live[0]}: one date per trading day since then.")
    if bt:
        gaps = {(pd.Timestamp(b) - pd.Timestamp(a)).days for a, b in zip(bt, bt[1:])}
        every = f", every {gaps.pop() // 7} weeks" if len(gaps) == 1 and next(iter(gaps)) % 7 == 0 else ""
        parts.append(f"Earlier dates are a backtest: {len(bt)} dates from {bt[0]} to {bt[-1]}{every}.")
    return " ".join(parts)


def date_label(t: dict, d: str) -> str:
    mode = date_modes(t).get(d)
    return d if mode in (None, "live") else f"{d} ({mode})"


def pick_date(t: dict, date: str | None) -> str:
    dates = score_dates(t)
    if not dates:
        if t.get("format_error"):
            raise SystemExit(t["format_error"])
        src = t.get("source", SOURCE)
        hint = ("run python scripts/make_fixture.py" if src == "mock"
                else f"expected {SCORE_PATHS.get(src, {}).get('scores')}")
        raise SystemExit(f"No scores found for source '{src}': {hint}.")
    if date is None:
        return dates[-1]
    eligible = [d for d in dates if d <= date]
    if not eligible:
        raise SystemExit(f"No scores on or before {date}. First scoring date is {dates[0]}.")
    return eligible[-1]


def prev_date(t: dict, date: str) -> str | None:
    earlier = [d for d in score_dates(t) if d < date]
    return earlier[-1] if earlier else None


# ---------------------------------------------------------------------------
# tier views used by both report and app
# ---------------------------------------------------------------------------
def day_scores(t: dict, date: str) -> pd.DataFrame:
    """One row per (ticker, investor) scored on `date`, plus prev_score (the score at the previous scoring date)."""
    sc = t.get("scores")
    if sc is None or sc.empty:
        return pd.DataFrame(columns=["ticker", "investor", "tier", "score", "prev_tier", "tier_changed",
                                     "prev_score", "sector", "name"])
    day = sc[sc["date"] == date].copy()
    pd_ = prev_date(t, date)
    if pd_ is not None:
        prev = sc[sc["date"] == pd_][["ticker", "investor", "score"]].rename(columns={"score": "prev_score"})
        day = day.merge(prev, on=["ticker", "investor"], how="left")
    else:
        day["prev_score"] = float("nan")
    return day.sort_values(["investor", "ticker"]).reset_index(drop=True)


def _wide(day: pd.DataFrame, col: str) -> pd.DataFrame:
    """ticker x investor for one column; groupby/unstack keeps null scores and every ticker."""
    return day.groupby(["ticker", "investor"])[col].first().unstack("investor").reindex(columns=INVESTORS)


def coverage_note(t: dict, day: pd.DataFrame) -> str | None:
    """A warning when fewer companies were scored on this date than the universe holds
    (src/run_daily.py keeps partial results when a scoring run stops early)."""
    n, u = day["ticker"].nunique(), len(t.get("universe", []))
    if u and n < u:
        missing = sorted(set(t["universe"]["ticker"]) - set(day["ticker"]))
        return (f"Incomplete day: {n} of {u} companies have scores for this date (missing: {', '.join(missing)}); "
                "the scoring run may have stopped early.")
    return None


def tier_board(day: pd.DataFrame) -> dict:
    """investor -> tier -> rows (A to Z) for that lens and tier."""
    return {i: {k: day[(day["investor"] == i) & (day["tier"] == k)].sort_values("ticker") for k in TIERS}
            for i in INVESTORS}


def company_view(t: dict, date: str, day: pd.DataFrame | None = None) -> pd.DataFrame:
    """One row per company: each lens's tier and score, the number of lenses in fit, 1d / 1m return."""
    day = day_scores(t, date) if day is None else day
    if day.empty:
        return pd.DataFrame(columns=["ticker", "sector", "name", "n_fit"])
    tiers, scores = _wide(day, "tier"), _wide(day, "score")
    out = tiers.add_prefix("tier_").join(scores.add_prefix("score_"))
    out["n_fit"] = (tiers == "fit").sum(axis=1)
    out = out.reset_index().merge(day.drop_duplicates("ticker")[["ticker", "sector", "name"]], on="ticker", how="left")
    rets = returns_on(t, date)
    if rets is not None:
        out = out.merge(rets, on="ticker", how="left")
    return out.sort_values(["n_fit", "ticker"], ascending=[False, True]).reset_index(drop=True)


def tier_changes(day: pd.DataFrame) -> pd.DataFrame:
    if day.empty or "tier_changed" not in day.columns:
        return day.iloc[0:0]
    ch = day[day["tier_changed"].astype(bool)].copy()
    ch["_order"] = ch["investor"].map({i: n for n, i in enumerate(INVESTORS)})
    return ch.sort_values(["ticker", "_order"]).drop(columns="_order")


def changes_by_lens(day: pd.DataFrame) -> dict:
    """investor -> that lens's tier changes on the day (A to Z), for every lens (empty frames included)."""
    ch = tier_changes(day)
    return {i: ch[ch["investor"] == i].sort_values("ticker") for i in INVESTORS}


def change_line(r) -> str:
    """'FSLR watch → no (flag: no margin of safety …)': ticker, previous → stored tier, veto or flag in brackets."""
    prev = "–" if _na(r.get("prev_tier")) else r["prev_tier"]
    vf = veto_flag(r)
    return f"{r['ticker']} {prev} → {r['tier']}" + (f" ({vf})" if vf else "")


def disagreements(day: pd.DataFrame) -> list[str]:
    """Tickers that are fit for at least one lens and no for another (A to Z)."""
    if day.empty:
        return []
    g = day.groupby("ticker")["tier"].agg(set)
    return sorted(tk for tk, tiers in g.items() if "fit" in tiers and "no" in tiers)


def agreement(day: pd.DataFrame) -> pd.DataFrame:
    """Lens x lens: share of companies in the same tier on this date (1.0 = identical tiers)."""
    wide = _wide(day, "tier") if len(day) else pd.DataFrame(columns=INVESTORS)

    def share(a: str, b: str) -> float:
        x, y = wide[a], wide[b]
        ok = x.notna() & y.notna()
        return float((x[ok] == y[ok]).mean()) if ok.any() else float("nan")

    return pd.DataFrame({b: [share(a, b) for a in INVESTORS] for b in INVESTORS}, index=INVESTORS)


def vetoes_of(row) -> list[str]:
    return as_list(row.get("vetoes")) if hasattr(row, "get") else []


def veto_split(row) -> tuple[list[str], list[str]]:
    """(blocking vetoes, flags) for one lens row (Ninon's review).

    An entry in `vetoes` is a blocking veto only when that lens's score is null; otherwise it is a
    flag and the score stays (e.g. the Buffett lens's "no margin of safety").
    """
    items = [v.strip().rstrip(".").strip() for v in vetoes_of(row)]
    items = [v for v in items if v]
    return (items, []) if _na(row.get("score")) else ([], items)


def veto_flag(row) -> str:
    """'veto: …' (null score) or 'flag: …' (score kept) or '' — one short phrase for listings."""
    vetoes, flags = veto_split(row)
    if vetoes:
        return "veto: " + "; ".join(vetoes)
    return "flag: " + "; ".join(flags) if flags else ""


def _num(x: float) -> str:
    """3.5, 4.0, 2.75, 0.25: two decimals without a trailing zero, but always one decimal."""
    s = f"{x:.2f}"
    return s[:-1] if s.endswith("0") else s


def tier_note(tier, score, investor: str, valuation) -> str | None:
    """Why the stored tier differs from what the score alone would give (no note for a blocking veto).

    The tier is never recomputed here; this only explains the change buffer and the Buffett
    margin-of-safety rule (src/agents/tiers.py), with numbers built from TIER_FIT/WATCH/BUFFER.
    """
    if _na(score) or tier not in TIERS:
        return None
    s, b = float(score), _num(TIER_BUFFER)
    if tier == "fit" and s < TIER_FIT:
        return f"Held in Fit by the {b} buffer (drops to Watch below {_num(TIER_FIT - TIER_BUFFER)})"
    if tier == "watch" and s >= TIER_FIT:
        if investor == "buffett" and not _na(valuation) and float(valuation) <= 2:
            return "Buffett lens needs valuation above 2 for Fit (margin of safety)"
        return f"Held in Watch by the {b} buffer (moves to Fit at {_num(TIER_FIT + TIER_BUFFER)})"
    if tier == "watch" and s < TIER_WATCH:
        return f"Held in Watch by the {b} buffer (drops to No below {_num(TIER_WATCH - TIER_BUFFER)})"
    if tier == "no" and s >= TIER_WATCH:
        return f"Held in No by the {b} buffer (moves to Watch at {_num(TIER_WATCH + TIER_BUFFER)})"
    return None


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


_EN_WORD = re.compile(r"[a-z]{3,}")
_CJK_RUN = re.compile(r"[一-鿿]{2,}")
_STOP = set("the and for are was were what which who whom whose does did has have had this that these those with from "
            "about into over under than then there their they them you your our out not but can could would should "
            "say says said lens lenses investor investors card cards principle principles".split())
# Most cards are written in Chinese: an English query also searches the Chinese term the cards use.
_GLOSSARY = {
    "circle of competence": "能力圈", "competence": "能力圈", "moat": "护城河", "moats": "护城河",
    "margin of safety": "安全边际", "intrinsic value": "内在价值", "management": "管理层", "culture": "企业文化",
    "benfen": "本分", "integrity": "诚信", "honesty": "诚信", "incentive": "激励", "incentives": "激励",
    "valuation": "估值", "price": "价格", "risk": "风险", "debt": "负债", "leverage": "杠杆",
    "buyback": "回购", "buybacks": "回购", "dividend": "分红", "capital allocation": "资本配置",
    "pricing power": "定价权", "competition": "竞争", "competitor": "竞争", "long term": "长期",
    "understand": "看懂", "simple": "简单", "brand": "品牌", "users": "用户", "customer": "客户",
    "owner earnings": "所有者收益", "float": "浮存金", "insurance": "保险", "bank": "银行",
    "technology": "技术", "mistake": "错误", "mistakes": "错误", "patience": "耐心", "compounding": "复利",
    "retained earnings": "留存收益", "free cash flow": "自由现金流", "return on capital": "资本回报",
    "inversion": "逆向", "invert": "逆向", "envy": "嫉妒", "leadership": "管理层", "ceo": "管理层",
}


def _query_terms(query: str) -> tuple[set, list]:
    """(English words without stop words, Chinese phrases incl. glossary translations of the English terms)."""
    q = str(query).lower()
    words = {w for w in _EN_WORD.findall(q) if w not in _STOP}
    phrases = _CJK_RUN.findall(q)
    phrases += [zh for en, zh in _GLOSSARY.items() if re.search(rf"\b{re.escape(en)}\b", q)]
    return words, list(dict.fromkeys(phrases))


def keyword_cards(cards: dict, investor: str, query: str, k: int = 5, before_date: str | None = None) -> list[dict]:
    """Offline fallback when the vector DB isn't built locally: keyword match over the cards.

    Score: English words in common (stop words left out) + 3 per Chinese phrase found in the card
    (the query's own Chinese, or the glossary term for an English one; else 1 per matching two-character piece).
    Like Jack's retrieval, the lens's own investor's cards come first (by score), then other cards tagged
    for the lens fill up.
    before_date is the scoring date; the Buffett cutoff is applied per card author (card_allowed).
    """
    words, phrases = _query_terms(query)
    person = _PERSON.get(investor, investor)
    hits = []
    for cid, c in cards.items():
        lens = c.get("lens") or []
        own = c.get("person") in (person, INVESTOR_NAMES.get(investor))
        if investor not in lens and not own:
            continue
        if not card_allowed(c.get("person"), c.get("date"), before_date):
            continue
        text = " ".join(str(c.get(f, "")) for f in ("principle", "quote", "explanation", "when_to_use")).lower()
        score = len(words & set(_EN_WORD.findall(text)))
        for p in phrases:
            score += 3 if p in text else sum(1 for i in range(len(p) - 1) if p[i:i + 2] in text)
        if score:
            hits.append((score, not own, cid, c))
    hits.sort(key=lambda h: (h[1], -h[0], h[2]))  # own investor's cards first, then by score, then id
    hits = [(s, cid, c) for s, _, cid, c in hits]
    return [{"id": cid, "investor": investor, "source_id": c.get("source_label") or c.get("source", ""),
             "date": c.get("date", ""), "type": "card", "url": public_url(c.get("url", "")),
             "text": (c.get("quote") or "") + " | " + c.get("principle", "")}
            for _, cid, c in hits[:k]]
