"""L11 history scoring: frozen inputs -> noise test -> Batches API run.

python -m src.agents.history freeze  <tag>   rebuild features, freeze a copy + manifest
python -m src.agents.history noise   <tag>   sample scored twice live (rep 1, 2): run-to-run variation
python -m src.agents.history submit  <tag>   all tickers x Fridays x investors, blind, Batches API (50% price)
python -m src.agents.history collect <tag>   wait for the batch, store scores, print a summary

Frozen inputs: data/derived/frozen/<tag>/features.parquet (local, contains vendor prices) and
data/runs/<tag>.json (committed manifest: features hash, prompt version, model, kb_version).
Re-running a later knowledge base on the same <tag> keeps every other input identical.
"""
import hashlib
import json
import shutil
import sys
import time
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime, timezone

import anthropic
import pandas as pd

from src.agents import score as S
from src.common.config import DATA, ROOT
from src.features import build as B

INVESTORS = ["buffett", "munger", "duan"]
NOISE_TICKERS = ["NVDA", "INTC", "CEG", "OKLO", "JPM"]
NOISE_DATES = 4


def _paths(tag: str) -> dict:
    d = DATA / "derived" / "frozen" / tag
    return {"dir": d, "features": d / "features.parquet", "manifest": ROOT / "data" / "runs" / f"{tag}.json",
            "noise": d / "noise.parquet", "batch": d / "batch.json"}


def _load(tag: str) -> tuple[pd.DataFrame, dict]:
    p = _paths(tag)
    m = json.loads(p["manifest"].read_text(encoding="utf-8"))
    f = pd.read_parquet(p["features"])
    if hashlib.sha256(p["features"].read_bytes()).hexdigest() != m["features_sha256"]:
        raise RuntimeError("frozen features changed since freeze: refuse to score")
    if S.prompt_version() != m["prompt_version"]:
        raise RuntimeError(f"prompt changed since freeze ({S.prompt_version()} vs {m['prompt_version']})")
    if S.model_name() != m["model"]:
        raise RuntimeError(f"model is {S.model_name()}, frozen run uses {m['model']}")
    return f, m


def freeze(tag: str) -> dict:
    p = _paths(tag)
    if p["manifest"].exists():
        raise RuntimeError(f"{tag} already frozen; pick a new tag")
    df = B.build(B.dates())
    df.to_parquet(B.OUT, index=False)
    fridays = sorted(d for d in df["date"].unique() if pd.Timestamp(d).day_of_week == 4)
    df = df[df["date"].isin(fridays)].reset_index(drop=True)
    p["dir"].mkdir(parents=True, exist_ok=True)
    df.to_parquet(p["features"], index=False)
    m = {"tag": tag, "created_at": datetime.now(timezone.utc).isoformat(timespec="seconds"),
         "features_sha256": hashlib.sha256(p["features"].read_bytes()).hexdigest(),
         "rows": len(df), "dates": fridays, "tickers": sorted(df["ticker"].unique()),
         "price_source": sorted(df.get("price_source", pd.Series(["see features"])).dropna().unique().tolist())
         if "price_source" in df else "data/market/prices.parquet if present, else data/raw/prices_tmp.parquet",
         "model": S.model_name(), "prompt_version": S.prompt_version(), "mode": "blind",
         "kb_versions_run": []}
    p["manifest"].parent.mkdir(parents=True, exist_ok=True)
    p["manifest"].write_text(json.dumps(m, indent=2), encoding="utf-8")
    return {k: m[k] for k in ("tag", "rows", "model", "prompt_version")} | {"dates": f"{fridays[0]}..{fridays[-1]} ({len(fridays)})"}


def noise(tag: str, workers: int = 4) -> dict:
    f, m = _load(tag)
    dates = [m["dates"][int(i)] for i in pd.Series(range(NOISE_DATES)) * (len(m["dates"]) - 1) / (NOISE_DATES - 1)]
    jobs = [(t, d, inv, rep) for rep in (1, 2) for t in NOISE_TICKERS for d in dates for inv in INVESTORS]
    client = anthropic.Anthropic()
    with ThreadPoolExecutor(workers) as ex:
        out = list(ex.map(lambda j: S.score(j[0], j[1], j[2], blind=True, client=client, features=f, rep=j[3])
                          | {"rep": j[3]}, jobs))
    df = pd.DataFrame(out)
    df.to_parquet(_paths(tag)["noise"], index=False)
    return noise_report(df)


def noise_report(df: pd.DataFrame) -> dict:
    ok = df[~df["abstained"]]
    w = ok.pivot_table(index=["ticker", "date", "investor"], columns="rep", values=["score", "stance"], aggfunc="first").dropna()
    diff = (w[("score", 1)] - w[("score", 2)]).abs()
    return {"pairs": len(w), "abstained": int(df["abstained"].sum()),
            "stance_agreement": round(float((w[("stance", 1)] == w[("stance", 2)]).mean()), 3),
            "score_absdiff_mean": round(float(diff.mean()), 1), "score_absdiff_p90": round(float(diff.quantile(0.9)), 1),
            "by_investor_agreement": (w[("stance", 1)] == w[("stance", 2)]).groupby(level="investor").mean().round(2).to_dict()}


def submit(tag: str) -> dict:
    f, m = _load(tag)
    preps, requests = {}, []
    for t in m["tickers"]:
        for d in m["dates"]:
            for inv in INVESTORS:
                p = S.prepare(t, d, inv, blind=True, features=f)
                if S.cached(p):
                    continue
                cid = f"r{len(preps)}"
                preps[cid] = (t, d, inv)
                requests.append({"custom_id": cid, "params": S.request_params(p["base"]["model"], p["system"], p["user"])})
    if not requests:
        return {"submitted": 0, "note": "everything already cached; run collect"}
    batch = anthropic.Anthropic().messages.batches.create(requests=requests)
    _paths(tag)["batch"].write_text(json.dumps({"batch_id": batch.id, "kb_version": S.KB_VERSION, "requests": preps}),
                                    encoding="utf-8")
    return {"batch_id": batch.id, "submitted": len(requests), "kb_version": S.KB_VERSION}


def collect(tag: str, poll_s: int = 60) -> dict:
    f, m = _load(tag)
    info = json.loads(_paths(tag)["batch"].read_text(encoding="utf-8"))
    if info["kb_version"] != S.KB_VERSION:
        raise RuntimeError(f"batch used kb {info['kb_version']}, now loaded {S.KB_VERSION}")
    client = anthropic.Anthropic()
    while (b := client.messages.batches.retrieve(info["batch_id"])).processing_status != "ended":
        print(f"{datetime.now():%H:%M:%S} processing={b.request_counts.processing} succeeded={b.request_counts.succeeded}",
              flush=True)
        time.sleep(poll_s)
    results = {r.custom_id: r.result for r in client.messages.batches.results(info["batch_id"])}
    signals = []
    for t in m["tickers"]:  # cached rows from earlier submits + this batch's results
        for d in m["dates"]:
            for inv in INVESTORS:
                p = S.prepare(t, d, inv, blind=True, features=f)
                hit = S.cached(p)
                if hit:
                    signals.append(hit)
                    continue
                cid = next((c for c, v in info["requests"].items() if tuple(v) == (t, d, inv)), None)
                r = results.get(cid)
                if r is None:
                    signals.append(S.finish(p, error="not in batch"))
                elif r.type == "succeeded":
                    signals.append(S.finish(p, r.message))
                else:
                    signals.append(S.finish(p, error=f"batch {r.type}: {getattr(r, 'error', '')}"))
    res = S.save(signals)
    if S.KB_VERSION not in m["kb_versions_run"]:
        m["kb_versions_run"].append(S.KB_VERSION)
        _paths(tag)["manifest"].write_text(json.dumps(m, indent=2), encoding="utf-8")
    df = pd.DataFrame(signals)
    usage = [json.loads(S.prepare(*k, blind=True, features=f)["cpath"].read_text(encoding="utf-8")).get("usage") or {}
             for k in [tuple(v) for v in info["requests"].values()]]
    tin = sum(u.get("input_tokens", 0) + (u.get("cache_creation_input_tokens") or 0) for u in usage)
    tout = sum(u.get("output_tokens", 0) for u in usage)
    return {"store": res, "abstained": int(df["abstained"].sum()), "tokens_in": tin, "tokens_out": tout,
            "stance_counts": df[~df["abstained"]].groupby("investor")["stance"].value_counts().unstack(fill_value=0).to_dict("index")}


if __name__ == "__main__":
    cmd, tag = sys.argv[1], sys.argv[2]
    print(json.dumps({"freeze": freeze, "noise": noise, "submit": submit, "collect": collect}[cmd](tag), indent=2, default=str))
