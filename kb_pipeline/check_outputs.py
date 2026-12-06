"""
检查 value_lens 打分输出的质量:引用的卡片是否真实存在、原话是否编造、规则是否执行正确。

用法:
    python kb_pipeline/check_outputs.py 输出文件或文件夹 [更多文件...]
    python kb_pipeline/check_outputs.py outputs/2026-12-04/ --report check_report.md

输入:value_lens.md 第 6 节格式的 JSON。可以是单个 JSON 文件、一个 JSON 列表、每行一个 JSON 的 .jsonl,
或者一个文件夹(读取里面所有 .json / .jsonl)。只需要本地有卡片文件(knowledge_base/cards/*.yaml),不需要向量库。

检查项(错误 = 必须修;提醒 = 建议人工看一眼):
  错误  引用的 card_id 不存在
  错误  引用了打分日之后才发表的卡片(前视偏差),或违反 PERSON_MAX_DATE
  错误  定性子项没有引用卡片,或没有依据
  错误  某个视角的结论没有引用该人物本人的卡片
  错误  否决规则没有按 value_lens 第 4 节执行
  错误  视角得分和按权重重算的结果不一致(相差超过 0.05)
  错误  出现"巴菲特认为"之类的表述,或出现买入、卖出、目标价
  错误  自由现金流收益率低于美债,但巴菲特视角的结论没有写明两者的对比
  提醒  引号里的原话在所引卡片的 quote 里找不到(可能是编造,也可能只是普通的强调用引号)
  提醒  卡片的子项和它被引用的子项对不上
  提醒  kb_version 和当前知识库版本不同
"""

from __future__ import annotations

import argparse
import json
import re
from collections import Counter
from pathlib import Path

import yaml

import config
from common import normalize
from dates import to_int

QUAL = ["moat", "management", "risk", "understandability"]
LENS_PERSON = {"buffett": "巴菲特", "munger": "芒格", "duan": "段永平"}
WEIGHTS = {  # value_lens.md 第 4 节
    "buffett": {"moat": .25, "management": .15, "financials": .20, "valuation": .30, "risk": .05, "understandability": .05},
    "munger":  {"moat": .25, "management": .20, "financials": .15, "valuation": .10, "risk": .20, "understandability": .10},
    "duan":    {"moat": .30, "management": .25, "financials": .10, "valuation": .10, "risk": .05, "understandability": .20},
}
BANNED = [r"(巴菲特|芒格|段永平)(认为|觉得|会说|表示)", r"(建议|应该|应当|可以|值得)(买入|卖出|加仓|减仓)",
          r"目标价", r"\b(buy|sell) (rating|recommendation)\b", r"target price"]
SOFT_BANNED = r"买入|卖出"   # "买入价格"这类说法是正常的,只提醒
QUOTE_RE = re.compile(r"[“「\"]([^”」\"]{8,})[”」\"]")   # 8 个字符以上的引号内容才检查
RATE_WORDS = re.compile(r"美债|国债|无风险|treasury|10[ -]?year", re.I)


def load_cards():
    cards = {}
    for p in sorted(config.CARDS_DIR.glob("*.yaml")):
        for c in yaml.safe_load(p.read_text(encoding="utf-8")) or []:
            cards[c["card_id"]] = c
    return cards


def load_outputs(paths):
    out = []
    files = []
    for p in map(Path, paths):
        files += sorted(p.rglob("*.json")) + sorted(p.rglob("*.jsonl")) if p.is_dir() else [p]
    for f in files:
        text = f.read_text(encoding="utf-8")
        if f.suffix == ".jsonl":
            out += [(f.name, json.loads(l)) for l in text.splitlines() if l.strip()]
            continue
        try:
            data = json.loads(text)
        except json.JSONDecodeError:          # JSON 后面跟着文字版时,取第一个完整的 JSON 对象
            data = json.JSONDecoder().raw_decode(text[text.index("{"):])[0]
        out += [(f.name, d) for d in (data if isinstance(data, list) else [data])]
    return out


def texts_of(o):
    """输出里所有给人读的文字,用于查禁用词和引号。"""
    parts = [o.get("comparison", "")]
    for s in (o.get("subscores") or {}).values():
        if isinstance(s, dict):
            parts += [str(s.get(k, "")) for k in ("evidence", "explanation", "how_it_makes_money", "confidence_reason")]
            for fp in s.get("failure_paths", []) or []:
                parts += [str(v) for v in fp.values()]
    for l in (o.get("lenses") or {}).values():
        parts.append(str(l.get("conclusion", "")))
    return "\n".join(parts)


def expected_vetoes(sub):
    """按 value_lens 第 4 节,算出每个视角应该触发哪些否决,以及是否应该不给得分。"""
    g = lambda k: (sub.get(k) or {}).get("score")
    v = {"buffett": [], "munger": [], "duan": []}
    no_score = {"buffett": False, "munger": False, "duan": False}
    if g("valuation") is not None and g("valuation") <= 2:
        v["buffett"].append("no_margin_of_safety")
    if g("management") == 1:
        v["buffett"].append("integrity"); no_score["buffett"] = True
    if (sub.get("risk") or {}).get("incentive_issue"):
        v["munger"].append("incentive")
    if g("understandability") is not None and g("understandability") <= 2:
        v["munger"].append("circle_of_competence"); no_score["munger"] = True
        v["duan"].append("dont_understand"); no_score["duan"] = True
    if g("management") is not None and g("management") <= 2:
        v["duan"].append("not_benfen"); no_score["duan"] = True
    return v, no_score


def weighted(sub, lens):
    w = {k: x for k, x in WEIGHTS[lens].items() if (sub.get(k) or {}).get("score") is not None}
    total = sum(w.values())
    return round(sum(sub[k]["score"] * x for k, x in w.items()) / total, 1) if total else None


def check(o, cards):
    errs, warns = [], []
    sub = o.get("subscores") or {}
    lenses = o.get("lenses") or {}
    as_of = o.get("as_of")
    missing = set(o.get("missing_inputs") or [])

    # kb_version
    if o.get("kb_version") and o["kb_version"] != config.KB_VERSION:
        warns.append(f"kb_version {o['kb_version']} ≠ 当前 {config.KB_VERSION}(卡片可能改过,下面的卡片检查以当前版本为准)")

    def check_card_ids(ids, where):
        found = []
        for cid in ids or []:
            c = cards.get(cid)
            if c is None:
                errs.append(f"{where}:card_id {cid} 不存在")
                continue
            d = str(c.get("date") or "")
            if as_of and d and to_int(d) > to_int(str(as_of)):
                errs.append(f"{where}:{cid} 发表于 {d},晚于打分日 {as_of}(前视偏差)")
            cap = config.PERSON_MAX_DATE.get(c["person"])
            if cap and d and to_int(d) > to_int(cap):
                errs.append(f"{where}:{cid}({c['person']},{d})超过 PERSON_MAX_DATE {cap}")
            found.append(c)
        return found

    cited = {}
    # 定性子项:要有依据和卡片
    for k in QUAL:
        s = sub.get(k)
        if not s:
            if k not in missing:
                errs.append(f"缺少子项 {k},也没写进 missing_inputs")
            continue
        if not str(s.get("evidence") or s.get("how_it_makes_money") or s.get("failure_paths") or "").strip():
            errs.append(f"{k}:没有依据")
        if not s.get("cards"):
            errs.append(f"{k}:没有引用卡片")
        for c in check_card_ids(s.get("cards"), k):
            cited[c["card_id"]] = c
            if k not in (c.get("applies_to") or []):
                warns.append(f"{k}:{c['card_id']} 的子项是 {c.get('applies_to')},不包含 {k}")
        sc = s.get("score")
        if sc is not None and sc not in (1, 2, 3, 4, 5):
            errs.append(f"{k}:分数 {sc} 不是 1~5 的整数")

    # 视角:本人卡片、否决、重算得分
    exp_v, exp_none = expected_vetoes(sub)
    for lens, person in LENS_PERSON.items():
        l = lenses.get(lens)
        if not l:
            errs.append(f"缺少视角 {lens}")
            continue
        own = [c for c in check_card_ids(l.get("cards"), f"{lens} 结论") if c["person"] == person]
        for c in own:
            cited[c["card_id"]] = c
        if not own:
            errs.append(f"{lens}:结论没有引用{person}本人的卡片")
        reported_v = l.get("vetoes") or []
        if exp_none[lens] and l.get("score") is not None:
            errs.append(f"{lens}:应触发不给得分的否决({exp_v[lens]}),但给了得分 {l['score']}")
        if exp_v[lens] and not reported_v:
            errs.append(f"{lens}:应触发否决 {exp_v[lens]},但 vetoes 为空")
        if not exp_v[lens] and reported_v:
            warns.append(f"{lens}:按分数不应触发否决,但 vetoes 写了 {reported_v}")
        if not exp_none[lens] and l.get("score") is not None:
            w = weighted(sub, lens)
            if w is not None and abs(w - float(l["score"])) > 0.05:
                errs.append(f"{lens}:得分 {l['score']} ≠ 按权重重算的 {w}")

    # 巴菲特视角的利率要求
    val = sub.get("valuation") or {}
    fy, ty = val.get("fcf_yield"), val.get("treasury_10y")
    fin_table = (sub.get("financials") or {}).get("table", "general")
    if fy is not None and ty is not None and fy < ty and fin_table.startswith("general"):
        concl = str((lenses.get("buffett") or {}).get("conclusion", ""))
        if not (RATE_WORDS.search(concl) and len(re.findall(r"\d+(\.\d+)?\s*%", concl)) >= 2):
            errs.append(f"buffett:自由现金流收益率 {fy} 低于美债 {ty},结论里没写明两者的对比")

    # 禁用表述
    text = texts_of(o)
    for pat in BANNED:
        m = re.search(pat, text, re.I)
        if m:
            errs.append(f"出现禁用表述:「{m.group(0)}」")

    for m in re.finditer(SOFT_BANNED, text):
        ctx = text[max(0, m.start() - 8): m.end() + 8].replace("\n", " ")
        if not re.search(r"买入(价|成本|时)|卖出(价|时)", ctx):
            warns.append(f"出现「{m.group(0)}」,确认不是买卖建议:…{ctx}…")

    # 引号里的原话,是否来自所引卡片的 quote
    quotes = [normalize(c.get("quote") or "") for c in cited.values() if c.get("quote")]
    for q in QUOTE_RE.findall(text):
        nq = normalize(q)
        if not any(nq in cq or cq in nq for cq in quotes if cq):
            warns.append(f"引号内容在所引卡片的 quote 里找不到:「{q[:40]}」")

    return errs, warns, list(cited)


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("paths", nargs="+")
    ap.add_argument("--report", help="把结果另存为 Markdown 文件")
    args = ap.parse_args()

    cards = load_cards()
    outputs = load_outputs(args.paths)
    print(f"卡片 {len(cards)} 张(KB_VERSION {config.KB_VERSION});打分输出 {len(outputs)} 份\n")

    lines, n_err, n_warn, used = [], 0, 0, Counter()
    for fname, o in outputs:
        errs, warns, cited = check(o, cards)
        used.update(cited)
        n_err += len(errs); n_warn += len(warns)
        head = f"{o.get('ticker', '?')} {o.get('as_of', '')}({fname}):错误 {len(errs)},提醒 {len(warns)}"
        print(head)
        lines.append(f"## {head}")
        for e in errs:
            print("  ✗ " + e); lines.append(f"- ✗ {e}")
        for w in warns:
            print("  ! " + w); lines.append(f"- ! {w}")

    summary = [f"\n合计:错误 {n_err},提醒 {n_warn}",
               f"被引用过的卡片 {len(used)} 张(人工审核时优先看这些),引用最多的:"]
    summary += [f"  {cid} ×{n}  [{cards[cid]['person']}] {cards[cid]['principle'][:40]}"
                for cid, n in used.most_common(10) if cid in cards]
    print("\n".join(summary))
    if args.report:
        Path(args.report).write_text("# 打分输出检查\n\n" + "\n".join(lines + summary) + "\n", encoding="utf-8")
        used_file = Path(args.report).with_name("cited_cards.txt")
        used_file.write_text("\n".join(f"{cid}\t{n}" for cid, n in used.most_common()), encoding="utf-8")
        print(f"\n报告 → {args.report};被引用的卡片清单 → {used_file}")


if __name__ == "__main__":
    main()
