"""
第 5 步:检索。先查卡片,必要时再查原文。可以直接被 skill 的调用代码 import。

命令行试用:
    python retrieve.py "这家公司业务很好,但市盈率处于十年最高,现在买是否合理" --lens buffett --sub valuation
    python retrieve.py "管理层多次在高位回购股票" --lens munger --sub management --show-raw
"""

from __future__ import annotations

import argparse

import config

_client = None
_cols = {}


def _col(name):
    global _client
    if _client is None:
        _client = config.get_client()
    if name not in _cols:
        _cols[name] = _client.get_collection(name, embedding_function=config.get_embedding_function())
    return _cols[name]


def raw_available() -> bool:
    """本地有没有原文向量库。没有时只用卡片层,检索照常工作,只是不能转查原文。"""
    try:
        _col(config.RAW_COLLECTION)
        return True
    except Exception:
        return False


def _rows(r):
    return [
        {"id": i, "text": d, "meta": m, "distance": round(dist, 3)}
        for i, d, m, dist in zip(r["ids"][0], r["documents"][0], r["metadatas"][0], r["distances"][0])
    ]


LENS_PERSON = {"buffett": "巴菲特", "munger": "芒格", "duan": "段永平"}


def _where(conds):
    return conds[0] if len(conds) == 1 else ({"$and": conds} if conds else None)


def _date_cond(before_date):
    """before_date='2026-09-30' → 只要发表日期不晚于这一天的。"""
    if not before_date:
        return []
    from dates import to_int
    return [{"date_int": {"$lte": to_int(str(before_date))}}]


def _person_cap_cond():
    """团队规则:config.PERSON_MAX_DATE 里的人物,只用截止日期之前发表的内容。"""
    from dates import to_int
    return [{"$or": [{"person": {"$ne": p}}, {"date_int": {"$lte": to_int(d)}}]}
            for p, d in config.PERSON_MAX_DATE.items()]


def search_cards(query: str, lens: str | None = None, subscore: str | None = None, k: int = 3,
                 before_date: str | None = None):
    """查卡片。指定视角时,先查这个人自己的卡片;不够 k 张,再用其他人标了这个视角的卡片补足
    (比如巴菲特视角会用到格雷厄姆的卡片)。before_date 用于历史回测,排除之后才发表的卡片。"""
    col = _col(config.CARDS_COLLECTION)
    base = ([{f"sub_{subscore}": True}] if subscore else []) + _date_cond(before_date) + _person_cap_cond()
    if not lens:
        return _rows(col.query(query_texts=[query], n_results=k, where=_where(base)))
    person = LENS_PERSON[lens]
    own = _rows(col.query(query_texts=[query], n_results=k, where=_where([{"person": person}] + base)))
    if len(own) >= k:
        return own
    others = _rows(col.query(query_texts=[query], n_results=k - len(own),
                             where=_where([{f"lens_{lens}": True}, {"person": {"$ne": person}}] + base)))
    return own + others


def search_kb(query: str, applies_to: str | None = None, lens: str | None = None, k: int = 3,
              per_person: int = 0, before_date: str | None = None) -> list[dict]:
    """给打分程序用的统一接口。返回卡片列表,每张是一个普通的 dict。

    query       用分析语言描述公司的情况,比如"毛利率连续下滑,竞争对手在降价"
    applies_to  子项:moat / management / financials / valuation / risk / understandability
    lens        只要某个视角的卡片:buffett / munger / duan(先查本人,不够再用其他人标了这个视角的)
    k           返回几张(per_person=0 时)
    per_person  >0 时,巴菲特、芒格、段永平各返回这么多张,保证三个视角都有可引用的卡片。
                打分时建议 per_person=1:每个子项 3 张,一人一张
    before_date 历史回测时传打分日期(YYYY-MM-DD),只返回在这之前已经发表的卡片

    每张卡片的字段:card_id、person、principle、explanation、when_to_use、source、quote、
    date、support(在几份资料中出现)、applies_to、distance(越小越相关)、kb_version
    """
    if per_person:
        rows = []
        for lens_name in config.LENSES:
            rows += search_cards(query, lens_name, applies_to, per_person, before_date)[:per_person]
    else:
        rows = search_cards(query, lens, applies_to, k, before_date)
    out = []
    for r in rows:
        m = r["meta"]
        out.append({
            "card_id": r["id"],
            "person": m.get("person", ""),
            "principle": m.get("principle", ""),
            "explanation": m.get("explanation", ""),
            "when_to_use": m.get("when_to_use", ""),
            "source": m.get("source", ""),
            "quote": m.get("quote", ""),
            "date": m.get("date", ""),
            "url": m.get("url", ""),
            "support": m.get("support", ""),
            "applies_to": [s for s in m.get("applies_to", "").split(",") if s],
            "distance": r["distance"],
            "kb_version": config.KB_VERSION,
        })
    return out


def search_raw(query: str, person: str | None = None, k: int = 3, primary_only: bool = True,
               before_date: str | None = None):
    """查原文。按 before_date 过滤之前,需要先运行 add_dates.py --raw 给原文块加上日期。"""
    conds = _date_cond(before_date) + _person_cap_cond()
    if person:
        conds.append({"person": person})
    if primary_only:
        conds.append({"source_type": "primary"})
    return _rows(_col(config.RAW_COLLECTION).query(query_texts=[query], n_results=k, where=_where(conds)))


def source_passage(card: dict, k: int = 1):
    """从卡片跳到原文:在同一份资料、同一页附近找与卡片最接近的原文块,用于核对原话。"""
    m = card["meta"]
    if not m.get("source_doc") or not raw_available():
        return []
    conds = [{"doc_id": m["source_doc"]}]
    if m.get("page", -1) >= 0:
        conds += [{"page_start": {"$lte": m["page"] + 3}}, {"page_end": {"$gte": m["page"]}}]
    where = conds[0] if len(conds) == 1 else {"$and": conds}
    query = m.get("quote") or card["text"]
    return _rows(_col(config.RAW_COLLECTION).query(query_texts=[query], n_results=k, where=where))


def retrieve_for_subscore(query: str, lens: str, subscore: str, k: int = 3,
                          threshold: float = config.CARD_DISTANCE_THRESHOLD, before_date: str | None = None):
    """skill 打分时调用:先查卡片;最相关的卡片都不够接近时,再到该人物的原文里查。"""
    cards = search_cards(query, lens, subscore, k, before_date)
    result = {"cards": cards, "raw": [], "fallback": False}
    if not cards or cards[0]["distance"] > threshold:
        result["fallback"] = True
        if raw_available():
            result["raw"] = search_raw(query, person=LENS_PERSON.get(lens), k=k, before_date=before_date)
        else:
            result["raw_unavailable"] = True   # 本地没有原文库,只返回卡片
    return result


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--lens", choices=config.LENSES)
    ap.add_argument("--sub", choices=config.SUBSCORES)
    ap.add_argument("-k", type=int, default=3)
    ap.add_argument("--show-raw", action="store_true", help="同时显示每张卡片对应的原文段落")
    ap.add_argument("--before", help="只用这一天之前发表的内容,格式 YYYY-MM-DD(历史回测)")
    args = ap.parse_args()

    if args.lens and args.sub:
        res = retrieve_for_subscore(args.query, args.lens, args.sub, args.k, before_date=args.before)
        cards, raw = res["cards"], res["raw"]
        if res["fallback"]:
            print(f"(最相关卡片的距离超过 {config.CARD_DISTANCE_THRESHOLD},已转查原文)")
    else:
        cards, raw = search_cards(args.query, args.lens, args.sub, args.k, args.before), []

    print("\n== 卡片 ==")
    for c in cards:
        support = f",{c['meta']['support']}" if c['meta'].get('support') else ""
        support += f",日期 {c['meta']['date']}" if c['meta'].get('date') else ""
        print(f"{c['id']}  [{c['meta']['person']}]  距离 {c['distance']}  {c['meta']['principle']}\n    出处:{c['meta']['source']}{support}")
        if args.show_raw:
            for p in source_passage(c):
                page = f",第 {p['meta']['page_start']} 页" if p['meta']['page_start'] >= 0 else ""
                print(f"    原文({p['meta']['title']}{page}):{p['text'][:150]}…")
    if raw:
        print("\n== 原文 ==")
        for r in raw:
            print(f"{r['id']}  距离 {r['distance']}  {r['meta']['title']}\n    {r['text'][:150]}…")


if __name__ == "__main__":
    main()
