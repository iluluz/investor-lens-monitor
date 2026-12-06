"""Paths, environment and the ticker universe shared by every ingest job."""
import os
from pathlib import Path

import pandas as pd
from dotenv import load_dotenv

ROOT = Path(__file__).resolve().parents[2]
load_dotenv(ROOT / ".env")

DATA = ROOT / "data"
MARKET = DATA / "market"   # committed Parquet tables (public-source data only)
RAW = DATA / "raw"         # local caches, gitignored
MARKET.mkdir(parents=True, exist_ok=True)
RAW.mkdir(parents=True, exist_ok=True)


def env(name: str, required: bool = False) -> str | None:
    v = os.environ.get(name, "").strip() or None
    if required and not v:
        raise RuntimeError(f"{name} is not set (put it in .env or GitHub secrets)")
    return v


def universe() -> pd.DataFrame:
    return pd.read_csv(DATA / "universe.csv")


def tickers() -> list[str]:
    return universe()["ticker"].tolist()
