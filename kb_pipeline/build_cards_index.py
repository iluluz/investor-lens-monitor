"""
第 4 步:把审核后的卡片存进向量库的 principle_cards 集合。

会读取 knowledge_base/cards/ 目录下所有 .yaml 文件(不含 extracted 子目录)。
每次运行都会清空卡片集合后重建,这样你在 YAML 里删改的卡片都能同步。

同一人物的两张卡片意思几乎相同时,只保留第一张,另一张的出处记到 also_sources 里,
并在 dedup_report.csv 里列出(距离最大的排在最前,最可能是误合并),方便人工复核。

用法:
    python build_cards_index.py
"""

import csv

import yaml

import config
from dates import to_int

REQUIRED = ["card_id", "person", "lens", "applies_to", "principle", "explanation", "when_to_use", "source"]


def load_cards():
    cards, seen = [], set()
    files = sorted(p for p in config.CARDS_DIR.glob("*.yaml"))
    for f in files:
        data = yaml.safe_load(f.read_text(encoding="utf-8")) or []
        for c in data:
            missing = [k for k in REQUIRED if not c.get(k)]
            if missing:
                print(f"跳过 {f.name} 中的 {c.get('card_id', '?')}:缺少 {missing}")
                continue
            if c["card_id"] in seen:
                print(f"跳过重复的 card_id:{c['card_id']}({f.name})")
                continue
            bad = [a for a in c["applies_to"] if a not in config.SUBSCORES] + [l for l in c["lens"] if l not in config.LENSES]
            if bad:
                print(f"跳过 {c['card_id']}:无效的子项或视角 {bad}")
                continue
            seen.add(c["card_id"])
            cards.append(c)
    print(f"从 {len(files)} 个文件读取到 {len(cards)} 张卡片")
    return cards


def card_text(c):
    return f"{c['principle']}。{c['explanation']} 适用场景:{c['when_to_use']}"


def card_meta(c):
    m = {
        "person": c["person"],
        "principle": c["principle"],
        "explanation": c["explanation"],
        "when_to_use": c["when_to_use"],
        "applies_to": ",".join(c["applies_to"]),
        "date": str(c.get("date") or ""),
        "url": str(c.get("url") or ""),
        "date_int": to_int(str(c.get("date") or "")),   # 历史回测按 before_date 过滤用
        "source": c["source"],
        "source_doc": c.get("source_doc", "") or "",
        "page": int(c.get("page", -1) if c.get("page") not in (None, "") else -1),
        "quote": c.get("quote", "") or "",
        # 核心卡片的其他出处是列表,Chroma 的元数据只能存字符串,拼成一行
        "also_sources": " | ".join(c.get("also_sources") or []) if isinstance(c.get("also_sources"), list)
                        else str(c.get("also_sources") or ""),
        "support": str(c.get("support") or ""),
    }
    for l in config.LENSES:
        m[f"lens_{l}"] = l in c["lens"]
    for s in config.SUBSCORES:
        m[f"sub_{s}"] = s in c["applies_to"]
    return m


def main():
    import numpy as np

    cards = load_cards()
    ef = config.get_embedding_function()

    # 1. 一次性批量算出所有卡片的向量(比逐张查询快得多)
    texts = [card_text(c) for c in cards]
    embs = []
    for b in range(0, len(texts), 64):
        embs.extend(ef(texts[b:b + 64]))
        print(f"\r计算向量 {min(b + 64, len(texts))}/{len(texts)}", end="", flush=True)
    print()
    embs = np.asarray(embs, dtype=np.float32)
    embs /= np.linalg.norm(embs, axis=1, keepdims=True) + 1e-12   # 归一化后,余弦距离 = 1 - 点积

    # 2. 去重:同一人物内,和已保留的卡片距离小于 DEDUP_DISTANCE 的视为重复,合并到先出现的那张
    kept, kept_by_person, dupes = [], {}, []
    metas = {}
    for i, c in enumerate(cards):
        idx = kept_by_person.setdefault(c["person"], [])
        if idx:
            dist = 1 - embs[idx] @ embs[i]
            j = int(np.argmin(dist))
            if dist[j] < config.DEDUP_DISTANCE:
                keep = cards[idx[j]]
                m = metas[keep["card_id"]]
                m["also_sources"] = (m["also_sources"] + f" | {c['card_id']}:{c['source']}").strip(" |")
                dupes.append([c["card_id"], c["principle"], keep["card_id"], keep["principle"], round(float(dist[j]), 3)])
                continue
        idx.append(i)
        kept.append(i)
        metas[c["card_id"]] = card_meta(c)

    # 3. 清空后重建集合,批量写入(直接用上面算好的向量)
    client = config.get_client()
    try:
        client.delete_collection(config.CARDS_COLLECTION)
    except Exception:
        pass
    col = client.get_or_create_collection(
        config.CARDS_COLLECTION, embedding_function=ef, metadata={"hnsw:space": "cosine"},
    )
    for b in range(0, len(kept), 256):
        part = kept[b:b + 256]
        col.add(
            ids=[cards[i]["card_id"] for i in part],
            documents=[texts[i] for i in part],
            embeddings=[embs[i].tolist() for i in part],
            metadatas=[metas[cards[i]["card_id"]] for i in part],
        )

    report = config.CARDS_DIR / "dedup_report.csv"
    with open(report, "w", encoding="utf-8-sig", newline="") as f:
        w = csv.writer(f)
        w.writerow(["被合并的卡片", "原则", "保留的卡片", "保留卡片的原则", "距离"])
        w.writerows(sorted(dupes, key=lambda r: -r[4]))   # 距离最大的排在前面,最可能是误合并,优先看

    print(f"\n入库 {col.count()} 张,合并重复 {len(dupes)} 张(详见 {report})")
    print(f"知识库版本 KB_VERSION = {config.KB_VERSION}")
    no_date = sum(1 for i in kept if not cards[i].get("date"))
    if no_date:
        print(f"注意:{no_date} 张卡片没有 date,历史回测时会被排除。先运行 python kb_pipeline/add_dates.py")
    print("按人物:")
    for person in kept_by_person:
        print(f"  {person}: {len(kept_by_person[person])} 张")
    print("按子项(一张卡片可以属于两个子项):")
    for s in config.SUBSCORES:
        n = sum(1 for i in kept if s in cards[i]["applies_to"])
        print(f"  {s}: {n} 张")


if __name__ == "__main__":
    main()
