"""TEMPORARY principle cards in Jack's card format (value_lens.md section 8) until his KB exists.

Our own short paraphrases of well-known public principles: no quotes (quote is empty on purpose,
the skill forbids invented quotations), source left to the real KB. Same call shape the real
retrieval should offer: filter by applies_to (the subscore), then rank by relevance.
"""
KB_VERSION = "stub-cards"

_C = [  # (card_id, person, principle, explanation, applies_to, when_to_use)
    ("buffett-s01", "buffett", "Durable competitive advantage",
     "Look for a business whose economic moat protects high returns on capital for many years.",
     ["moat"], "judging whether margins and market position can last"),
    ("buffett-s02", "buffett", "Pricing power",
     "The best test of a business is whether it can raise prices without losing customers.",
     ["moat"], "commodity-like products, price competition"),
    ("buffett-s03", "buffett", "Capital allocation is management's key job",
     "Each retained dollar should create at least a dollar of market value; buybacks only below intrinsic value.",
     ["management"], "buybacks, acquisitions, dividend policy"),
    ("buffett-s04", "buffett", "Candor",
     "Managers who report mistakes plainly deserve more trust than those who always explain them away.",
     ["management"], "restatements, write-offs, changing targets"),
    ("buffett-s05", "buffett", "Avoid permanent loss of capital",
     "Rule one is not to lose money: heavy debt and fragile funding can turn a bad year into a permanent loss.",
     ["risk"], "leverage, funding risk, single points of failure"),
    ("buffett-s06", "buffett", "Circle of competence",
     "Know the edges of what you understand; it is fine to pass on what you cannot evaluate.",
     ["understandability"], "complex or fast-changing businesses"),
    ("buffett-s07", "buffett", "Margin of safety",
     "Price is what you pay, value is what you get; buy only when price is well below a conservative value.",
     ["valuation"], "explaining the valuation score"),
    ("munger-s01", "munger", "Great business at a fair price",
     "A great business at a fair price beats a fair business at a great price; returns track return on capital over time.",
     ["moat", "valuation"], "high-quality businesses at full prices"),
    ("munger-s02", "munger", "Incentives drive behaviour",
     "Show me the incentive and I will show you the outcome: pay schemes explain conduct better than stated intentions.",
     ["management", "risk"], "compensation, sales practices, misaligned incentives"),
    ("munger-s03", "munger", "Invert",
     "Ask first how the investment could fail, and avoid those paths.",
     ["risk"], "listing failure paths"),
    ("munger-s04", "munger", "Too-hard pile",
     "Most ideas belong in the too-hard pile; act only where the outcome is reasonably clear.",
     ["understandability"], "technology or regulatory outcomes that cannot be judged"),
    ("munger-s05", "munger", "Capital-hungry businesses",
     "Avoid businesses that must keep investing heavily just to stand still.",
     ["moat", "risk"], "heavy capex, commodity cycles"),
    ("duan-s01", "duan", "Business model first",
     "Look at the business model first, then culture, then price; a good model earns cash without constant new capital.",
     ["moat"], "judging the source of profits"),
    ("duan-s02", "duan", "Benfen (本分, doing the right thing)",
     "A company should do the right thing for users over the long run, even at short-term cost.",
     ["management"], "culture, user-first behaviour, short-termism"),
    ("duan-s03", "duan", "Stop-doing list",
     "Keep a list of things not to do: no leverage, no chasing what others chase.",
     ["risk", "management"], "leverage, empire building, fads"),
    ("duan-s04", "duan", "Do not invest in what you do not understand (不懂不做)",
     "Invest only where you can explain how the company makes money and roughly what it looks like in ten years.",
     ["understandability"], "complex businesses, uncertain technology"),
    ("duan-s05", "duan", "Buying a stock is buying a company",
     "Value a company by the cash it can earn over its life, not by the share price trend.",
     ["valuation", "understandability"], "explaining valuation; price-driven narratives"),
]
CARDS = [{"card_id": c, "person": p, "principle": pr, "explanation": ex, "applies_to": ap, "when_to_use": w,
          "source": "stub paraphrase (real source from the knowledge base)", "quote": "", "date": ""}
         for c, p, pr, ex, ap, w in _C]


def search_cards(subscore: str, query: str = "", k: int = 3, person: str | None = None,
                 before_date: str | None = None) -> list[dict]:
    """Cards whose applies_to contains subscore (optionally one person), best first. The stub has no
    ranking: it returns them in file order. before_date: cards dated after it are excluded."""
    out = [c for c in CARDS if subscore in c["applies_to"] and (person is None or c["person"] == person)
           and (not before_date or not c["date"] or c["date"] <= before_date)]
    return out[:k]


def search_kb(query: str, applies_to: str | None = None, lens: str | None = None, k: int = 3,
              per_person: int = 0, before_date: str | None = None) -> list[dict]:
    """Jack's src.kb.search_kb call shape (fallback when his card index is not built)."""
    if per_person:
        return [c for p in ("buffett", "munger", "duan")
                for c in search_cards(applies_to, query, k=per_person, person=p, before_date=before_date)]
    return search_cards(applies_to, query, k=k, person=lens, before_date=before_date)
