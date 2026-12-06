"""
第 3 步:用大模型从原文中提取原则卡片,输出待审核的 YAML 文件。

用法:
    python extract_cards.py --dry-run                     # 不调用模型,只看要处理多少段、提示词长什么样
    python extract_cards.py --person 巴菲特 --max-windows 5   # 先小范围试跑,检查卡片质量
    python extract_cards.py                               # 处理全部一手资料(默认同时处理 4 段)
    python extract_cards.py --workers 8                   # 同时处理 8 段,更快;报限流就调小
    python extract_cards.py --export-only                 # 不调用模型,只把已提取的结果导出成待审核 YAML

已处理过的段落会记录在 progress.txt 中,中途中断后重新运行会从断点继续。
默认只处理 source_type 为 primary(本人一手)的文件,加 --include-secondary 才处理传记和他人整理的资料。
"""

from __future__ import annotations

import argparse
import hashlib
import json
import re
import time

import yaml

import config
from common import chunk_doc, load_docs, normalize

SYSTEM_PROMPT = """你在帮助建立一个投资分析知识库。知识库借鉴巴菲特、芒格、段永平的投资体系,用于从以下 6 个子项分析一家公司:
- moat:商业模式与护城河
- management:管理层与企业文化(资本配置、坦诚、利益一致、"本分")
- financials:财务质量(盈利能力、现金流、负债)
- valuation:估值与安全边际
- risk:主要风险(逆向思考、永久性亏损、激励机制、心理误判)
- understandability:可理解性与确定性(能力圈、"不懂不做"、长期确定性)

你的任务:阅读一段原文,提取其中可以用来分析一家公司的投资原则,写成原则卡片。

提取规则:
1. 只提取可以迁移到分析其他公司的原则。不要提取:某一年的业绩数字、具体交易经过、寒暄致谢、个人生活、对某只股票当时价格的判断。
2. 用自己的话写,不要照抄原文。原则一句话说清楚;解释两到三句话。
3. 每段最多 {max_cards} 张卡片。这段原文没有合适的原则,就返回空数组 []。宁缺毋滥。
4. speaker 写这个原则是谁表达的。如果原文是作者在转述别人(比如巴菲特引用格雷厄姆),speaker 写被转述的人。
5. quote 可选:从原文中原样复制最能代表这个原则的一句话,不超过 60 个字符,必须与原文一字不差。没有合适的就留空字符串。
6. applies_to 从 6 个子项代码中选 1 到 2 个最相关的;lens 从 buffett、munger、duan 中选适合使用这张卡片的视角。

只输出一个 JSON 数组,不要输出任何其他文字。每个元素的格式:
{{"principle": "...", "explanation": "...", "when_to_use": "在什么分析情境下用到这张卡片", "applies_to": ["valuation"], "lens": ["buffett"], "speaker": "巴菲特", "quote": "..."}}"""

USER_TEMPLATE = """资料信息:
- 人物:{person}
- 标题:{title}
- 日期:{date}
- 资料类型:{source_type}

原文:
<<<
{text}
>>>"""


def windows_of(doc):
    """把文件切成适合一次交给模型的大段。"""
    return chunk_doc(doc, size=config.EXTRACT_WINDOW, overlap=0)


# 这些错误重试也没用(代码写错、key 无效、模型名不对等),直接停下并显示原因
NO_RETRY = {"TypeError", "ValueError", "AuthenticationError", "PermissionDeniedError",
            "NotFoundError", "BadRequestError"}


def call_llm(client, system, user, retries=4):
    # 注意:新版 SDK(2.x,API 版本 2026-10-21)不再接受 temperature / top_p / top_k 参数,传了会直接报 TypeError
    for attempt in range(retries):
        try:
            resp = client.messages.create(
                model=config.LLM_MODEL,
                max_tokens=2000,
                system=system,
                messages=[{"role": "user", "content": user}],
            )
            return "".join(b.text for b in resp.content if getattr(b, "type", "") == "text")
        except Exception as e:
            name = e.__class__.__name__
            if name in NO_RETRY:
                raise RuntimeError(f"调用失败,不再重试:{name}: {e}") from e
            wait = 2 ** attempt * 5   # 限流或网络错误:等一会重试
            print(f"  调用失败({name}: {str(e)[:200]}),{wait} 秒后重试")
            time.sleep(wait)
    raise RuntimeError("多次调用失败,请检查 API key 和网络")


def parse_cards(text: str) -> list[dict]:
    m = re.search(r"\[.*\]", text, re.S)
    if not m:
        return []
    try:
        data = json.loads(m.group(0))
    except json.JSONDecodeError:
        return []
    return [c for c in data if isinstance(c, dict)]


def validate(card: dict, window_text: str) -> tuple[dict | None, list[str]]:
    """检查格式;引文不在原文里就删掉引文并记录。返回 (卡片或 None, 问题列表)。"""
    issues = []
    for k in ("principle", "explanation", "when_to_use"):
        if not str(card.get(k, "")).strip():
            return None, [f"缺少 {k}"]
    applies = [a for a in card.get("applies_to", []) if a in config.SUBSCORES]
    lens = [l for l in card.get("lens", []) if l in config.LENSES]
    if not applies:
        return None, ["applies_to 无效"]
    if not lens:
        return None, ["lens 无效"]
    quote = str(card.get("quote", "") or "").strip()
    if quote and normalize(quote) not in normalize(window_text):
        issues.append("引文与原文不符,已删除")
        quote = ""
    out = {
        "principle": str(card["principle"]).strip(),
        "explanation": str(card["explanation"]).strip(),
        "when_to_use": str(card["when_to_use"]).strip(),
        "applies_to": applies,
        "lens": lens,
        "speaker": str(card.get("speaker", "") or "").strip(),
        "quote": quote,
    }
    return out, issues


def page_of(window, quote):
    if window.page_start < 0:
        return -1
    return window.page_start  # 只能定位到这一大段的起始页;需要精确页码时查原文


def canon_person(name: str) -> str:
    """把说话人统一成知识库里的人物名;去掉括号里的说明再比对。不是收录人物的原样返回。"""
    base = re.split(r"[（(]", name or "")[0].strip().lower()
    for person, names in config.PERSON_ALIASES.items():
        if base in names:
            return person
    return (name or "").strip()


def export_for_review():
    if not config.CARDS_RAW.exists():
        print("还没有提取结果")
        return
    rows = [json.loads(l) for l in config.CARDS_RAW.read_text(encoding="utf-8").splitlines() if l.strip()]
    cards, others = [], []
    for r in rows:
        person = canon_person(r["speaker"]) or r["person"]
        prefix = config.PERSON_PREFIX.get(person, "ot")
        # 编号由所在段落和原则内容决定,重复导出时保持不变
        digest = hashlib.sha1((r["window"] + r["principle"]).encode("utf-8")).hexdigest()[:8]
        src = f'{r["title"]}' + (f',{r["date"]}' if r["date"] else "") + (f',第 {r["page"]} 页' if r["page"] >= 0 else "")
        # 说话人不是知识库收录的人物(比如对谈里的盖茨),单独放一个文件,不进入待审核列表
        target = cards if person in config.PERSON_PREFIX else others
        target.append({
            "card_id": f"{prefix}-{digest}",
            "person": person,
            "lens": r["lens"],
            "applies_to": r["applies_to"],
            "principle": r["principle"],
            "explanation": r["explanation"],
            "when_to_use": r["when_to_use"],
            "quote": r["quote"],
            "source": src,
            "source_doc": r["doc_id"],
            "page": r["page"],
            "source_type": r["source_type"],
            "review_notes": "; ".join(r.get("issues", [])),
        })
    config.CARDS_FOR_REVIEW.parent.mkdir(parents=True, exist_ok=True)
    with open(config.CARDS_FOR_REVIEW, "w", encoding="utf-8") as f:
        yaml.safe_dump(cards, f, allow_unicode=True, sort_keys=False, width=1000)
    print(f"已导出 {len(cards)} 张待审核卡片 → {config.CARDS_FOR_REVIEW}")
    other_path = config.CARDS_FOR_REVIEW.with_name("cards_other_speakers.yaml")
    with open(other_path, "w", encoding="utf-8") as f:
        yaml.safe_dump(others, f, allow_unicode=True, sort_keys=False, width=1000)
    if others:
        names = sorted({c["person"] for c in others})
        print(f"另有 {len(others)} 张卡片的说话人是 {'、'.join(names)},不是知识库收录的人物,"
              f"已单独放到 {other_path},默认不入库")
    print("审核后另存为 knowledge_base/cards/ 目录下的 .yaml 文件(不要放在 extracted 子目录里),再运行 build_cards_index.py")


def main():
    ap = argparse.ArgumentParser()
    ap.add_argument("--person")
    ap.add_argument("--max-windows", type=int, default=0, help="最多处理多少段,用于试跑")
    ap.add_argument("--include-secondary", action="store_true")
    ap.add_argument("--dry-run", action="store_true")
    ap.add_argument("--export-only", action="store_true")
    ap.add_argument("--workers", type=int, default=4, help="同时发出几个请求;遇到限流(429)就调小")
    args = ap.parse_args()

    if args.export_only:
        export_for_review()
        return

    docs = load_docs()
    if args.person:
        docs = [d for d in docs if d.person == args.person]
    if not args.include_secondary:
        docs = [d for d in docs if d.source_type != "secondary"]

    config.CARDS_RAW.parent.mkdir(parents=True, exist_ok=True)
    done = set(config.CARDS_PROGRESS.read_text(encoding="utf-8").split()) if config.CARDS_PROGRESS.exists() else set()

    todo = []
    for d in docs:
        for i, w in enumerate(windows_of(d)):
            wid = f"{d.doc_id}#w{i:04d}"
            if wid not in done:
                todo.append((d, i, w, wid))
    if args.max_windows:
        todo = todo[: args.max_windows]

    chars = sum(len(w.text) for _, _, w, _ in todo)
    print(f"待处理 {len(todo)} 段,共 {chars:,} 字符(已完成 {len(done)} 段)")
    system = SYSTEM_PROMPT.format(max_cards=config.MAX_CARDS_PER_WINDOW)

    if args.dry_run:
        if todo:
            d, _, w, _ = todo[0]
            print("\n----- 系统提示词 -----\n" + system)
            print("\n----- 第一段的用户消息(截取前 800 字)-----")
            print(USER_TEMPLATE.format(person=d.person, title=d.title, date=d.date or "未知",
                                       source_type=d.source_type, text=w.text)[:800])
        return

    import anthropic
    from concurrent.futures import ThreadPoolExecutor, as_completed
    client = anthropic.Anthropic()

    def work(item):
        """在线程里执行:调用模型、解析、核对引文。只返回结果,不写文件。"""
        d, i, w, wid = item
        user = USER_TEMPLATE.format(person=d.person, title=d.title, date=d.date or "未知",
                                    source_type=d.source_type, text=w.text)
        reply = call_llm(client, system, user)
        cards = []
        for c in parse_cards(reply)[: config.MAX_CARDS_PER_WINDOW]:
            card, issues = validate(c, w.text)
            if card is None:
                continue
            card.update({
                "person": d.person, "doc_id": d.doc_id, "title": d.title, "date": d.date,
                "source_type": d.source_type, "page": page_of(w, card["quote"]),
                "window": wid, "issues": issues,
            })
            cards.append(card)
        return wid, cards

    # 同时发出 workers 个请求;写文件只在主线程做,不会写乱
    n_cards, k, failed = 0, 0, 0
    print(f"同时处理 {args.workers} 段")
    with open(config.CARDS_RAW, "a", encoding="utf-8") as out, \
         open(config.CARDS_PROGRESS, "a", encoding="utf-8") as prog, \
         ThreadPoolExecutor(max_workers=args.workers) as pool:
        futures = {pool.submit(work, item): item[3] for item in todo}
        try:
            for fut in as_completed(futures):
                k += 1
                try:
                    wid, cards = fut.result()
                except Exception as e:
                    failed += 1
                    print(f"[{k}/{len(todo)}] {futures[fut]}:失败,下次运行会重试({e})")
                    if "不再重试" in str(e):
                        print("这是 key、模型名或代码的问题,重试没用,先停下。")
                        pool.shutdown(wait=False, cancel_futures=True)
                        break
                    continue
                for card in cards:
                    out.write(json.dumps(card, ensure_ascii=False) + "\n")
                prog.write(wid + "\n")
                out.flush(); prog.flush()
                n_cards += len(cards)
                print(f"[{k}/{len(todo)}] {wid}:{len(cards)} 张")
        except KeyboardInterrupt:
            print("\n已中断。已完成的段落都保存了,重新运行会从断点继续。")
            pool.shutdown(wait=False, cancel_futures=True)

    if failed:
        print(f"\n有 {failed} 段失败,重新运行同一条命令即可补上")
    print(f"\n本次提取 {n_cards} 张卡片")
    export_for_review()


if __name__ == "__main__":
    main()
