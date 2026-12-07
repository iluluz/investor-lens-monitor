"""Form 4 insider transactions -> data/derived/insider_trades.parquet (local; one row per transaction line).

python -m src.ingest.insiders [since]     default since 2025-06-01 (a trailing year for every history date)

Incremental: accessions already read are skipped. Parsed with edgartools (Form4.to_dataframe).
Used only as management evidence: open-market purchases (code P) and sales (S), the 10b5-1 flag,
and shares held after each transaction. The filings list also holds Form 4s where our company is the
reporting OWNER of another issuer's stock (Berkshire, Goldman funds): issuer_ticker tells them apart. as_of = the filing date (public from then on).
"""
import os
import sys

import pandas as pd

from src.common.config import DATA, env
from src.common.store import read

OUT = DATA / "derived" / "insider_trades.parquet"
COLS = {"Code": "code", "Shares": "shares", "Price": "price", "Date": "trade_date", "Insider": "insider",
        "Position": "position", "Remaining Shares": "remaining", "Transaction Type": "type",
        "Issuer": "issuer", "Ticker": "issuer_ticker"}


def fetch(since: str = "2025-06-01") -> dict:
    os.environ.setdefault("EDGAR_RATE_LIMIT_PER_SEC", env("EDGAR_RATE_LIMIT_PER_SEC") or "5")
    import edgar
    edgar.set_identity(env("EDGAR_IDENTITY", required=True))
    fl = read("filings")
    todo = fl[(fl["form"] == "4") & (fl["date"] >= since)]
    old = pd.read_parquet(OUT) if OUT.exists() else pd.DataFrame(columns=["accession"])
    todo = todo[~todo["accession"].isin(set(old["accession"]))]
    rows, errors = [], []
    for n, r in enumerate(todo.itertuples(), 1):
        try:
            f = edgar.get_by_accession_number(r.accession).obj()
            df = f.to_dataframe()
            plan = bool(getattr(f, "aff10b5_one", False))
        except Exception as e:  # noqa: BLE001  one filing failing must not stop the rest
            errors.append(f"{r.ticker} {r.accession}: {type(e).__name__}")
            continue
        if df is None or df.empty:  # keep a marker so the filing is not read again
            rows.append(pd.DataFrame([{"ticker": r.ticker, "accession": r.accession, "as_of": r.date, "code": ""}]))
            continue
        df = df.rename(columns=COLS)[[c for c in COLS.values() if c in df.rename(columns=COLS)]]
        rows.append(df.assign(ticker=r.ticker, accession=r.accession, as_of=r.date, plan_10b5_1=plan))
        if n % 200 == 0:
            print(f"{n}/{len(todo)}", flush=True)
    new = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    for c in ("shares", "price", "remaining"):
        if c in new:
            new[c] = pd.to_numeric(new[c], errors="coerce")
    if "trade_date" in new:
        new["trade_date"] = new["trade_date"].astype(str)
    out = pd.concat([old, new], ignore_index=True) if len(old) else new
    if len(out):
        OUT.parent.mkdir(parents=True, exist_ok=True)
        out.to_parquet(OUT, index=False)
    return {"filings_read": len(todo) - len(errors), "rows": len(new), "errors": errors[:20], "n_errors": len(errors)}


if __name__ == "__main__":
    print(fetch(*sys.argv[1:]))
