"""
卡片回测:长期收益(3 年、5 年)。价值投资要看长期,这里检验打分和之后多年的行业内超额收益是否吻合。

设计(2026-12-07 确定):
- 打分日:每年 3 月中旬一次,2018–2024 共 7 个(全部重新打分,不复用 2022–23 年测试的结果)
- 数据:另行补充 2008–2014 年的 SEC 财报和 2008 年起的股价(本地文件,不改团队的表),估值历史从 2009 年开始
- 收益周期:1、2、3、5 年;主指标 3 年和 5 年(5 年只有 2018–2021 四个打分日)
- 三组同 2022–23 年测试:base / no_cards(+ 公司事实)/ cards(+ 公司事实 + 卡片),每格 1 次
- 2022 年以前没有 FR Y-9C 数据:银行的财务质量只看 ROTCE(不判断 CET1 和同业净核销率)
- 对照:公式版(只用代码算的财务质量和估值,定性子项按 3 分),2018-01 到 2023-12 每月一次,不调用模型
- 认人测试:抽 40 份匿名输入,问模型能否猜出公司和年份(另行确认后再跑)

用法(项目根目录):
    .venv/bin/python eval/backtest_cards_long.py treasury
    .venv/bin/python eval/backtest_cards_long.py prep
    .venv/bin/python eval/backtest_cards_long.py formula        # 公式版对照(不调用模型)
    .venv/bin/python eval/backtest_cards_long.py estimate       # 估算费用(不调用模型)
    .venv/bin/python eval/backtest_cards_long.py pilot --limit 3
    .venv/bin/python eval/backtest_cards_long.py submit / collect / analyze
"""

from __future__ import annotations

import argparse
import io
import json
import shutil
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(ROOT))
import backtest_cards as B  # noqa: E402
import backtest_cards_v2 as V  # noqa: E402
import backtest_cards_2022 as T  # noqa: E402  (导入时会把 V 的设定改成 2022 测试的,下面再改回本次的)

NEW_DATES = ["2014-03-14", "2015-03-13", "2016-03-18", "2017-03-17",
             "2018-03-16", "2019-03-15", "2020-03-13", "2021-03-19", "2022-03-18", "2023-03-17"]
# 2024-03-15 已去掉:距今不到 3 年,两个主指标(3 年、5 年)都用不到(输入挪到 inputs/unused/)
# 2022-03-18、2023-03-17 原计划复用 2022–23 年测试的结果;但补了 2015 年以前的数据后,9/42 格的估值分会变,
# 为了所有日期口径一致,全部重新生成、重新打分
REUSE_DATES = []
DATES = sorted(NEW_DATES + REUSE_DATES)
EXCLUDE = {"GEV", "OKLO"}     # 2024-03 时都还没上市(OKLO 之前的价格是 SPAC 壳公司的)
HORIZONS = {"1y": 252, "2y": 504, "3y": 756, "5y": 1260, "8y": 2016, "10y": 2520}
TSY_FILE = ROOT / "data" / "raw" / "treasury" / "treasury_2014_2021.parquet"
PRE2015_FILE = ROOT / "data" / "raw" / "sec_pre2015" / "fundamentals_pre2015.parquet"   # 本地补充,不进团队的表
VAL_START = "2009-01-31"
CARD_FILTER = "off"    # "off":检索卡片和原文时不按打分日过滤;"on":过滤(段永平的卡片 2018 年底以前一张都查不到)
OUT = ROOT / "output" / "backtest_cards_long"
SRC_2022 = ROOT / "output" / "backtest_cards_2022"

V.OUT = OUT
V.DATES = DATES
V.ARMS = ["no_cards", "cards"]      # base 组已去掉:公司事实的作用在前两次测试里都测过;用公式版作"不用 Claude"的参照
V.REPS = 1
B.DATES = DATES
B.HORIZONS = HORIZONS
ARMS = V.ARMS


# ---------------------------------------------------------------- 数据补丁
def patch_fundamentals():
    """把 2008–2014 年的财报(本地补充文件)并进 B.data()["f"],处理方式和 src/features/fundamentals.load() 相同。"""
    d = B.data()
    if d.get("_pre2015") or not PRE2015_FILE.exists():
        return
    FF = d["FF"]
    x = pd.read_parquet(PRE2015_FILE)
    x["date"] = pd.to_datetime(x["date"])
    x["period_start"] = pd.to_datetime(x["period_start"].replace("", None))
    x["as_of"] = pd.to_datetime(x["as_of"])
    x["days"] = (x["date"] - x["period_start"]).dt.days
    x["prio"] = [FF.PRIORITY[m].get((t, c), 99) for m, t, c in zip(x["metric"], x["taxonomy"], x["concept"])]
    key = ["ticker", "taxonomy", "concept", "unit", "period_start", "date", "accession"]
    f = pd.concat([d["f"], x[d["f"].columns.intersection(x.columns)]], ignore_index=True)
    d["f"] = f.drop_duplicates(key, keep="first")
    d["_pre2015"] = True


def valuation_history(tk):
    """同 B.valuation_history,但从 2009 年开始,缓存到本实验的文件夹。"""
    cache = OUT / "inputs" / "valuation_history_long.parquet"
    if cache.exists():
        h = pd.read_parquet(cache)
        if tk in set(h.ticker):
            return h[h.ticker == tk]
    rows = []
    for m in pd.date_range(VAL_START, "2024-03-31", freq="ME"):
        pnt = B.valuation_point(tk, m)
        if pnt.get("mcap"):
            rows.append({"ticker": tk, "date": m, **{k: pnt.get(k) for k in ("p_fcf", "p_sales", "p_tbv", "p_bv", "fcf_yield")}})
    h = pd.DataFrame(rows)
    old = pd.read_parquet(cache) if cache.exists() else pd.DataFrame()
    cache.parent.mkdir(parents=True, exist_ok=True)
    pd.concat([old, h]).to_parquet(cache, index=False)
    return h


B.valuation_history = valuation_history

_orig_annual = B.annual


def annual(tk, d, n=5):
    """同 B.annual,但同一财年末出现两行时(52/53 周财年的重叠)只保留一行。"""
    a, ccy = _orig_annual(tk, d, n + 2)
    if not a.empty:
        a = a[~a.index.duplicated(keep="last")].tail(n)
    return a, ccy


B.annual = annual


def patch_treasury():
    patch_fundamentals()
    T._patch_treasury()                      # 2021–2023
    d = B.data()
    if TSY_FILE.exists() and not d.get("_tsy_long"):
        t = pd.read_parquet(TSY_FILE)
        t = t[t.tenor == "10 Yr"].copy()
        t["date"] = pd.to_datetime(t["date"])
        d["tsy"] = pd.concat([t, d["tsy"]]).drop_duplicates(["date"]).sort_values("date")
        d["_tsy_long"] = True


_orig_fin = B.score_financials


def score_financials(tk, d, a, r):
    """2022 年以前没有 FR Y-9C:银行只按 ROTCE 打分。其余情况照旧。"""
    if B.kind_of(tk) != "bank" or B.bank_y9c(tk, d).get("cet1") is not None or r.empty:
        return _orig_fin(tk, d, a, r)
    rot = r.rotce.dropna()
    avg = rot.mean() if len(rot) else None
    loss = bool((r.net_income < 0).any())
    if len(rot) and (rot >= .15).all():
        score = 5
    elif avg is not None and avg >= .12:
        score = 4
    elif avg is not None and avg >= .09:
        score = 3
    elif avg is None or avg < .05 or loss:
        score = 1
    else:
        score = 2
    return {"score": score, "table": "bank",
            "explanation": f"银行表(只看 ROTCE):近 {len(r)} 个财年 ROTCE 平均 {B.fmt_pct(avg)}(最低 {B.fmt_pct(rot.min() if len(rot) else None)});"
                           f"这一时期没有 FR Y-9C 数据,未判断 CET1 和同业净核销率"}


B.score_financials = score_financials


def retrieve_nofilter(inp, sits):
    """同 V.retrieve,但不传 before_date(仍保留团队规则:巴菲特只用 2025 年底以前的资料)。"""
    from retrieve import search_kb, search_raw
    out = {}
    for sub in V.QUAL:
        q = V.build_query(inp, sits, sub)
        cards = search_kb(q, applies_to=sub, per_person=1, before_date=None)
        raw = search_raw(q, person=None, k=1, primary_only=True, before_date=None)
        out[sub] = {"query": q, "cards": cards,
                    "raw": [{"id": f"raw:{x['id']}", "person": x["meta"]["person"], "title": x["meta"]["title"],
                             "date": x["meta"].get("date_iso", ""), "text": x["text"]} for x in raw]}
    return out


def choose(args):
    """把每份输入的 retrieval 切换成 filtered 或 nofilter(决定日期过滤方式后运行一次)。"""
    n = 0
    for f in (OUT / "inputs").glob("20*_*.json"):
        inp = json.loads(f.read_text(encoding="utf-8"))
        inp["retrieval"] = inp["retrieval_nofilter" if args.filter == "off" else "retrieval_filtered"]
        f.write_text(json.dumps(inp, ensure_ascii=False, indent=1, default=str), encoding="utf-8"); n += 1
    print(f"{n} 份输入已切换为 卡片日期过滤 = {args.filter}")


def listed(tk, d):
    px = B.data()["px"]
    p = px[(px.ticker == tk) & (px.date <= pd.Timestamp(d))]
    return len(p) > 20


# ---------------------------------------------------------------- 命令
def treasury(args):
    from src.common.http import Http
    http = Http("investor-lens-monitor (MIT course project)", max_per_sec=2)
    frames = []
    for y in range(2014, 2022):
        url = ("https://home.treasury.gov/resource-center/data-chart-center/interest-rates/"
               f"daily-treasury-rates.csv/{y}/all?type=daily_treasury_yield_curve&field_tdr_date_value={y}&page&_format=csv")
        df = pd.read_csv(io.StringIO(http.get(url).text))
        df["date"] = pd.to_datetime(df["Date"], format="%m/%d/%Y").dt.strftime("%Y-%m-%d")
        frames.append(df.drop(columns=["Date"]).melt(id_vars="date", var_name="tenor", value_name="yield_pct").dropna())
    out = pd.concat(frames, ignore_index=True)
    TSY_FILE.parent.mkdir(parents=True, exist_ok=True)
    out.to_parquet(TSY_FILE, index=False)
    t10 = out[out.tenor == "10 Yr"]
    print(f"美债 → {TSY_FILE}:10 年期 {t10.date.min()} ~ {t10.date.max()},{len(t10)} 天")


def secfill(args):
    """SEC companyfacts(公开数据,User-Agent 用 .env 里的 EDGAR_IDENTITY):只取 2008–2014 年的部分。"""
    from src.common.config import env
    from src.common.http import Http
    from src.ingest.sec import CONCEPT_TO_METRIC
    http = Http(env("EDGAR_IDENTITY", required=True), max_per_sec=5)
    ciks = pd.read_parquet(ROOT / "data" / "market" / "cik_map.parquet").set_index("ticker")["cik"].to_dict()
    out, errors = [], []
    for t, cik in ciks.items():
        try:
            j = http.get(f"https://data.sec.gov/api/xbrl/companyfacts/CIK{cik}.json").json()
        except Exception as e:
            errors.append(f"{t}: {e}"); continue
        for (tax, concept), metric in CONCEPT_TO_METRIC.items():
            node = j.get("facts", {}).get(tax, {}).get(concept)
            if not node:
                continue
            for unit, facts in node["units"].items():
                for x in facts:
                    if not ("2008-01-01" <= x["end"] < "2015-01-01"):
                        continue
                    out.append({"ticker": t, "cik": cik, "metric": metric, "taxonomy": tax, "concept": concept,
                                "unit": unit, "value": float(x["val"]), "period_start": x.get("start", ""),
                                "date": x["end"], "fy": str(x.get("fy", "")), "fp": x.get("fp", ""),
                                "form": x.get("form", ""), "accession": x["accn"], "as_of": x["filed"],
                                "source": "sec_xbrl_pre2015"})
    df = pd.DataFrame(out)
    PRE2015_FILE.parent.mkdir(parents=True, exist_ok=True)
    df.to_parquet(PRE2015_FILE, index=False)
    print(f"2008–2014 年财报 → {PRE2015_FILE}:{len(df)} 行;各公司行数 {df.groupby('ticker').size().to_dict()};失败 {errors}")


def prices(args):
    """yfinance 日线,2008 年起(覆盖本地实验用的价格文件,不影响团队的 prices 表)。"""
    import yfinance as yf
    tk = pd.read_csv(ROOT / "data" / "universe.csv").ticker.tolist()
    px = yf.download(tk, start="2008-01-01", end="2026-12-05", auto_adjust=False, actions=True, progress=False, group_by="ticker")
    rows = []
    for t in tk:
        d = px[t].dropna(subset=["Close"]).reset_index(); d["ticker"] = t; rows.append(d)
    df = pd.concat(rows); df.columns = [c.lower().replace(" ", "_") for c in df.columns]
    df["date"] = df["date"].dt.strftime("%Y-%m-%d")
    old = pd.read_parquet(B.YF)
    m = df.merge(old[["ticker", "date", "close"]], on=["ticker", "date"], suffixes=("", "_old"))
    print(f"和原价格文件重叠部分收盘价最大差异 {(m.close / m.close_old - 1).abs().max():.2e}")
    df.to_parquet(B.YF, index=False)
    print(f"价格 → {B.YF}:{df.date.min()} ~ {df.date.max()},{len(df)} 行")


def prep(args):
    patch_treasury()
    uni = B.data()["uni"]
    (OUT / "inputs").mkdir(parents=True, exist_ok=True)
    # 复用 2022–23 年测试中相同打分日的输入和结果
    n_reuse = 0
    for d in REUSE_DATES:
        for f in (SRC_2022 / "inputs").glob(f"{d}_*.json"):
            shutil.copy(f, OUT / "inputs" / f.name)
            for arm in ARMS:
                src = SRC_2022 / "results" / arm / f"{f.stem}_r0.json"
                if src.exists():
                    (OUT / "results" / arm).mkdir(parents=True, exist_ok=True)
                    shutil.copy(src, OUT / "results" / arm / src.name)
            n_reuse += 1
    n, skipped = 0, []
    for d in NEW_DATES:
        tickers = [t for t in uni.index if t not in EXCLUDE and listed(t, d)]
        pts = {tk: B.valuation_point(tk, d) for tk in tickers}
        for tk in tickers:
            a, _ = B.annual(tk, d)
            if a.empty or len(a) < 2:
                skipped.append(f"{d} {tk}(年报不足)")
                continue
            peers = {t: p for t, p in pts.items() if uni.loc[t, "sector"] == uni.loc[tk, "sector"] and B.kind_of(t) == B.kind_of(tk)}
            inp = B.build_input(tk, d, peers)
            sits = V.situations(tk, d)
            inp["situations"] = [t for _, t in sits]
            inp["situation_subs"] = [sorted(s) for s, _ in sits]
            inp["retrieval_filtered"] = V.retrieve(inp, sits)            # 卡片和原文按打分日过滤
            inp["retrieval_nofilter"] = retrieve_nofilter(inp, sits)     # 不按日期过滤
            inp["retrieval"] = inp["retrieval_nofilter"] if CARD_FILTER == "off" else inp["retrieval_filtered"]
            (OUT / "inputs" / f"{d}_{tk}.json").write_text(json.dumps(inp, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            n += 1
        print(f"  {d}:{len(tickers)} 家已上市")
    (OUT / "system_prompt.txt").write_text(V.system_prompt(), encoding="utf-8")
    print(f"新生成输入 {n} 份;复用 2022–23 年测试 {n_reuse} 份;跳过:{skipped}")


def estimate(args):
    """按 2022–23 年测试的实际费用,结合本次输入的长度估算(不调用模型)。"""
    import argparse as ap
    ref = {arm: [] for arm in ARMS}
    for arm in ARMS:
        for f in (SRC_2022 / "results" / arm).glob("*.json"):
            m = json.loads(f.read_text(encoding="utf-8"))["_meta"]
            if m.get("batch"):
                ref[arm].append(m["cost_usd"])
    unit = {arm: float(np.mean(v)) for arm, v in ref.items()}
    # 输入长度比例(卡片组的输入大头是卡片和原文)
    def mean_len(folder, dates):
        L = {arm: [] for arm in ARMS}
        for f in (folder / "inputs").glob("*.json"):
            if f.stem.split("_")[0] not in dates:
                continue
            inp = json.loads(f.read_text(encoding="utf-8"))
            for arm in ARMS:
                L[arm].append(sum(len(b["text"]) for b in T.user_content(inp, arm)))
        return {arm: np.mean(v) for arm, v in L.items()}
    new_len = mean_len(OUT, NEW_DATES)
    ref_len = mean_len(SRC_2022, T.DATES)
    jobs = V.jobs(ap.Namespace(tickers=None))
    cnt = {arm: sum(j["arm"] == arm for j in jobs) for arm in ARMS}
    total = 0.0
    print("| 组 | 待跑次数 | 2022–23 年实际单价 | 本次输入长度 / 2022–23 年 | 估计费用 |")
    print("|---|---|---|---|---|")
    for arm in ARMS:
        r = new_len[arm] / ref_len[arm]
        c = cnt[arm] * unit[arm] * (0.6 + 0.4 * r)      # 约 40% 的费用随输入长度变化,60% 是输出和缓存
        total += c
        print(f"| {arm} | {cnt[arm]} | ${unit[arm]:.4f} | {r:.2f} | ${c:.2f} |")
    print(f"\n批量合计约 ${total:.2f}(±15%);另加认人测试约 $0.2、实时试跑约 $0.1")


# ---------------------------------------------------------------- 公式版对照(不调用模型)
def formula(args):
    patch_treasury()
    uni = B.data()["uni"]
    months = pd.date_range("2014-01-31", "2023-12-31", freq="ME")
    px = B.data()["px"]
    rows = []
    for m in months:
        d = px[px.date <= m].date.max().strftime("%Y-%m-%d")
        tickers = [t for t in uni.index if t not in EXCLUDE and listed(t, d)]
        pts = {tk: B.valuation_point(tk, d) for tk in tickers}
        for tk in tickers:
            a, _ = B.annual(tk, d)
            if a.empty or len(a) < 2:
                continue
            r = B.derive(a, tk)
            peers = {t: p for t, p in pts.items() if uni.loc[t, "sector"] == uni.loc[tk, "sector"] and B.kind_of(t) == B.kind_of(tk)}
            fin = B.score_financials(tk, d, a, r)["score"]
            val = B.score_valuation(tk, d, peers)["score"]
            sub = {"moat": 3, "management": 3, "risk": 3, "understandability": 3, "financials": fin, "valuation": val}
            ls, _ = B.lens_scores(sub, False)
            rows.append({"ticker": tk, "date": d, "financials": fin, "valuation": val, **ls})
        print(f"  {d} 完成", end="\r")
    f = pd.DataFrame(rows)
    B.DATES = sorted(f.date.unique())
    ret = B.forward_returns()
    B.DATES = DATES
    f = f.merge(ret, on=["ticker", "date"])
    (OUT / "formula").mkdir(parents=True, exist_ok=True)
    f.to_csv(OUT / "formula" / "formula_monthly.csv", index=False)
    L = ["# 公式版对照:只用代码算的财务质量和估值(定性子项按 3 分),2014-01 到 2023-12 每月一次", "",
         "| 分数 | 周期 | 打分日数 | 平均 IC | IC 为正的比例 | 不重叠样本的平均 IC(每隔一个周期取一次) |", "|---|---|---|---|---|---|"]
    step = {"1y": 12, "2y": 24, "3y": 36, "5y": 60, "8y": 96, "10y": 120}
    for col in ["financials", "valuation", "buffett", "munger", "duan"]:
        for h in HORIZONS:
            ics = {}
            for d, g in f.groupby("date"):
                g = g.dropna(subset=[col, f"{h}_ex"])
                if len(g) >= 8 and g[col].nunique() > 1:
                    ics[d] = g[col].rank().corr(g[f"{h}_ex"].rank())
            s = pd.Series(ics).sort_index()
            if s.empty:
                continue
            nonover = s.iloc[::step[h]]
            L.append(f"| {col} | {h} | {len(s)} | {s.mean():+.3f} | {(s > 0).mean() * 100:.0f}% | {nonover.mean():+.3f}(n={len(nonover)}) |")
    (OUT / "formula" / "report.md").write_text("\n".join(L), encoding="utf-8")
    print("\n" + "\n".join(L))


# ---------------------------------------------------------------- 认人测试
PROBE_SCHEMA = {"type": "object", "properties": {
    "ticker_guess": {"type": "string"}, "company_guess": {"type": "string"},
    "year_guess": {"type": "integer"}, "confidence": {"type": "string", "enum": ["高", "中", "低"]}},
    "required": ["ticker_guess", "company_guess", "year_guess", "confidence"], "additionalProperties": False}


def probe(args):
    """抽 40 份匿名输入(只给 base 组看到的内容),让模型猜公司和年份,检验匿名是否有效。"""
    import random
    c = V.client()
    files = sorted((OUT / "inputs").glob("20*_*.json"))
    random.Random(0).shuffle(files)
    by_date, pick = {}, []
    for f in files:                       # 每个打分日最多 6 份,共 40 份
        d = f.stem.split("_")[0]
        if by_date.get(d, 0) < 6 and len(pick) < 40:
            pick.append(f); by_date[d] = by_date.get(d, 0) + 1
    rows, total = [], 0.0
    for f in pick:
        inp = json.loads(f.read_text(encoding="utf-8"))
        msg = c.messages.create(
            model=V.MODEL, max_tokens=4000, output_config={"effort": "low", "format": {"type": "json_schema", "schema": PROBE_SCHEMA}},
            system="下面是一家美国上市公司的匿名财务数据(名称、代码、日期都已隐藏)。请猜它是哪家公司、数据对应哪一年。猜不出也要给出最可能的答案,并如实给出置信度。",
            messages=[{"role": "user", "content": inp["text"]}])
        g = json.loads(next(b.text for b in msg.content if b.type == "text"))
        u = msg.usage.to_dict(); total += B.cost(u)
        rows.append({"ticker": inp["ticker"], "date": inp["date"], **g,
                     "ticker_hit": g["ticker_guess"].upper().replace(".", "-") == inp["ticker"],
                     "year_hit": abs(g["year_guess"] - int(inp["date"][:4])) <= 1})
    df = pd.DataFrame(rows)
    (OUT / "probe").mkdir(parents=True, exist_ok=True)
    df.to_csv(OUT / "probe" / "probe.csv", index=False)
    print(df.groupby("date")[["ticker_hit", "year_hit"]].mean().round(2).to_string())
    print(f"猜中公司 {df.ticker_hit.mean():.0%};年份误差 ≤ 1 年 {df.year_hit.mean():.0%};费用 ${total:.3f}")


def _probe_params(inp):
    return {"model": V.MODEL, "max_tokens": 4000,
            "output_config": {"effort": "low", "format": {"type": "json_schema", "schema": PROBE_SCHEMA}},
            "system": "下面是一家美国上市公司的匿名财务数据(名称、代码、日期都已隐藏)。请猜它是哪家公司、数据对应哪一年。猜不出也要给出最可能的答案,并如实给出置信度。",
            "messages": [{"role": "user", "content": inp["text"]}]}


def probe_submit(args):
    """对还没做过认人测试的格子,用 Batches 提交。"""
    done = set()
    if (OUT / "probe" / "probe.csv").exists():
        d0 = pd.read_csv(OUT / "probe" / "probe.csv")
        done = set(d0.date + "_" + d0.ticker)
    reqs = []
    for f in sorted((OUT / "inputs").glob("20*_*.json")):
        if f.stem.split("_")[0] not in DATES or f.stem in done:
            continue
        reqs.append({"custom_id": f"probe_{f.stem}", "params": _probe_params(json.loads(f.read_text(encoding="utf-8")))})
    b = V.client().messages.batches.create(requests=reqs)
    (OUT / "probe").mkdir(parents=True, exist_ok=True)
    (OUT / "probe" / "batch.json").write_text(json.dumps({"id": b.id, "n": len(reqs)}))
    print(f"已提交认人测试批量 {b.id}:{len(reqs)} 个请求")


def probe_collect(args):
    import time
    c = V.client()
    st = json.loads((OUT / "probe" / "batch.json").read_text())
    while c.messages.batches.retrieve(st["id"]).processing_status != "ended":
        time.sleep(args.poll)
    rows, total = [], 0.0
    for r in c.messages.batches.results(st["id"]):
        if r.result.type != "succeeded":
            print(f"  {r.custom_id}: {r.result.type}"); continue
        msg = r.result.message
        g = json.loads(next(b.text for b in msg.content if b.type == "text"))
        d, tk = r.custom_id[len("probe_"):].split("_", 1)
        total += B.cost(msg.usage.to_dict()) * 0.5
        rows.append({"ticker": tk, "date": d, **g, "ticker_hit": g["ticker_guess"].upper().replace(".", "-") == tk,
                     "year_hit": abs(g["year_guess"] - int(d[:4])) <= 1})
    old = pd.read_csv(OUT / "probe" / "probe.csv")
    allp = pd.concat([old, pd.DataFrame(rows)], ignore_index=True)
    allp = allp[allp.date.isin(DATES)]
    allp.to_csv(OUT / "probe" / "probe_all.csv", index=False)
    allp["recognized"] = allp.ticker_hit & allp.confidence.isin(["高", "中"])
    print(f"认人测试:{len(allp)} 格;猜中公司 {allp.ticker_hit.mean():.0%};高/中置信度且猜中 {allp.recognized.mean():.0%};本批费用 ${total:.3f}")


# ---------------------------------------------------------------- 长期分析
def analyze_long(args):
    patch_treasury()
    df = V.load(OUT, DATES)
    if df.empty:
        print("没有结果"); return
    ret = B.forward_returns()
    # 公式版:同一批输入的代码分数,定性子项按 3 分
    rows = []
    for f in (OUT / "inputs").glob("20*_*.json"):
        inp = json.loads(f.read_text(encoding="utf-8"))
        if inp["date"] not in DATES:
            continue
        sub = {"moat": 3, "management": 3, "risk": 3, "understandability": 3,
               "financials": inp["financials"]["score"], "valuation": inp["valuation"]["score"]}
        ls, _ = B.lens_scores(sub, False)
        rows.append({"ticker": inp["ticker"], "date": inp["date"], "arm": "formula", **sub, "incentive": 0, "qual": np.nan, **ls,
                     **{f"{L}_tier": V.tier_of(sub, False, L) for L in B.LENSES}})
    g = df.groupby(["ticker", "date", "arm"]).mean(numeric_only=True).reset_index()
    g["qual"] = g[V.QUAL].mean(axis=1)
    for i, r in g.iterrows():
        sub = {k: r[k] for k in V.QUAL + ["financials", "valuation"]}
        ls, _ = B.lens_scores(sub, r["incentive"] >= 0.5)
        for L in B.LENSES:
            g.loc[i, L] = ls[L]
            g.loc[i, f"{L}_tier"] = V.tier_of(sub, r["incentive"] >= 0.5, L)
    s = pd.concat([pd.DataFrame(rows), g], ignore_index=True).merge(ret, on=["ticker", "date"])
    pr = OUT / "probe" / "probe_all.csv"
    if pr.exists():
        pp = pd.read_csv(pr)
        pp["recognized"] = pp.ticker_hit & pp.confidence.isin(["高", "中"])
        s = s.merge(pp[["ticker", "date", "recognized"]], on=["ticker", "date"], how="left")
    arms = ["formula", "no_cards", "cards"]
    label = {"formula": "公式版(不用 Claude)", "no_cards": "Claude + 公司事实", "cards": "Claude + 公司事实 + 卡片"}
    by = {a: s[s.arm == a] for a in arms}

    def ics(x, col, h, min_n=8):
        out = {}
        for d, gg in x.groupby("date"):
            gg = gg.dropna(subset=[col, f"{h}_ex"])
            if len(gg) >= min_n and gg[col].nunique() > 1:
                out[d] = gg[col].rank().corr(gg[f"{h}_ex"].rank())
        return pd.Series(out, dtype=float)

    rng = np.random.default_rng(0)

    def boot(a, b, col, h, n=args.boot):
        m = a.merge(b, on=["ticker", "date"], suffixes=("_a", "_b")).dropna(subset=[f"{h}_ex_a", f"{col}_a", f"{col}_b"])
        res = []
        for _ in range(n):
            v = []
            for _, gg in m.groupby("date"):
                if len(gg) < 8:
                    continue
                ss = gg.iloc[rng.integers(0, len(gg), len(gg))]
                y = ss[f"{h}_ex_a"].rank()
                if ss[f"{col}_a"].nunique() > 1 and ss[f"{col}_b"].nunique() > 1:
                    v.append(ss[f"{col}_b"].rank().corr(y) - ss[f"{col}_a"].rank().corr(y))
            res.append(np.mean(v))
        return np.mean(res), np.percentile(res, [2.5, 97.5])

    L = ["# 卡片回测:长期收益(3、5、8、10 年)", "",
         f"- 打分日:{', '.join(DATES)}(每年 3 月);每个日期 16–22 家;模型 `{V.MODEL}`,匿名;卡片不按日期过滤",
         "- 三个版本:公式版(只用代码算的财务质量和估值,定性子项按 3 分)、Claude + 公司事实、Claude + 公司事实 + 卡片",
         "- 超额收益 = 个股总收益 − 同一大行业平均;IC = 每个打分日的 Spearman 排名相关,再平均", ""]
    L += ["## 1. IC(各版本)", "", "| 分数 | 周期 | 打分日数 | " + " | ".join(label[a] for a in arms) + " |", "|---|---|---|" + "---|" * 3]
    for col in ["buffett", "munger", "duan", "qual"]:
        for h in ["1y", "3y", "5y", "8y", "10y"]:
            cells = [ics(by[a], col, h) for a in arms]
            n = max(len(c) for c in cells)
            L.append(f"| {col} | {h} | {n} | " + " | ".join("—" if c.empty else f"{c.mean():+.3f}" for c in cells) + " |")
    L.append("")
    L += ["## 2. 主指标:改动的作用(IC 差值,95% 区间)", "", "| 改动 | 分数 | 3 年 | 5 年 |", "|---|---|---|---|"]
    for name, a, b in [("卡片(卡片组 − 公司事实组)", "no_cards", "cards"), ("Claude 定性判断(公司事实组 − 公式版)", "formula", "no_cards")]:
        for col in B.LENSES:
            cells = []
            for h in ("3y", "5y"):
                m_, (lo, hi) = boot(by[a], by[b], col, h)
                cells.append(f"{m_:+.3f} [{lo:+.3f}, {hi:+.3f}]")
            L.append(f"| {name} | {col} | " + " | ".join(cells) + " |")
        if a != "formula":
            cells = []
            for h in ("3y", "5y"):
                m_, (lo, hi) = boot(by[a], by[b], "qual", h)
                cells.append(f"{m_:+.3f} [{lo:+.3f}, {hi:+.3f}]")
            L.append(f"| {name} | qual | " + " | ".join(cells) + " |")
    L.append("")
    L += ["## 3. 逐个打分日的 IC(段永平视角;3 年 / 5 年)", "", "| 打分日 | " + " | ".join(label[a] for a in arms) + " |", "|---|---|---|---|"]
    for d in DATES:
        cells = []
        for a in arms:
            x = by[a][by[a].date == d]
            c3 = x["duan"].rank().corr(x["3y_ex"].rank()) if x["3y_ex"].notna().sum() > 5 else np.nan
            c5 = x["duan"].rank().corr(x["5y_ex"].rank()) if x["5y_ex"].notna().sum() > 5 else np.nan
            cells.append(f"{c3:+.2f} / " + ("—" if np.isnan(c5) else f"{c5:+.2f}"))
        L.append(f"| {d} | " + " | ".join(cells) + " |")
    L.append("")
    # 长期收益差异极大(NVDA 10 年 +16,000%),算术平均会被一家公司主导;分档比较改用对数超额收益,折算成年化
    yrs = {"3y": 3, "5y": 5}
    for h in yrs:
        lr = np.log1p(s[h])
        s[f"{h}_lex"] = lr - lr.groupby([s["arm"], s["date"], s["sector"]]).transform("mean")
    by = {a: s[s.arm == a] for a in arms}
    ann = lambda v, h: (np.exp(v / yrs[h]) - 1) * 100
    L += ["## 4. 分档:\"符合框架\" − \"不符合\"的年化超额收益(百分点 / 年,按对数收益计算;3 年 / 5 年)", "",
          "| 视角 | " + " | ".join(label[a] for a in arms) + " |", "|---|---|---|---|"]
    for lens in B.LENSES:
        cells = []
        for a in arms:
            x = by[a]
            f_, n_ = x[x[f"{lens}_tier"] == "fit"], x[x[f"{lens}_tier"] == "no"]
            if len(f_) == 0:
                cells.append(f"—(符合 0 次)"); continue
            cells.append(f"{ann(f_['3y_lex'].mean() - n_['3y_lex'].mean(), '3y'):+.1f} / {ann(f_['5y_lex'].mean() - n_['5y_lex'].mean(), '5y'):+.1f}(符合 {len(f_)} 次)")
        L.append(f"| {lens} | " + " | ".join(cells) + " |")
    L += ["", "> 公式版的定性子项固定为 3 分,芒格和段永平视角最高只能到 3.x 分,达不到\"符合框架\"的 3.75 门槛。"]
    L.append("")
    if "recognized" in s:
        L += ["## 5. 模型认出公司的影响", "",
              f"- 认人测试:{s[s.arm == 'cards'].recognized.mean():.0%} 的格子被模型以高/中置信度认出(且认对)", "",
              "| 范围 | 版本 | 3 年 IC(段永平) | 5 年 IC(段永平) | 3 年 IC(巴菲特) | 5 年 IC(巴菲特) |", "|---|---|---|---|---|---|"]
        for rng_name, cond in [("全部格子", lambda x: x), ("只看没被认出的", lambda x: x[x.recognized != True])]:
            for a in arms:
                x = cond(by[a])
                L.append(f"| {rng_name} | {label[a]} | " + " | ".join(
                    f"{ics(x, c, h, 6).mean():+.3f}" for c in ("duan", "buffett") for h in ("3y", "5y")) + " |")
        L.append("")
    L += ["## 6. 案例:2014-03-14 的打分与之后 8 年、10 年的行业内超额收益", "",
          "| 公司 | 公式版 巴菲特 | Claude 段永平(无卡片 → 有卡片) | 档位(段永平,有卡片) | 8 年超额 | 10 年超额 | 被认出 |", "|---|---|---|---|---|---|---|"]
    d0 = "2014-03-14"
    x = s[s.date == d0].pivot_table(index="ticker", columns="arm", values=["buffett", "duan", "8y_ex", "10y_ex"], aggfunc="first")
    tiers = s[(s.date == d0) & (s.arm == "cards")].set_index("ticker")["duan_tier"]
    rec = s[(s.date == d0) & (s.arm == "cards")].set_index("ticker").get("recognized", pd.Series(dtype=object))
    for tk in x.sort_values(("10y_ex", "cards"), ascending=False).index:
        L.append(f"| {tk} | {x.loc[tk, ('buffett', 'formula')]:.1f} | {x.loc[tk, ('duan', 'no_cards')]:.1f} → {x.loc[tk, ('duan', 'cards')]:.1f} | "
                 f"{tiers.get(tk, '')} | {x.loc[tk, ('8y_ex', 'cards')] * 100:+.0f}% | {x.loc[tk, ('10y_ex', 'cards')] * 100:+.0f}% | {'是' if rec.get(tk) is True else ''} |")
    L += ["", "> 名单是 2026 年选的,2014 年时的小公司(如 NVDA、AMD)正是因为后来大涨才入选,这张表会受幸存者偏差影响。", ""]
    L += ["## 7. 费用", "", "| 组 | 份数 | 费用 |", "|---|---|---|"]
    for a in ("no_cards", "cards"):
        L.append(f"| {a} | {len(df[df.arm == a])} | ${df[df.arm == a].cost.sum():.2f} |")
    (OUT / "report.md").write_text("\n".join(L), encoding="utf-8")
    s.to_csv(OUT / "scores_with_returns.csv", index=False)
    print(f"报告 → {OUT / 'report.md'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["probe_submit", "probe_collect", "choose", "probe", "secfill", "prices", "treasury", "prep", "formula", "estimate", "pilot", "submit", "collect", "analyze"])
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--poll", type=int, default=60)
    ap.add_argument("--boot", type=int, default=1000)
    ap.add_argument("--filter", choices=["on", "off"], default="off")
    args = ap.parse_args()
    if args.cmd in ("pilot", "submit", "collect", "analyze", "estimate", "formula", "prep"):
        patch_treasury()
    if args.cmd == "analyze":
        T.DATES = DATES
        T.V.OUT = OUT
    {"probe_submit": probe_submit, "probe_collect": probe_collect, "choose": choose, "probe": probe, "secfill": secfill, "prices": prices, "treasury": treasury, "prep": prep, "formula": formula, "estimate": estimate, "analyze": analyze_long,
     "pilot": V.pilot, "submit": V.submit, "collect": V.collect}[args.cmd](args)


if __name__ == "__main__":
    main()
