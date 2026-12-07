"""
卡片消融实验:同一套评分规则、同一份财务数据,比较"不给卡片"和"给卡片"两种情况下 Claude 的打分。

  A 组 no_cards : 评分规则(docs/value_lens.md) + 财务数据
  B 组 cards    : 评分规则 + 财务数据 + search_kb 检索的原则卡片

两组的 system prompt 逐字相同;user 消息里的财务数据逐字相同;唯一差别是 B 组多一段卡片。

用法(项目根目录):
    .venv/bin/python eval/card_ablation.py --tickers NVDA JPM MU      # 先跑几只试试
    .venv/bin/python eval/card_ablation.py                            # 全部 24 只
    .venv/bin/python eval/card_ablation.py --compare-only              # 只重新生成对比报告

输出:output/card_ablation/<arm>/<TICKER>.json(解析后的 JSON)、.md(模型原文)、.prompt.txt(user 消息)
      output/card_ablation/compare.md(对比报告)
已经跑过的(.json 存在)会跳过,不重复付费;要重跑就删掉对应文件。
"""

from __future__ import annotations

import argparse
import json
import re
import sys
from concurrent.futures import ThreadPoolExecutor, as_completed
from pathlib import Path

import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "kb_pipeline"))
OUT = ROOT / "output" / "card_ablation"
MARKET = ROOT / "data" / "market"

MODEL = "claude-opus-5-5"
EFFORT = "medium"
ARMS = ["no_cards", "cards"]
QUAL = ["moat", "management", "risk", "understandability"]
SUBS = ["moat", "management", "financials", "valuation", "risk", "understandability"]
LENSES = ["buffett", "munger", "duan"]

BANKS = {"JPM", "BAC", "GS", "AXP"}
INSURERS = {"CB", "BRK-B"}
CYCLICAL = {"MU"}

SUBSECTOR_DESC = {
    "uranium_miner_fuel": "铀矿开采与核燃料",
    "utility_operator": "电力公司 / 核电站运营",
    "equipment_reactor_smr": "反应堆与电力设备",
    "clean_energy": "太阳能组件制造",
    "designer": "芯片设计",
    "foundry": "晶圆代工",
    "foundry_idm": "IDM(自有设计和制造)+ 代工",
    "equipment": "半导体设备",
    "memory": "存储芯片",
    "bank": "银行(存款与贷款)",
    "bank_investment": "投资银行",
    "payments": "支付网络 / 发卡",
    "ratings_data": "信用评级与数据",
    "insurance_conglomerate": "保险浮存金 + 多元化控股",
    "insurer": "财产险与意外险",
}

# 每个定性子项的检索语句后缀(卡片多为中文,向量模型 bge-m3 支持中英文)
SUB_QUERY = {
    "moat": "护城河、定价权、竞争优势是否持久,对手能否侵蚀",
    "management": "管理层资本配置、回购与并购、坦诚、激励是否与股东一致、企业文化本分",
    "risk": "逆向思考:这家公司最可能怎样失败,永久性资本损失,杠杆,激励机制问题",
    "understandability": "能力圈,能否看懂这门生意怎么赚钱,10 年后的确定性",
}

# fundamentals 里同一指标可能有多个 concept,按这个顺序优先
CONCEPT_PRIORITY = [
    "Revenues", "RevenueFromContractWithCustomerExcludingAssessedTax", "RevenueFromContractWithCustomerIncludingAssessedTax",
    "RevenuesNetOfInterestExpense", "RegulatedAndUnregulatedOperatingRevenue", "SalesRevenueNet", "Revenue",
    "NetIncomeLoss", "ProfitLossAttributableToOwnersOfParent", "NetIncomeLossAvailableToCommonStockholdersBasic", "ProfitLoss",
    "StockholdersEquity", "EquityAttributableToOwnersOfParent", "StockholdersEquityIncludingPortionAttributableToNoncontrollingInterest", "Equity",
    "LongTermDebt", "LongTermDebtNoncurrent", "Borrowings",
    "NetCashProvidedByUsedInOperatingActivities", "CashFlowsFromUsedInOperatingActivities",
    "PaymentsToAcquirePropertyPlantAndEquipment", "PurchaseOfPropertyPlantAndEquipmentClassifiedAsInvestingActivities",
    "PaymentsOfDividends", "PaymentsOfDividendsCommonStock", "DividendsPaidClassifiedAsFinancingActivities",
    "WeightedAverageNumberOfDilutedSharesOutstanding", "EntityCommonStockSharesOutstanding",
]
FLOW = {"revenue", "net_income", "operating_income", "gross_profit", "operating_cash_flow", "capex", "rnd",
        "buybacks", "dividends_paid", "interest_expense", "net_interest_income", "noninterest_income",
        "credit_loss_provision", "eps_diluted"}
INSTANT = {"equity", "total_assets", "total_liabilities", "cash", "long_term_debt"}


# ---------------------------------------------------------------- 财务数据
def load_market(as_of: str):
    f = pd.read_parquet(MARKET / "fundamentals.parquet")
    f = f[f.as_of.astype(str) <= as_of]
    p = pd.read_parquet(MARKET / "prices.parquet")
    p = p[p.date.astype(str) <= as_of]
    t = pd.read_parquet(MARKET / "macro_treasury.parquet")
    t = t[(t.tenor == "10 Yr") & (t.date.astype(str) <= as_of)].sort_values("date")
    return f, p, t


def annual_table(f: pd.DataFrame, ticker: str, years: int = 6) -> tuple[pd.DataFrame, str]:
    d = f[(f.ticker == ticker) & (f.fp == "FY") & f.form.str.match(r"^(10-K|20-F|40-F)")].copy()
    if d.empty:
        return pd.DataFrame(), ""
    d["prio"] = d.concept.map({c: i for i, c in enumerate(CONCEPT_PRIORITY)}).fillna(99)
    ps = pd.to_datetime(d.period_start, errors="coerce")
    end = pd.to_datetime(d.date, errors="coerce")
    days = (end - ps).dt.days
    is_flow = d.metric.isin(FLOW)
    d = d[(is_flow & days.between(330, 380)) | (d.metric.isin(INSTANT) & ps.isna())]
    # 财报货币(非 per-share 的金额单位)
    money_units = d[~d.unit.str.contains("/") & (d.unit != "shares")].unit
    ccy = money_units.mode().iloc[0] if not money_units.empty else "USD"
    d = d[(d.unit == ccy) | (d.unit == f"{ccy}/shares")]
    # 同一 (指标, 期末) 取最新披露(可能重述),再按 concept 优先级
    d = d.sort_values(["metric", "date", "as_of", "prio"], ascending=[True, True, False, True])
    d = d.drop_duplicates(["metric", "date"])
    wide = d.pivot(index="date", columns="metric", values="value").sort_index()
    # 财年末相差几天的合并(52/53 周财年);只保留每个财年一行
    wide.index = pd.to_datetime(wide.index)
    wide = wide[wide.get("revenue", wide.get("net_income")).notna()] if ("revenue" in wide or "net_income" in wide) else wide
    return wide.tail(years), ccy


def fmt_money(x, ccy):
    if x is None or pd.isna(x):
        return "—"
    a = abs(x)
    if a >= 1e9:
        return f"{x/1e9:,.2f}B"
    if a >= 1e6:
        return f"{x/1e6:,.1f}M"
    return f"{x:,.0f}"


def pct(x):
    return "—" if x is None or pd.isna(x) else f"{x*100:.1f}%"


def build_financials(ticker: str, row: pd.Series, f, p, t, as_of: str) -> tuple[str, dict]:
    """返回 (给模型看的财务数据文本, 用于检索语句的特征)。所有比率由代码算好,模型不用自己算。"""
    kind = "银行" if ticker in BANKS else "保险" if ticker in INSURERS else "一般"
    wide, ccy = annual_table(f, ticker)
    lines = [
        f"## 公司概况",
        f"- 代码:{ticker};名称:{row['name']};行业:{row['sector']} / {SUBSECTOR_DESC.get(row['subsector'], row['subsector'])}",
        f"- 公司类型:{kind};是否强周期:{'是' if ticker in CYCLICAL else '否'}",
        f"- 备注:{row['notes'] if isinstance(row['notes'], str) and row['notes'] else '无'}",
        f"- 打分日期 as_of:{as_of}(所有数据均为该日或之前已公开的)",
        "",
        f"## 年度财务指标(来自 SEC XBRL 年报,金额单位 {ccy})",
    ]
    feats = {}
    if wide.empty:
        lines.append("(没有可用的年度财务数据)")
    else:
        w = wide
        g = lambda c: w[c] if c in w else pd.Series(index=w.index, dtype=float)
        rev, ni, eq = g("revenue"), g("net_income"), g("equity")
        ocf, capex = g("operating_cash_flow"), g("capex")
        fcf = ocf - capex.fillna(0) if "operating_cash_flow" in w else pd.Series(index=w.index, dtype=float)
        netdebt = g("long_term_debt") - g("cash")   # 任一缺失就留空,不当作 0
        if kind != "一般":   # 银行、保险的经营现金流和债务口径没有可比意义
            fcf = pd.Series(index=w.index, dtype=float); netdebt = fcf; ocf = fcf; capex = fcf
        tab = pd.DataFrame({
            "收入": rev, "收入增速": rev.pct_change(),
            "毛利率": g("gross_profit") / rev, "营业利润率": g("operating_income") / rev, "净利率": ni / rev,
            "净利润": ni, "股东权益": eq, "ROE(净利润/期末权益)": (ni / eq).where(eq > 0),
            "经营现金流": ocf, "资本开支": capex, "自由现金流(经营现金流−资本开支)": fcf,
            "长期债务": g("long_term_debt"), "现金": g("cash"), "净负债(长期债务−现金)": netdebt,
            "利息支出": g("interest_expense"), "研发": g("rnd"), "回购": g("buybacks"), "分红": g("dividends_paid"),
            "净利息收入": g("net_interest_income"), "非利息收入": g("noninterest_income"), "信用损失拨备": g("credit_loss_provision"),
            "总资产": g("total_assets"), "稀释每股收益": g("eps_diluted"),
        })
        tab = tab.dropna(axis=1, how="all")
        ratio_cols = {"收入增速", "毛利率", "营业利润率", "净利率", "ROE(净利润/期末权益)"}
        hdr = "| 指标 | " + " | ".join(f"FY{d.year}({d:%Y-%m-%d})" for d in tab.index) + " |"
        lines += [hdr, "|" + "---|" * (len(tab.index) + 1)]
        for c in tab.columns:
            vals = [pct(v) if c in ratio_cols else (f"{v:.2f}" if c == "稀释每股收益" and pd.notna(v) else fmt_money(v, ccy)) for v in tab[c]]
            lines.append(f"| {c} | " + " | ".join(vals) + " |")
        neg_eq = [str(d.year) for d, v in eq.items() if pd.notna(v) and v <= 0]
        if neg_eq:
            lines.append(f"\n- 净资产为负(或为零)的财年:{', '.join(neg_eq)},这些年份 ROE 无意义")
        lines.append("- EBITDA 数据缺失(没有折旧摊销字段),净负债/EBITDA 无法计算;可用营业利润近似判断偿债能力")
        if kind != "一般":
            lines.append("- 金融公司的经营现金流、自由现金流和净负债没有可比意义,未列出")
        if kind == "银行":
            lines.append("- ROTCE、CET1 比率、CET1 监管要求、净核销率及同业中位数:数据缺失")
        if kind == "保险":
            lines.append("- 每股净资产、综合成本率:数据缺失")
        # 检索特征
        last = tab.iloc[-1]
        gm, roe_avg = last.get("毛利率"), (ni / eq).where(eq > 0).mean()
        growth = rev.pct_change().iloc[-1] if rev.notna().sum() >= 2 else None
        feats = {
            "unprofitable": pd.notna(ni.iloc[-1]) and ni.iloc[-1] < 0,
            "high_margin": pd.notna(gm) and gm >= 0.55,
            "high_roe": pd.notna(roe_avg) and roe_avg >= 0.2,
            "low_roe": pd.notna(roe_avg) and roe_avg < 0.08,
            "rapid_growth": growth is not None and pd.notna(growth) and growth >= 0.3,
            "shrinking": growth is not None and pd.notna(growth) and growth < -0.05,
            "neg_fcf": fcf.notna().any() and fcf.dropna().iloc[-1] < 0,
            "heavy_capex": pd.notna(last.get("资本开支")) and pd.notna(last.get("经营现金流")) and last.get("经营现金流", 0) > 0 and last["资本开支"] / last["经营现金流"] > 0.6,
        }

    # 市场数据
    px = p[p.ticker == ticker].sort_values("date")
    tsy = t.iloc[-1] if not t.empty else None
    lines += ["", "## 市场与估值参考"]
    fcf_yield = None
    if not px.empty:
        close = px.close.iloc[-1]
        last_date = px.date.iloc[-1]
        one_y = px[px.date.astype(str) >= str(pd.Timestamp(as_of) - pd.Timedelta(days=365))[:10]]
        hi, lo = one_y.close.max(), one_y.close.min()
        chg_1y = close / one_y.close.iloc[0] - 1
        pos = (px.close <= close).mean()
        lines += [
            f"- 收盘价({last_date}):{close:,.2f} USD",
            f"- 近一年涨跌:{pct(chg_1y)};近一年最高 {hi:,.2f} / 最低 {lo:,.2f};距最高点 {pct(close/hi-1)}",
            f"- 当前价格在现有价格历史(仅 {px.date.iloc[0]} 起,约 2 年)中的分位:{pos*100:.0f}%",
        ]
        feats["price_fall"] = close / hi - 1 <= -0.3
        feats["rally"] = chg_1y >= 0.6
        sh = f[(f.ticker == ticker) & (f.metric == "shares_outstanding")].sort_values(["date", "as_of"])
        sh_entity = sh[sh.concept == "EntityCommonStockSharesOutstanding"]
        shares = (sh_entity if not sh_entity.empty else sh).value.iloc[-1] if not sh.empty else None
        if shares and ccy == "USD" and not wide.empty:
            mcap = close * shares
            lines.append(f"- 市值(收盘价 × 最新股数 {shares/1e9:.3f}B 股):{fmt_money(mcap, 'USD')} USD")
            fcf_last = fcf.dropna().iloc[-1] if fcf.notna().any() else None
            rev_last = rev.dropna().iloc[-1] if rev.notna().any() else None
            eq_last = eq.dropna().iloc[-1] if eq.notna().any() else None
            ni_last = ni.dropna().iloc[-1] if ni.notna().any() else None
            if fcf_last is not None and kind == "一般":
                fcf_yield = fcf_last / mcap
                lines.append(f"- 最近财年自由现金流收益率 fcf_yield:{pct(fcf_yield)}" + (f";市价/自由现金流:{mcap/fcf_last:.1f} 倍" if fcf_last > 0 else "(自由现金流为负)"))
            if ni_last and ni_last > 0:
                lines.append(f"- 市盈率(按最近财年净利润):{mcap/ni_last:.1f} 倍")
            if rev_last:
                lines.append(f"- 市价/销售额:{mcap/rev_last:.2f} 倍")
            if eq_last and eq_last > 0:
                lines.append(f"- 市价/净资产:{mcap/eq_last:.2f} 倍(银行的有形净资产缺失)")
        else:
            lines.append(f"- 市值及估值倍数:无法计算(" + ("财报货币为 " + ccy + ",股价为 USD,没有汇率数据" if ccy != "USD" else "缺少股数") + ")")
    lines.append("- 估值倍数的历史序列(近 10 年):数据缺失,只有约 2 年的价格历史,无法计算估值的历史分位;同行当前估值也未提供")
    if tsy is not None:
        lines.append(f"- 10 年期美债收益率 treasury_10y({tsy.date}):{tsy.yield_pct:.2f}%")
    lines.append("- 近期重大事件:未提供")
    feats["fcf_yield"] = fcf_yield
    feats["treasury_10y"] = None if tsy is None else float(tsy.yield_pct) / 100
    return "\n".join(lines), feats


def build_query(ticker, row, feats, sub):
    words = [row["name"], SUBSECTOR_DESC.get(row["subsector"], row["subsector"])]
    tag = {"unprofitable": "仍在亏损,投机性强", "high_margin": "毛利率很高,有定价权", "high_roe": "资本回报率高",
           "low_roe": "资本回报率低", "rapid_growth": "高速增长,能否持续", "shrinking": "收入萎缩",
           "neg_fcf": "自由现金流为负", "heavy_capex": "资本密集,资本开支大", "price_fall": "股价大跌,市场恐慌",
           "rally": "股价大涨,热门股"}
    words += [v for k, v in tag.items() if feats.get(k)]
    if ticker in BANKS:
        words.append("银行杠杆与信用风险")
    if ticker in INSURERS:
        words.append("保险浮存金与承保纪律")
    if ticker in CYCLICAL:
        words.append("强周期行业")
    return ",".join(words) + "。" + SUB_QUERY[sub]


def retrieve_cards(ticker, row, feats, as_of):
    from retrieve import search_kb
    by_sub, seen = {}, {}
    for sub in QUAL:
        q = build_query(ticker, row, feats, sub)
        cards = search_kb(q, applies_to=sub, per_person=1, before_date=as_of)
        by_sub[sub] = {"query": q, "cards": cards}
        for c in cards:
            seen[c["card_id"]] = c
    return by_sub, seen


def cards_text(by_sub):
    out = ["## 原则卡片(来自知识库 search_kb,每个定性子项各检索一次,巴菲特、芒格、段永平各 1 张)"]
    kb_version = None
    for sub, r in by_sub.items():
        out.append(f"\n### 子项 {sub}")
        for c in r["cards"]:
            kb_version = c["kb_version"]
            out += [
                f"- card_id: {c['card_id']}",
                f"  person: {c['person']}",
                f"  principle: {c['principle']}",
                f"  explanation: {c['explanation']}",
                f"  when_to_use: {c['when_to_use']}",
                f"  applies_to: {c['applies_to']}",
                f"  source: {c['source']}",
                f"  quote: {c['quote'] or '(空)'}",
                f"  date: {c['date']}",
            ]
    out.append(f"\nkb_version: {kb_version}")
    return "\n".join(out), kb_version


EXPERIMENT_NOTE = """## 本次运行的说明
- 本次没有代码算好的财务质量和估值分数。请按第 3.3、3.4 节的表,只根据上面给出的数字判断这两项的分数,`scored_by` 写 "model",并在解释里写明哪些所需字段缺失、因此 confidence 如何调整。
- 估值的历史分位数据缺失,如果无法按表打分,也可以写进 `missing_inputs` 不出分;二者择一,在解释里说明理由。"""

NOTE_NO_CARDS = "- 本次**没有提供原则卡片**(知识库不可用)。按第 1 节,没有卡片就不引用;所有 `cards` 字段填空列表 []。`kb_version` 填 null。"
NOTE_CARDS = "- 原则卡片见下文。"


def build_user(fin_text, arm, cards_block):
    parts = [f"请按 value-lens 的流程分析下面这家公司,先输出 JSON,再输出文字版。\n\n{fin_text}\n\n{EXPERIMENT_NOTE}\n"]
    parts.append(NOTE_NO_CARDS if arm == "no_cards" else NOTE_CARDS)
    if arm == "cards":
        parts.append("\n" + cards_block)
    return "\n".join(parts)


# ---------------------------------------------------------------- 调用 Claude
def call_claude(client, system, user):
    with client.beta.messages.stream(
        model=MODEL,
        max_tokens=32000,
        betas=["server-side-fallback-2026-07-01"],
        fallbacks="default",
        output_config={"effort": EFFORT},
        system=[{"type": "text", "text": system, "cache_control": {"type": "ephemeral"}}],
        messages=[{"role": "user", "content": user}],
    ) as stream:
        msg = stream.get_final_message()
    if msg.stop_reason == "refusal":
        raise RuntimeError(f"refusal: {msg.stop_details}")
    text = "".join(b.text for b in msg.content if b.type == "text")
    return text, msg


def parse_json(text):
    m = re.search(r"```json\s*(\{.*?\})\s*```", text, re.S)
    if m:
        try:
            return json.loads(m.group(1))
        except json.JSONDecodeError:
            pass
    return json.JSONDecoder().raw_decode(text[text.index("{"):])[0]


# Opus 5.5 价格(美元 / 百万 token)
PRICE = {"in": 4.0, "out": 20.0, "cache_write": 5.0, "cache_read": 0.4}


def cost(u):
    return (u.get("input_tokens", 0) * PRICE["in"] + u.get("output_tokens", 0) * PRICE["out"]
            + (u.get("cache_creation_input_tokens") or 0) * PRICE["cache_write"]
            + (u.get("cache_read_input_tokens") or 0) * PRICE["cache_read"]) / 1e6


def run_one(client, system, ticker, arm, user):
    d = OUT / arm
    d.mkdir(parents=True, exist_ok=True)
    (d / f"{ticker}.prompt.txt").write_text(user, encoding="utf-8")
    text, msg = call_claude(client, system, user)
    (d / f"{ticker}.md").write_text(text, encoding="utf-8")
    usage = msg.usage.to_dict()
    try:
        data = parse_json(text)
    except Exception as e:
        (d / f"{ticker}.error.txt").write_text(f"JSON 解析失败:{e}", encoding="utf-8")
        return ticker, arm, None, usage
    data["_meta"] = {"model": msg.model, "effort": EFFORT, "usage": usage, "cost_usd": round(cost(usage), 4)}
    (d / f"{ticker}.json").write_text(json.dumps(data, ensure_ascii=False, indent=2), encoding="utf-8")
    return ticker, arm, data, usage


# ---------------------------------------------------------------- 对比
QUOTE_RE = re.compile(r"[“「\"]([^”」\"]{8,})[”」\"]")
ATTRIB_RE = re.compile(r"(巴菲特|芒格|段永平)[^。;\n]{0,12}(说|讲|写道|曾言|名言|提到|所说|指出)")


def all_text(o):
    parts = [o.get("comparison", "")]
    for s in (o.get("subscores") or {}).values():
        if isinstance(s, dict):
            for k in ("evidence", "explanation", "how_it_makes_money", "confidence_reason"):
                parts.append(str(s.get(k, "")))
            for fp in s.get("failure_paths") or []:
                parts += [str(v) for v in fp.values()]
    for l in (o.get("lenses") or {}).values():
        parts.append(str(l.get("conclusion", "")))
    return "\n".join(parts)


def score(o, sub):
    return ((o.get("subscores") or {}).get(sub) or {}).get("score")


def lens_score(o, lens):
    l = (o.get("lenses") or {}).get(lens) or {}
    return l.get("score"), l.get("vetoes") or []


def compare(tickers):
    import check_outputs
    cards_db = check_outputs.load_cards()
    rows, checks = [], {a: [] for a in ARMS}
    for t in tickers:
        res = {}
        for arm in ARMS:
            f = OUT / arm / f"{t}.json"
            if f.exists():
                res[arm] = json.loads(f.read_text(encoding="utf-8"))
        if len(res) < 2:
            continue
        rows.append((t, res))
        for arm, o in res.items():
            errs, warns, _ = check_outputs.check(o, cards_db)
            checks[arm].append((t, errs, warns))

    L = ["# 卡片消融实验:不给卡片 vs 给卡片", "",
         f"- 模型:`{MODEL}`,effort `{EFFORT}`;两组 system prompt 相同(`docs/value_lens.md` 全文),财务数据相同",
         "- A 组 `no_cards`:评分规则 + 财务数据;B 组 `cards`:评分规则 + 财务数据 + `search_kb` 卡片(每个定性子项 3 张)",
         f"- 公司数:{len(rows)}", ""]

    # 1. 子项分数差异
    L += ["## 1. 子项分数(A → B)", "",
          "| 代码 | " + " | ".join(SUBS) + " |", "|---|" + "---|" * len(SUBS)]
    diffs = {s: [] for s in SUBS}
    for t, r in rows:
        cells = []
        for s in SUBS:
            a, b = score(r["no_cards"], s), score(r["cards"], s)
            if a is not None and b is not None:
                diffs[s].append(b - a)
            cells.append(f"{a if a is not None else '—'}→{b if b is not None else '—'}" + (" ⚑" if a != b else ""))
        L.append(f"| {t} | " + " | ".join(cells) + " |")
    L += ["", "| 子项 | 可比公司数 | 分数不同的公司数 | 平均变化(B−A) | 平均绝对变化 |", "|---|---|---|---|---|"]
    for s in SUBS:
        d = diffs[s]
        if d:
            L.append(f"| {s} | {len(d)} | {sum(x != 0 for x in d)} | {sum(d)/len(d):+.2f} | {sum(map(abs, d))/len(d):.2f} |")
    L += ["", "> 财务质量和估值两项不依赖卡片,两组输入完全一样,它们的变化可以当作模型本身的随机波动基线;"
          "定性四项的变化如果明显大于这个基线,才说明卡片有影响。", ""]

    # 2. 视角得分
    L += ["## 2. 三个视角的得分与否决(A → B)", "", "| 代码 | 巴菲特 | 芒格 | 段永平 |", "|---|---|---|---|"]
    ldiffs = {l: [] for l in LENSES}
    for t, r in rows:
        cells = []
        for l in LENSES:
            (a, va), (b, vb) = lens_score(r["no_cards"], l), lens_score(r["cards"], l)
            if a is not None and b is not None:
                ldiffs[l].append(float(b) - float(a))
            fa = f"{a}" + (f"[{','.join(map(str, va))}]" if va else "")
            fb = f"{b}" + (f"[{','.join(map(str, vb))}]" if vb else "")
            cells.append(f"{fa} → {fb}")
        L.append(f"| {t} | " + " | ".join(cells) + " |")
    L += ["", "| 视角 | 平均变化(B−A) | 平均绝对变化 |", "|---|---|---|"]
    for l in LENSES:
        d = ldiffs[l]
        if d:
            L.append(f"| {l} | {sum(d)/len(d):+.2f} | {sum(map(abs, d))/len(d):.2f} |")
    L.append("")

    # 3. 引用与可追溯性
    L += ["## 3. 引用、原话和表述", "",
          "| 指标 | A 不给卡片 | B 给卡片 |", "|---|---|---|"]
    def agg(arm):
        n_q = n_attr = n_cards = n_ids = n_conf_low = n_missing = 0
        out_tok = 0; usd = 0.0
        for t, r in rows:
            o = r[arm]
            txt = all_text(o)
            n_q += len(QUOTE_RE.findall(txt))
            n_attr += len(ATTRIB_RE.findall(txt))
            ids = set()
            for s in (o.get("subscores") or {}).values():
                if isinstance(s, dict):
                    ids |= set(s.get("cards") or [])
                    n_conf_low += s.get("confidence") == "低"
            for l in (o.get("lenses") or {}).values():
                ids |= set(l.get("cards") or [])
            n_ids += len(ids)
            n_missing += len(o.get("missing_inputs") or [])
            m = o.get("_meta", {})
            out_tok += m.get("usage", {}).get("output_tokens", 0)
            usd += m.get("cost_usd", 0)
        n = max(len(rows), 1)
        return {"引号内 ≥8 字的引文(每份)": f"{n_q/n:.1f}",
                "「某人说/指出」式归因(每份)": f"{n_attr/n:.1f}",
                "引用的不同 card_id(每份)": f"{n_ids/n:.1f}",
                "confidence=低 的子项(每份)": f"{n_conf_low/n:.1f}",
                "missing_inputs 条数(每份)": f"{n_missing/n:.1f}",
                "输出 token(每份)": f"{out_tok/n:,.0f}",
                "费用(合计,美元)": f"{usd:.2f}"}
    A, B = agg("no_cards"), agg("cards")
    for k in A:
        L.append(f"| {k} | {A[k]} | {B[k]} |")
    L.append("")

    # 4. check_outputs 结果
    L += ["## 4. `check_outputs.py` 检查结果", "",
          "A 组按规定没有卡片,所以「没有引用卡片」「结论没有引用本人卡片」这两类错误是设计使然,下表单独列出,其余错误才是真问题。", "",
          "| 组 | 合计错误 | 其中:缺卡片类 | 其他错误 | 提醒 | 其中:引号内容找不到出处 |", "|---|---|---|---|---|---|"]
    card_err = re.compile(r"没有引用卡片|没有引用.*本人的卡片")
    detail = []
    for arm in ARMS:
        ne = sum(len(e) for _, e, _ in checks[arm])
        nc = sum(sum(bool(card_err.search(x)) for x in e) for _, e, _ in checks[arm])
        nw = sum(len(w) for _, _, w in checks[arm])
        nq = sum(sum("引号内容" in x for x in w) for _, _, w in checks[arm])
        L.append(f"| {arm} | {ne} | {nc} | {ne-nc} | {nw} | {nq} |")
        for t, e, w in checks[arm]:
            other = [x for x in e if not card_err.search(x)]
            if other or w:
                detail.append(f"- **{arm} / {t}**")
                detail += [f"  - ✗ {x}" for x in other] + [f"  - ! {x}" for x in w]
    L += ["", "<details><summary>逐条明细(不含缺卡片类错误)</summary>", ""] + detail + ["", "</details>", ""]

    # 5. 结论文字并排
    L += ["## 5. 视角结论并排(便于人工看质量差别)", ""]
    for t, r in rows:
        L.append(f"### {t}")
        for l in LENSES:
            for arm in ARMS:
                c = ((r[arm].get("lenses") or {}).get(l) or {}).get("conclusion", "")
                L.append(f"- **{l} · {arm}**:{c}")
        L.append("")
    (OUT / "compare.md").write_text("\n".join(L), encoding="utf-8")
    print(f"对比报告 → {OUT / 'compare.md'}")


# ---------------------------------------------------------------- main
def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--as-of", default=None, help="打分日期,默认取价格数据的最后一天")
    ap.add_argument("--workers", type=int, default=4)
    ap.add_argument("--compare-only", action="store_true")
    ap.add_argument("--dry-run", action="store_true", help="只生成 prompt,不调用 API")
    args = ap.parse_args()

    uni = pd.read_csv(ROOT / "data" / "universe.csv").set_index("ticker")
    tickers = args.tickers or list(uni.index)
    if args.compare_only:
        compare(tickers)
        return

    from dotenv import load_dotenv
    load_dotenv(ROOT / ".env")
    as_of = args.as_of or str(pd.read_parquet(MARKET / "prices.parquet").date.max())[:10]
    f, p, t = load_market(as_of)
    system = (ROOT / "docs" / "value_lens.md").read_text(encoding="utf-8")

    jobs = []
    for tk in tickers:
        row = uni.loc[tk]
        fin, feats = build_financials(tk, row, f, p, t, as_of)
        by_sub, _ = retrieve_cards(tk, row, feats, as_of)
        cblock, _ = cards_text(by_sub)
        (OUT / "retrieval").mkdir(parents=True, exist_ok=True)
        (OUT / "retrieval" / f"{tk}.json").write_text(json.dumps(by_sub, ensure_ascii=False, indent=2), encoding="utf-8")
        for arm in ARMS:
            if (OUT / arm / f"{tk}.json").exists():
                print(f"跳过 {tk}/{arm}(已有结果)")
                continue
            jobs.append((tk, arm, build_user(fin, arm, cblock)))

    if args.dry_run:
        for tk, arm, user in jobs:
            (OUT / arm).mkdir(parents=True, exist_ok=True)
            (OUT / arm / f"{tk}.prompt.txt").write_text(user, encoding="utf-8")
        print(f"已生成 {len(jobs)} 份 prompt(未调用 API)→ {OUT}")
        return

    import anthropic
    client = anthropic.Anthropic()
    print(f"as_of {as_of};调用 {len(jobs)} 次 {MODEL}")
    total = 0.0
    with ThreadPoolExecutor(args.workers) as ex:
        futs = {ex.submit(run_one, client, system, tk, arm, user): (tk, arm) for tk, arm, user in jobs}
        for fu in as_completed(futs):
            tk, arm = futs[fu]
            try:
                _, _, data, usage = fu.result()
                c = cost(usage); total += c
                print(f"  {tk:6s} {arm:9s} {'OK' if data else 'JSON 解析失败'}  out={usage.get('output_tokens')}  ${c:.3f}")
            except Exception as e:
                print(f"  {tk:6s} {arm:9s} 失败:{type(e).__name__}: {e}")
    print(f"本次费用约 ${total:.2f}")
    compare(tickers)


if __name__ == "__main__":
    main()
