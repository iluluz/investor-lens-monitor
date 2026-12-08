"""SEC EDGAR jobs (public data, no API key; User-Agent must name a contact).

Jobs: cik_map -> filings -> events (8-K item 2.02) -> fundamentals (XBRL companyfacts).
Fair access: we stay at <= 5 requests/s (SEC allows 10).
"""
import json
from datetime import date

import pandas as pd

from src.common.config import RAW, env, tickers
from src.common.http import Http
from src.common.store import append, read

SEC_DIR = RAW / "sec"
SEC_DIR.mkdir(parents=True, exist_ok=True)
FUND_SINCE = "2015-01-01"   # period_end cutoff for fundamentals (multi-year lens)
FILINGS_SINCE = "2024-01-01"
# Kept forms: periodic reports, current reports, insider trades, ownership, proxies, offerings of stock.
# Dropped: 424B2/FWP/424B3 structured-note prospectuses (100k+ rows from JPM/GS/BAC, no signal).
KEEP_FORMS = {"10-K", "10-K/A", "10-Q", "10-Q/A", "8-K", "8-K/A", "20-F", "20-F/A", "40-F", "40-F/A",
              "6-K", "4", "SC 13D", "SC 13D/A", "SC 13G", "SC 13G/A", "SCHEDULE 13D", "SCHEDULE 13D/A",
              "SCHEDULE 13G", "SCHEDULE 13G/A", "DEF 14A", "S-1", "S-3", "S-3ASR", "144",
              # late-filing notices (Form 12b-25): a filed fact that a periodic report is delayed
              "NT 10-K", "NT 10-K/A", "NT 10-Q", "NT 10-Q/A", "NT 20-F", "NT 20-F/A"}
PERIODIC = {"10-K", "10-Q", "20-F", "40-F"}

# canonical metric -> candidate (taxonomy, concept); consumers pick the first that exists
METRICS = {
    "revenue": [("us-gaap", "Revenues"), ("us-gaap", "RevenueFromContractWithCustomerExcludingAssessedTax"),
                ("us-gaap", "SalesRevenueNet"), ("us-gaap", "RevenueFromContractWithCustomerIncludingAssessedTax"),
                ("us-gaap", "RevenuesNetOfInterestExpense"), ("us-gaap", "RegulatedAndUnregulatedOperatingRevenue"),
                ("ifrs-full", "Revenue")],
    "net_income": [("us-gaap", "NetIncomeLoss"), ("us-gaap", "ProfitLoss"),
                   ("us-gaap", "NetIncomeLossAvailableToCommonStockholdersBasic"), ("ifrs-full", "ProfitLossAttributableToOwnersOfParent"),
                   ("ifrs-full", "ProfitLoss")],
    "operating_income": [("us-gaap", "OperatingIncomeLoss"), ("ifrs-full", "ProfitLossFromOperatingActivities")],
    "gross_profit": [("us-gaap", "GrossProfit"), ("ifrs-full", "GrossProfit")],
    "equity": [("us-gaap", "StockholdersEquity"),
               ("us-gaap", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest"), ("ifrs-full", "EquityAttributableToOwnersOfParent"),
               ("ifrs-full", "Equity")],
    "total_assets": [("us-gaap", "Assets"), ("ifrs-full", "Assets")],
    "total_liabilities": [("us-gaap", "Liabilities"), ("ifrs-full", "Liabilities")],
    "long_term_debt": [("us-gaap", "LongTermDebtNoncurrent"), ("us-gaap", "LongTermDebt"),
                       ("us-gaap", "LongTermDebtAndCapitalLeaseObligationsIncludingCurrentMaturities"),
                       ("ifrs-full", "NoncurrentPortionOfNoncurrentBorrowings"), ("ifrs-full", "LongtermBorrowings"),
                       ("ifrs-full", "NoncurrentPortionOfNoncurrentBondsIssued"), ("ifrs-full", "Borrowings")],
    "cash": [("us-gaap", "CashAndCashEquivalentsAtCarryingValue"), ("ifrs-full", "CashAndCashEquivalents")],
    "operating_cash_flow": [("us-gaap", "NetCashProvidedByUsedInOperatingActivities"),
                            ("ifrs-full", "CashFlowsFromUsedInOperatingActivities")],
    "capex": [("us-gaap", "PaymentsToAcquirePropertyPlantAndEquipment"), ("us-gaap", "PaymentsToAcquireProductiveAssets"),
              ("ifrs-full", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities"),
              ("derived", "CustomCapex")],  # company-specific tags, filled by custom_capex()
    "rnd": [("us-gaap", "ResearchAndDevelopmentExpense"), ("ifrs-full", "ResearchAndDevelopmentExpense")],
    "eps_diluted": [("us-gaap", "EarningsPerShareDiluted"), ("ifrs-full", "DilutedEarningsLossPerShare")],
    "shares_outstanding": [("dei", "EntityCommonStockSharesOutstanding"),
                           ("us-gaap", "WeightedAverageNumberOfDilutedSharesOutstanding")],
    "dividends_paid": [("us-gaap", "PaymentsOfDividends"), ("us-gaap", "PaymentsOfDividendsCommonStock"),
                       ("us-gaap", "PaymentsOfOrdinaryDividends"),
                       ("ifrs-full", "DividendsPaidClassifiedAsFinancingActivities")],
    "buybacks": [("us-gaap", "PaymentsForRepurchaseOfCommonStock")],
    "interest_expense": [("us-gaap", "InterestExpense")],
    "net_interest_income": [("us-gaap", "InterestIncomeExpenseNet")],
    "noninterest_income": [("us-gaap", "NoninterestIncome")],
    "credit_loss_provision": [("us-gaap", "ProvisionForLoanLeaseAndOtherLosses"),
                              ("us-gaap", "ProvisionForCreditLosses")],
    # --- value_lens inputs (EBITDA, net debt, ROTCE, bank credit, insurers) ---
    "dna": [("us-gaap", "DepreciationDepletionAndAmortization"), ("us-gaap", "DepreciationAndAmortization"),
            ("us-gaap", "DepreciationAmortizationAndAccretionNet"), ("us-gaap", "Depreciation"),
            ("ifrs-full", "DepreciationAndAmortisationExpense"), ("ifrs-full", "AdjustmentsForDepreciationAndAmortisationExpense"),
            ("ifrs-full", "AdjustmentsForDepreciationExpense"),
            ("ifrs-full", "DepreciationAmortisationAndImpairmentLossReversalOfImpairmentLossRecognisedInProfitOrLoss")],
    # current debt and short-term borrowings are separate metrics: some filers report both (additive)
    "debt_current": [("us-gaap", "DebtCurrent"), ("us-gaap", "LongTermDebtCurrent"),
                     ("ifrs-full", "CurrentPortionOfNoncurrentBorrowings")],
    "short_term_borrowings": [("us-gaap", "ShortTermBorrowings"), ("us-gaap", "CommercialPaper"),
                              ("ifrs-full", "ShorttermBorrowings")],
    "goodwill": [("us-gaap", "Goodwill"), ("ifrs-full", "Goodwill")],
    "intangibles": [("us-gaap", "IntangibleAssetsNetExcludingGoodwill"), ("us-gaap", "FiniteLivedIntangibleAssetsNet"),
                    ("ifrs-full", "IntangibleAssetsOtherThanGoodwill"),
                    ("ifrs-full", "IntangibleAssetsAndGoodwill")],  # CCJ reports both combined
    "preferred_equity": [("us-gaap", "PreferredStockValue"), ("us-gaap", "PreferredStockValueOutstanding")],
    "net_charge_offs": [("us-gaap", "FinancingReceivableExcludingAccruedInterestAllowanceForCreditLossWriteoffAfterRecovery"),
                        ("us-gaap", "FinancingReceivableAllowanceForCreditLossWriteoffAfterRecovery"),
                        ("us-gaap", "AllowanceForLoanAndLeaseLossesWriteOffsNet")],
    "loans": [("us-gaap", "LoansAndLeasesReceivableNetOfDeferredIncome"),
              ("us-gaap", "FinancingReceivableExcludingAccruedInterestBeforeAllowanceForCreditLoss"),
              ("us-gaap", "LoansAndLeasesReceivableNetReportedAmount")],
    "premiums_earned": [("us-gaap", "PremiumsEarnedNet")],
    "claims_incurred": [("us-gaap", "PolicyholderBenefitsAndClaimsIncurredNet"),
                        ("us-gaap", "IncurredClaimsPropertyCasualtyAndLiability")],
    "acquisition_costs": [("us-gaap", "DeferredPolicyAcquisitionCostAmortizationExpense"),
                          ("us-gaap", "AmortizationOfDeferredPolicyAcquisitionCosts")],
    # V / BRK-B report EPS and shares only per share class (dropped by companyfacts); filled by class_shares()
    "classeq_shares": [("derived", "ClassEquivalentShares")],
    "general_admin": [("us-gaap", "OtherUnderwritingExpense"), ("us-gaap", "GeneralAndAdministrativeExpense")],
}
CONCEPT_TO_METRIC = {c: m for m, cands in METRICS.items() for c in cands}


def client() -> Http:
    return Http(env("EDGAR_IDENTITY", required=True), max_per_sec=float(env("EDGAR_RATE_LIMIT_PER_SEC") or 5))


def cik_map(http: Http) -> dict:
    j = http.get("https://www.sec.gov/files/company_tickers.json").json()
    by_ticker = {v["ticker"].upper(): v for v in j.values()}
    rows, missing = [], []
    for t in tickers():
        v = by_ticker.get(t) or by_ticker.get(t.replace("-", "."))
        if not v:
            missing.append(t)
            continue
        rows.append({"ticker": t, "cik": f"{int(v['cik_str']):010d}", "sec_name": v["title"],
                     "source": "sec_company_tickers", "as_of": date.today().isoformat()})
    res = append("cik_map", pd.DataFrame(rows))
    res["missing"] = missing
    return res


def _ciks() -> dict:
    m = read("cik_map")
    if m.empty:
        raise RuntimeError("cik_map is empty: run cik_map first")
    return dict(zip(m["ticker"], m["cik"]))


def _submission_frames(http: Http, cik: str) -> list[pd.DataFrame]:
    j = http.get(f"https://data.sec.gov/submissions/CIK{cik}.json").json()
    (SEC_DIR / f"submissions_{cik}.json").write_text(json.dumps(j), encoding="utf-8")
    frames = [pd.DataFrame(j["filings"]["recent"])]
    for f in j["filings"].get("files", []):  # older pages, only if they reach our window
        if f.get("filingTo", "") >= FILINGS_SINCE:
            frames.append(pd.DataFrame(http.get(f"https://data.sec.gov/submissions/{f['name']}").json()))
    return frames


def filings(http: Http) -> dict:
    out, errors = [], []
    for t, cik in _ciks().items():
        try:
            df = pd.concat(_submission_frames(http, cik), ignore_index=True)
        except Exception as e:  # one company failing must not stop the rest
            errors.append(f"{t}: {e}")
            continue
        df = df[(df["filingDate"] >= FILINGS_SINCE) & df["form"].isin(KEEP_FORMS)]
        acc = df["accessionNumber"]
        out.append(pd.DataFrame({
            "ticker": t, "cik": cik, "accession": acc, "form": df["form"], "date": df["filingDate"],
            "report_date": df.get("reportDate", ""), "as_of": df["acceptanceDateTime"],
            "items": df.get("items", ""), "primary_doc": df["primaryDocument"],
            "url": [f"https://www.sec.gov/Archives/edgar/data/{int(cik)}/{a.replace('-', '')}/{d}"
                    for a, d in zip(acc, df["primaryDocument"])],
            "source": "sec_submissions",
        }))
    res = append("filings", pd.concat(out, ignore_index=True)) if out else {"new_rows": 0}
    res["errors"] = errors
    return res


def _nt_narrative(page: str) -> str:
    """Part III (Narrative) of a Form 12b-25 late-filing notice: the company's own reason for the delay."""
    import html as _html
    import re as _re
    txt = _re.sub(r"\s+", " ", _html.unescape(_re.sub(r"<[^>]+>", " ", page)))
    m = _re.search(r"PART III\s*[-–—:]?\s*NARRATIVE", txt, _re.I)
    if not m:
        return ""
    body = txt[m.end():]
    body = _re.sub(r"^\s*State below in reasonable detail.*?prescribed time period\.?\s*", "", body, flags=_re.I)
    end = _re.search(r"PART IV\b", body, _re.I)
    return body[: end.start() if end else 4000].strip()[:4000]


def late_filing_texts(http: Http) -> dict:
    """The narrative of each late-filing notice (NT 10-Q / NT 10-K / NT 20-F) not fetched yet."""
    f = read("filings")
    nt = f[f["form"].astype(str).str.startswith("NT ")]
    have = set(read("filing_texts")["accession"])
    rows, errors = [], []
    for r in nt[~nt["accession"].isin(have)].itertuples():
        try:
            text = _nt_narrative(http.get(r.url).text)
        except Exception as e:  # noqa: BLE001  one notice failing must not stop the rest
            errors.append(f"{r.ticker} {r.accession}: {e}")
            continue
        rows.append({"ticker": r.ticker, "accession": r.accession, "form": r.form, "date": r.date,
                     "as_of": r.as_of, "text": text, "url": r.url, "source": "sec_nt_part_iii"})
    res = append("filing_texts", pd.DataFrame(rows)) if rows else {"new_rows": 0}
    res["errors"] = errors
    return res


def events_from_filings() -> dict:
    """Earnings releases = 8-K with item 2.02. Foreign filers (6-K) are not covered here."""
    f = read("filings")
    e = f[(f["form"] == "8-K") & f["items"].fillna("").str.contains("2.02", regex=False)]
    df = pd.DataFrame({"ticker": e["ticker"], "date": e["date"], "event_type": "earnings_release",
                       "detail": e["url"], "source": "sec_8k_item_2.02", "as_of": e["as_of"]})
    # proxy for names without 8-K 2.02 (foreign filers, OKLO): periodic report filed
    p = f[f["form"].isin(PERIODIC)]
    df2 = pd.DataFrame({"ticker": p["ticker"], "date": p["date"], "event_type": "periodic_report",
                        "detail": p["form"] + " " + p["url"], "source": "sec_periodic_filing", "as_of": p["as_of"]})
    return append("events", pd.concat([df, df2], ignore_index=True))


def fundamentals(http: Http) -> dict:
    out, errors = [], []
    for t, cik in _ciks().items():
        try:
            j = http.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json").json()
        except Exception as e:
            errors.append(f"{t}: {e}")
            continue
        (SEC_DIR / f"companyfacts_{cik}.json").write_text(json.dumps(j), encoding="utf-8")
        for (tax, concept), metric in CONCEPT_TO_METRIC.items():
            node = j.get("facts", {}).get(tax, {}).get(concept)
            if not node:
                continue
            for unit, facts in node["units"].items():
                for x in facts:
                    if x["end"] < FUND_SINCE:
                        continue
                    out.append({"ticker": t, "cik": cik, "metric": metric, "taxonomy": tax,
                                "concept": concept, "unit": unit, "value": float(x["val"]),
                                "period_start": x.get("start", ""), "date": x["end"],
                                "fy": str(x.get("fy", "")), "fp": x.get("fp", ""), "form": x.get("form", ""),
                                "accession": x["accn"], "as_of": x["filed"], "source": "sec_xbrl"})
    res = append("fundamentals", pd.DataFrame(out)) if out else {"new_rows": 0}
    res["errors"] = errors
    return res


GAPFILL_SINCE = "2025-01-01"
CORE = {"revenue", "net_income", "equity"}


def fundamentals_gapfill(max_filings: int = 15, force: tuple = ()) -> dict:
    """Fallback for the companyfacts lag (seen: CEG Q3 and NEE Q2-Q3 2026 missing weeks after filing;
    TSM's FY2025 20-F there with cover facts only). For every periodic filing in `filings` whose
    accession has no core facts yet, read that filing's own XBRL with edgartools.
    Same table key as companyfacts rows (accession included), so when companyfacts catches up its
    identical rows are simply deduplicated."""
    import os
    os.environ.setdefault("EDGAR_RATE_LIMIT_PER_SEC", env("EDGAR_RATE_LIMIT_PER_SEC") or "5")
    import edgar
    edgar.set_identity(env("EDGAR_IDENTITY", required=True))

    fl, fu = read("filings"), read("fundamentals")
    covered = set(fu.loc[fu["metric"].isin(CORE), "accession"])
    todo = fl[(fl["form"].isin(PERIODIC) & (fl["date"] >= GAPFILL_SINCE) & ~fl["accession"].isin(covered))
              | fl["accession"].isin(force)]
    todo = todo.sort_values("date", ascending=False).head(max_filings)
    units = {"usd": "USD", "usdpershare": "USD/shares", "shares": "shares"}
    out, errors, done = [], [], []
    for _, r in todo.iterrows():
        try:
            df = edgar.get_by_accession_number(r["accession"]).xbrl().facts.to_dataframe()
        except Exception as e:  # noqa: BLE001  one filing failing must not stop the rest
            errors.append(f"{r['ticker']} {r['accession']}: {type(e).__name__}: {e}")
            continue
        df = df[~df["is_dimensioned"].astype(bool) & df["numeric_value"].notna()]
        n0 = len(out)
        for x in df.itertuples():
            tax, _, concept = str(x.concept).partition(":")
            metric = CONCEPT_TO_METRIC.get((tax, concept))
            if not metric:
                continue
            instant = x.period_type == "instant"
            end = x.period_instant if instant else x.period_end
            if not isinstance(end, str) or end < FUND_SINCE:
                continue
            u = str(x.unit_ref).lower()  # companyfacts style: USD, TWD/shares, shares
            unit = units.get(u) or (u[:-len("pershare")].upper() + "/shares" if u.endswith("pershare") else u.upper())
            out.append({"ticker": r["ticker"], "cik": r["cik"], "metric": metric, "taxonomy": tax,
                        "concept": concept, "unit": unit,
                        "value": float(x.numeric_value), "period_start": "" if instant else x.period_start,
                        "date": end, "fy": str(x.fiscal_year or ""), "fp": str(x.fiscal_period or ""),
                        "form": r["form"], "accession": r["accession"], "as_of": r["date"],
                        "source": "sec_filing_xbrl"})
        done.append(f"{r['ticker']} {r['form']} {r['report_date']}: {len(out) - n0} facts")
    res = append("fundamentals", pd.DataFrame(out)) if out else {"new_rows": 0}
    res.update(filings=done, errors=errors)
    return res


CLASS_SHARES = {"V": "class_a_diluted", "BRK-B": "b_equivalent"}


def class_shares(since: str = "2016-01-01") -> dict:
    """Share counts for multi-class filers, read from each 10-K (all years) and recent 10-Qs.
    V: diluted weighted-average Class A shares (as-converted, the basis of its Class A EPS).
    BRK-B: Class B equivalents = Class A x 1,500 + Class B (cover page counts)."""
    import os
    os.environ.setdefault("EDGAR_RATE_LIMIT_PER_SEC", env("EDGAR_RATE_LIMIT_PER_SEC") or "5")
    import edgar
    edgar.set_identity(env("EDGAR_IDENTITY", required=True))
    ciks = _ciks()
    have = set(read("fundamentals").query("metric == 'classeq_shares'")["accession"])
    out, errors = [], []
    for t, how in CLASS_SHARES.items():
        sub = json.loads((SEC_DIR / f"submissions_{ciks[t]}.json").read_text(encoding="utf-8"))
        r = pd.DataFrame(sub["filings"]["recent"])
        r = r[(r["filingDate"] >= since) & (r["form"].eq("10-K") | (r["form"].eq("10-Q") & (r["filingDate"] >= "2025-01-01")))]
        for _, x in r.iterrows():
            if x["accessionNumber"] in have:
                continue
            try:
                df = edgar.get_by_accession_number(x["accessionNumber"]).xbrl().facts.to_dataframe()
            except Exception as e:  # noqa: BLE001
                errors.append(f"{t} {x['accessionNumber']}: {type(e).__name__}: {e}")
                continue
            lab = df.get("dimension_member_label", pd.Series("", index=df.index)).fillna("").astype(str)
            undim = ~df["is_dimensioned"].astype(bool)
            if how == "class_a_diluted":
                d = df[(df["concept"] == "us-gaap:WeightedAverageNumberOfDilutedSharesOutstanding")
                       & (lab.str.contains("Class A", case=False) | undim) & df["numeric_value"].gt(0)].copy()
                if d.empty:
                    errors.append(f"{t} {x['accessionNumber']}: no Class A diluted shares")
                    continue
                d["days"] = (pd.to_datetime(d["period_end"]) - pd.to_datetime(d["period_start"])).dt.days
                d = d.sort_values(["period_end", "days"]).iloc[-1]
                val, end = float(d["numeric_value"]), d["period_end"]
            else:
                d = df[df["concept"] == "dei:EntityCommonStockSharesOutstanding"]
                a = d[lab[d.index].str.contains("Class A", case=False)]["numeric_value"]
                b = d[lab[d.index].str.contains("Class B", case=False)]["numeric_value"]
                if a.empty or b.empty:
                    errors.append(f"{t} {x['accessionNumber']}: no per-class cover shares")
                    continue
                val, end = float(a.iloc[0]) * 1500 + float(b.iloc[0]), x["reportDate"]
            out.append({"ticker": t, "cik": ciks[t], "metric": "classeq_shares", "taxonomy": "derived",
                        "concept": "ClassEquivalentShares", "unit": "shares", "value": val, "period_start": "",
                        "date": end, "fy": "", "fp": "", "form": x["form"], "accession": x["accessionNumber"],
                        "as_of": x["filingDate"], "source": "sec_filing_xbrl_class"})
    res = append("fundamentals", pd.DataFrame(out)) if out else {"new_rows": 0}
    res["errors"] = errors
    return res


# Capex tagged only with company-specific concepts (absent from companyfacts). NEE reports capex in
# parts; their sum is its total capital expenditures.
CUSTOM_CAPEX = {
    "NVDA": (["nvda:PurchasesOfPropertyAndEquipmentAndIntangibleAssets"], "2016-01-01", "2022-06-30"),
    # NEE renamed its tags over time (PublicUtility -> FPL; OtherCapitalExpenditures -> ...AndOtherInvestments);
    # acquisitions (e.g. Gulf Power 2019) are excluded
    "NEE": (["nee:CapitalExpendituresOfFPL", "nee:CapitalExpendituresOfPublicUtility", "nee:IndependentPowerInvestments",
             "us-gaap:PaymentsForProceedsFromNuclearFuel", "nee:OtherCapitalExpendituresAndOtherInvestments",
             "nee:OtherCapitalExpenditures"],
            "2016-01-01", "2099-12-31"),
}


def custom_capex() -> dict:
    import os
    os.environ.setdefault("EDGAR_RATE_LIMIT_PER_SEC", env("EDGAR_RATE_LIMIT_PER_SEC") or "5")
    import edgar
    edgar.set_identity(env("EDGAR_IDENTITY", required=True))
    ciks = _ciks()
    have = set(read("fundamentals").query("concept == 'CustomCapex'")["accession"])
    out, errors = [], []
    for t, (concepts, start, end) in CUSTOM_CAPEX.items():
        for f in edgar.Company(t).get_filings(form=["10-K", "10-Q"]):
            fd = str(f.filing_date)
            if not (start <= fd <= end) or f.accession_no in have:
                continue
            try:
                df = f.xbrl().facts.to_dataframe()
            except Exception as e:  # noqa: BLE001
                errors.append(f"{t} {f.accession_no}: {type(e).__name__}: {e}")
                continue
            d = df[df["concept"].isin(concepts) & ~df["is_dimensioned"].astype(bool) & df["numeric_value"].notna()]
            d = d.drop_duplicates(["concept", "period_start", "period_end"])
            for (ps, pe), g in d.groupby(["period_start", "period_end"]):
                if pe < FUND_SINCE:
                    continue
                out.append({"ticker": t, "cik": ciks[t], "metric": "capex", "taxonomy": "derived",
                            "concept": "CustomCapex", "unit": "USD", "value": float(g["numeric_value"].sum()),
                            "period_start": ps, "date": pe, "fy": "", "fp": "", "form": f.form,
                            "accession": f.accession_no, "as_of": fd, "source": "sec_filing_xbrl_custom"})
    res = append("fundamentals", pd.DataFrame(out)) if out else {"new_rows": 0}
    res["errors"] = errors
    return res
