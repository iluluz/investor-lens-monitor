"""lulu 打分代码(src/agents/score.py)约定的检索接口,见 docs/kb_interface_jack.md。

    from src.kb.search import search_kb, KB_VERSION
    chunks = search_kb("duan", "chip designer, very high margins, moat, management", k=6, before_date="2025-06-30")

底层是 kb_pipeline/retrieve.py 的卡片检索(向量模型 bge-m3,中英文都能查),这里只做两件事:
1. 按约定的参数调用:investor 只返回这位投资人本人的卡片;before_date 只返回发表日期早于该日的卡片;
2. 把卡片转成约定的字段:id、investor、source_id、date、type、url、text。

id 用卡片的 card_id(bf- 巴菲特、mg- 芒格、dy- 段永平),由卡片内容哈希得到,重建索引不变,
可以直接在 knowledge_base/cards/*.yaml 里查到,也能用 kb_pipeline/check_outputs.py 检查。
本地需要先建好卡片库:python kb_pipeline/build_cards_index.py。
"""

from __future__ import annotations

from datetime import date, timedelta

from src.kb import KB_VERSION  # noqa: F401  score.py 用它区分哪一版知识库打的分
from src.kb import search_kb as _search_cards

PERSON = {"buffett": "巴菲特", "munger": "芒格", "duan": "段永平"}


def _day_before(d: str) -> str:
    """约定是只返回 date < before_date;底层过滤是 <=,所以往前挪一天。"""
    return (date.fromisoformat(str(d)[:10]) - timedelta(days=1)).isoformat()


def _type(source: str) -> str:
    s = source or ""
    if "致股东的信" in s or "letter" in s.lower():
        return "letter"
    if "股东大会" in s or "meeting" in s.lower() or "Best of Charlie Munger" in s:
        return "transcript"
    if "问答" in s or "访谈" in s or "采访" in s or "interview" in s.lower():
        return "interview"
    if "雪球" in s or "博客" in s or "微博" in s:
        return "post"
    return "book"


def _text(c: dict) -> str:
    parts = [c["principle"], c["explanation"]]
    if c.get("quote"):
        parts.append(f"原话:{c['quote']}")
    parts.append(f"出处:{c['source']}")
    return "\n".join(p for p in parts if p)


def search_kb(investor: str, query: str, k: int = 6, before_date: str | None = None) -> list[dict]:
    """返回 k 张这位投资人本人的原则卡片,按相关度从高到低排。同样的输入总是返回同样的结果。"""
    if investor not in PERSON:
        raise ValueError(f"investor 必须是 {list(PERSON)} 之一,收到 {investor!r}")
    rows = _search_cards(query, lens=investor, k=k,
                         before_date=_day_before(before_date) if before_date else None)
    rows = [r for r in rows if r["person"] == PERSON[investor]][:k]   # 只要本人的,不用其他人标了这个视角的卡片
    return [{
        "id": r["card_id"],
        "investor": investor,
        "source_id": r["source"],
        "date": r["date"],
        "type": _type(r["source"]),
        "url": r.get("url", ""),
        "text": _text(r),
        "applies_to": r["applies_to"],
        "distance": r["distance"],
    } for r in rows]
