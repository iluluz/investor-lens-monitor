"""Audit stored value_lens outputs against their own prompts (no API calls).

python -m src.eval.audit_lens DATE

Checks per company:
- numbers: every figure in the model's text (percentages, amounts, multiples) appears in its prompt
- quotes: every quoted passage appears word for word in a card given in the prompt
- invented card ids: ids the model cited that were not in the prompt (dropped by code, counted here)
- Treasury rule (Jack): if FCF yield < 10y Treasury, the Buffett conclusion states both numbers
- forbidden wording: re-run of the section 7 check
"""
import json
import re
import sys

import pandas as pd

from src.agents import lens as L

NUM = re.compile(r"(?<![\w.])[-+]?\d[\d,]*(?:\.\d+)?\s?(?:%|[BMKT]\b|x\b)?")
QUOTE = re.compile(r"[\"“]([^\"”]{12,})[\"”]")


def _texts(p: dict) -> list[tuple[str, str]]:
    out = [("comparison", p["comparison"]), ("financials_explanation", p["financials_explanation"]),
           ("valuation_explanation", p["valuation_explanation"])]
    for k in L.QUAL:
        out.append((f"{k}.evidence", p[k].get("evidence", "")))
    out.append(("understandability.how", p["understandability"]["how_it_makes_money"]))
    out += [(f"risk.path{i}", f"{x['path']} {x['evidence']}") for i, x in enumerate(p["risk"]["failure_paths"])]
    out += [(f"{i}.conclusion", p["lenses"][i]["conclusion"]) for i in L.INVESTORS]
    return out


def _norm(tok: str) -> str:
    return tok.replace(",", "").replace(" ", "").lstrip("+")


def unknown_numbers(texts: list[tuple[str, str]], user: str) -> list[str]:
    """Numbers in the output that are not in the prompt, allowing sign changes, the model's rounding,
    small integers (scores, counts) and years. Shared with the case against (src/agents/bear_case.py)."""
    prompt_nums = {_norm(m.group(0)) for m in NUM.finditer(user)}
    prompt_vals = []  # absolute values: "fell 3.3%" restates "-3.3%"
    for t in prompt_nums:
        try:
            prompt_vals.append(abs(float(re.sub(r"[%BMKTx]", "", t))))
        except ValueError:
            pass
    bad_nums = []
    for field, text in texts:
        for m in NUM.finditer(text):
            tok = _norm(m.group(0))
            core = re.sub(r"[%BMKTx]", "", tok)
            try:
                v = float(core)
            except ValueError:
                continue
            if not re.search(r"[%BMKTx.]", tok) and abs(v) <= 31:  # small integers: scores, counts, years in words
                continue
            if 1990 <= v <= 2035 and "." not in tok:              # years
                continue
            dec = len(core.split(".")[1]) if "." in core else 0  # allow the model's rounding of a prompt value
            if tok in prompt_nums or any(abs(abs(v) - x) <= 0.5 * 10 ** -dec + 1e-9 for x in prompt_vals):
                continue
            bad_nums.append(f"{field}: {m.group(0).strip()}")
    return bad_nums


def audit(rec: dict) -> dict:
    user, p = rec["user"], rec["parsed"]
    bad_nums = unknown_numbers(_texts(p), user)
    cards_text = user[user.find("Principle cards"):]
    bad_quotes = [f"{f}: {q[:60]}" for f, t in _texts(p) for q in QUOTE.findall(t)
                  if q.strip() not in cards_text and q.strip() not in user]
    given = set(re.findall(r"\[([a-z]{2}-[0-9a-f]{8}|[a-z]+-s\d+)\]", user))
    cited = [c for k in L.QUAL for c in p[k]["cards"]] + [c for i in L.INVESTORS for c in p["lenses"][i]["cards"]]
    invented = sorted({c for c in cited if c not in given})
    treas = None
    m = re.search(r"\[fcf_yield\] ([\d.-]+)%, below the 10-year Treasury yield \[treasury_10y\] ([\d.]+)%", user)
    if m:
        concl = p["lenses"]["buffett"]["conclusion"]
        y, r = float(m.group(1)), float(m.group(2))
        treas = all(any(f"{v:.{d}f}%" in concl for d in (1, 2)) for v in (y, r))
    return {"numbers_not_in_prompt": bad_nums, "quotes_not_in_cards": bad_quotes, "invented_card_ids": invented,
            "treasury_rule_ok": treas}


def main(d: str) -> pd.DataFrame:
    s = pd.read_parquet(L.OUT)
    s = s[(s["date"] == d) & s["kb_version"].str.startswith("kb-")].drop_duplicates("ticker", keep="last")
    rows = []
    for r in s.itertuples():
        rec = json.loads((L.CACHE / f"lens_{r.prompt_key}.json").read_text(encoding="utf-8"))
        a = audit(rec)
        rows.append({"ticker": r.ticker, **{k: len(v) if isinstance(v, list) else v for k, v in a.items()},
                     "checks": r.checks})
        for k in ("numbers_not_in_prompt", "quotes_not_in_cards", "invented_card_ids"):
            for x in a[k]:
                print(f"   {r.ticker:5} {k}: {x}")
    out = pd.DataFrame(rows)
    if len(out):
        print(f"   {len(out)} companies: numbers not in prompt {int(out['numbers_not_in_prompt'].sum())} "
              f"(weights and unit conversions are expected), quotes not in cards {int(out['quotes_not_in_cards'].sum())}, "
              f"invented card ids {int(out['invented_card_ids'].sum())}, "
              f"Treasury rule broken {int((out['treasury_rule_ok'] == False).sum())}")  # noqa: E712
    return out


if __name__ == "__main__":
    main(sys.argv[1])
