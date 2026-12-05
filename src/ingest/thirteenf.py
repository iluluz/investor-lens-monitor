"""13F holdings of the investors' vehicles (structured rows; Jack turns <=2024 actions into KB text).

Split rule (leakage guard): period <= 2024-12-31 may enter the knowledge base;
2025+ is for evaluation only. Berkshire 13Fs from 2026 are Greg Abel's era.
"""
from lxml import etree
import pandas as pd

from src.common.config import DATA
from src.common.http import Http
from src.common.store import append, read

SINCE = "2016-01-01"
FILERS = {  # name -> CIK (None = look up by ticker in SEC's company list)
    "Berkshire Hathaway": "0001067983",
    "H&H International Investment (Duan Yongping)": "0001759760",
    "Daily Journal Corp (Munger)": ("ticker", "DJCO"),
}


def _resolve(http: Http, v) -> str:
    if isinstance(v, str):
        return v
    j = http.get("https://www.sec.gov/files/company_tickers.json").json()
    hit = [x for x in j.values() if x["ticker"].upper() == v[1]]
    if not hit:
        raise RuntimeError(f"ticker {v[1]} not in SEC list")
    return f"{int(hit[0]['cik_str']):010d}"


def _filings(http: Http, cik: str) -> pd.DataFrame:
    j = http.get(f"https://data.sec.gov/submissions/CIK{cik}.json").json()
    frames = [pd.DataFrame(j["filings"]["recent"])]
    for f in j["filings"].get("files", []):
        if f.get("filingTo", "") >= SINCE:
            frames.append(pd.DataFrame(http.get(f"https://data.sec.gov/submissions/{f['name']}").json()))
    df = pd.concat(frames, ignore_index=True)
    return df[df["form"].isin(["13F-HR", "13F-HR/A"]) & (df["filingDate"] >= SINCE)]


def _infotable(http: Http, cik: str, acc: str) -> bytes:
    base = f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{acc.replace('-', '')}"
    items = http.get(f"{base}/index.json").json()["directory"]["item"]
    xmls = [i["name"] for i in items if i["name"].lower().endswith(".xml") and i["name"] != "primary_doc.xml"]
    if not xmls:
        raise RuntimeError(f"no information table in {acc}")
    return http.get(f"{base}/{xmls[0]}").content


def _parse(xml: bytes) -> pd.DataFrame:
    root = etree.fromstring(xml)
    rows = []
    for it in root.iter("{*}infoTable"):
        g = lambda tag: (it.findtext(f".//{{*}}{tag}") or "").strip()
        rows.append({"issuer": g("nameOfIssuer"), "title_class": g("titleOfClass"), "cusip": g("cusip").upper(),
                     "value_raw": float(g("value") or 0), "shares": float(g("sshPrnamt") or 0),
                     "put_call": g("putCall") or "none"})
    return pd.DataFrame(rows)


def holdings(http: Http) -> dict:
    done = set(read("holdings_13f")["accession"]) if not read("holdings_13f").empty else set()
    cmap = _cusip_map()
    out, errors = [], []
    for name, v in FILERS.items():
        try:
            cik = _resolve(http, v)
            fl = _filings(http, cik)
        except Exception as e:  # noqa: BLE001
            errors.append(f"{name}: {e}")
            continue
        for _, f in fl.iterrows():
            acc = f["accessionNumber"]
            if acc in done:
                continue
            try:
                df = _parse(_infotable(http, cik, acc))
            except Exception as e:  # noqa: BLE001
                errors.append(f"{name} {acc}: {e}")
                continue
            if df.empty:
                continue
            # values are in $ thousands before 2023-01-03, in $ after
            mult = 1000.0 if f["filingDate"] < "2023-01-03" else 1.0
            agg = (df.groupby(["cusip", "put_call"], as_index=False)
                     .agg(issuer=("issuer", "first"), title_class=("title_class", "first"),
                          value_raw=("value_raw", "sum"), shares=("shares", "sum")))
            agg["value_usd"] = agg["value_raw"] * mult
            agg = agg.drop(columns="value_raw")
            agg["filer"], agg["filer_cik"], agg["accession"] = name, cik, acc
            agg["form"], agg["date"], agg["as_of"] = f["form"], f["reportDate"], f["filingDate"]
            agg["ticker"] = agg["cusip"].map(cmap).fillna("")
            agg["source"] = "sec_13f_infotable"
            out.append(agg)
    res = append("holdings_13f", pd.concat(out, ignore_index=True)) if out else {"new_rows": 0}
    res["errors"] = errors[:20]
    return res


def _cusip_map() -> dict:
    p = DATA / "cusip_map.csv"   # cusip,ticker for our universe (hand-checked)
    if not p.exists():
        return {}
    m = pd.read_csv(p, dtype=str)
    return dict(zip(m["cusip"].str.upper(), m["ticker"]))
