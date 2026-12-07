"""
卡片回测 2022–23 年:公司事实、卡片,能不能让打分和之后的股价更吻合。

三组(system prompt 和输出格式完全相同,只有输入不同):
  base     : 财务比率 + 代码打分
  no_cards : 再加"数据中值得注意的情况"(代码识别)
  cards    : 再加按情况检索的卡片 + 原文段落,并逐张表态
对比:no_cards − base = 公司事实的作用;cards − no_cards = 卡片的作用

8 个打分日(每季度财报季后)× 22 家(GEV、OKLO 当时未上市;CRDO 没有年报的日期跳过)× 3 组 × 1 次
其余设定同第二版(eval/backtest_cards_v2.py):匿名、Sonnet 5.5、effort medium、JSON 结构化输出、Batches + 缓存。
10 年期美债 2022–23 年的数据单独下载到 data/raw/treasury/,不改团队共用的 macro_treasury.parquet。

用法(项目根目录):
    .venv/bin/python eval/backtest_cards_2022.py treasury
    .venv/bin/python eval/backtest_cards_2022.py prep
    .venv/bin/python eval/backtest_cards_2022.py pilot --tickers JPM --limit 3
    .venv/bin/python eval/backtest_cards_2022.py submit
    .venv/bin/python eval/backtest_cards_2022.py collect
    .venv/bin/python eval/backtest_cards_2022.py analyze
"""

from __future__ import annotations

import argparse
import io
import json
import sys
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
sys.path.insert(0, str(ROOT))
import backtest_cards as B  # noqa: E402
import backtest_cards_v2 as V  # noqa: E402

DATES = ["2022-03-18", "2022-05-20", "2022-08-19", "2022-11-18", "2023-03-17", "2023-05-19", "2023-08-18", "2023-11-17"]
EXCLUDE = {"GEV", "OKLO"}
TSY_FILE = ROOT / "data" / "raw" / "treasury" / "treasury_2022_2023.parquet"

# 让第二版的函数使用本次的设定(它们读模块级变量)
V.OUT = ROOT / "output" / "backtest_cards_2022"
V.DATES = DATES
V.ARMS = ["base", "no_cards", "cards"]
V.REPS = 1
B.DATES = DATES
ARMS = V.ARMS


def user_content(inp, arm):
    data = "请按上面的设定,对下面这家公司的 4 个定性子项打分。\n\n" + inp["text"]
    if arm != "base":
        data += V.sit_block([(set(), t) for t in inp["situations"]])
    tail = B.NOTE["cards" if arm == "cards" else "no_cards"].strip()
    if arm == "cards":
        tail += "\n\n" + V.cards_block(inp["retrieval"])
    # 每格只跑 1 次,user 消息不会被重复读取,不加缓存标记(否则要多付 25% 的缓存写入费);system 照常缓存
    return [{"type": "text", "text": data}, {"type": "text", "text": tail}]


V.user_content = user_content


def _patch_treasury():
    d = B.data()
    if TSY_FILE.exists() and not d.get("_tsy_patched"):
        t = pd.read_parquet(TSY_FILE)
        t = t[t.tenor == "10 Yr"].copy()
        t["date"] = pd.to_datetime(t["date"])
        d["tsy"] = pd.concat([t, d["tsy"]]).drop_duplicates(["date"]).sort_values("date")
        d["_tsy_patched"] = True


# ---------------------------------------------------------------- 命令
def treasury(args):
    """财政部每日国债收益率(公开数据,不需要 key),只存到本地文件。"""
    from src.common.http import Http
    http = Http("investor-lens-monitor (MIT course project)", max_per_sec=2)
    frames = []
    for y in (2021, 2022, 2023):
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


def prep(args):
    _patch_treasury()
    uni = B.data()["uni"]
    tickers = [t for t in uni.index if t not in EXCLUDE]
    (V.OUT / "inputs").mkdir(parents=True, exist_ok=True)
    n, skipped = 0, []
    for d in DATES:
        pts = {tk: B.valuation_point(tk, d) for tk in tickers}
        for tk in tickers:
            a, _ = B.annual(tk, d)
            if a.empty:
                skipped.append(f"{d} {tk}")
                continue
            peers = {t: p for t, p in pts.items() if uni.loc[t, "sector"] == uni.loc[tk, "sector"] and B.kind_of(t) == B.kind_of(tk)}
            inp = B.build_input(tk, d, peers)
            sits = V.situations(tk, d)
            inp["situations"] = [t for _, t in sits]
            inp["situation_subs"] = [sorted(s) for s, _ in sits]
            inp["retrieval"] = V.retrieve(inp, sits)
            (V.OUT / "inputs" / f"{d}_{tk}.json").write_text(json.dumps(inp, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            n += 1
        print(f"  {d} 完成")
    (V.OUT / "system_prompt.txt").write_text(V.system_prompt(), encoding="utf-8")
    print(f"输入 {n} 份;跳过(没有年报):{skipped}")


def analyze(args):
    df = V.load(V.OUT, DATES)
    if df.empty:
        print("没有结果"); return
    ret = B.forward_returns()
    g = df.groupby(["ticker", "date", "arm"]).mean(numeric_only=True).reset_index()
    g["qual"] = g[V.QUAL].mean(axis=1)
    rows = []
    for _, r in g.iterrows():
        sub = {k: r[k] for k in V.QUAL + ["financials", "valuation"]}
        ls, _ = B.lens_scores(sub, r["incentive"] >= 0.5)
        tiers = {f"{L}_tier": V.tier_of(sub, r["incentive"] >= 0.5, L) for L in B.LENSES}
        rows.append({**r.to_dict(), **ls, **tiers})
    s = pd.DataFrame(rows).merge(ret, on=["ticker", "date"])
    by = {arm: s[s.arm == arm] for arm in ARMS}
    label = {"base": "base(只有财务)", "no_cards": "no_cards(+ 公司事实)", "cards": "cards(+ 公司事实 + 卡片)"}

    def ic(x, col, h):
        v = [gg[col].rank().corr(gg[f"{h}_ex"].rank()) for _, gg in x.groupby("date") if gg[col].nunique() > 1 and gg[f"{h}_ex"].notna().sum() > 5]
        return np.mean(v) if v else np.nan

    rng = np.random.default_rng(0)

    def boot(a, b, col, h, n=args.boot):
        m = a.merge(b, on=["ticker", "date"], suffixes=("_a", "_b")).dropna(subset=[f"{h}_ex_a"])
        out = []
        for _ in range(n):
            v = []
            for _, gg in m.groupby("date"):
                ss = gg.iloc[rng.integers(0, len(gg), len(gg))]
                y = ss[f"{h}_ex_a"].rank()
                if ss[f"{col}_a"].nunique() > 1 and ss[f"{col}_b"].nunique() > 1:
                    v.append(ss[f"{col}_b"].rank().corr(y) - ss[f"{col}_a"].rank().corr(y))
            out.append(np.mean(v))
        return np.mean(out), np.percentile(out, [2.5, 97.5])

    L = ["# 卡片回测 2022–23 年:公司事实和卡片对股价吻合度的作用", "",
         f"- 打分日:{', '.join(DATES)};{s.ticker.nunique()} 家;三组各 1 次;模型 `{V.MODEL}`(effort {V.EFFORT}),匿名",
         "- base:财务比率 + 代码打分;no_cards:再加代码识别的公司事实;cards:再加卡片 + 原文段落并逐张表态",
         "- 超额收益 = 个股收益 − 同一大行业平均;IC = 每个打分日的 Spearman 排名相关,再平均", ""]
    L += ["## 1. IC", "", "| 分数 | 周期 | " + " | ".join(label[a] for a in ARMS) + " |", "|---|---|" + "---|" * len(ARMS)]
    for col in ["qual", "financials", "valuation"] + B.LENSES + V.QUAL:
        for h in ("3m", "6m"):
            L.append(f"| {col} | {h} | " + " | ".join(f"{ic(by[a], col, h):+.3f}" for a in ARMS) + " |")
    L.append("")
    L += ["## 2. 各项改动的作用(IC 差值与 95% 区间)", "", "| 改动 | 分数 | 3 个月 | 6 个月 |", "|---|---|---|---|"]
    for name, a, b in [("公司事实(no_cards − base)", "base", "no_cards"), ("卡片(cards − no_cards)", "no_cards", "cards"),
                       ("两者一起(cards − base)", "base", "cards")]:
        for col in ["qual"] + B.LENSES:
            cells = []
            for h in ("3m", "6m"):
                mval, (lo, hi) = boot(by[a], by[b], col, h)
                cells.append(f"{mval:+.3f} [{lo:+.3f}, {hi:+.3f}]")
            L.append(f"| {name} | {col} | " + " | ".join(cells) + " |")
    L.append("")
    L += ["## 3. 逐个打分日的 IC(定性四项平均分,3 个月 / 6 个月)", "", "| 打分日 | " + " | ".join(label[a] for a in ARMS) + " |", "|---|" + "---|" * len(ARMS)]
    for d in DATES:
        cells = []
        for a in ARMS:
            gg = by[a][by[a].date == d]
            cells.append(f"{gg.qual.rank().corr(gg['3m_ex'].rank()):+.2f} / {gg.qual.rank().corr(gg['6m_ex'].rank()):+.2f}")
        L.append(f"| {d} | " + " | ".join(cells) + " |")
    L.append("")
    L += ["## 4. 分档:\"符合框架\" − \"不符合\"的平均超额收益(百分点)", "", "| 组 | 视角 | 符合框架次数 | 不符合次数 | 3 个月 | 6 个月 |", "|---|---|---|---|---|---|"]
    for a in ARMS:
        for lens in B.LENSES:
            x = by[a]
            f, n_ = x[x[f"{lens}_tier"] == "fit"], x[x[f"{lens}_tier"] == "no"]
            L.append(f"| {a} | {lens} | {len(f)} | {len(n_)} | {(f['3m_ex'].mean() - n_['3m_ex'].mean()) * 100:+.1f} | {(f['6m_ex'].mean() - n_['6m_ex'].mean()) * 100:+.1f} |")
    L.append("")
    L += ["## 5. 分数差别(三组之间,平均绝对差 / 平均变化)", "", "| 对比 | " + " | ".join(V.QUAL) + " |", "|---|" + "---|" * 4]
    p = s.set_index(["ticker", "date", "arm"])[V.QUAL]
    for a, b in [("base", "no_cards"), ("no_cards", "cards")]:
        dd = p.xs(b, level="arm") - p.xs(a, level="arm")
        L.append(f"| {b} − {a} | " + " | ".join(f"{dd[k].abs().mean():.2f} / {dd[k].mean():+.2f}" for k in V.QUAL) + " |")
    L.append("")
    L += ["## 6. 费用", "", "| 组 | 份数 | 平均输出 token | 费用 |", "|---|---|---|---|"]
    for a in ARMS:
        x = df[df.arm == a]
        L.append(f"| {a} | {len(x)} | {x.out_tokens.mean():,.0f} | ${x.cost.sum():.2f} |")
    L.append(f"\n合计 ${df.cost.sum():.2f}")
    (V.OUT / "report.md").write_text("\n".join(L), encoding="utf-8")
    s.to_csv(V.OUT / "scores_with_returns.csv", index=False)
    print(f"报告 → {V.OUT / 'report.md'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["treasury", "prep", "pilot", "submit", "collect", "analyze"])
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--poll", type=int, default=60)
    ap.add_argument("--boot", type=int, default=1000)
    args = ap.parse_args()
    if args.cmd in ("pilot", "submit", "collect"):
        _patch_treasury()
    {"treasury": treasury, "prep": prep, "analyze": analyze,
     "pilot": V.pilot, "submit": V.submit, "collect": V.collect}[args.cmd](args)


if __name__ == "__main__":
    main()
