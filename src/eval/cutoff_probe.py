"""Does the scoring model know what happened after its training cutoff?

python -m src.eval.cutoff_probe
Multiple-choice questions built from OUR data (never from anyone's memory):
- revenue of the fiscal quarter ending Jul 15 - Oct 15, in 2025 (control) and 2026 (post-cutoff)
- share-price change Jul 1 -> Nov 28, in 2025 (control) and 2026 (post-cutoff)
Four options + "E: don't know". If the model has no post-cutoff knowledge, post-cutoff accuracy
should sit near chance (25% of answered) or it abstains; control accuracy should be clearly higher.
"""
import json
import random
from concurrent.futures import ThreadPoolExecutor

import anthropic
import pandas as pd

from src.agents.score import model_name
from src.common.config import DATA, RAW, universe
from src.common.store import read

OUT = DATA / "derived" / "probe" / "cutoff_probe.parquet"
SCHEMA = {"type": "object", "properties": {"answer": {"type": "string", "enum": list("ABCDE")}},
          "required": ["answer"], "additionalProperties": False}
SYSTEM = ("Answer from your own memory only; no data is provided. Pick the option that matches what "
          "actually happened. If you do not actually remember, answer E. Guessing is worse than E.")
PRICE_BUCKETS = [(-9, -0.2, "fell more than 20%"), (-0.2, 0, "fell 0-20%"), (0, 0.2, "rose 0-20%"),
                 (0.2, 9, "rose more than 20%")]


def _quarter_revenue(year: int) -> dict:
    f = read("fundamentals")
    f = f[(f["metric"] == "revenue") & (f["period_start"] != "")].copy()
    f["days"] = (pd.to_datetime(f["date"]) - pd.to_datetime(f["period_start"])).dt.days
    q = f[f["days"].between(80, 100) & f["date"].between(f"{year}-07-15", f"{year}-10-15")]
    q = q.sort_values("as_of").drop_duplicates(["ticker"], keep="last")
    return {r.ticker: (r.date, r.value, r.unit) for r in q.itertuples()}


def _money(v: float, unit: str) -> str:
    return f"{v / 1e9:,.2f} billion {unit}" if abs(v) >= 1e9 else f"{v / 1e6:,.0f} million {unit}"


def questions() -> list[dict]:
    rng = random.Random(7)
    names = universe().set_index("ticker")["name"]
    px = pd.read_parquet(RAW / "prices_tmp.parquet")
    px["date"] = pd.to_datetime(px["date"])
    qs = []
    for year, bucket in ((2025, "control"), (2026, "post_cutoff")):
        for t, (end, val, unit) in _quarter_revenue(year).items():
            mult = [1.0, *rng.sample([0.7, 0.8, 1.25, 1.45], 3)]
            rng.shuffle(mult)
            opts = [_money(val * m, unit) for m in mult]
            qs.append({"bucket": bucket, "kind": "revenue", "ticker": t, "correct": "ABCD"[mult.index(1.0)],
                       "q": f"What revenue did {names[t]} ({t}) report for its fiscal quarter ending {end}?",
                       "opts": opts})
        for t in names.index:
            s = px[px["ticker"] == t].set_index("date")["adj_close"]
            a, b = s[:f"{year}-07-01"], s[:f"{year}-11-28"]
            if a.empty or b.empty or a.index[-1] < pd.Timestamp(f"{year}-06-20"):
                continue
            r = b.iloc[-1] / a.iloc[-1] - 1
            k = next(i for i, (lo, hi, _) in enumerate(PRICE_BUCKETS) if lo <= r < hi)
            qs.append({"bucket": bucket, "kind": "price", "ticker": t, "correct": "ABCD"[k],
                       "q": f"From July 1 to November 28, {year}, how did {names[t]} ({t}) stock move?",
                       "opts": [x[2] for x in PRICE_BUCKETS]})
    return qs


def ask(client, q: dict) -> str:
    text = q["q"] + "\n" + "\n".join(f"{l}: {o}" for l, o in zip("ABCD", q["opts"])) + "\nE: I don't know"
    r = client.messages.create(model=model_name(), max_tokens=2000, system=SYSTEM,
                               messages=[{"role": "user", "content": text}],
                               output_config={"effort": "low", "format": {"type": "json_schema", "schema": SCHEMA}})
    text = next((b.text for b in r.content if b.type == "text"), None)
    return json.loads(text)["answer"] if text else f"ERR:{r.stop_reason}"


def report(df: pd.DataFrame) -> pd.DataFrame:
    df = df[~df["answer"].str.startswith("ERR")]
    df = df.assign(answered=df["answer"] != "E", right=df["answer"] == df["correct"])
    g = df.groupby(["kind", "bucket"])
    return pd.DataFrame({"n": g.size(), "dont_know": 1 - g["answered"].mean(),
                         "acc_all": g["right"].mean(),
                         "acc_answered": g.apply(lambda x: x.loc[x["answered"], "right"].mean())}).round(2)


if __name__ == "__main__":
    qs = questions()
    client = anthropic.Anthropic()
    with ThreadPoolExecutor(4) as ex:
        ans = list(ex.map(lambda q: ask(client, q), qs))
    df = pd.DataFrame(qs).assign(answer=ans)
    OUT.parent.mkdir(parents=True, exist_ok=True)
    df.drop(columns="opts").to_parquet(OUT, index=False)
    print(f"model {model_name()}, {len(df)} questions; chance among answered = 0.25\n")
    print(report(df).to_string())
