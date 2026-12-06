"""TEMPORARY stand-in for Jack's search_kb() until his vector DB is ready.

Same signature and chunk shape as the contract. Principles below are our own short
paraphrases, not quotes. Delete this file once src/kb/search.py exists.
"""

STUB = {
    "buffett": [
        ("B-001", "Buy businesses with a durable competitive advantage that protects high returns on capital."),
        ("B-002", "A wonderful company at a fair price beats a fair company at a wonderful price."),
        ("B-003", "Judge management by capital allocation: retained earnings should create more than a dollar of value each."),
        ("B-004", "Avoid heavy debt; financial strength lets you survive bad years."),
        ("B-005", "Stay inside your circle of competence; it is fine to pass on what you cannot understand."),
        ("B-006", "Price is what you pay, value is what you get; demand a margin of safety."),
    ],
    "munger": [
        ("M-001", "Invert: ask what would make the investment fail and avoid that."),
        ("M-002", "Over the long run a stock's return tracks the business's return on capital."),
        ("M-003", "Most ideas belong in the too-hard pile; act only on the obvious ones."),
        ("M-004", "Watch incentives; they explain behaviour better than stated intentions."),
        ("M-005", "Avoid businesses that keep needing capital just to stay in place."),
        ("M-006", "Paying a fair price for a great business is fine; a silly price is not."),
    ],
    "duan": [
        ("D-001", "Invest only in what you understand; 不懂不做."),
        ("D-002", "Look at the business model first, then culture, then price."),
        ("D-003", "Buying a stock is buying a company: value it by the cash it can earn over its life."),
        ("D-004", "Keep a stop-doing list: no leverage, no shorting, no chasing what others chase."),
        ("D-005", "Good culture means doing the right thing for users over the long run, even at short-term cost."),
        ("D-006", "Hold great businesses for the long term; most of the return comes from few decisions."),
    ],
}


def search_kb(investor: str, query: str, k: int = 6, before_date: str | None = None) -> list[dict]:
    return [{"id": cid, "investor": investor, "source_id": "stub", "date": "", "type": "principle_stub",
             "text": text} for cid, text in STUB[investor][:k]]
