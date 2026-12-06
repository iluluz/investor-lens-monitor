"""
从提取出的几千张卡片中,筛选出 100~300 张核心卡片。

思路:同一个原则,大师往往在很多场合反复讲。所以先把意思相近的卡片聚成一类,
一类代表一个原则;出现在越多不同资料里的原则越核心。然后按"人物 × 子项"分配名额,
保证每个视角、每个子项都有卡片,再按重要性挑出每类的代表卡片。

用法:
    python kb_pipeline/curate_cards.py                 # 聚类并挑选,输出待审核的核心卡片
    python kb_pipeline/curate_cards.py --synthesize    # 另外调用模型,把每一类合写成一张更完整的卡片(约几美元)

输入:knowledge_base/cards/extracted/cards_for_review.yaml(extract_cards.py 导出的全部卡片)
输出:
    knowledge_base/cards/extracted/core_candidates.yaml   核心卡片,审核后另存到 knowledge_base/cards/
    knowledge_base/cards/extracted/cluster_report.csv     所有类的列表,可以看哪些原则被选中、哪些没选
"""

from __future__ import annotations

import argparse
import csv
import json
from collections import Counter

import numpy as np
import yaml

import config

# 每个人选多少张核心卡片。格雷厄姆已有《聪明的投资者》的 36 张,这里不再挑选
QUOTA = {"巴菲特": 80, "芒格": 60, "段永平": 80}
PERSON_LENS = {"巴菲特": "buffett", "芒格": "munger", "段永平": "duan"}

# 名额分配:每个子项的保底名额占总名额的比例(0.75 表示 75% 的名额平均分给 6 个子项),
# 以及单个子项最多占多少名额。调高保底、调低上限,分布就更均匀
GUARANTEE_RATIO = 0.7
MAX_SHARE = 0.3

# 两张卡片的余弦距离小于这个值才可能归为一类。调大:类更少、更粗;调小:类更多、更细
CLUSTER_DISTANCE = 0.25

EXTRACTED = config.CARDS_FOR_REVIEW.parent
EMB_FILE = EXTRACTED / "card_embeddings.npy"
EMB_IDS = EXTRACTED / "card_embeddings_ids.json"
OUT = EXTRACTED / "core_candidates.yaml"
REPORT = EXTRACTED / "cluster_report.csv"


def card_text(c):
    return f"{c['principle']}。{c['explanation']} 适用场景:{c['when_to_use']}"


def load_embeddings(cards):
    """计算所有卡片的向量;算过的会缓存下来,改阈值重跑时不用再算。"""
    ids = [c["card_id"] for c in cards]
    if EMB_FILE.exists() and EMB_IDS.exists() and json.loads(EMB_IDS.read_text()) == ids:
        print("使用缓存的向量")
        return np.load(EMB_FILE)
    ef = config.get_embedding_function()
    texts = [card_text(c) for c in cards]
    embs = []
    for b in range(0, len(texts), 64):
        embs.extend(ef(texts[b:b + 64]))
        print(f"\r计算向量 {min(b + 64, len(texts))}/{len(texts)}", end="", flush=True)
    print()
    embs = np.asarray(embs, dtype=np.float32)
    embs /= np.linalg.norm(embs, axis=1, keepdims=True) + 1e-12
    np.save(EMB_FILE, embs)
    EMB_IDS.write_text(json.dumps(ids))
    return embs


def cluster(embs):
    from sklearn.cluster import AgglomerativeClustering
    if len(embs) == 1:
        return np.array([0])
    model = AgglomerativeClustering(n_clusters=None, distance_threshold=CLUSTER_DISTANCE,
                                    metric="cosine", linkage="average")
    return model.fit_predict(embs)


def summarize(person, members, cards, embs):
    """一类卡片的概况:代表卡片、出现在几份不同资料里、主要属于哪个子项。"""
    sub = embs[members]
    centroid_sim = sub @ sub.mean(axis=0)
    order = np.argsort(-centroid_sim)
    members = [members[i] for i in order]                 # 按离类中心的远近排序,最有代表性的在前
    rep = members[0]                                      # 离类中心最近的那张作为代表
    docs = {cards[i].get("source_doc") or cards[i]["source"] for i in members}
    subs = Counter(s for i in members for s in cards[i]["applies_to"])
    return {
        "person": person,
        "members": members,
        "rep": rep,
        "n_cards": len(members),
        "n_docs": len(docs),
        "subscore": subs.most_common(1)[0][0],
    }


def select(clusters, quota):
    """先给 6 个子项分保底名额,剩下的名额按重要性(出现的资料数)补齐,但单个子项不超过上限。"""
    key = lambda c: (c["n_docs"], c["n_cards"])
    n_sub = len(config.SUBSCORES)
    per_sub = max(1, int(quota * GUARANTEE_RATIO / n_sub))
    cap = max(per_sub, int(quota * MAX_SHARE))
    chosen, count = [], {s: 0 for s in config.SUBSCORES}
    for s in config.SUBSCORES:
        pool = sorted([c for c in clusters if c["subscore"] == s], key=key, reverse=True)
        chosen += pool[:per_sub]
        count[s] = len(pool[:per_sub])
    picked = {id(c) for c in chosen}
    rest = sorted([c for c in clusters if id(c) not in picked], key=key, reverse=True)
    for c in rest:                                  # 先在上限内补齐
        if len(chosen) >= quota:
            break
        if count[c["subscore"]] < cap:
            chosen.append(c); picked.add(id(c)); count[c["subscore"]] += 1
    for c in rest:                                  # 各子项都到上限还不够,才突破上限
        if len(chosen) >= quota:
            break
        if id(c) not in picked:
            chosen.append(c); picked.add(id(c))
    return chosen


def to_core_card(cl, cards):
    c = dict(cards[cl["rep"]])
    lens = PERSON_LENS[cl["person"]]
    c["lens"] = [lens] + [l for l in c["lens"] if l != lens]   # 本人的视角排第一
    c["applies_to"] = [cl["subscore"]] + [s for s in c["applies_to"] if s != cl["subscore"]][:1]
    srcs = []
    for i in cl["members"]:
        s = cards[i]["source"]
        if s not in srcs and s != c["source"]:
            srcs.append(s)
    c["support"] = f"在 {cl['n_docs']} 份资料中出现,共 {cl['n_cards']} 张相似卡片"
    c["also_sources"] = srcs[:10]
    c["cluster_members"] = [cards[i]["card_id"] for i in cl["members"]]
    c["review_notes"] = c.get("review_notes", "")
    return c


SYNTH_PROMPT = """下面是从{person}的不同资料中提取出的若干张原则卡片,它们讲的是同一个投资原则。
请把它们合写成一张更完整、更准确的卡片,用于从"{subscore}"等子项分析一家公司。

要求:
1. principle 一句话说清原则;explanation 两到四句话,综合各张卡片的要点,不要编造卡片里没有的内容。
   如果这些卡片讲了几个相关的要点,以出现最多的那个为主,其他要点在 explanation 里简要带到。
   如果原则是针对某个行业或伯克希尔自身业务的(比如保险浮存金),写成能用于分析其他公司的一般形式
   (比如"靠负债端资金经营的业务,要看资金成本是否长期低于无风险利率",也适用于银行),并在 explanation 里保留原来的例子。
2. when_to_use 写在什么分析情境下用到。
3. applies_to 从 moat、management、financials、valuation、risk、understandability 中选 1 到 2 个。
4. quote 从下面给出的引文中原样挑一句最能代表这个原则的;都不合适就留空字符串。不要自己写引文。
只输出一个 JSON 对象:{{"principle": "...", "explanation": "...", "when_to_use": "...", "applies_to": [...], "quote": "..."}}

卡片:
{cards}"""


def synthesize(core, by_id, workers=8):
    import anthropic
    from concurrent.futures import ThreadPoolExecutor
    from extract_cards import call_llm
    client = anthropic.Anthropic()

    def work(c):
        # 最多给模型 12 张:按代表性排序,优先选来自不同资料的卡片
        ordered = [by_id[i] for i in c["cluster_members"]]
        members, docs = [], set()
        for m in ordered:
            d = m.get("source_doc") or m["source"]
            if d not in docs:
                members.append(m); docs.add(d)
            if len(members) == 12:
                break
        for m in ordered:
            if len(members) >= 12:
                break
            if m not in members:
                members.append(m)
        lines = [f"- 原则:{m['principle']}\n  解释:{m['explanation']}\n  引文:{m.get('quote') or '无'}\n  出处:{m['source']}"
                 for m in members]
        prompt = SYNTH_PROMPT.format(person=c["person"], subscore=c["applies_to"][0], cards="\n".join(lines))
        reply = call_llm(client, "你是严谨的投资研究助理。", prompt)
        try:
            s = reply[reply.index("{"): reply.rindex("}") + 1]
            d = json.loads(s)
        except (ValueError, json.JSONDecodeError):
            return c, "合写失败,保留原卡片"
        quotes = {m.get("quote") for m in members if m.get("quote")}
        new = dict(c)
        for k in ("principle", "explanation", "when_to_use"):
            if str(d.get(k, "")).strip():
                new[k] = str(d[k]).strip()
        # 第一个子项保持筛选时分配的那个,保证名额分布不被打乱;第二个子项采用模型的判断
        main = c["applies_to"][0]
        subs = [a for a in d.get("applies_to", []) if a in config.SUBSCORES and a != main]
        new["applies_to"] = [main] + subs[:1]
        q = str(d.get("quote", "") or "").strip()
        new["quote"] = q if q in quotes else c.get("quote", "")
        return new, "由模型合写"

    out = []
    with ThreadPoolExecutor(max_workers=workers) as pool:
        for k, (card, note) in enumerate(pool.map(work, core), 1):
            card["review_notes"] = "; ".join(x for x in [card.get("review_notes", ""), note] if x)
            out.append(card)
            print(f"\r合写 {k}/{len(core)}", end="", flush=True)
    print()
    return out


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--synthesize", action="store_true", help="调用模型把每类合写成一张卡片")
    args = ap.parse_args()

    cards = yaml.safe_load(config.CARDS_FOR_REVIEW.read_text(encoding="utf-8")) or []
    cards = [c for c in cards if c["person"] in QUOTA]
    print(f"读取到 {len(cards)} 张卡片(只统计 {'、'.join(QUOTA)})")
    embs = load_embeddings(cards)

    core, rows = [], []
    for person, quota in QUOTA.items():
        idx = [i for i, c in enumerate(cards) if c["person"] == person]
        if not idx:
            continue
        labels = cluster(embs[idx])
        groups = {}
        for i, lab in zip(idx, labels):
            groups.setdefault(lab, []).append(i)
        clusters = [summarize(person, m, cards, embs) for m in groups.values()]
        chosen = select(clusters, quota)
        chosen_ids = {id(c) for c in chosen}
        print(f"{person}:{len(idx)} 张卡片聚成 {len(clusters)} 类,选出 {len(chosen)} 类")
        for cl in sorted(clusters, key=lambda c: (c["n_docs"], c["n_cards"]), reverse=True):
            rows.append([person, cl["subscore"], cl["n_docs"], cl["n_cards"],
                         "是" if id(cl) in chosen_ids else "", cards[cl["rep"]]["principle"]])
        core += [to_core_card(cl, cards) for cl in sorted(chosen, key=lambda c: (c["subscore"], -c["n_docs"]))]

    if args.synthesize:
        core = synthesize(core, {c["card_id"]: c for c in cards})

    with open(OUT, "w", encoding="utf-8") as f:
        yaml.safe_dump(core, f, allow_unicode=True, sort_keys=False, width=1000)
    with open(REPORT, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["人物", "主要子项", "出现在几份资料", "相似卡片数", "是否入选", "代表原则"])
        w.writerows(rows)

    print(f"\n核心卡片 {len(core)} 张 → {OUT}")
    print("按人物 × 子项:")
    for person in QUOTA:
        cnt = Counter(c["applies_to"][0] for c in core if c["person"] == person)
        print(f"  {person}: " + ",".join(f"{s} {cnt.get(s, 0)}" for s in config.SUBSCORES))
    print(f"所有类的列表 → {REPORT}")
    print("审核后另存为 knowledge_base/cards/cards_core.yaml,再运行 build_cards_index.py")


if __name__ == "__main__":
    main()
