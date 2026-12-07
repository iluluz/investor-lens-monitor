"""
给卡片和原文块加上发表日期,用于历史回测时按 before_date 过滤(不能引用打分日之后才发表的内容)。

用法:
    python kb_pipeline/add_dates.py            # 给 knowledge_base/cards/ 下的卡片补 date 字段,并列出日期没法确定的资料
    python kb_pipeline/add_dates.py --raw      # 同时给原文向量库的每一块加日期(不用重新计算向量,几分钟)
    python kb_pipeline/add_dates.py --force    # 已有 date 的卡片也重新计算

同时会把 md 文件头里的 source_url(也就是 data/sources.csv 里填的链接)写进卡片和原文块的 url 字段。

卡片的日期怎么定:
- 合写的核心卡片由一类卡片合成,取这一类里最早的那份资料的日期:这个原则最早在那时就已经公开了。
- 每份资料的日期来自 md 文件头,规则见 dates.py:拿不准时取最晚可能的日期。
- 没有原文出处的卡片(《聪明的投资者》),按 config.DEFAULT_PERSON_DATE。
跑完以后重新运行 build_cards_index.py,日期才会进入向量库。
"""

import argparse

import yaml

import config
from common import load_docs
from dates import to_int, to_iso


def doc_dates():
    """doc_id → (日期, 依据, 标题)"""
    out = {}
    for d in load_docs():
        iso, basis = to_iso(d.date, d.title)
        out[d.doc_id] = (iso, basis, d.title)
    return out


def doc_urls():
    """doc_id → 来源链接(来自 md 文件头的 source_url,也就是 data/sources.csv 里填的)"""
    return {d.doc_id: d.url for d in load_docs()}


def dump_with_header(path, cards):
    """保留文件开头的注释行,再写回卡片。"""
    header = []
    for line in path.read_text(encoding="utf-8").splitlines():
        if line.startswith("#"):
            header.append(line)
        else:
            break
    body = yaml.safe_dump(cards, allow_unicode=True, sort_keys=False, width=1000)
    path.write_text("\n".join(header + [body]) if header else body, encoding="utf-8")


def date_cards(dates, urls, force):
    review = {}
    if config.CARDS_FOR_REVIEW.exists():
        for c in yaml.safe_load(config.CARDS_FOR_REVIEW.read_text(encoding="utf-8")) or []:
            review[c["card_id"]] = c.get("source_doc") or ""

    unknown = []
    for path in sorted(config.CARDS_DIR.glob("*.yaml")):
        cards = yaml.safe_load(path.read_text(encoding="utf-8")) or []
        changed = 0
        for c in cards:
            if c.get("date") and not force:
                if c.get("source_doc") and urls.get(c["source_doc"]) and c.get("url") != urls[c["source_doc"]]:
                    c["url"] = urls[c["source_doc"]]
                    changed += 1
                continue
            members = c.get("cluster_members") or [c["card_id"]]
            docs = {review.get(m) for m in members} | {c.get("source_doc")}
            if c.get("source_doc") and urls.get(c["source_doc"]):
                c["url"] = urls[c["source_doc"]]
            found = sorted(dates[d][0] for d in docs if d and d in dates and dates[d][0])
            if found:
                c["date"], c["date_basis"] = found[0], "earliest_source"
            elif c["person"] in config.DEFAULT_PERSON_DATE and not c.get("source_doc"):
                c["date"], c["date_basis"] = config.DEFAULT_PERSON_DATE[c["person"]], "book_default"
            else:
                c["date"], c["date_basis"] = "", "unknown"
                unknown.append(f"{path.name}:{c['card_id']}({c['source']})")
            changed += 1
        if changed:
            dump_with_header(path, cards)
        print(f"{path.name}:{len(cards)} 张,补了 {changed} 张的日期")
    return unknown


def date_raw(dates, urls):
    from retrieve import _col
    col = _col(config.RAW_COLLECTION)
    n = 0
    for doc_id, (iso, _, _) in dates.items():
        got = col.get(where={"doc_id": doc_id}, include=["metadatas"])
        if not got["ids"]:
            continue
        metas = [dict(m, date_iso=iso, date_int=to_int(iso), url=urls.get(doc_id) or m.get("url", ""))
                 for m in got["metadatas"]]
        for b in range(0, len(metas), 500):
            col.update(ids=got["ids"][b:b + 500], metadatas=metas[b:b + 500])
        n += len(metas)
    print(f"原文库:{n:,} 块已更新日期和链接")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--raw", action="store_true", help="同时给原文向量库加日期")
    ap.add_argument("--force", action="store_true", help="已有日期的卡片也重新计算")
    args = ap.parse_args()

    dates = doc_dates()
    by_basis = {}
    for iso, basis, title in dates.values():
        by_basis.setdefault(basis, []).append(f"{title} → {iso or '?'}")
    print(f"读取到 {len(dates)} 份资料的日期:" + ",".join(f"{k} {len(v)} 份" for k, v in by_basis.items()))
    for title in by_basis.get("unknown", []):
        print(f"  日期未知:{title}(在 data/sources.csv 里补上 date,再运行 prepare_md.py apply)")
    recent = sorted((iso, t) for iso, _, t in dates.values() if iso >= "2026-01-01")
    if recent:
        print("2026 年发表的资料(回测时会按日期过滤,请确认日期准确):")
        for iso, t in recent:
            print(f"  {iso}  {t}")

    urls = doc_urls()
    print(f"有来源链接的资料:{sum(1 for u in urls.values() if u)}/{len(urls)} 份")
    unknown = date_cards(dates, urls, args.force)
    if unknown:
        print(f"\n有 {len(unknown)} 张卡片定不出日期,历史回测时会被排除,建议手动补上 date:")
        for u in unknown[:20]:
            print("  " + u)
    if args.raw:
        date_raw(dates, urls)
    print("\n下一步:python kb_pipeline/build_cards_index.py")


if __name__ == "__main__":
    main()
