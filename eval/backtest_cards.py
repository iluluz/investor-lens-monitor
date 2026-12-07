"""
卡片回测:给卡片 vs 不给卡片,哪一组的定性打分和之后 3~6 个月的行业内超额收益更吻合。

设计(2026-12-06 与团队确定):
- 24 家公司 × 7 个打分日(每季度财报季后一次)× 2 组 × 2 次重复;模型 claude-sonnet-5-5,effort medium
- 匿名:不给代码、公司名、日期、金额绝对值;只给公司类型、细分行业的通用描述和比率
- 模型只打 4 个定性子项(护城河、管理层、主要风险、可理解性),JSON 结构化输出,不要文字版
- 财务质量、估值由代码按 value_lens 3.3 / 3.4 打分;三个视角的得分和否决由代码按第 4 节计算
- 被否决(不给得分)的视角记 0 分
- 规则文本(value_lens 全文 + 本次实验说明)放在 system 里缓存;两组 system 逐字相同
- 主指标:4 个定性子项平均分 与 未来 3、6 个月行业内超额收益 的 Spearman IC,按打分日平均
- 卡片的前视问题(卡片 date 取最早出处)按团队决定暂不处理

用法(项目根目录):
    .venv/bin/python eval/backtest_cards.py prep                 # 生成全部输入和 prompt(不调用 API)
    .venv/bin/python eval/backtest_cards.py run --limit 4        # 试跑 4 次,量费用
    .venv/bin/python eval/backtest_cards.py run                  # 跑全部(已有结果的跳过)
    .venv/bin/python eval/backtest_cards.py analyze              # 计算 IC,生成报告
价格来自 yfinance(data/raw/yfinance/prices.parquet,先运行 prep 前已下载)。
"""

from __future__ import annotations

import argparse
import json
import math
import sys
import time
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))
sys.path.insert(0, str(ROOT / "kb_pipeline"))
OUT = ROOT / "output" / "backtest_cards"
MARKET = ROOT / "data" / "market"
YF = ROOT / "data" / "raw" / "yfinance" / "prices.parquet"

MODEL = "claude-sonnet-5-5"
EFFORT = "medium"
DATES = ["2025-03-14", "2025-05-16", "2025-08-15", "2025-11-14", "2026-03-13", "2026-05-15", "2026-08-14"]
ARMS = ["no_cards", "cards"]
REPS = 2
QUAL = ["moat", "management", "risk", "understandability"]
LENSES = ["buffett", "munger", "duan"]
WEIGHTS = {  # value_lens 第 4 节
    "buffett": {"moat": .25, "management": .15, "financials": .20, "valuation": .30, "risk": .05, "understandability": .05},
    "munger":  {"moat": .25, "management": .20, "financials": .15, "valuation": .10, "risk": .20, "understandability": .10},
    "duan":    {"moat": .30, "management": .25, "financials": .10, "valuation": .10, "risk": .05, "understandability": .20},
}
HORIZONS = {"1d": 1, "3m": 63, "6m": 126}

BANKS = {"JPM", "BAC", "GS", "AXP"}
INSURERS = {"CB", "BRK-B"}
CYCLICAL = {"MU"}
ADR_RATIO = {"TSM": 5}              # 1 股 ADR = 5 股普通股
Y9C_NAME = {"AXP": "AMERICAN EXPRESS COMPANY"}
SUBSECTOR_DESC = {
    "uranium_miner_fuel": "铀矿开采、铀转化与浓缩等核燃料业务",
    "utility_operator": "发电与售电,拥有核电站等发电资产",
    "equipment_reactor_smr": "发电设备或核反应堆(含小型模块化反应堆)的研发与制造",
    "clean_energy": "太阳能组件制造",
    "designer": "芯片设计(无晶圆厂,委托代工生产)",
    "foundry": "晶圆代工(为其他芯片公司制造芯片)",
    "foundry_idm": "芯片设计与自有晶圆制造,同时开展代工业务",
    "equipment": "半导体制造设备",
    "memory": "存储芯片(DRAM、NAND)的设计与制造",
    "bank": "商业银行:吸收存款、发放贷款,含信用卡",
    "bank_investment": "投资银行:并购顾问、证券承销、交易与资产管理",
    "payments": "支付网络或发卡业务",
    "ratings_data": "信用评级与金融数据分析",
    "insurance_conglomerate": "保险(利用浮存金投资)加多元化控股",
    "insurer": "财产险与意外险",
}
SUB_QUERY = {
    "moat": "护城河、定价权、竞争优势是否持久,对手能否侵蚀",
    "management": "管理层资本配置、回购与并购、坦诚、激励是否与股东一致、企业文化本分",
    "risk": "逆向思考:这家公司最可能怎样失败,永久性资本损失,杠杆,激励机制问题",
    "understandability": "能力圈,能否看懂这门生意怎么赚钱,10 年后的确定性",
}

# Sonnet 5.5 价格(美元 / 百万 token)
PRICE = {"in": 2.0, "out": 10.0, "cache_write": 2.5, "cache_read": 0.10}


# =====================================================================================
# 数据
# =====================================================================================
_DATA = {}


def data():
    if not _DATA:
        from src.features import fundamentals as FF
        _DATA["FF"] = FF
        _DATA["f"] = FF.load()
        px = pd.read_parquet(YF)
        px["date"] = pd.to_datetime(px["date"])
        _DATA["px"] = px.sort_values(["ticker", "date"])
        t = pd.read_parquet(MARKET / "macro_treasury.parquet")
        t = t[t.tenor == "10 Yr"].copy()
        t["date"] = pd.to_datetime(t["date"])
        _DATA["tsy"] = t.sort_values("date")
        fx = pd.read_parquet(MARKET / "macro_fx.parquet")
        fx["date"] = pd.to_datetime(fx["date"])
        _DATA["fx"] = fx.sort_values("date")
        y = pd.read_parquet(MARKET / "bank_y9c.parquet")
        y["date"] = pd.to_datetime(y["date"])
        y["as_of"] = pd.to_datetime(y["as_of"])
        for tk, name in Y9C_NAME.items():
            y.loc[y["name"] == name, "ticker"] = tk
        _DATA["y9c"] = y
        _DATA["cet1_req"] = pd.read_csv(ROOT / "data" / "bank_cet1_requirements.csv").set_index("ticker")["cet1_req_pct"].to_dict()
        _DATA["uni"] = pd.read_csv(ROOT / "data" / "universe.csv").set_index("ticker")
    return _DATA


def kind_of(tk):
    return "bank" if tk in BANKS else "insurance" if tk in INSURERS else "general"


def last_on_or_before(df, d, col="date"):
    x = df[df[col] <= d]
    return x.iloc[-1] if len(x) else None


def close_on(tk, d):
    px = data()["px"]
    r = last_on_or_before(px[px.ticker == tk], d)
    return None if r is None else r


def split_factor(tk, since, until=None):
    """since(不含)到 until(含)之间的拆股倍数之积;yfinance 的 close 已按此调整。"""
    px = data()["px"]
    s = px[(px.ticker == tk) & (px.stock_splits > 0) & (px.date > since)]
    if until is not None:
        s = s[s.date <= until]
    return float(np.prod(s.stock_splits)) if len(s) else 1.0


def fx_rate(ccy, d):
    """1 美元 = 多少本币。"""
    if ccy in (None, "USD"):
        return 1.0
    fx = data()["fx"]
    r = last_on_or_before(fx[fx.currency == ccy], d)
    return None if r is None else float(r.per_usd)


def snapshot(tk, d):
    return data()["FF"].snapshot(data()["f"], tk, pd.Timestamp(d))


def market_cap_usd(tk, d, s):
    """收盘价(yfinance,已按之后的拆股调整)× 当时披露的股数 × 披露日之后的拆股倍数。"""
    r = close_on(tk, d)
    if r is None:
        return None, None
    shares, sdate = s.get("classeq_shares"), s.get("classeq_shares_date")
    if not shares:
        shares, sdate = s.get("shares_outstanding"), s.get("shares_outstanding_date")
    stale = sdate is None or (pd.Timestamp(d) - pd.Timestamp(sdate)).days > 400
    ni, eps = s.get("net_income_ttm"), s.get("eps_ttm")
    if (not shares or stale) and ni and eps and ni > 0 and eps > 0:
        shares, sdate = ni / eps, s.get("fund_period_end")       # 股数过旧时用 净利润/每股收益 推算
    if not shares or sdate is None:
        return None, float(r.close)
    mcap = float(r.close) * shares * split_factor(tk, pd.Timestamp(sdate)) / ADR_RATIO.get(tk, 1)
    return mcap, float(r.close)


# ---------------- 年度表(最近 5 个财年,只用打分日已公开的数据)
def annual(tk, d, n=5):
    FF = data()["FF"]
    f = data()["f"]
    known = f[(f.ticker == tk) & (f.as_of <= pd.Timestamp(d))]
    series = {}
    for m, g in known.groupby("metric"):
        g = FF._pick_concept(g)
        if m in FF.FLOW:
            a = g[g.days.between(350, 380)]
            series[m] = ("flow", a.set_index("date")["value"].sort_index())
        else:
            a = g[g.period_start.isna()]
            series[m] = ("inst", a.set_index("date")["value"].sort_index())
    base = series.get("revenue") or series.get("net_income")
    if base is None or base[1].empty:
        return pd.DataFrame(), None
    ends = list(base[1].index[-n:])
    rows = []
    for e in ends:
        row = {"fy_end": e}
        for m, (typ, s) in series.items():
            if typ == "flow":
                v = s[(s.index - e).map(abs) <= pd.Timedelta(days=10)]
            else:
                v = s[(s.index - e).map(abs) <= pd.Timedelta(days=100)]
                if len(v):
                    v = v.iloc[[np.argmin(np.abs((v.index - e).days))]]
            row[m] = float(v.iloc[-1]) if len(v) else np.nan
        rows.append(row)
    a = pd.DataFrame(rows).set_index("fy_end")
    unit = known[known.metric.isin(["revenue", "net_income"])].sort_values("date").unit
    ccy = unit.iloc[-1] if len(unit) else "USD"
    return a, ccy


def col(a, m):
    return a[m] if m in a else pd.Series(np.nan, index=a.index)


def derive(a, tk):
    """年度表 → 打分和展示用的比率。股数按之后的拆股调整到同一口径。"""
    rev, ni, eq = col(a, "revenue"), col(a, "net_income"), col(a, "equity")
    ocf, capex = col(a, "operating_cash_flow"), col(a, "capex")
    fcf = ocf - capex.fillna(0)
    debt = col(a, "long_term_debt").fillna(0) + col(a, "debt_current").fillna(0) + col(a, "short_term_borrowings").fillna(0)
    nd = debt - col(a, "cash").fillna(0)
    ebitda = col(a, "operating_income") + col(a, "dna").fillna(0)
    pref = col(a, "preferred_equity").fillna(0)
    tce = eq - pref - col(a, "goodwill").fillna(0) - col(a, "intangibles").fillna(0)
    sh = col(a, "classeq_shares").combine_first(col(a, "shares_outstanding"))
    sh = sh * pd.Series([split_factor(tk, e) for e in a.index], index=a.index)
    out = pd.DataFrame({
        "revenue_growth": rev.pct_change(fill_method=None),
        "gross_margin": col(a, "gross_profit") / rev,
        "operating_margin": col(a, "operating_income") / rev,
        "net_margin": ni / rev,
        "roe": (ni / eq).where(eq > 0),
        "fcf": fcf.where(ocf.notna()),
        "fcf_margin": (fcf / rev).where(ocf.notna()),
        "capex_to_ocf": (capex / ocf).where(ocf > 0),
        "rnd_to_revenue": col(a, "rnd") / rev,
        "net_debt_to_ebitda": np.where(ebitda > 0, nd / ebitda, np.where(nd > 0, np.inf, 0.0)),
        "payout": ((col(a, "dividends_paid").fillna(0) + col(a, "buybacks").fillna(0)) / ni).where(ni > 0),
        "goodwill_to_assets": col(a, "goodwill") / col(a, "total_assets"),
        "rotce": (ni / tce).where(tce > 0),
        "nii_share": col(a, "net_interest_income") / rev,
        "provision_to_revenue": col(a, "credit_loss_provision") / rev,
        "nco_rate": col(a, "net_charge_offs") / col(a, "loans"),
        "combined_ratio": (col(a, "claims_incurred") + col(a, "acquisition_costs") + col(a, "general_admin")) / col(a, "premiums_earned"),
        "bvps": (eq - pref) / sh,
        "net_income": ni,
        "equity": eq,
    }, index=a.index)
    out["net_debt_to_ebitda"] = out["net_debt_to_ebitda"].where(ebitda.notna() | (nd <= 0))
    out["share_change"] = sh.pct_change(fill_method=None)
    return out


# ---------------- 银行:CET1 和同业净核销率(FR Y-9C)
def bank_y9c(tk, d):
    y = data()["y9c"]
    y = y[(y.as_of <= pd.Timestamp(d)) & (y.date.dt.month == 12)]
    if y.empty:
        return {}
    last = y.date.max()
    yr = y[y.date == last].copy()
    yr["nco"] = (yr.chargeoffs_ytd - yr.recoveries_ytd) / yr.loans
    peers = yr[(yr.loans / yr.total_assets >= 0.30) & (yr.total_assets >= 100e9)]
    own = yr[yr.ticker == tk]
    out = {"y9c_year": last.year, "peer_nco_median": float(peers.nco.median()), "n_peers": len(peers)}
    if len(own):
        o = own.iloc[0]
        cet1 = np.nanmin([o.cet1_std_pct, o.cet1_adv_pct])
        out.update({"cet1": float(cet1), "own_nco": float(o.nco)})
    out["cet1_req"] = data()["cet1_req"].get(tk)
    return out


# =====================================================================================
# 代码打分:财务质量(value_lens 3.3)
# =====================================================================================
def score_financials(tk, d, a, r):
    kind = kind_of(tk)
    notes = []
    if r.empty:
        return {"score": None, "table": kind, "explanation": "没有年度财务数据"}
    roe = r.roe.dropna()
    if kind == "general":
        cyc = tk in CYCLICAL
        fcf = r.fcf.dropna()
        nde = r.net_debt_to_ebitda.dropna()
        nde_last = float(nde.iloc[-1]) if len(nde) else None
        avg = roe.mean() if len(roe) else None
        pos = int((fcf > 0).sum())
        losses = (r.net_income < 0).astype(int)
        consec_loss = bool((losses.rolling(2).sum() >= 2).any())
        if len(roe) < len(r):
            notes.append(f"{len(r) - len(roe)} 个财年净资产为负或缺失,不计入 ROE 平均")
        if nde_last is None:
            notes.append("净负债/EBITDA 缺失,按不满足处理")
        ok_nd = lambda x: nde_last is not None and nde_last <= x
        if cyc:
            ok5 = avg is not None and avg >= .20 and fcf.mean() > 0 and ok_nd(1)
            ok4 = avg is not None and avg >= .15 and fcf.mean() > 0 and ok_nd(2)
            ok3 = avg is not None and avg >= .10 and ok_nd(3)
            notes.append("强周期:用 5 年平均值,不看每年条件")
        else:
            ok5 = len(roe) > 0 and (roe >= .20).all() and len(fcf) > 0 and (fcf > 0).all() and ok_nd(1)
            ok4 = avg is not None and avg >= .15 and pos >= 4 and ok_nd(2)
            ok3 = avg is not None and avg >= .10 and pos >= 3 and ok_nd(3)
        bad1 = avg is None or avg < .05 or consec_loss or (nde_last is not None and nde_last > 4)
        score = 5 if ok5 else 4 if ok4 else 3 if ok3 else 1 if bad1 else 2
        expl = (f"一般公司表{'(强周期)' if cyc else ''}:近 {len(r)} 个财年 ROE 平均 {fmt_pct(avg)},"
                f"自由现金流为正 {pos}/{len(fcf)} 年,最近一年净负债/EBITDA {fmt_x(nde_last)}")
        return {"score": score, "table": "general_cyclical" if cyc else "general", "explanation": expl + ("。" + ";".join(notes) if notes else "")}
    if kind == "bank":
        rot = r.rotce.dropna()
        avg = rot.mean() if len(rot) else None
        b = bank_y9c(tk, d)
        cet1, req = b.get("cet1"), b.get("cet1_req")
        nco, med = b.get("own_nco"), b.get("peer_nco_median")
        loss = bool((r.net_income < 0).any())
        has_cet1 = cet1 is not None and req is not None
        has_nco = nco is not None and med is not None
        ok5 = len(rot) > 0 and (rot >= .15).all() and has_cet1 and cet1 >= req + 2 and has_nco and nco < med
        ok4 = avg is not None and avg >= .12 and has_cet1 and cet1 > req and has_nco and nco <= 2 * med
        ok3 = avg is not None and avg >= .09
        bad1 = avg is None or avg < .05 or loss
        near_floor = has_cet1 and cet1 < req + 0.5
        score = 5 if ok5 else 4 if ok4 else 3 if (ok3 and not near_floor) else 1 if bad1 else 2
        expl = (f"银行表:近 {len(r)} 个财年 ROTCE 平均 {fmt_pct(avg)}(净利润/有形普通股权益,未扣优先股股息);"
                f"CET1 {fmt_num(cet1)}% vs 监管要求 {fmt_num(req)}%(要求用 2026 年版);"
                f"净核销率 {fmt_pct(nco)} vs 同业中位数 {fmt_pct(med)}({b.get('n_peers')} 家,FR Y-9C {b.get('y9c_year')})")
        return {"score": score, "table": "bank", "explanation": expl}
    # insurance
    bv = r.bvps.dropna()
    cagr = (bv.iloc[-1] / bv.iloc[0]) ** (1 / max(len(bv) - 1, 1)) - 1 if len(bv) >= 2 and bv.iloc[0] > 0 else None
    avg = roe.mean() if len(roe) else None
    cr = r.combined_ratio.dropna()
    loss = bool((r.net_income < 0).any())
    if len(cr):
        ok5 = cagr is not None and cagr >= .10 and avg >= .12 and (cr < 1).all()
        ok4 = cagr is not None and cagr >= .07 and avg >= .10 and cr.mean() < 1
        cr_bad = cr.mean() > 1
    else:
        ok5 = cagr is not None and cagr >= .10 and avg is not None and avg >= .12
        ok4 = cagr is not None and cagr >= .07 and avg is not None and avg >= .10
        cr_bad = False
        notes.append("综合成本率算不出,只用前两项")
    ok3 = cagr is not None and cagr >= .04 and avg is not None and avg >= .07
    bad1 = cagr is None or cagr < 0 or loss
    score = 5 if ok5 else 4 if ok4 else 3 if ok3 and not cr_bad else 1 if bad1 else 2
    expl = (f"保险表:每股净资产年复合增长 {fmt_pct(cagr)},ROE 平均 {fmt_pct(avg)},"
            f"综合成本率平均 {fmt_pct(cr.mean() if len(cr) else None)}")
    return {"score": score, "table": "insurance", "explanation": expl + ("。" + ";".join(notes) if notes else "")}


# =====================================================================================
# 代码打分:估值(value_lens 3.4)
# =====================================================================================
def valuation_point(tk, d, s=None):
    """某一天的估值指标。返回 dict(metric, value, fcf_yield, ...)。"""
    s = s or snapshot(tk, d)
    mcap, close = market_cap_usd(tk, d, s)
    if mcap is None:
        return {"mcap": None}
    fx = fx_rate(s.get("currency"), pd.Timestamp(d))
    usd = (lambda v: None if v is None or fx is None else v / fx)
    kind = kind_of(tk)
    out = {"mcap": mcap}
    if kind == "bank":
        tbv = (s.get("equity") or 0) - (s.get("preferred_equity") or 0) - (s.get("goodwill") or 0) - (s.get("intangibles") or 0)
        out["p_tbv"] = mcap / usd(tbv) if s.get("equity") and tbv > 0 else None
    elif kind == "insurance":
        bv = (s.get("equity") or 0) - (s.get("preferred_equity") or 0)
        out["p_bv"] = mcap / usd(bv) if s.get("equity") and bv > 0 else None
    else:
        fcf, rev = usd(s.get("fcf_ttm")), usd(s.get("revenue_ttm"))
        out["fcf_yield"] = fcf / mcap if fcf is not None else None
        out["p_fcf"] = mcap / fcf if fcf and fcf > 0 else None
        out["p_sales"] = mcap / rev if rev and rev > 0 else None
    return out


def valuation_history(tk):
    """月末估值序列(2015-01 起),缓存到文件。"""
    cache = OUT / "inputs" / "valuation_history.parquet"
    if cache.exists():
        h = pd.read_parquet(cache)
        if tk in set(h.ticker):
            return h[h.ticker == tk]
    rows = []
    for m in pd.date_range("2015-01-31", DATES[-1], freq="ME"):
        p = valuation_point(tk, m)
        if p.get("mcap"):
            rows.append({"ticker": tk, "date": m, **{k: p.get(k) for k in ("p_fcf", "p_sales", "p_tbv", "p_bv", "fcf_yield")}})
    h = pd.DataFrame(rows)
    old = pd.read_parquet(cache) if cache.exists() else pd.DataFrame()
    cache.parent.mkdir(parents=True, exist_ok=True)
    pd.concat([old, h]).to_parquet(cache, index=False)
    return h


def pct_score(p):
    return 5 if p <= .20 else 4 if p <= .40 else 3 if p <= .60 else 2 if p <= .80 else 1


def score_valuation(tk, d, peer_points):
    kind = kind_of(tk)
    cur = valuation_point(tk, d)
    tsy = last_on_or_before(data()["tsy"], pd.Timestamp(d))
    t10 = float(tsy.yield_pct) / 100 if tsy is not None else None
    base = {"scored_by": "code", "fcf_yield": cur.get("fcf_yield"), "treasury_10y": t10, "step2_adjustment": 0}
    if not cur.get("mcap"):
        return {**base, "score": None, "metric": None, "explanation": "市值算不出"}
    metric = {"bank": "p_tbv", "insurance": "p_bv"}.get(kind, "p_fcf")
    if metric == "p_fcf" and cur.get("p_fcf") is None:
        metric = "p_sales"
    if cur.get(metric) is None:
        return {**base, "score": None, "metric": metric, "explanation": "没有收入或净资产为负,估值指标算不出(写进 missing_inputs)"}
    h = valuation_history(tk)
    h = h[(h.date < pd.Timestamp(d)) & (h.date >= pd.Timestamp(d) - pd.DateOffset(years=10))].dropna(subset=[metric])
    years = (pd.Timestamp(d) - h.date.min()).days / 365.25 if len(h) else 0
    if years >= 3 and len(h) >= 24:
        p = float((h[metric] <= cur[metric]).mean())
        score = pct_score(p)
        how = f"自身 {years:.1f} 年历史分位 {p*100:.0f}%"
        mode = "history"
    else:
        peers = {t: v for t, v in peer_points.items() if t != tk and v.get(metric) is not None}
        if len(peers) < 3:
            return {**base, "score": None, "metric": metric, "explanation": f"历史只有 {years:.1f} 年,同行可比公司不足,估值不出分"}
        vals = list(peers.values())
        p = float(np.mean([v[metric] <= cur[metric] for v in vals]))
        score = pct_score(p)
        how = f"历史不足 3 年({years:.1f} 年),改为与 {len(peers)} 家同行业公司当前估值比较,分位 {p*100:.0f}%"
        mode = "peer"
        metric_out = "peer"
    adj = 0
    if metric == "p_fcf" and cur.get("fcf_yield") is not None and t10 is not None and cur["fcf_yield"] >= t10 + .03:
        adj = 1
    final = min(5, score + adj)
    expl = f"{ {'p_fcf': '市价/自由现金流', 'p_sales': '市价/销售额(自由现金流为负)', 'p_tbv': '市价/有形净资产', 'p_bv': '市价/净资产'}[metric]} {cur[metric]:.1f} 倍,{how},基础分 {score}" + (",自由现金流收益率高于美债 3 个百分点以上,加 1 分" if adj else "")
    return {**base, "score": final, "metric": "peer" if mode == "peer" else metric, "history_years": round(years, 1),
            "percentile": round(p, 3), "step2_adjustment": adj, "value": cur[metric], "explanation": expl}


# =====================================================================================
# 匿名输入
# =====================================================================================
def fmt_pct(x):
    return "—" if x is None or (isinstance(x, float) and (math.isnan(x) or math.isinf(x))) else f"{x*100:.1f}%"


def fmt_x(x):
    if x is None or (isinstance(x, float) and math.isnan(x)):
        return "—"
    if isinstance(x, float) and math.isinf(x):
        return "EBITDA 为负"
    return "净现金" if x <= 0 else f"{x:.2f} 倍"


def fmt_num(x):
    return "—" if x is None or (isinstance(x, float) and math.isnan(x)) else f"{x:.1f}"


def price_stats(tk, d):
    px = data()["px"]
    p = px[(px.ticker == tk) & (px.date <= pd.Timestamp(d))]
    if p.empty:
        return {}
    c = p.adj_close
    y1 = p[p.date > pd.Timestamp(d) - pd.Timedelta(days=365)]
    rets = c.pct_change().tail(250)
    return {"ret_1y": float(c.iloc[-1] / y1.adj_close.iloc[0] - 1) if len(y1) > 200 else None,
            "drawdown_52w": float(c.iloc[-1] / y1.adj_close.max() - 1) if len(y1) else None,
            "vol_1y": float(rets.std() * np.sqrt(252)) if len(rets) > 100 else None,
            "listed_years": (pd.Timestamp(d) - p.date.iloc[0]).days / 365.25}


def build_input(tk, d, peer_points):
    uni = data()["uni"]
    kind = kind_of(tk)
    a, ccy = annual(tk, d)
    r = derive(a, tk) if not a.empty else pd.DataFrame()
    fin = score_financials(tk, d, a, r)
    val = score_valuation(tk, d, peer_points)
    ps = price_stats(tk, d)
    s = snapshot(tk, d)
    lines = [
        "## 公司概况(名称、代码、日期、金额绝对值均已隐藏)",
        f"- 主营业务:{SUBSECTOR_DESC[uni.loc[tk, 'subsector']]}",
        f"- 公司类型:{ {'general': '一般', 'bank': '银行', 'insurance': '保险'}[kind]};是否强周期:{'是' if tk in CYCLICAL else '否'}",
        (f"- 上市时间:约 {ps['listed_years']:.1f} 年" if ps and ps["listed_years"] < 10 else "- 上市时间:超过 10 年"),
        "",
        "## 近几个财年的财务比率(Y0 = 最近一个已公布的财年)",
    ]
    if r.empty:
        lines.append("(没有可用的年度财务数据)")
    else:
        n = len(r)
        hdr = [f"Y-{n-1-i}" if i < n - 1 else "Y0" for i in range(n)]
        rows_spec = [("收入增速", "revenue_growth", fmt_pct), ("毛利率", "gross_margin", fmt_pct),
                     ("营业利润率", "operating_margin", fmt_pct), ("净利率", "net_margin", fmt_pct),
                     ("ROE", "roe", fmt_pct)]
        if kind == "general":
            rows_spec += [("自由现金流/收入", "fcf_margin", fmt_pct), ("资本开支/经营现金流", "capex_to_ocf", fmt_pct),
                          ("研发/收入", "rnd_to_revenue", fmt_pct), ("净负债/EBITDA", "net_debt_to_ebitda", fmt_x)]
        if kind == "bank":
            rows_spec += [("ROTCE", "rotce", fmt_pct), ("净利息收入/收入", "nii_share", fmt_pct),
                          ("信用损失拨备/收入", "provision_to_revenue", fmt_pct), ("净核销率", "nco_rate", fmt_pct)]
        if kind == "insurance":
            rows_spec += [("综合成本率", "combined_ratio", fmt_pct)]
        rows_spec += [("分红+回购/净利润", "payout", fmt_pct), ("股数变化", "share_change", fmt_pct),
                      ("商誉/总资产", "goodwill_to_assets", fmt_pct)]
        lines += ["| 指标 | " + " | ".join(hdr) + " |", "|---|" + "---|" * n]
        for label, c, fn in rows_spec:
            vals = r[c] if c in r else pd.Series(np.nan, index=r.index)
            if vals.isna().all():
                continue
            lines.append(f"| {label} | " + " | ".join(fn(v) if not pd.isna(v) or isinstance(v, float) and math.isinf(v) else "—" for v in vals) + " |")
        neg = (r.equity <= 0).sum()
        if neg:
            lines.append(f"- 有 {neg} 个财年净资产为负,这些年份 ROE 无意义")
    lines += ["", "## 最近十二个月(TTM)"]
    lines.append(f"- 收入同比 {fmt_pct(s.get('revenue_growth_yoy'))};净利润同比 {fmt_pct(s.get('net_income_growth_yoy'))};"
                 f"净利率 {fmt_pct(s.get('net_margin'))};自由现金流/收入 {fmt_pct(s.get('fcf_margin'))}")
    lines += ["", "## 股价"]
    lines.append(f"- 近一年涨跌 {fmt_pct(ps.get('ret_1y'))};距 52 周高点 {fmt_pct(ps.get('drawdown_52w'))};年化波动率 {fmt_pct(ps.get('vol_1y'))}")
    lines += ["", "## 代码已算好的分数(只读,不要修改)",
              f"- 财务质量:{fin['score'] if fin['score'] is not None else '不出分'} 分。{fin['explanation']}",
              f"- 估值与安全边际:{val['score'] if val['score'] is not None else '不出分'} 分。{val['explanation']}"]
    feats = {
        "unprofitable": s.get("net_income_ttm") is not None and s["net_income_ttm"] < 0,
        "high_margin": (s.get("gross_margin") or 0) >= .55,
        "high_roe": (s.get("roe") or 0) >= .20,
        "low_roe": s.get("roe") is not None and s["roe"] < .08,
        "rapid_growth": (s.get("revenue_growth_yoy") or 0) >= .30,
        "shrinking": s.get("revenue_growth_yoy") is not None and s["revenue_growth_yoy"] < -.05,
        "neg_fcf": s.get("fcf_ttm") is not None and s["fcf_ttm"] < 0,
        "heavy_capex": (s.get("capex_to_ocf") or 0) > .6,
        "price_fall": (ps.get("drawdown_52w") or 0) <= -.3,
        "rally": (ps.get("ret_1y") or 0) >= .6,
    }
    return {"ticker": tk, "date": d, "text": "\n".join(lines), "financials": fin, "valuation": val, "feats": feats,
            "subsector": uni.loc[tk, "subsector"]}


def build_query(inp, sub):
    tag = {"unprofitable": "仍在亏损,投机性强", "high_margin": "毛利率很高,有定价权", "high_roe": "资本回报率高",
           "low_roe": "资本回报率低", "rapid_growth": "高速增长,能否持续", "shrinking": "收入萎缩",
           "neg_fcf": "自由现金流为负", "heavy_capex": "资本密集,资本开支大", "price_fall": "股价大跌,市场恐慌",
           "rally": "股价大涨,热门股"}
    tk = inp["ticker"]
    words = [SUBSECTOR_DESC[inp["subsector"]]] + [v for k, v in tag.items() if inp["feats"].get(k)]
    if tk in BANKS:
        words.append("银行杠杆与信用风险")
    if tk in INSURERS:
        words.append("保险浮存金与承保纪律")
    if tk in CYCLICAL:
        words.append("强周期行业")
    return ",".join(words) + "。" + SUB_QUERY[sub]


def retrieve(inp):
    from retrieve import search_kb
    out = {}
    for sub in QUAL:
        q = build_query(inp, sub)
        out[sub] = {"query": q, "cards": search_kb(q, applies_to=sub, per_person=1, before_date=inp["date"])}
    return out


def cards_block(ret):
    lines = ["## 原则卡片(知识库检索结果,每个定性子项 3 张:巴菲特、芒格、段永平各 1 张)"]
    for sub, r in ret.items():
        lines.append(f"\n### 子项 {sub}")
        for c in r["cards"]:
            lines += [f"- card_id: {c['card_id']}", f"  person: {c['person']}", f"  principle: {c['principle']}",
                      f"  explanation: {c['explanation']}", f"  when_to_use: {c['when_to_use']}",
                      f"  quote: {c['quote'] or '(空)'}", f"  source: {c['source']}"]
    return "\n".join(lines)


EXPERIMENT_SYSTEM = """

---

# 本次任务的设定(优先于上文第 2、5、6 节中与之冲突的要求)

1. **只给 4 个定性子项打分**:moat(商业模式与护城河)、management(管理层与企业文化)、risk(主要风险)、understandability(可理解性与确定性)。财务质量和估值已由代码打分并在输入中给出,只作参考,不要输出;三个视角的得分、否决规则由代码按第 4 节计算,也不要输出。
2. **匿名**:公司名称、代码、日期和金额绝对值都已隐藏。只根据输入里的信息判断,不要猜测这是哪家公司,也不要使用你对任何公司后来发展的了解。
3. **只输出符合 JSON schema 的结果,不要文字版。** 要简短:每个 evidence 不超过 80 字;how_it_makes_money 不超过三句话;failure_paths 最多 3 条,path 不超过 30 字。
4. cards 只能填本次输入中出现过的 card_id;输入中没有卡片时一律填 []。
5. 资料不足时按各子项的规则处理(例如管理层资料不足打 3 分、confidence 填"低")。missing_inputs 列出影响判断的缺失信息,没有则填 []。
"""

NOTE = {"no_cards": "\n\n本次没有提供原则卡片,所有 cards 字段填 []。",
        "cards": "\n\n原则卡片见下文。只采用和这家公司情况相关的卡片。"}

_score = {"type": "integer", "enum": [1, 2, 3, 4, 5]}
_conf = {"type": "string", "enum": ["高", "中", "低"]}
_cards = {"type": "array", "items": {"type": "string"}}


def _item(extra=None):
    props = {"score": _score, "evidence": {"type": "string"}, "cards": _cards, "confidence": _conf, **(extra or {})}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


SCHEMA = {
    "type": "object",
    "properties": {
        "moat": _item(),
        "management": _item(),
        "risk": _item({
            "failure_paths": {"type": "array", "items": {
                "type": "object",
                "properties": {"path": {"type": "string"}, "likelihood": {"type": "string", "enum": ["低", "中", "高"]},
                               "outcome": {"type": "string", "enum": ["可承受的损失", "永久性资本损失"]}},
                "required": ["path", "likelihood", "outcome"], "additionalProperties": False}},
            "incentive_issue": {"type": "boolean"},
        }),
        "understandability": _item({"how_it_makes_money": {"type": "string"}}),
        "missing_inputs": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["moat", "management", "risk", "understandability", "missing_inputs"],
    "additionalProperties": False,
}


def system_prompt():
    return (ROOT / "docs" / "value_lens.md").read_text(encoding="utf-8") + EXPERIMENT_SYSTEM


def user_prompt(inp, arm, ret):
    u = "请按上面的设定,对下面这家公司的 4 个定性子项打分。\n\n" + inp["text"] + NOTE[arm]
    if arm == "cards":
        u += "\n\n" + cards_block(ret)
    return u


# =====================================================================================
# prep / run
# =====================================================================================
def prep(args):
    uni = data()["uni"]
    tickers = args.tickers or list(uni.index)
    (OUT / "inputs").mkdir(parents=True, exist_ok=True)
    print("估值历史(每家公司 2015 年起的月末序列)…")
    for tk in tickers:
        valuation_history(tk)
    for d in DATES:
        # 同行(同一大行业)当前估值,用于历史不足 3 年时的比较
        pts = {tk: valuation_point(tk, d) for tk in uni.index}
        for tk in tickers:
            sector = uni.loc[tk, "sector"]
            peers = {t: p for t, p in pts.items() if uni.loc[t, "sector"] == sector and kind_of(t) == kind_of(tk)}
            inp = build_input(tk, d, peers)
            inp["retrieval"] = retrieve(inp)
            (OUT / "inputs" / f"{d}_{tk}.json").write_text(json.dumps(inp, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
        print(f"  {d} 完成")
    (OUT / "system_prompt.txt").write_text(system_prompt(), encoding="utf-8")
    (OUT / "schema.json").write_text(json.dumps(SCHEMA, ensure_ascii=False, indent=1), encoding="utf-8")
    print(f"输入 → {OUT / 'inputs'}")


def cost(u):
    return (u.get("input_tokens", 0) * PRICE["in"] + u.get("output_tokens", 0) * PRICE["out"]
            + (u.get("cache_creation_input_tokens") or 0) * PRICE["cache_write"]
            + (u.get("cache_read_input_tokens") or 0) * PRICE["cache_read"]) / 1e6


def call(client, system, user):
    resp = client.beta.messages.create(
        model=MODEL,
        max_tokens=16000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
    )
    if resp.stop_reason == "refusal":
        raise RuntimeError(f"refusal: {resp.stop_details}")
    if resp.stop_reason == "max_tokens":
        raise RuntimeError("max_tokens")
    text = next(b.text for b in resp.content if b.type == "text")
    return json.loads(text), resp


def job_list(args):
    jobs = []
    for f in sorted((OUT / "inputs").glob("*_*.json")):
        d, tk = f.stem.split("_", 1)
        if args.tickers and tk not in args.tickers:
            continue
        for rep in range(REPS):
            for arm in ARMS:
                out = OUT / "results" / arm / f"{d}_{tk}_r{rep}.json"
                if not out.exists():
                    jobs.append((f, d, tk, arm, rep, out))
    # 试跑时让不同公司 / 组别交错
    jobs.sort(key=lambda j: (j[4], j[1], j[2], j[3]))
    return jobs


def run(args):
    from dotenv import load_dotenv
    import anthropic
    load_dotenv(ROOT / ".env")
    client = anthropic.Anthropic()
    system = system_prompt()
    jobs = job_list(args)
    if args.limit:
        jobs = jobs[: args.limit]
    print(f"{len(jobs)} 次调用({MODEL},effort {EFFORT})")
    if not jobs:
        return

    def one(j):
        f, d, tk, arm, rep, out = j
        inp = json.loads(f.read_text(encoding="utf-8"))
        user = user_prompt(inp, arm, inp["retrieval"])
        t0 = time.time()
        res, resp = call(client, system, user)
        usage = resp.usage.to_dict()
        res["_meta"] = {"ticker": tk, "date": d, "arm": arm, "rep": rep, "model": resp.model, "usage": usage,
                        "cost_usd": round(cost(usage), 5), "seconds": round(time.time() - t0, 1)}
        out.parent.mkdir(parents=True, exist_ok=True)
        out.write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
        return res["_meta"]

    total, n_ok = 0.0, 0
    # 第一次单独跑,写入缓存;之后并行可以命中
    first, rest = jobs[:1], jobs[1:]
    for batch, workers in ((first, 1), (rest, args.workers)):
        with ThreadPoolExecutor(workers) as ex:
            futs = {ex.submit(one, j): j for j in batch}
            for fu in as_completed(futs):
                j = futs[fu]
                try:
                    m = fu.result()
                    total += m["cost_usd"]; n_ok += 1
                    u = m["usage"]
                    print(f"  {j[1]} {j[2]:6s} {j[3]:8s} r{j[4]}  in={u.get('input_tokens')} cache_r={u.get('cache_read_input_tokens')} "
                          f"cache_w={u.get('cache_creation_input_tokens')} out={u.get('output_tokens')}  ${m['cost_usd']:.4f}  {m['seconds']}s  [{m['model']}]")
                except Exception as e:
                    print(f"  {j[1]} {j[2]:6s} {j[3]:8s} r{j[4]}  失败:{type(e).__name__}: {e}")
    print(f"成功 {n_ok}/{len(jobs)},本次费用 ${total:.3f},平均每次 ${total / max(n_ok, 1):.4f}")
    remaining = len(job_list(args))
    print(f"剩余 {remaining} 次;按本次平均估计还需约 ${remaining * total / max(n_ok, 1):.2f}")


# =====================================================================================
# analyze
# =====================================================================================
def lens_scores(sub, incentive):
    """value_lens 第 4 节;不给得分的否决记 0。"""
    out, vetoes = {}, {}
    # 缺失的子项(None 或 NaN,例如估值不出分)不参与计算,其余权重重新归一化
    sub = {k: (None if v is None or (isinstance(v, float) and math.isnan(v)) else v) for k, v in sub.items()}
    for lens in LENSES:
        v = []
        w = {k: x for k, x in WEIGHTS[lens].items() if sub.get(k) is not None}
        score = round(sum(sub[k] * x for k, x in w.items()) / sum(w.values()), 2)
        if lens == "buffett" and sub.get("management") == 1:
            v.append("integrity"); score = 0.0
        if lens == "buffett" and sub.get("valuation") is not None and sub["valuation"] <= 2:
            v.append("no_margin_of_safety")
        if lens == "munger" and incentive:
            v.append("incentive")
        if lens == "munger" and sub["understandability"] <= 2:
            v.append("circle_of_competence"); score = 0.0
        if lens == "duan" and (sub["understandability"] <= 2 or sub["management"] <= 2):
            v.append("dont_understand" if sub["understandability"] <= 2 else "not_benfen"); score = 0.0
        out[lens], vetoes[lens] = score, v
    return out, vetoes


def forward_returns():
    px = data()["px"]
    uni = data()["uni"]
    rows = []
    for tk, g in px.groupby("ticker"):
        g = g.reset_index(drop=True)
        for d in DATES:
            i = g.index[g.date <= pd.Timestamp(d)]
            if not len(i):
                continue
            i = i[-1]
            row = {"ticker": tk, "date": d, "sector": uni.loc[tk, "sector"]}
            for h, n in HORIZONS.items():
                row[h] = g.adj_close[i + n] / g.adj_close[i] - 1 if i + n < len(g) else np.nan
            rows.append(row)
    r = pd.DataFrame(rows)
    for h in HORIZONS:
        r[f"{h}_ex"] = r[h] - r.groupby(["date", "sector"])[h].transform("mean")
    return r


def load_results():
    rows = []
    for arm in ARMS:
        for f in sorted((OUT / "results" / arm).glob("*.json")):
            o = json.loads(f.read_text(encoding="utf-8"))
            m = o["_meta"]
            inp = json.loads((OUT / "inputs" / f"{m['date']}_{m['ticker']}.json").read_text(encoding="utf-8"))
            sub = {k: o[k]["score"] for k in QUAL}
            sub["financials"] = inp["financials"]["score"]
            sub["valuation"] = inp["valuation"]["score"]
            ls, vs = lens_scores(sub, o["risk"]["incentive_issue"])
            rows.append({"ticker": m["ticker"], "date": m["date"], "arm": arm, "rep": m["rep"],
                         **{k: sub[k] for k in QUAL}, "qual": np.mean([sub[k] for k in QUAL]),
                         "financials": sub["financials"], "valuation": sub["valuation"],
                         **ls, **{f"{k}_veto": bool(vs[k] and ls[k] == 0) for k in LENSES},
                         "n_cards": len({c for k in QUAL for c in o[k]["cards"]}), "cost": m["cost_usd"],
                         "out_tokens": m["usage"].get("output_tokens", 0), "model": m["model"]})
    return pd.DataFrame(rows)


def ic_table(df, score_col, h):
    """每个打分日一次 Spearman IC,返回 Series(date → IC)。"""
    out = {}
    for d, g in df.groupby("date"):
        g = g.dropna(subset=[score_col, f"{h}_ex"])
        if len(g) >= 8 and g[score_col].nunique() > 1:
            out[d] = g[score_col].rank().corr(g[f"{h}_ex"].rank())
    return pd.Series(out, dtype=float)


def bootstrap_diff(df_a, df_b, score_col, h, n=2000, seed=0):
    """在每个打分日内对公司有放回抽样,计算 平均IC(B) − 平均IC(A) 的 95% 区间。"""
    rng = np.random.default_rng(seed)
    m = df_a.merge(df_b, on=["ticker", "date"], suffixes=("_a", "_b"))
    m = m.dropna(subset=[f"{h}_ex_a"])
    dates = sorted(m.date.unique())
    diffs = []
    for _ in range(n):
        ics = []
        for d in dates:
            g = m[m.date == d]
            s = g.iloc[rng.integers(0, len(g), len(g))]
            ra, rb, y = s[f"{score_col}_a"].rank(), s[f"{score_col}_b"].rank(), s[f"{h}_ex_a"].rank()
            if ra.nunique() > 1 and rb.nunique() > 1:
                ics.append(rb.corr(y) - ra.corr(y))
        diffs.append(np.mean(ics))
    return np.percentile(diffs, [2.5, 97.5])


def analyze(args):
    res = load_results()
    if res.empty:
        print("没有结果")
        return
    ret = forward_returns()
    L = ["# 卡片回测:给卡片 vs 不给卡片", "",
         f"- 模型 `{MODEL}`(effort {EFFORT}),匿名输入,只打 4 个定性子项;财务质量、估值和三个视角的得分由代码计算",
         f"- 打分日:{', '.join(DATES)};结果 {len(res)} 份(每格 {REPS} 次重复取平均)",
         "- 超额收益 = 个股收益 − 同一大行业(核能/新能源、芯片、金融各 8 家)平均收益;IC = 每个打分日的 Spearman 排名相关,再按日期平均",
         "- 被否决(不给得分)的视角记 0 分", ""]
    avg = res.groupby(["ticker", "date", "arm"]).mean(numeric_only=True).reset_index()
    data_ = {arm: avg[avg.arm == arm].merge(ret, on=["ticker", "date"]) for arm in ARMS}

    # 1. 主指标
    L += ["## 1. 主指标:定性四项平均分的 IC", "", "| 周期 | 不给卡片 | 给卡片 | 差值(B−A) | 差值 95% 区间 | 打分日数 |", "|---|---|---|---|---|---|"]
    for h in ["3m", "6m", "1d"]:
        a, b = ic_table(data_["no_cards"], "qual", h), ic_table(data_["cards"], "qual", h)
        lo, hi = bootstrap_diff(data_["no_cards"], data_["cards"], "qual", h, n=args.boot)
        L.append(f"| {h}{'(参考)' if h == '1d' else ''} | {a.mean():+.3f} | {b.mean():+.3f} | {b.mean() - a.mean():+.3f} | [{lo:+.3f}, {hi:+.3f}] | {len(a)} |")
    L += ["", "> 差值区间包含 0,说明在这个样本量下看不出两组有差别。", ""]

    # 2. 逐日 IC
    L += ["## 2. 逐个打分日的 IC(定性四项平均分)", "", "| 打分日 | 3m 不给 | 3m 给 | 6m 不给 | 6m 给 |", "|---|---|---|---|---|"]
    ics = {(arm, h): ic_table(data_[arm], "qual", h) for arm in ARMS for h in ("3m", "6m")}
    for d in DATES:
        L.append(f"| {d} | " + " | ".join(f"{ics[(arm, h)].get(d, float('nan')):+.3f}" for h in ("3m", "6m") for arm in ARMS) + " |")
    L.append("")

    # 3. 次要指标
    L += ["## 3. 次要指标:各子项与三个视角得分的 IC", "", "| 分数 | 3m 不给 | 3m 给 | 6m 不给 | 6m 给 |", "|---|---|---|---|---|"]
    for c in QUAL + ["financials", "valuation"] + LENSES:
        cells = [f"{ic_table(data_[arm], c, h).mean():+.3f}" for h in ("3m", "6m") for arm in ARMS]
        L.append(f"| {c}{'(两组相同)' if c in ('financials', 'valuation') else ''} | " + " | ".join(cells) + " |")
    L.append("")

    # 4. 否决
    L += ["## 4. 被否决(不给得分)的视角:之后的超额收益", "", "| 组 | 视角 | 被否决次数 | 被否决的 3m 超额收益 | 未被否决的 3m 超额收益 | 被否决的 6m | 未被否决的 6m |", "|---|---|---|---|---|---|---|"]
    for arm in ARMS:
        x = res[res.arm == arm].merge(ret, on=["ticker", "date"])
        for lens in ["buffett", "munger", "duan"]:
            v = x[x[f"{lens}_veto"]]
            nv = x[~x[f"{lens}_veto"]]
            L.append(f"| {arm} | {lens} | {len(v)} | {fmt_pct(v['3m_ex'].mean() if len(v) else None)} | {fmt_pct(nv['3m_ex'].mean())} | "
                     f"{fmt_pct(v['6m_ex'].mean() if len(v) else None)} | {fmt_pct(nv['6m_ex'].mean())} |")
    L.append("")

    # 5. 稳定性
    L += ["## 5. 稳定性:同一输入两次重复的差别(随机波动基线)", "", "| 组 | 子项 | 两次分数相同的比例 | 两次平均绝对差 |", "|---|---|---|---|"]
    for arm in ARMS:
        x = res[res.arm == arm].pivot_table(index=["ticker", "date"], columns="rep", values=QUAL)
        for k in QUAL:
            if (k, 0) in x and (k, 1) in x:
                dd = (x[(k, 0)] - x[(k, 1)]).dropna()
                L.append(f"| {arm} | {k} | {(dd == 0).mean() * 100:.0f}% | {dd.abs().mean():.2f} |")
    m = avg[avg.arm == "no_cards"].merge(avg[avg.arm == "cards"], on=["ticker", "date"], suffixes=("_a", "_b"))
    L += ["", "| 子项 | 两组平均分差(B−A) | 两组平均绝对差 |", "|---|---|---|"]
    for k in QUAL:
        dd = m[f"{k}_b"] - m[f"{k}_a"]
        L.append(f"| {k} | {dd.mean():+.2f} | {dd.abs().mean():.2f} |")
    L += ["", "> 两组之间的差别如果和同组两次重复之间的差别差不多大,说明卡片的影响淹没在随机波动里。", ""]

    # 6. 费用
    L += ["## 6. 费用与用量", "", "| 组 | 份数 | 平均输出 token | 平均引用卡片数 | 费用(美元) |", "|---|---|---|---|---|"]
    for arm in ARMS:
        x = res[res.arm == arm]
        L.append(f"| {arm} | {len(x)} | {x.out_tokens.mean():,.0f} | {x.n_cards.mean():.1f} | {x.cost.sum():.2f} |")
    models = res.model.value_counts().to_dict()
    L += ["", f"实际响应模型:{models}", ""]
    (OUT / "report.md").write_text("\n".join(L), encoding="utf-8")
    avg.merge(ret, on=["ticker", "date"]).to_csv(OUT / "scores_with_returns.csv", index=False)
    print(f"报告 → {OUT / 'report.md'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["prep", "run", "analyze"])
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--workers", type=int, default=8)
    ap.add_argument("--boot", type=int, default=2000)
    args = ap.parse_args()
    {"prep": prep, "run": run, "analyze": analyze}[args.cmd](args)


if __name__ == "__main__":
    main()
