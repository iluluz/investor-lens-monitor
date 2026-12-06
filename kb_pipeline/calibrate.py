"""
校准检索阈值 CARD_DISTANCE_THRESHOLD:用一组相关和无关的查询,看最相关卡片的距离分布在哪里。

用法:
    python kb_pipeline/calibrate.py

看输出里"相关查询"的距离大多落在哪个范围、"无关查询"的距离从哪里开始,
把 config.py 里的 CARD_DISTANCE_THRESHOLD 设在两者之间。也可以在下面的列表里换成你们自己的查询。
"""

import config
from retrieve import search_cards

# (查询, 视角, 子项):和我们 8 只股票相关、知识库应该能回答的
RELEVANT = [
    ("公司营收增长很快,但市盈率处于十年最高位,现在买是否合理", "buffett", "valuation"),
    ("自由现金流收益率低于十年期国债收益率", "buffett", "valuation"),
    ("公司在搜索广告市场占绝对优势,用户转换成本低但习惯很强", "buffett", "moat"),
    ("CEO 大规模回购股票,同时发放大量股权激励", "munger", "management"),
    ("加密货币交易所的收入高度依赖币价和交易量,周期性很强", "munger", "risk"),
    ("电动车行业价格战激烈,毛利率持续下降", "duan", "moat"),
    ("芯片公司技术领先,但行业变化很快,看不清十年后的格局", "duan", "understandability"),
    ("银行的净息差收窄,不良贷款率上升", "buffett", "financials"),
    ("创始人掌握公司控制权,在元宇宙上持续巨额投入", "duan", "management"),
    ("公司负债率很高,靠借钱扩张", "munger", "financials"),
]
# 知识库不该能回答的(用来看"不相关"的距离从多少开始)
IRRELEVANT = [
    ("红烧肉怎么做才好吃", "buffett", "valuation"),
    ("明天波士顿会下雪吗", "duan", "moat"),
    ("如何提高马拉松成绩", "munger", "risk"),
    ("Python 列表推导式的写法", "buffett", "management"),
]


def run(items, label):
    print(f"\n== {label} ==")
    ds = []
    for q, lens, sub in items:
        cards = search_cards(q, lens, sub, k=1)
        if not cards:
            print(f"  (没有结果) {q}")
            continue
        d = cards[0]["distance"]
        ds.append(d)
        print(f"  {d:.3f}  [{lens}/{sub}] {q}\n         → {cards[0]['meta']['principle'][:60]}")
    return ds


rel = run(RELEVANT, "相关查询:看结果是否真的相关")
irr = run(IRRELEVANT, "无关查询")
if rel and irr:
    print(f"\n相关查询的距离:{min(rel):.3f} ~ {max(rel):.3f},中位数 {sorted(rel)[len(rel) // 2]:.3f}")
    print(f"无关查询的距离:{min(irr):.3f} ~ {max(irr):.3f}")
    print(f"当前阈值 CARD_DISTANCE_THRESHOLD = {config.CARD_DISTANCE_THRESHOLD}")
    print("建议:阈值设在相关查询的最大值和无关查询的最小值之间;两者有重叠时,偏向相关查询的最大值。")
