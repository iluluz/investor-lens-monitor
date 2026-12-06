"""Append-only Parquet tables. Existing rows always win: nothing is overwritten."""
from datetime import datetime, timezone

import pandas as pd

from .config import MARKET
from .schema import TABLES


def now_utc() -> str:
    return datetime.now(timezone.utc).strftime("%Y-%m-%dT%H:%M:%SZ")


def path(table: str):
    return MARKET / f"{table}.parquet"


def read(table: str) -> pd.DataFrame:
    p = path(table)
    return pd.read_parquet(p) if p.exists() else pd.DataFrame(columns=TABLES[table]["columns"])


def append(table: str, df: pd.DataFrame) -> dict:
    spec = TABLES[table]
    df = df.copy()
    df["ingested_at"] = now_utc()
    missing = [c for c in spec["columns"] if c not in df.columns]
    if missing:
        raise ValueError(f"{table}: missing columns {missing}")
    df = df[spec["columns"]]
    key = spec["key"]
    if df[key].isna().any().any():
        raise ValueError(f"{table}: null in key columns {key}")
    old = read(table)
    before = len(old)
    both = pd.concat([old, df], ignore_index=True) if before else df
    both = both.drop_duplicates(subset=key, keep="first")  # append-only: first seen wins
    tmp = path(table).with_suffix(".tmp")
    both.to_parquet(tmp, index=False)
    tmp.replace(path(table))
    return {"table": table, "new_rows": len(both) - before, "total_rows": len(both)}


def log_run(source: str, status: str, detail: str = "", new_rows: int = 0) -> None:
    row = pd.DataFrame([{"run_at": now_utc(), "source": source, "status": status,
                         "new_rows": int(new_rows), "detail": detail[:500]}])
    p = MARKET / "_runs.parquet"
    out = pd.concat([pd.read_parquet(p), row], ignore_index=True) if p.exists() else row
    out.to_parquet(p, index=False)
