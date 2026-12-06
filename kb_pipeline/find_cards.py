"""
在全部提取出的卡片里按意思搜索,用来给核心卡片补缺。

用法:
    python kb_pipeline/find_cards.py "高杠杆 债务风险 借钱扩张" --person 芒格
    python kb_pipeline/find_cards.py "护城河 定价权" --person 芒格 --sub moat -k 10
    python kb_pipeline/find_cards.py "高杠杆" --person 芒格 --save       # 把结果追加到 to_add.yaml,方便复制

搜索的是 knowledge_base/cards/extracted/cards_for_review.yaml 里的全部卡片(不只是核心卡片),
用的是 curate_cards.py 缓存的向量,不用重新计算。已经在 cards_core.yaml 里的卡片会标出来。
"""

import argparse
import json

import numpy as np
import yaml

import config

EXTRACTED = config.CARDS_FOR_REVIEW.parent


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("query")
    ap.add_argument("--person", choices=["巴菲特", "芒格", "段永平"])
    ap.add_argument("--sub", choices=config.SUBSCORES, help="只看标了这个子项的卡片")
    ap.add_argument("-k", type=int, default=8)
    ap.add_argument("--save", action="store_true", help="把结果追加到 extracted/to_add.yaml")
    args = ap.parse_args()

    emb_file, ids_file = EXTRACTED / "card_embeddings.npy", EXTRACTED / "card_embeddings_ids.json"
    if not emb_file.exists():
        raise SystemExit("找不到缓存的向量,请先运行 python kb_pipeline/curate_cards.py")
    embs = np.load(emb_file)
    ids = json.loads(ids_file.read_text())
    cards = {c["card_id"]: c for c in yaml.safe_load(config.CARDS_FOR_REVIEW.read_text(encoding="utf-8"))}

    core_file = config.CARDS_DIR / "cards_core.yaml"
    in_core = set()
    if core_file.exists():
        for c in yaml.safe_load(core_file.read_text(encoding="utf-8")) or []:
            in_core.add(c["card_id"])
            in_core.update(c.get("cluster_members") or [])

    q = np.asarray(config.get_embedding_function()([args.query])[0], dtype=np.float32)
    q /= np.linalg.norm(q) + 1e-12
    dist = 1 - embs @ q

    hits = []
    for i in np.argsort(dist):
        c = cards.get(ids[i])
        if c is None:
            continue
        if args.person and c["person"] != args.person:
            continue
        if args.sub and args.sub not in c["applies_to"]:
            continue
        hits.append((float(dist[i]), c))
        if len(hits) >= args.k:
            break

    for d, c in hits:
        mark = "  (已在核心卡片的类里)" if c["card_id"] in in_core else ""
        print(f"\n{c['card_id']}  [{c['person']}] {c['applies_to']}  距离 {d:.3f}{mark}")
        print(f"  原则:{c['principle']}")
        print(f"  出处:{c['source']}")

    if args.save and hits:
        out = EXTRACTED / "to_add.yaml"
        with open(out, "a", encoding="utf-8") as f:
            yaml.safe_dump([c for _, c in hits], f, allow_unicode=True, sort_keys=False, width=1000)
        print(f"\n已追加到 {out}。挑出要用的卡片,复制到 knowledge_base/cards/cards_core.yaml 末尾")


if __name__ == "__main__":
    main()
