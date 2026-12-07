"""
卡片回测 第二版:让卡片有东西可用,看卡片对打分的影响能不能放大(只比较影响大小,不看股价)。

相对第一版(eval/backtest_cards.py)的改动:
- 两组都多了"数据中值得注意的情况":由代码从财报和估值历史里识别,例如估值高位时大额回购、
  股数和商誉同时跳升(可能是用股票做的收购)、毛利率连续下滑、杠杆快速上升。
- 给卡片组:检索语句由这些情况拼成(每个子项不同);每个子项 3 张卡片 + 1 段原文;
  模型先对每张卡片 / 每段原文逐一表态(是否适用、加分还是减分、理由),再打分。
- 3 个打分日(2025-03-14、2025-11-14、2026-05-15)× 24 家 × 2 组 × 2 次重复 = 288 次
- 实时试跑几次后,其余用 Batches API 提交(费用减半);两次重复的输入相同,user 消息加了缓存标记

用法(项目根目录):
    .venv/bin/python eval/backtest_cards_v2.py prep
    .venv/bin/python eval/backtest_cards_v2.py pilot --limit 4      # 实时试跑
    .venv/bin/python eval/backtest_cards_v2.py submit [--limit N]    # 提交批量(已有结果的跳过)
    .venv/bin/python eval/backtest_cards_v2.py collect               # 等批量结束并保存结果
    .venv/bin/python eval/backtest_cards_v2.py analyze
"""

from __future__ import annotations

import argparse
import json
import sys
import time
from pathlib import Path

import numpy as np
import pandas as pd

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT / "eval"))
import backtest_cards as B  # noqa: E402

OUT = ROOT / "output" / "backtest_cards_v2"
V1 = ROOT / "output" / "backtest_cards"
DATES = ["2025-03-14", "2025-11-14", "2026-05-15"]
ARMS = B.ARMS
REPS = 2
QUAL = B.QUAL
MODEL, EFFORT = B.MODEL, B.EFFORT


# =====================================================================================
# 代码识别"值得注意的情况"
# =====================================================================================
def _lbl(i, n):
    return "Y0" if i == n - 1 else f"Y-{n - 1 - i}"


def _pct(x):
    return f"{x * 100:.0f}%"


def valuation_pct_at(tk, e):
    """财年末 e 时估值在自身此前 10 年历史中的分位。"""
    h = B.valuation_history(tk)
    if h.empty:
        return None
    kind = B.kind_of(tk)
    metric = {"bank": "p_tbv", "insurance": "p_bv"}.get(kind, "p_fcf")
    h = h.dropna(subset=[metric])
    cur = h[h.date <= e].tail(1)
    hist = h[(h.date < e) & (h.date >= e - pd.DateOffset(years=10))]
    if cur.empty or len(hist) < 24:
        return None
    return float((hist[metric] <= cur[metric].iloc[0]).mean())


def situations(tk, d):
    """返回 [(子项集合, 中文描述)]。只用打分日已公开的数据。"""
    a, _ = B.annual(tk, d)
    if a.empty:
        return []
    r = B.derive(a, tk)
    n = len(r)
    out = []
    add = lambda subs, text: out.append((set(subs), text))
    kind = B.kind_of(tk)

    # 回购时机
    for i in range(max(0, n - 3), n):
        e = r.index[i]
        bb, ni = a["buybacks"].get(e, np.nan) if "buybacks" in a else np.nan, r.net_income.iloc[i]
        if pd.notna(bb) and pd.notna(ni) and ni > 0 and bb / ni >= 0.5:
            p = valuation_pct_at(tk, e)
            if p is not None and p >= 0.8:
                add({"management"}, f"{_lbl(i, n)}:估值处于自身历史约 {_pct(p)} 分位的高位时,回购额相当于当年净利润的 {_pct(bb / ni)}")
            elif p is not None and p <= 0.3:
                add({"management"}, f"{_lbl(i, n)}:估值处于自身历史约 {_pct(p)} 分位的低位时,回购额相当于当年净利润的 {_pct(bb / ni)}")
    # 股票收购 / 稀释 / 持续缩股
    sc, gw = r.share_change, r.goodwill_to_assets
    for i in range(1, n):
        if pd.notna(sc.iloc[i]) and sc.iloc[i] >= 0.05 and pd.notna(gw.iloc[i]) and pd.notna(gw.iloc[i - 1]) and gw.iloc[i] - gw.iloc[i - 1] >= 0.05:
            add({"management", "risk"}, f"{_lbl(i, n)}:股数增加 {_pct(sc.iloc[i])},商誉占总资产从 {_pct(gw.iloc[i - 1])} 升到 {_pct(gw.iloc[i])},可能是用股票做的大额收购")
    scv = sc.dropna()
    if len(scv) >= 3 and scv.mean() >= 0.03:
        add({"management"}, f"股数平均每年增加 {_pct(scv.mean())},股东权益被持续稀释")
    if len(scv) >= 3 and (scv < 0).all():
        add({"management"}, f"股数连续 {len(scv)} 年减少(累计约 {_pct(1 - np.prod(1 + scv))}),持续回购")
    if pd.notna(gw.iloc[-1]) and gw.iloc[-1] >= 0.30:
        add({"risk", "management"}, f"商誉占总资产 {_pct(gw.iloc[-1])},过去的收购规模很大,有减值风险")
    # 利润率趋势
    m = r.gross_margin if r.gross_margin.notna().sum() >= 3 else r.operating_margin
    name = "毛利率" if r.gross_margin.notna().sum() >= 3 else "营业利润率"
    mv = m.dropna()
    if len(mv) >= 3:
        last3 = mv.iloc[-3:]
        if last3.is_monotonic_decreasing and last3.iloc[0] - last3.iloc[-1] >= 0.03:
            add({"moat", "risk"}, f"{name}连续下滑:{' → '.join(_pct(x) for x in last3)}")
        if mv.iloc[-1] - mv.min() >= 0.10 and mv.iloc[-1] == mv.max():
            add({"moat"}, f"{name}从 {_pct(mv.min())} 升到 {_pct(mv.iloc[-1])},处于近几年最高")
    # 回报率
    roe = r.roe.dropna()
    if kind == "general" and len(roe) >= 4 and (roe >= 0.20).all():
        add({"moat"}, f"ROE 连续 {len(roe)} 年不低于 20%(最低 {_pct(roe.min())})")
    if len(roe) >= 3 and roe.mean() < 0.08:
        add({"moat"}, f"ROE 平均只有 {_pct(roe.mean())},资本回报率低")
    # 收入周期性与萎缩
    g = r.revenue_growth.dropna()
    if len(g) >= 3 and g.max() - g.min() >= 0.6:
        add({"moat", "understandability"}, f"收入增速在 {_pct(g.min())} 到 {_pct(g.max())} 之间大幅波动,呈强周期")
    if len(g) >= 2 and (g.iloc[-2:] < 0).all():
        add({"moat", "risk"}, f"收入连续两年下降({_pct(g.iloc[-2])}、{_pct(g.iloc[-1])})")
    # 亏损、现金流、资本开支、杠杆
    ni = r.net_income
    if (ni.iloc[-3:] < 0).sum() >= 2:
        add({"risk", "understandability"}, f"近 3 个财年有 {(ni.iloc[-3:] < 0).sum()} 年亏损")
    if kind == "general":
        fcf = r.fcf.dropna()
        if len(fcf) >= 3 and (fcf < 0).sum() >= 3:
            add({"risk"}, f"近 {len(fcf)} 个财年中有 {(fcf < 0).sum()} 年自由现金流为负")
        co = r.capex_to_ocf.dropna()
        if len(co) >= 3 and co.iloc[-1] >= 0.6 and co.iloc[:-1].min() <= 0.4:
            add({"risk", "management"}, f"资本开支/经营现金流从 {_pct(co.iloc[:-1].min())} 升到 {_pct(co.iloc[-1])},进入重投入期")
        nd = r.net_debt_to_ebitda.replace([np.inf], np.nan).dropna()
        if len(nd) and nd.iloc[-1] > 3:
            add({"risk"}, f"最近一年净负债/EBITDA {nd.iloc[-1]:.1f} 倍,杠杆偏高")
        elif len(nd) >= 3 and nd.iloc[-1] - nd.iloc[-3] >= 1.0:
            add({"risk"}, f"净负债/EBITDA 两年内从 {nd.iloc[-3]:.1f} 倍升到 {nd.iloc[-1]:.1f} 倍")
    po = r.payout.dropna()
    if len(po) and po.iloc[-1] > 1.0:
        add({"management", "risk"}, f"最近一年分红加回购是净利润的 {_pct(po.iloc[-1])},返还超过了当年利润")
    # 银行 / 保险
    if kind == "bank":
        b = B.bank_y9c(tk, d)
        if b.get("own_nco") and b.get("peer_nco_median") and b["own_nco"] > 2 * b["peer_nco_median"]:
            add({"risk"}, f"净核销率 {_pct(b['own_nco'])},超过同业中位数({_pct(b['peer_nco_median'])})的 2 倍")
        if b.get("cet1") and b.get("cet1_req") and b["cet1"] < b["cet1_req"] + 1:
            add({"risk"}, f"CET1 {b['cet1']:.1f}%,只比监管要求高 {b['cet1'] - b['cet1_req']:.1f} 个百分点")
        rot = r.rotce.dropna()
        if len(rot) >= 4 and (rot >= 0.15).all():
            add({"moat"}, f"ROTCE 连续 {len(rot)} 年不低于 15%")
    if kind == "insurance":
        cr = r.combined_ratio.dropna()
        if len(cr) and (cr > 1).any():
            add({"risk", "moat"}, f"有 {(cr > 1).sum()} 个财年综合成本率超过 100%(承保亏损)")
        elif len(cr) >= 3:
            add({"moat"}, f"综合成本率每年都低于 100%(平均 {_pct(cr.mean())}),承保持续盈利")
    # 股价
    ps = B.price_stats(tk, d)
    if (ps.get("drawdown_52w") or 0) <= -0.4:
        add({"risk"}, f"股价距 52 周高点 {_pct(ps['drawdown_52w'])},市场明显恐慌")
    if (ps.get("ret_1y") or 0) >= 1.0:
        add({"risk"}, f"股价一年上涨 {_pct(ps['ret_1y'])},市场热度很高")
    return out


# =====================================================================================
# 检索与 prompt
# =====================================================================================
def build_query(inp, sits, sub):
    desc = B.SUBSECTOR_DESC[inp["subsector"]]
    texts = [t for s, t in sits if sub in s]
    if not texts:   # 没有专属情况时退回第一版的特征词
        tag = {"unprofitable": "仍在亏损,投机性强", "high_margin": "毛利率很高,有定价权", "high_roe": "资本回报率高",
               "low_roe": "资本回报率低", "rapid_growth": "高速增长,能否持续", "shrinking": "收入萎缩",
               "neg_fcf": "自由现金流为负", "heavy_capex": "资本密集,资本开支大", "price_fall": "股价大跌,市场恐慌",
               "rally": "股价大涨,热门股"}
        texts = [v for k, v in tag.items() if inp["feats"].get(k)]
    return f"{desc}。" + ";".join(texts) + "。" + B.SUB_QUERY[sub]


def retrieve(inp, sits):
    from retrieve import search_kb, search_raw
    out = {}
    for sub in QUAL:
        q = build_query(inp, sits, sub)
        cards = search_kb(q, applies_to=sub, per_person=1, before_date=inp["date"])
        raw = search_raw(q, person=None, k=1, primary_only=True, before_date=inp["date"])
        out[sub] = {"query": q, "cards": cards,
                    "raw": [{"id": f"raw:{x['id']}", "person": x["meta"]["person"], "title": x["meta"]["title"],
                             "date": x["meta"].get("date_iso", ""), "text": x["text"]} for x in raw]}
    return out


def sit_block(sits):
    if not sits:
        return "\n\n## 数据中值得注意的情况(代码自动识别)\n- 没有识别出特别的情况"
    return "\n\n## 数据中值得注意的情况(代码自动识别)\n" + "\n".join(f"- {t}" for _, t in sits)


def cards_block(ret):
    L = ["## 原则卡片与原文段落(每个子项:巴菲特、芒格、段永平各 1 张卡片,另加 1 段原文)"]
    for sub, r in ret.items():
        L.append(f"\n### 子项 {sub}")
        for c in r["cards"]:
            L += [f"- card_id: {c['card_id']}", f"  person: {c['person']}", f"  principle: {c['principle']}",
                  f"  explanation: {c['explanation']}", f"  when_to_use: {c['when_to_use']}",
                  f"  quote: {c['quote'] or '(空)'}", f"  source: {c['source']}"]
        for x in r["raw"]:
            L += [f"- card_id: {x['id']}", f"  person: {x['person']}(原文段落)", f"  source: {x['title']}",
                  f"  text: {x['text']}"]
    return "\n".join(L)


EXPERIMENT_SYSTEM_V2 = B.EXPERIMENT_SYSTEM + """6. 输入中的"数据中值得注意的情况"由代码从财务数据自动识别,可以直接作为依据。
7. **如果输入提供了原则卡片和原文段落**:每个子项先在 card_assessments 里,对该子项下列出的每一张卡片和原文段落逐一表态:
   - applies:这条原则是否适用于这家公司的具体情况;
   - direction:适用时,它指向"加分"、"减分"还是"不影响";不适用时填"不影响";
   - reason:不超过 30 字,说明对应到输入数据里的哪一点。
   表态完再写 evidence 和打分;适用且有方向的原则必须在 evidence 和分数里体现。cards 填 applies 为 true 的 id。
   输入中没有卡片时,card_assessments 一律填 []。
"""

_assess = {"type": "array", "items": {
    "type": "object",
    "properties": {"card_id": {"type": "string"}, "applies": {"type": "boolean"},
                   "direction": {"type": "string", "enum": ["加分", "减分", "不影响"]}, "reason": {"type": "string"}},
    "required": ["card_id", "applies", "direction", "reason"], "additionalProperties": False}}


def _item(extra=None):
    props = {"card_assessments": _assess, "evidence": {"type": "string"}, "score": B._score,
             "cards": B._cards, "confidence": B._conf, **(extra or {})}
    return {"type": "object", "properties": props, "required": list(props), "additionalProperties": False}


SCHEMA = {
    "type": "object",
    "properties": {
        "moat": _item(),
        "management": _item(),
        "risk": _item({"failure_paths": B.SCHEMA["properties"]["risk"]["properties"]["failure_paths"],
                       "incentive_issue": {"type": "boolean"}}),
        "understandability": _item({"how_it_makes_money": {"type": "string"}}),
        "missing_inputs": {"type": "array", "items": {"type": "string"}},
    },
    "required": ["moat", "management", "risk", "understandability", "missing_inputs"],
    "additionalProperties": False,
}


def system_prompt():
    return (ROOT / "docs" / "value_lens.md").read_text(encoding="utf-8") + EXPERIMENT_SYSTEM_V2


def user_content(inp, arm):
    data = "请按上面的设定,对下面这家公司的 4 个定性子项打分。\n\n" + inp["text"] + sit_block([(set(), t) for t in inp["situations"]])
    tail = B.NOTE[arm].strip() + ("\n\n" + cards_block(inp["retrieval"]) if arm == "cards" else "")
    # 最后一个块加缓存标记:同一份输入的两次重复可以读缓存
    return [{"type": "text", "text": data}, {"type": "text", "text": tail, "cache_control": {"type": "ephemeral"}}]


def params(inp, arm):
    return {"model": MODEL, "max_tokens": 16000,
            "output_config": {"effort": EFFORT, "format": {"type": "json_schema", "schema": SCHEMA}},
            "system": [{"type": "text", "text": system_prompt(), "cache_control": {"type": "ephemeral"}}],
            "messages": [{"role": "user", "content": user_content(inp, arm)}]}


# =====================================================================================
# prep / pilot / submit / collect
# =====================================================================================
def prep(args):
    (OUT / "inputs").mkdir(parents=True, exist_ok=True)
    n_sit = []
    for d in DATES:
        for f in sorted(V1.glob(f"inputs/{d}_*.json")):
            inp = json.loads(f.read_text(encoding="utf-8"))
            sits = situations(inp["ticker"], d)
            inp["situations"] = [t for _, t in sits]
            inp["situation_subs"] = [sorted(s) for s, _ in sits]
            inp["retrieval"] = retrieve(inp, sits)
            (OUT / "inputs" / f.name).write_text(json.dumps(inp, ensure_ascii=False, indent=1, default=str), encoding="utf-8")
            n_sit.append(len(sits))
        print(f"  {d} 完成")
    (OUT / "system_prompt.txt").write_text(system_prompt(), encoding="utf-8")
    print(f"输入 {len(n_sit)} 份;每份识别出的情况平均 {np.mean(n_sit):.1f} 条,最多 {max(n_sit)} 条,没有情况的 {n_sit.count(0)} 份")


def jobs(args):
    out = []
    for f in sorted((OUT / "inputs").glob("*.json")):
        d, tk = f.stem.split("_", 1)
        if args.tickers and tk not in args.tickers:
            continue
        for rep in range(REPS):
            for arm in ARMS:
                p = OUT / "results" / arm / f"{d}_{tk}_r{rep}.json"
                if not p.exists():
                    out.append({"custom_id": f"{d}_{tk}_{arm}_r{rep}", "file": f, "d": d, "tk": tk, "arm": arm, "rep": rep, "out": p})
    # 同一份输入的两次重复挨在一起,便于命中缓存
    out.sort(key=lambda j: (j["d"], j["tk"], j["arm"], j["rep"]))
    return out


def save(j, msg, batch):
    text = next(b.text for b in msg.content if b.type == "text")
    res = json.loads(text)
    usage = msg.usage.to_dict()
    res["_meta"] = {"ticker": j["tk"], "date": j["d"], "arm": j["arm"], "rep": j["rep"], "model": msg.model,
                    "usage": usage, "batch": batch, "cost_usd": round(B.cost(usage) * (0.5 if batch else 1), 5)}
    j["out"].parent.mkdir(parents=True, exist_ok=True)
    j["out"].write_text(json.dumps(res, ensure_ascii=False, indent=1), encoding="utf-8")
    return res["_meta"]


def client():
    from dotenv import load_dotenv
    import anthropic
    load_dotenv(ROOT / ".env")
    return anthropic.Anthropic()


def pilot(args):
    c = client()
    js = jobs(args)[: args.limit]
    total = 0.0
    for j in js:      # 顺序执行:第二次重复能读到第一次写的缓存
        inp = json.loads(j["file"].read_text(encoding="utf-8"))
        t0 = time.time()
        msg = c.messages.create(**params(inp, j["arm"]))
        if msg.stop_reason != "end_turn":
            print(f"  {j['custom_id']} stop_reason={msg.stop_reason}");
            continue
        m = save(j, msg, batch=False)
        u = m["usage"]; total += m["cost_usd"]
        print(f"  {j['custom_id']:32s} in={u['input_tokens']} cache_r={u.get('cache_read_input_tokens')} "
              f"cache_w={u.get('cache_creation_input_tokens')} out={u['output_tokens']}  ${m['cost_usd']:.4f}  {time.time() - t0:.0f}s")
    print(f"试跑 {len(js)} 次,${total:.3f}")


def submit(args):
    c = client()
    js = jobs(args)
    if args.limit:
        js = js[: args.limit]
    if not js:
        print("没有待提交的请求"); return
    reqs = [{"custom_id": j["custom_id"], "params": params(json.loads(j["file"].read_text(encoding="utf-8")), j["arm"])} for j in js]
    b = c.messages.batches.create(requests=reqs)
    state = json.loads((OUT / "batches.json").read_text()) if (OUT / "batches.json").exists() else []
    state.append({"id": b.id, "n": len(reqs), "created": time.strftime("%Y-%m-%d %H:%M:%S")})
    (OUT / "batches.json").write_text(json.dumps(state, indent=1))
    print(f"已提交批量 {b.id}:{len(reqs)} 个请求")


def collect(args):
    c = client()
    state = json.loads((OUT / "batches.json").read_text())
    byid = {j["custom_id"]: j for j in jobs(argparse.Namespace(tickers=None))}
    for s in state:
        if s.get("collected"):
            continue
        while True:
            b = c.messages.batches.retrieve(s["id"])
            if b.processing_status == "ended":
                break
            rc = b.request_counts
            print(f"  {s['id']} 处理中:完成 {rc.succeeded + rc.errored},剩余 {rc.processing}")
            time.sleep(args.poll)
        ok = bad = 0; total = 0.0
        for r in c.messages.batches.results(s["id"]):
            j = byid.get(r.custom_id)
            if j is None:
                continue
            if r.result.type == "succeeded" and r.result.message.stop_reason == "end_turn":
                total += save(j, r.result.message, batch=True)["cost_usd"]; ok += 1
            else:
                bad += 1
                print(f"  {r.custom_id}: {r.result.type} {getattr(r.result, 'error', '') or r.result.message.stop_reason}")
        s["collected"] = True
        print(f"{s['id']}:成功 {ok},失败 {bad},费用 ${total:.3f}")
    (OUT / "batches.json").write_text(json.dumps(state, indent=1))


# =====================================================================================
# analyze:卡片的影响有没有变大
# =====================================================================================
def load(root, dates):
    rows = []
    for arm in ARMS:
        for f in sorted((root / "results" / arm).glob("*.json")):
            o = json.loads(f.read_text(encoding="utf-8"))
            m = o["_meta"]
            if m["date"] not in dates:
                continue
            inp = json.loads((root / "inputs" / f"{m['date']}_{m['ticker']}.json").read_text(encoding="utf-8"))
            sub = {k: o[k]["score"] for k in QUAL}
            sub["financials"], sub["valuation"] = inp["financials"]["score"], inp["valuation"]["score"]
            row = {"ticker": m["ticker"], "date": m["date"], "arm": arm, "rep": m["rep"], **sub,
                   "incentive": o["risk"]["incentive_issue"], "cost": m["cost_usd"],
                   "out_tokens": m["usage"]["output_tokens"], "in_tokens": m["usage"]["input_tokens"],
                   "cache_read": m["usage"].get("cache_read_input_tokens") or 0}
            ass = [a for k in QUAL for a in o[k].get("card_assessments", [])]
            row["n_assess"] = len(ass)
            row["n_apply"] = sum(a["applies"] for a in ass)
            for k in QUAL:
                aa = [a for a in o[k].get("card_assessments", []) if a["applies"]]
                row[f"{k}_net"] = sum((a["direction"] == "加分") - (a["direction"] == "减分") for a in aa)
            rows.append(row)
    return pd.DataFrame(rows)


def tier_of(sub, incentive, lens):
    ls, vs = B.lens_scores(sub, incentive)
    s = ls[lens]
    if s == 0 or s < 3.0:
        return "no"
    if s >= 3.75 and not vs[lens] and not (lens == "buffett" and sub.get("valuation") is not None and sub["valuation"] <= 2):
        return "fit"
    return "watch"


def effect_table(df, label):
    rows = []
    for k in QUAL:
        within = []
        for arm in ARMS:
            p = df[df.arm == arm].pivot_table(index=["ticker", "date"], columns="rep", values=k)
            if 0 in p and 1 in p:
                within.append((p[0] - p[1]).abs().mean())
        avg = df.groupby(["ticker", "date", "arm"])[k].mean().unstack("arm")
        between = (avg["cards"] - avg["no_cards"])
        rows.append({"版本": label, "子项": k, "同组两次平均绝对差": np.mean(within),
                     "两组平均绝对差": between.abs().mean(), "两组平均变化": between.mean(),
                     "倍数(两组 ÷ 同组)": between.abs().mean() / max(np.mean(within), 1e-9),
                     "两组分数不同的格子比例": (between != 0).mean()})
    return pd.DataFrame(rows)


def tier_stats(df):
    out = {}
    for lens in B.LENSES:
        t = {}
        for (tk, d, arm, rep), g in df.groupby(["ticker", "date", "arm", "rep"]):
            r = g.iloc[0]
            sub = {k: r[k] for k in QUAL + ["financials", "valuation"]}
            t[(tk, d, arm, rep)] = tier_of(sub, r["incentive"], lens)
        s = pd.Series(t)
        idx = s.index
        within = np.mean([np.mean([s[(tk, d, arm, 0)] == s[(tk, d, arm, 1)] for tk, d, a, rp in idx if a == arm and rp == 0])
                          for arm in ARMS])
        between = np.mean([s[(tk, d, "cards", i)] == s[(tk, d, "no_cards", j)]
                           for tk, d, a, rp in idx if a == "cards" and rp == 0 for i in (0, 1) for j in (0, 1)])
        fit = {arm: np.mean([v == "fit" for (tk, d, a, rp), v in s.items() if a == arm]) for arm in ARMS}
        out[lens] = (within, between, fit)
    return out


def analyze(args):
    v2 = load(OUT, DATES)
    v1 = load(V1, DATES)
    if v2.empty:
        print("没有结果"); return
    L = ["# 卡片回测第二版:卡片的影响有没有放大", "",
         f"- 打分日 {', '.join(DATES)};24 家;两组各 2 次重复;模型 `{MODEL}`(effort {EFFORT})",
         "- 第二版相对第一版:两组都加了代码识别的\"值得注意的情况\";卡片组按情况检索卡片 + 原文段落,并要求逐张表态后再打分",
         "- 第一版的数字取同样 3 个打分日的结果,便于对比", ""]
    et = pd.concat([effect_table(v1, "第一版"), effect_table(v2, "第二版")])
    L += ["## 1. 子项层面:两组之间的差别 vs 同组两次重复的差别", "",
          "| 子项 | 版本 | 同组两次平均绝对差 | 两组平均绝对差 | 倍数 | 两组平均变化(B−A) | 两组分数不同的格子 |", "|---|---|---|---|---|---|---|"]
    for k in QUAL:
        for _, r in et[et["子项"] == k].iterrows():
            L.append(f"| {k} | {r['版本']} | {r['同组两次平均绝对差']:.2f} | {r['两组平均绝对差']:.2f} | {r['倍数(两组 ÷ 同组)']:.1f} | {r['两组平均变化']:+.2f} | {r['两组分数不同的格子比例'] * 100:.0f}% |")
    L += ["", "> 倍数越大,说明卡片造成的差别越明显地超出随机波动。", ""]

    L += ["## 2. 档位层面(lulu 的分档规则,单次结果,不加缓冲)", "",
          "| 视角 | 版本 | 同组两次档位一致 | 两组档位一致 | \"符合框架\"占比(不给 → 给) |", "|---|---|---|---|---|"]
    for label, df in (("第一版", v1), ("第二版", v2)):
        for lens, (w, b, fit) in tier_stats(df).items():
            L.append(f"| {lens} | {label} | {w * 100:.1f}% | {b * 100:.1f}% | {fit['no_cards'] * 100:.1f}% → {fit['cards'] * 100:.1f}% |")
    L.append("")

    c = v2[v2.arm == "cards"]
    L += ["## 3. 模型怎样使用卡片(第二版,给卡片组)", "",
          f"- 每份结果平均表态 {c.n_assess.mean():.1f} 条(应为 16:4 个子项 × 3 张卡片 + 1 段原文),其中认为适用的 {c.n_apply.mean():.1f} 条({c.n_apply.sum() / max(c.n_assess.sum(), 1) * 100:.0f}%)", ""]
    avg = v2.groupby(["ticker", "date", "arm"]).mean(numeric_only=True)
    L += ["| 子项 | 适用卡片的净方向(加分 − 减分,平均) | 净方向与分数变化(B − A)的相关 |", "|---|---|---|"]
    for k in QUAL:
        net = avg.xs("cards", level="arm")[f"{k}_net"]
        diff = avg.xs("cards", level="arm")[k] - avg.xs("no_cards", level="arm")[k]
        L.append(f"| {k} | {net.mean():+.2f} | {net.corr(diff):+.2f} |")
    L += ["", "> 相关为正,说明卡片指向加分时分数确实更高、指向减分时确实更低,也就是表态真的影响了分数。", ""]

    sits = [json.loads(f.read_text(encoding="utf-8")) for f in (OUT / "inputs").glob("*.json")]
    L += ["## 4. 代码识别的情况", "", f"- 每份输入平均 {np.mean([len(s['situations']) for s in sits]):.1f} 条;"
          f"没有任何情况的 {sum(1 for s in sits if not s['situations'])} 份", ""]
    L += ["## 5. 费用", "", "| 组 | 份数 | 平均输入 token(未缓存) | 平均缓存读取 | 平均输出 token | 费用 |", "|---|---|---|---|---|---|"]
    for arm in ARMS:
        x = v2[v2.arm == arm]
        L.append(f"| {arm} | {len(x)} | {x.in_tokens.mean():,.0f} | {x.cache_read.mean():,.0f} | {x.out_tokens.mean():,.0f} | ${x.cost.sum():.2f} |")
    L.append(f"\n合计 ${v2.cost.sum():.2f}")
    (OUT / "report.md").write_text("\n".join(L), encoding="utf-8")
    print(f"报告 → {OUT / 'report.md'}")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("cmd", choices=["prep", "pilot", "submit", "collect", "analyze"])
    ap.add_argument("--tickers", nargs="*")
    ap.add_argument("--limit", type=int)
    ap.add_argument("--poll", type=int, default=60)
    args = ap.parse_args()
    {"prep": prep, "pilot": pilot, "submit": submit, "collect": collect, "analyze": analyze}[args.cmd](args)


if __name__ == "__main__":
    main()
