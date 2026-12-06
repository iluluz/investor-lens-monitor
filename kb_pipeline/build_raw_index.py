"""
第 2 步:把所有 md 文件切块,存进向量库的 raw_chunks 集合。

用法:
    python build_raw_index.py                 # 处理全部文件,已入库的文件自动跳过
    python build_raw_index.py --person 段永平  # 只处理一个人的资料
    python build_raw_index.py --rebuild       # 清空后重建
    python build_raw_index.py --dry-run       # 只切块并统计,不生成向量(先用它检查切块效果)
"""

import argparse
import time

import config
from common import chunk_doc, load_docs

BATCH = 128


def chunk_metadata(doc, i, ch):
    # Chroma 的元数据不能是 None,也不能是列表
    return {
        "doc_id": doc.doc_id,
        "person": doc.person,
        "title": doc.title,
        "date": doc.date,
        "source_type": doc.source_type,
        "url": doc.url,
        "heading": ch.heading[:200],
        "page_start": ch.page_start,
        "page_end": ch.page_end,
        "chunk_index": i,
    }


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--person")
    ap.add_argument("--rebuild", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--show", help="dry-run 时展示文件名包含这个关键词的文件")
    args = ap.parse_args()

    docs = load_docs()
    if args.person:
        docs = [d for d in docs if d.person == args.person]
    print(f"读取到 {len(docs)} 个文件")

    plan = [(d, chunk_doc(d)) for d in docs]
    total_chunks = sum(len(c) for _, c in plan)
    total_chars = sum(len(d.text) for d in docs)
    print(f"共 {total_chars:,} 字符,切成 {total_chunks:,} 块")

    if args.dry_run:
        lens = sorted(len(c.text) for _, cs in plan for c in cs)
        if lens:
            q = lambda x: lens[min(len(lens) - 1, int(len(lens) * x))]
            print(f"块长度:最短 {lens[0]},10% 分位 {q(0.1)},中位数 {q(0.5)},90% 分位 {q(0.9)},最长 {lens[-1]}")
        ovs = []
        for _, cs in plan:
            for a, b in zip(cs, cs[1:]):
                k = next((k for k in range(min(len(b.text), 2 * config.CHUNK_OVERLAP + 50), 0, -1)
                          if a.text.endswith(b.text[:k])), 0)
                ovs.append(k / max(len(a.text), 1))
        if ovs:
            ovs.sort()
            print(f"相邻块重叠比例:中位数 {ovs[len(ovs) // 2]:.0%},"
                  f"没有重叠的 {sum(1 for o in ovs if o == 0)} 处(通常是整段很长、找不到句子边界)")

        shown = [x for x in plan if args.show and args.show in x[0].doc_id] or plan[:3]
        for d, chunks in shown[:3]:
            print(f"\n=== {d.doc_id}({d.person},{len(chunks)} 块)")
            for i, c in enumerate(chunks[:4]):
                page = f" | 第 {c.page_start}-{c.page_end} 页" if c.page_start >= 0 else ""
                print(f"\n--- 第 {i + 1} 块 | {len(c.text)} 字{page}")
                body = c.text.replace("\n", " ")
                print(f"开头:{body[:120]}")
                print(f"结尾:{body[-120:]}")
        print("\n看相邻两块:上一块的「结尾」应该出现在下一块的「开头」,这就是重叠部分。")
        print("想看某个文件:python kb_pipeline/build_raw_index.py --dry-run --show 文件名里的关键词")
        return

    client = config.get_client()
    if args.rebuild:
        try:
            client.delete_collection(config.RAW_COLLECTION)
        except Exception:
            pass
    col = client.get_or_create_collection(
        config.RAW_COLLECTION,
        embedding_function=config.get_embedding_function(),
        metadata={"hnsw:space": "cosine"},
    )

    start = time.time()
    done = 0
    skipped = 0  # 上次已入库、这次跳过的块,不计入速度
    for d, chunks in plan:
        existing = col.get(where={"doc_id": d.doc_id}, include=[])["ids"]
        if len(existing) == len(chunks):
            done += len(chunks)
            skipped += len(chunks)
            continue
        if existing:  # 上次没跑完或文件改过,删掉重来
            col.delete(ids=existing)
        ids = [f"{d.doc_id}::{i:05d}" for i in range(len(chunks))]
        docs_text = [c.text for c in chunks]
        metas = [chunk_metadata(d, i, c) for i, c in enumerate(chunks)]
        for b in range(0, len(ids), BATCH):
            col.upsert(ids=ids[b:b + BATCH], documents=docs_text[b:b + BATCH], metadatas=metas[b:b + BATCH])
            n = done + min(b + BATCH, len(ids))
            rate = (n - skipped) / max(time.time() - start, 1)
            left = (total_chunks - n) / max(rate, 0.01) / 60
            print(f"[{n:,}/{total_chunks:,}] {d.doc_id}  约 {rate:.1f} 块/秒,预计还要 {left:.0f} 分钟", flush=True)
        done += len(chunks)

    print(f"\n完成。raw_chunks 共 {col.count():,} 块,用时 {(time.time() - start) / 60:.1f} 分钟")


if __name__ == "__main__":
    main()
