"""Company profile for the value_lens input package (value_lens.md section 2, "公司概况"):
ticker, name, sector, bank or not, a short business description, and revenue mix from XBRL.

python -m src.features.profiles fetch      read the last 2 annual filings per ticker (SEC, ~48 requests)
python -m src.features.profiles show DATE  print every profile as the model would see it on DATE

Revenue mix: one-axis dimensioned revenue facts for the fiscal year the filing covers, by business
segment, else product / service; geography kept apart. Point-in-time: the profile on date d uses
the latest annual filing filed on or before d. Stored in data/derived/segments.parquet (local).
Descriptions are our own two-sentence summaries of what the company sells and to whom: stable
business facts only, no events, figures or dates, so they are safe for any date in the history.
"""
import os
import re
import sys

import pandas as pd

from src.common.config import DATA, env, universe
from src.common.store import read

OUT = DATA / "derived" / "segments.parquet"
ANNUAL = ("10-K", "20-F", "40-F")
REVENUE = {"us-gaap:Revenues", "us-gaap:RevenueFromContractWithCustomerExcludingAssessedTax",
           "us-gaap:RevenueFromContractWithCustomerIncludingAssessedTax", "us-gaap:RevenuesNetOfInterestExpense",
           "ifrs-full:Revenue", "ifrs-full:RevenueFromContractsWithCustomers"}
AXES = {"us-gaap:StatementBusinessSegmentsAxis": "segment", "srt:ProductOrServiceAxis": "product",
        "srt:StatementGeographicalAxis": "geography", "ifrs-full:SegmentsAxis": "segment",
        "ifrs-full:ProductsAndServicesAxis": "product", "ifrs-full:GeographicalAreasAxis": "geography"}

DESCRIPTIONS = {
    "CCJ": "Cameco mines and mills uranium, mainly in Saskatchewan and Kazakhstan, and sells it to nuclear utilities under long-term contracts. It also provides conversion and fuel fabrication services and owns a stake in Westinghouse, which builds reactors and services nuclear plants.",
    "LEU": "Centrus Energy supplies enriched uranium to nuclear utilities, largely from contracts sourced from overseas enrichers. It also runs a U.S. government contract to produce high-assay low-enriched uranium (HALEU) at its Ohio centrifuge plant, aimed at next-generation reactors.",
    "CEG": "Constellation Energy owns the largest fleet of nuclear plants in the United States and sells their carbon-free power to wholesale markets, utilities, businesses and data-center operators. It also runs a large retail energy supply business for commercial and residential customers.",
    "VST": "Vistra generates electricity from natural gas, nuclear, coal and solar plants and sells it in wholesale markets, chiefly in Texas and the eastern U.S. It also sells power directly to millions of retail customers through brands such as TXU Energy.",
    "NEE": "NextEra Energy owns Florida Power & Light, a regulated utility whose rates are set by the state regulator. It also owns NextEra Energy Resources, one of the world's largest developers of wind, solar and battery projects, which sells power under long-term contracts.",
    "OKLO": "Oklo is developing small fast-neutron reactors (the Aurora powerhouse) and plans to own and operate them, selling electricity and heat to customers such as data centers under long-term agreements. It has no commercial reactor in operation yet and also pursues fuel recycling and radioisotope businesses.",
    "GEV": "GE Vernova makes and services gas turbines, wind turbines and grid equipment such as transformers and power electronics for utilities and power producers. Recurring service contracts on its large installed base are a major part of its business, and it is developing the BWRX-300 small modular reactor.",
    "FSLR": "First Solar manufactures thin-film solar panels in the U.S. and abroad and sells them mainly to developers of utility-scale solar farms under multi-year contracts. Its cadmium-telluride technology does not depend on the Chinese polysilicon supply chain.",
    "NVDA": "NVIDIA designs graphics processors and AI accelerators, together with the networking hardware and CUDA software they run on, and sells them mostly to cloud providers and large companies building data centers. It also sells chips for gaming PCs, professional visualization and cars; manufacturing is outsourced, mainly to TSMC.",
    "AMD": "AMD designs CPUs and GPUs for data centers, PCs and game consoles, as well as adaptive chips from its Xilinx acquisition. It has no factories of its own and relies on TSMC to manufacture its chips.",
    "AVGO": "Broadcom designs networking, custom AI and connectivity chips sold to cloud providers, phone makers and network equipment companies. It also sells infrastructure software, chiefly VMware's virtualization products, under subscription licenses to large enterprises.",
    "CRDO": "Credo designs high-speed connectivity chips and active electrical cables that link servers and switches inside data centers. Most of its sales go to a small number of hyperscale cloud customers and their suppliers.",
    "TSM": "TSMC is the world's largest contract chipmaker: it manufactures chips designed by customers such as Apple, NVIDIA and AMD, with most capacity in Taiwan. Its leading-edge process technology and advanced packaging capacity are central to AI and smartphone chip production.",
    "INTC": "Intel designs and manufactures CPUs for PCs and servers in its own factories. It is also building a contract manufacturing business (Intel Foundry) to make chips for other companies.",
    "ASML": "ASML makes lithography machines that chipmakers use to print circuit patterns on silicon wafers, and is the only supplier of extreme-ultraviolet (EUV) systems needed for the most advanced chips. It also earns recurring revenue servicing and upgrading its installed base.",
    "MU": "Micron manufactures memory chips, DRAM and NAND flash, in its own factories and sells them to data-center, PC, phone and auto customers. Memory prices move in pronounced cycles, and high-bandwidth memory for AI accelerators has become a key product.",
    "JPM": "JPMorgan Chase is the largest U.S. bank, taking deposits and lending to consumers and businesses, and running a leading credit-card business. It is also a major investment bank, trading house and asset and wealth manager.",
    "BAC": "Bank of America takes deposits and makes loans to U.S. consumers and businesses through a large branch and digital network. It also runs Merrill wealth management and a global investment banking and trading business.",
    "GS": "Goldman Sachs earns most of its revenue from investment banking advice, underwriting and trading securities for institutions. It also manages assets and wealth for institutions and wealthy individuals.",
    "V": "Visa runs a global card payments network that routes transactions between merchants' and cardholders' banks and charges fees on payment volume and transactions processed. It does not lend money or bear the credit risk of cardholders.",
    "AXP": "American Express issues charge and credit cards, lends to card members and runs its own payments network, earning both merchant fees and interest. Its customers skew toward affluent consumers and businesses, attracted by premium rewards and travel benefits.",
    "MCO": "Moody's earns fees for rating bonds and other debt issued by companies and governments, a business that issuers in practice need for market access. It also sells data, analytics and risk software to banks, insurers and investors through Moody's Analytics.",
    "BRK-B": "Berkshire Hathaway owns large insurance businesses, such as GEICO and General Re, whose premiums it invests. It also wholly owns the BNSF railroad, utilities and many industrial and consumer companies, and holds a large portfolio of listed stocks.",
    "CB": "Chubb is a global property and casualty insurer that underwrites commercial, specialty, personal and agricultural insurance as well as reinsurance. It earns money from underwriting profit and from investing the premiums it holds until claims are paid.",
}


OPERATING = {"srt:ConsolidationItemsAxis": {"us-gaap:OperatingSegmentsMember", "ifrs-full:OperatingSegmentsMember"}}
COUNTRY = {"US": "United States", "CN": "China", "TW": "Taiwan", "HK": "Hong Kong", "JP": "Japan", "KR": "South Korea",
           "SG": "Singapore", "NL": "Netherlands", "CA": "Canada", "GB": "United Kingdom", "DE": "Germany",
           "IN": "India", "FR": "France", "CH": "Switzerland", "IE": "Ireland", "MY": "Malaysia"}


def _axis_member(row: pd.Series, dims: list[str]):
    """The one target axis of a fact; a second axis is allowed only as ConsolidationItems = operating segments."""
    target, other = [], []
    for c in dims:
        v = row[c]
        if not isinstance(v, str):
            continue
        ax = c[4:].replace("_", ":", 1)
        (target if ax in AXES else other).append((ax, v))
    if len(target) != 1 or any(OPERATING.get(ax) is None or v not in OPERATING[ax] for ax, v in other):
        return None, None
    return target[0]


def _label(member: str, labels: dict) -> str:
    if member.startswith("country:"):
        return COUNTRY.get(member[8:], member[8:])
    if member in labels:
        return str(labels[member]).replace(" [member]", "").replace(" [Member]", "").strip()
    name = member.split(":", 1)[-1].removesuffix("Member")
    return re.sub(r"(?<=[a-z])(?=[A-Z])|(?<=[A-Z])(?=[A-Z][a-z])", " ", name)


def mix_from_filing(facts: pd.DataFrame, period_end: str) -> pd.DataFrame:
    """Revenue by member for the fiscal year ending period_end."""
    f = facts[facts["concept"].isin(REVENUE) & (facts["period_type"] == "duration")
              & (facts["period_end"] == period_end) & facts["numeric_value"].notna()].copy()
    if f.empty:
        return f
    days = (pd.to_datetime(f["period_end"]) - pd.to_datetime(f["period_start"])).dt.days
    f = f[days > 300]
    total = f[~f["is_dimensioned"].astype(bool)]
    tot = total["numeric_value"].max() if len(total) else None
    d = f[f["is_dimensioned"].astype(bool)].copy()
    dims = [c for c in d.columns if c.startswith("dim_")]
    am = d.apply(lambda r: _axis_member(r, dims), axis=1, result_type="expand") if len(d) else None
    if am is None or am.empty:
        return d.iloc[0:0]
    d["axis_name"], d["member"] = am[0], am[1]
    d = d[d["axis_name"].notna()]
    if d.empty:
        return d
    # a member's own label: from any fact where it is the (first) dimension
    own = facts[facts["dimension"].isin(AXES) & facts["member"].notna()]
    labels = dict(zip(own["member"], own["dimension_member_label"]))
    d = d.assign(axis=d["axis_name"].map(AXES), label=[_label(m, labels) for m in d["member"]],
                 value=d["numeric_value"], total=tot)
    # several revenue concepts can tag the same member; keep the largest value per member
    d = d.sort_values("value", ascending=False).drop_duplicates(["axis", "member"])
    return d[["axis", "member", "label", "concept", "value", "total", "currency"]]


def fetch(per_ticker: int = 2) -> dict:
    os.environ.setdefault("EDGAR_RATE_LIMIT_PER_SEC", env("EDGAR_RATE_LIMIT_PER_SEC") or "5")
    import edgar
    edgar.set_identity(env("EDGAR_IDENTITY", required=True))
    fl = read("filings")
    todo = fl[fl["form"].isin(ANNUAL)].sort_values("date").groupby("ticker").tail(per_ticker)
    rows, errors = [], []
    for r in todo.itertuples():
        try:
            facts = edgar.get_by_accession_number(r.accession).xbrl().facts.to_dataframe()
        except Exception as e:  # noqa: BLE001  one filing failing must not stop the rest
            errors.append(f"{r.ticker} {r.accession}: {type(e).__name__}: {e}")
            continue
        m = mix_from_filing(facts, r.report_date)
        if m.empty:
            errors.append(f"{r.ticker} {r.form} {r.report_date}: no one-axis revenue facts")
            continue
        rows.append(m.assign(ticker=r.ticker, form=r.form, period_end=r.report_date, as_of=r.date,
                             accession=r.accession))
    out = pd.concat(rows, ignore_index=True) if rows else pd.DataFrame()
    if len(out):
        OUT.parent.mkdir(parents=True, exist_ok=True)
        out.to_parquet(OUT, index=False)
    return {"rows": len(out), "tickers": out["ticker"].nunique() if len(out) else 0, "errors": errors}


# segment abbreviations used in the filings' own labels
EXPAND = {"CMBU": "Cloud Memory", "CDBU": "Core Data Center", "MCBU": "Mobile and Client", "AEBU": "Automotive and Embedded",
          "USCS": "U.S. Consumer Services", "CS": "Commercial Services", "ICS": "International Card Services",
          "GMNS": "Global Merchant and Network Services", "CIB": "Commercial & Investment Bank",
          "CCB": "Consumer & Community Banking", "MIS": "Moody's Investors Service (ratings)", "MA": "Moody's Analytics"}
EXCLUDE = {"CCJ": ("WEC",)}  # Westinghouse: equity-accounted, its revenue is not Cameco's
MIN_COVER = 0.85             # a split must explain most of revenue, else try the next axis


def _clean(g: pd.DataFrame) -> pd.DataFrame:
    """Drop subtotal and reconciling members so the shares describe a real split of revenue."""
    bad = g["member"].str.contains("Elimination|Intersegment|Reconcil|Corporate|AllOther|Consolidat|Adjust",
                                   case=False, regex=True)
    g = g[~bad & (g["value"] > 0)]
    tot = g["total"].iloc[0] if len(g) and pd.notna(g["total"].iloc[0]) else None
    if tot:
        g = g[g["value"] < tot * 0.995]  # a member equal to the total is not a split
        # nested members (e.g. a region and its countries) make the sum exceed the total; keep the
        # largest members that still add up to at most ~101% of revenue
        keep, s = [], 0.0
        for i, v in g.sort_values("value", ascending=False)["value"].items():
            if s + v <= tot * 1.01:
                keep.append(i)
                s += v
        g = g.loc[keep]
    return g.sort_values("value", ascending=False)


def revenue_mix(ticker: str, date, seg: pd.DataFrame | None = None, top: int = 6) -> dict:
    """Latest annual revenue split public on `date`: {'period_end', 'basis', 'items': [(label, share)],
    'geography': [...]}; empty when the filing has no usable split."""
    seg = seg if seg is not None else (pd.read_parquet(OUT) if OUT.exists() else pd.DataFrame())
    if seg.empty:
        return {}
    s = seg[(seg["ticker"] == ticker) & (pd.to_datetime(seg["as_of"]) <= pd.Timestamp(date))]
    if s.empty:
        return {}
    s = s[s["accession"] == s.sort_values("as_of")["accession"].iloc[-1]]
    out = {"period_end": s["period_end"].iloc[0], "form": s["form"].iloc[0]}
    for axis, name in (("segment", "items"), ("product", "items"), ("geography", "geography")):
        if name in out:
            continue
        g = s[(s["axis"] == axis) & ~s["label"].isin(EXCLUDE.get(ticker, ()))]
        g = _clean(g)
        if len(g) < 2:
            continue
        tot = g["total"].iloc[0] if pd.notna(g["total"].iloc[0]) else g["value"].sum()
        if g["value"].sum() < MIN_COVER * tot:
            continue
        out[name] = [(EXPAND.get(lab, lab), round(float(v / tot), 3)) for lab, v in zip(g["label"].head(top), g["value"].head(top))]
        if name == "items":
            out["basis"] = axis
    return out


def profile(ticker: str, date, seg: pd.DataFrame | None = None) -> dict:
    from src.features.value_lens import kind
    u = universe().set_index("ticker").loc[ticker]
    return {"ticker": ticker, "name": u["name"], "sector": u["sector"], "subsector": u["subsector"],
            "table": kind(ticker), "is_bank": kind(ticker) == "bank", "description": DESCRIPTIONS.get(ticker, ""),
            "revenue_mix": revenue_mix(ticker, date, seg)}


def render_profile(p: dict) -> str:
    kind_txt = {"bank": "bank (bank financial-quality table)", "insurer": "insurer (insurer table)",
                "general": "not a bank"}[p["table"]]
    lines = [f"Company: {p['name']} ({p['ticker']}); sector {p['sector']} / {p['subsector']}; {kind_txt}.",
             f"What it does: {p['description']}" if p["description"] else "What it does: [missing]"]
    m = p["revenue_mix"]
    if m.get("items"):
        lines.append(f"Revenue by {m['basis']} (fiscal year ending {m['period_end']}, {m['form']}): "
                     + "; ".join(f"{lab} {sh:.0%}" for lab, sh in m["items"]))
    if m.get("geography"):
        lines.append("Revenue by geography: " + "; ".join(f"{lab} {sh:.0%}" for lab, sh in m["geography"]))
    if not m.get("items"):
        lines.append("Revenue by segment: not available from the latest annual filing's structured data "
                     "(use the description).")
    return "\n".join(lines)


if __name__ == "__main__":
    if sys.argv[1] == "fetch":
        print(fetch())
    else:
        seg = pd.read_parquet(OUT)
        for t in universe()["ticker"]:
            print(render_profile(profile(t, sys.argv[2], seg)), "\n")
