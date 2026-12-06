"""FR Y-9C (bank holding company quarterly report) -> bank_y9c table.

The FFIEC site blocks scripted downloads, so the quarterly zips are downloaded by hand from
https://www.ffiec.gov/npw/FinancialReport/FinancialDataDownload (FR Y-9C, CSV) into data/raw/ffiec/.
This job reads them in place. Kept: every holding company with total assets >= $100B (the peer
group for charge-off medians), our three banks tagged with their ticker.

Items (MDRM codes; dollar amounts in thousands): BHCK2170 total assets, BHCK2122 loans and leases,
BHCK4635 / BHCK4605 charge-offs / recoveries year-to-date, BHCAP793 / BHCWP793 CET1 ratio (%),
standardized / advanced approaches.
"""
import csv
import io
import zipfile

import pandas as pd

from src.common.config import RAW
from src.common.store import append

DIR = RAW / "ffiec"
RSSD = {"1039502": "JPM", "1073757": "BAC", "2380443": "GS"}  # confirmed by name in the files
ITEMS = {"BHCK2170": "total_assets", "BHCK2122": "loans", "BHCK4635": "chargeoffs_ytd",
         "BHCK4605": "recoveries_ytd", "BHCAP793": "cet1_std_pct", "BHCWP793": "cet1_adv_pct"}
PEER_MIN_ASSETS = 100e9


def _read(z: zipfile.ZipFile, name: str) -> pd.DataFrame:
    text = io.TextIOWrapper(z.open(name), encoding="latin-1")
    df = pd.read_csv(text, sep="^", dtype=str, quoting=csv.QUOTE_NONE,
                     usecols=lambda c: c in {"RSSD9001", "RSSD9017", "RSSD9999", *ITEMS})
    return df[df["RSSD9001"].str.fullmatch(r"\d+", na=False)]


def y9c() -> dict:
    frames = []
    for zp in sorted(DIR.glob("BHCF*.ZIP")) + sorted(DIR.glob("BHCF*.zip")):
        with zipfile.ZipFile(zp) as z:
            name = next(n for n in z.namelist() if n.lower().endswith(".txt"))
            frames.append(_read(z, name))
    if not frames:
        return {"skipped": f"no BHCF*.ZIP in {DIR}"}
    df = pd.concat(frames, ignore_index=True).rename(columns={"RSSD9001": "rssd", "RSSD9017": "name", **ITEMS})
    for c in ITEMS.values():
        df[c] = pd.to_numeric(df[c], errors="coerce")
    for c in ("total_assets", "loans", "chargeoffs_ytd", "recoveries_ytd"):
        df[c] = df[c] * 1000                                   # thousands -> USD
    df = df[(df["total_assets"] >= PEER_MIN_ASSETS) | df["rssd"].isin(RSSD)]
    d = pd.to_datetime(df["RSSD9999"], format="%Y%m%d")
    df["date"] = d.dt.strftime("%Y-%m-%d")
    # public after the filing deadline: 45 days after Q4, 40 days after other quarters
    df["as_of"] = (d + pd.to_timedelta(d.dt.month.eq(12).map({True: 45, False: 40}), unit="D")).dt.strftime("%Y-%m-%d")
    df["ticker"] = df["rssd"].map(RSSD).fillna("")
    df["source"] = "ffiec_fr_y9c"
    cols = ["rssd", "name", "ticker", "date", *ITEMS.values(), "source", "as_of"]
    return append("bank_y9c", df[cols])
