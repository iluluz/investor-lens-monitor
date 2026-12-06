"""Macro / sector context: US Treasury daily par yield curve (no key), EIA nuclear outages (key),
Fed H.10 exchange rates for the foreign filers (no key)."""
import io
import zipfile
from datetime import date, timedelta

import pandas as pd

from src.common.config import env
from src.common.http import Http
from src.common.store import append

UA = "investor-lens-monitor (MIT course project)"
TREASURY = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
            "daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")


def treasury(years: list[int] | None = None) -> dict:
    http = Http(UA, max_per_sec=2)
    years = years or [date.today().year]
    frames = []
    for y in years:
        df = pd.read_csv(io.StringIO(http.get(TREASURY.format(y=y)).text))
        df["date"] = pd.to_datetime(df["Date"], format="%m/%d/%Y").dt.strftime("%Y-%m-%d")
        long = df.drop(columns=["Date"]).melt(id_vars="date", var_name="tenor", value_name="yield_pct").dropna()
        frames.append(long)
    out = pd.concat(frames, ignore_index=True)
    out["source"] = "us_treasury_par_yield"
    out["as_of"] = out["date"]  # published after close the same business day
    return append("macro_treasury", out)


def eia_nuclear(days_back: int = 30) -> dict:
    key = env("EIA_API_KEY")
    if not key:
        return {"skipped": "EIA_API_KEY not set"}
    http = Http(UA, max_per_sec=2)
    start = (date.today() - timedelta(days=days_back)).isoformat()
    params = {"api_key": key, "frequency": "daily", "data[]": ["capacity", "outage", "percentOutage"],
              "start": start, "sort[0][column]": "period", "sort[0][direction]": "desc", "length": 5000}
    j = http.get("https://api.eia.gov/v2/nuclear-outages/us-nuclear-outages/data/", params=params).json()
    rows = j["response"]["data"]
    df = pd.DataFrame({"date": [r["period"] for r in rows],
                       "capacity_mw": [float(r["capacity"]) for r in rows],
                       "outage_mw": [float(r["outage"]) for r in rows],
                       "percent_outage": [float(r["percentOutage"]) for r in rows]})
    df["source"] = "eia_v2_nuclear_outages"
    df["as_of"] = df["date"]
    return append("macro_eia_nuclear", df)


H10 = "https://www.federalreserve.gov/datadownload/Output.aspx?rel=H10&filetype=zip"
FX_SERIES = {"RXI$US_N.B.EU": ("EUR", True), "RXI_N.B.CA": ("CAD", False), "RXI_N.B.TA": ("TWD", False)}


def fx(since: str = "2015-01-01") -> dict:
    """Daily noon buying rates for TSM (TWD), ASML (EUR), CCJ (CAD), stored as local currency per USD.
    The Fed retires this download package on 2027-03-31 (after the project); fallback: yfinance FX."""
    from lxml import etree
    raw = Http(UA, max_per_sec=1).get(H10).content
    root = etree.fromstring(zipfile.ZipFile(io.BytesIO(raw)).read("H10_data.xml"))
    rows = []
    for s in root.iter("{*}Series"):
        cur, invert = FX_SERIES.get(s.get("SERIES_NAME"), (None, None))
        if not cur:
            continue
        for o in s.iter("{*}Obs"):
            v, d = float(o.get("OBS_VALUE")), o.get("TIME_PERIOD")
            if o.get("OBS_STATUS") == "A" and v > 0 and d >= since:
                rows.append({"date": d, "currency": cur, "per_usd": 1 / v if invert else v})
    df = pd.DataFrame(rows)
    df["source"] = "fed_h10"
    df["as_of"] = df["date"]
    return append("macro_fx", df)
