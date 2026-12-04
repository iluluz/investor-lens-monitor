#!/usr/bin/env python3
"""
Step 0 验证脚本 (ipo-copilot)。在仓库根目录运行:  python verify_env.py

需要的环境变量（可放在 .env，不要提交到 git）:
  ANTHROPIC_API_KEY   Claude API key
  ANTHROPIC_MODEL     可选，默认 claude-sonnet-5-5
  FINNHUB_API_KEY     Finnhub key
  EDGAR_IDENTITY      "你的名字 你的邮箱@mit.edu"  (SEC 要求声明身份)

输出:
  docs/verification_log.md      人读的验证结果
  docs/verification_results.json 机器可读结果
  docs/spcx_lockup_snippets.md  SPCX 424B4 中 lock-up 相关原文片段（供人工核对）
  data/filings/                 抓取到的样本文件
"""
import json
import os
import re
import sys
import traceback
from collections import Counter
from pathlib import Path

ROOT = Path(__file__).resolve().parent
DOCS = ROOT / "docs"
FILINGS = ROOT / "data" / "filings"
DOCS.mkdir(exist_ok=True)
FILINGS.mkdir(parents=True, exist_ok=True)

RESULTS = []


def load_dotenv():
    p = ROOT / ".env"
    if not p.exists():
        return
    for line in p.read_text().splitlines():
        line = line.strip()
        if not line or line.startswith("#") or "=" not in line:
            continue
        k, v = line.split("=", 1)
        os.environ.setdefault(k.strip(), v.strip().strip('"').strip("'"))


def record(vid, name, status, detail="", fallback=""):
    RESULTS.append(dict(id=vid, name=name, status=status, detail=detail, fallback=fallback))
    print(f"[{status:6}] {vid} {name} :: {detail[:400]}")


def run(vid, name, fn, fallback=""):
    try:
        status, detail = fn()
        record(vid, name, status, detail, "" if status == "PASS" else fallback)
    except Exception as e:  # noqa: BLE001
        tb = traceback.format_exc(limit=3)
        record(vid, name, "FAIL", f"{type(e).__name__}: {e}\n{tb}", fallback)


# ---------------------------------------------------------------- V1
def v1_claude():
    key = os.environ.get("ANTHROPIC_API_KEY")
    if not key:
        return "FAIL", "ANTHROPIC_API_KEY 未设置"
    import anthropic

    model = os.environ.get("ANTHROPIC_MODEL", "claude-sonnet-5-5")
    client = anthropic.Anthropic(api_key=key)
    msg = client.messages.create(
        model=model,
        max_tokens=100,
        messages=[{"role": "user", "content": 'Return only this JSON and nothing else: {"ok": true}'}],
    )
    text = "".join(b.text for b in msg.content if getattr(b, "type", "") == "text").strip()
    text = re.sub(r"^```(?:json)?|```$", "", text, flags=re.M).strip()
    ok = json.loads(text).get("ok") is True
    return ("PASS" if ok else "FAIL"), f"model={model}, reply={text!r}"


# ---------------------------------------------------------------- V2 / V6 / V7
SECTION_PATTERNS = {
    "summary": r"prospectus\s+summary|^summary\b",
    "risk_factors": r"risk\s+factors",
    "use_of_proceeds": r"use\s+of\s+proceeds",
    "capitalization": r"\bcapitalization\b",
    "dilution": r"\bdilution\b",
    "mdna": r"management.s\s+discussion\s+and\s+analysis",
    "principal_stockholders": r"principal\s+(and\s+selling\s+)?(stock|share)holders",
    "underwriting": r"\bunderwrit(ing|ers)\b",
    "shares_eligible": r"shares\s+eligible\s+for\s+future\s+sale",
}


def get_text(filing):
    for attr in ("markdown", "text"):
        try:
            t = getattr(filing, attr)()
            if t and len(t) > 1000:
                return t
        except Exception:  # noqa: BLE001
            continue
    return ""


def v2_edgar():
    ident = os.environ.get("EDGAR_IDENTITY")
    if not ident:
        return "FAIL", "EDGAR_IDENTITY 未设置（格式: 'Name email@mit.edu'）"
    from edgar import get_filings, set_identity

    set_identity(ident)
    try:
        from edgar import set_rate_limit

        set_rate_limit(5)
    except Exception:  # noqa: BLE001
        pass

    out = []
    s1 = get_filings(year=2025, quarter=2, form="S-1")
    out.append(f"S-1 2025Q2 count={len(s1)}")
    b4 = get_filings(year=2025, quarter=2, form="424B4")
    out.append(f"424B4 2025Q2 count={len(b4)}")

    # 取前若干份 S-1，保留文本最长的 3 份作为样本
    cands = []
    for i in range(min(8, len(s1))):
        try:
            t = get_text(s1[i])
            if t:
                cands.append((len(t), i, t))
        except Exception as e:  # noqa: BLE001
            out.append(f"S-1[{i}] 读取失败: {e}")
    cands.sort(reverse=True)
    for rank, (n, i, t) in enumerate(cands[:3]):
        (FILINGS / f"sample_S1_{rank}.md").write_text(t, encoding="utf-8")
        out.append(f"sample_S1_{rank}: {n} chars")
    if not cands:
        return "FAIL", "; ".join(out) + " | 没有读到任何 S-1 正文"
    return "PASS", "; ".join(out)


def v6_sections():
    files = sorted(FILINGS.glob("sample_S1_*.md"))
    if not files:
        return "FAIL", "没有样本 S-1（先通过 V2）"
    lines, scores = [], []
    for f in files:
        t = f.read_text(encoding="utf-8")
        hit = {k: bool(re.search(p, t, flags=re.I | re.M)) for k, p in SECTION_PATTERNS.items()}
        scores.append(sum(hit.values()))
        miss = [k for k, v in hit.items() if not v]
        lines.append(f"{f.name}: {sum(hit.values())}/{len(hit)} 命中; 缺失={miss}")
    avg = sum(scores) / len(scores)
    return ("PASS" if avg >= 6 else "FAIL"), f"平均命中 {avg:.1f}/9 | " + " | ".join(lines)


def v7_tokens():
    files = sorted(FILINGS.glob("*.md"))
    if not files:
        return "FAIL", "没有样本文件"
    parts = [f"{f.name}: ~{len(f.read_text(encoding='utf-8')) // 4:,} tokens" for f in files]
    return "PASS", " | ".join(parts)


# ---------------------------------------------------------------- SPCX 旗舰案例
def spcx_424b4():
    if not os.environ.get("EDGAR_IDENTITY"):
        return "FAIL", "EDGAR_IDENTITY 未设置"
    from edgar import Company, set_identity

    set_identity(os.environ["EDGAR_IDENTITY"])
    c = Company("SPCX")
    fl = c.get_filings(form="424B4")
    if len(fl) == 0:
        return "FAIL", "没有找到 SPCX 的 424B4（ticker 映射可能失败，改用 CIK 或 SEC 全文搜索）"
    f = fl[0]
    t = get_text(f)
    if not t:
        return "FAIL", "找到 424B4 但读不到正文"
    (FILINGS / "SPCX_424B4.md").write_text(t, encoding="utf-8")

    pat = re.compile(r"lock-?up", re.I)
    snippets, last_end = [], -1
    for m in pat.finditer(t):
        if m.start() < last_end:
            continue
        s, e = max(0, m.start() - 300), min(len(t), m.end() + 500)
        snippets.append(t[s:e].replace("\n", " "))
        last_end = e
        if len(snippets) >= 12:
            break
    md = ["# SPCX 424B4 lock-up 相关片段（人工核对用）\n"]
    md += [f"## 片段 {i + 1}\n{s}\n" for i, s in enumerate(snippets)]
    (DOCS / "spcx_lockup_snippets.md").write_text("\n".join(md), encoding="utf-8")

    found_dec8 = bool(re.search(r"December\s+8,\s+2026", t))
    found_180 = bool(re.search(r"180[-\s]day", t, re.I))
    return "PASS", (
        f"filing date={getattr(f, 'filing_date', '?')}, chars={len(t)}, lock-up 提及={len(pat.findall(t))}, "
        f"'December 8, 2026' 出现={found_dec8}, '180-day' 出现={found_180}。"
        "（二手来源称 Dec 8 为主要 180 天锁定期结束日，必须以此文件为准核对）"
    )


# ---------------------------------------------------------------- V3
def v3_finnhub():
    key = os.environ.get("FINNHUB_API_KEY")
    if not key:
        return "FAIL", "FINNHUB_API_KEY 未设置"
    import finnhub

    c = finnhub.Client(api_key=key)
    r = c.ipo_calendar(_from="2025-01-01", to="2025-03-31")
    rows = r.get("ipoCalendar", []) if isinstance(r, dict) else []
    if not rows:
        return "FAIL", f"返回为空或无权限: {str(r)[:200]}"
    status_counts = Counter(x.get("status") for x in rows)
    return "PASS", f"2025Q1 IPO 行数={len(rows)}, 字段={sorted(rows[0].keys())}, status 分布={dict(status_counts)}"


# ---------------------------------------------------------------- V4
def v4_prices():
    import yfinance as yf

    df = yf.download("SPCX", start="2026-06-08", end="2026-06-20", progress=False, auto_adjust=False)
    if df is None or df.empty:
        return "FAIL", "SPCX 价格为空（可能 yfinance 尚未收录或网络问题）"
    close = df["Close"]
    if hasattr(close, "columns"):
        close = close.iloc[:, 0]
    first_date = str(close.index[0].date())
    first_close = float(close.iloc[0])
    msg = f"首个交易日={first_date}, 收盘={first_close:.2f}"
    ref = 160.95
    ok = first_date == "2026-06-12" and abs(first_close - ref) / ref < 0.02
    return ("PASS" if ok else "FAIL"), msg + f"（媒体报道首日收盘约 {ref}，核对一致性: {ok}）"


# ---------------------------------------------------------------- V5 (部分手动)
def v5_rules():
    p = FILINGS / "SPCX_424B4.md"
    if not p.exists():
        return "MANUAL", "需先通过 SPCX 424B4 抓取；静默期规则需人工核对（不同来源有25/40天等说法）"
    return "MANUAL", (
        "锁定期: 见 docs/spcx_lockup_snippets.md 人工核对；"
        "静默期: 需人工查 3-5 个已上市样本的首次分析师覆盖日期，结果写入 config.yaml(quiet_period_days)"
    )


def write_log():
    icon = {"PASS": "✅", "FAIL": "❌", "MANUAL": "🖐"}
    lines = ["# Step 0 验证记录\n", "| ID | 项目 | 结果 |", "|---|---|---|"]
    for r in RESULTS:
        lines.append(f"| {r['id']} | {r['name']} | {icon.get(r['status'], r['status'])} {r['status']} |")
    lines.append("\n## 详情\n")
    for r in RESULTS:
        lines.append(f"### {r['id']} {r['name']} — {r['status']}\n\n```\n{r['detail']}\n```\n")
        if r["fallback"]:
            lines.append(f"**备选方案:** {r['fallback']}\n")
    (DOCS / "verification_log.md").write_text("\n".join(lines), encoding="utf-8")
    (DOCS / "verification_results.json").write_text(json.dumps(RESULTS, ensure_ascii=False, indent=2), encoding="utf-8")


def main():
    load_dotenv()
    # edgartools>=6 移除了 set_rate_limit()，改为在 import 时读取该环境变量（默认 9/s）。
    # 必须在首次 import edgar 之前设置，才能满足 SEC 限速 <=5/s。
    os.environ.setdefault("EDGAR_RATE_LIMIT_PER_SEC", "5")
    run("V1", "Claude API 调用", v1_claude,
        "改用 Claude Code 驱动 workflow，交付导出的 workflow + prompts + 脚本；联系助教确认")
    run("V2", "EDGAR / edgartools 拉取 S-1、424B4", v2_edgar,
        "改用 data.sec.gov/submissions/CIK##########.json 取 accession 后 requests 下载（带 User-Agent，限速 ≤5/s）")
    run("V3", "Finnhub IPO 日历", v3_finnhub,
        "用 424B4 清单自建 IPO 样本池，或手工从 Nasdaq / Renaissance Capital 页面整理 30 个样本")
    run("V4", "价格数据 (yfinance, SPCX)", v4_prices,
        "换数据源（Stooq / Alpha Vantage / 手工 CSV），并检查代码变更与缺失")
    run("SPCX", "SPCX 424B4 抓取与 lock-up 片段", spcx_424b4,
        "用 CIK 直接访问 EDGAR 文件目录；或手工下载 424B4 放入 data/filings/SPCX_424B4.md")
    run("V6", "S-1 章节切分命中率", v6_sections,
        "只处理 Summary / Risk Factors / MD&A / Underwriting / Shares Eligible 五个核心章节")
    run("V7", "S-1 token 量估算", v7_tokens, "")
    run("V5", "静默期/锁定期规则核对", v5_rules, "")
    write_log()

    print("\n=== 汇总 ===")
    for r in RESULTS:
        print(f"{r['id']:5} {r['status']:7} {r['name']}")
    print("\n详见 docs/verification_log.md")


if __name__ == "__main__":
    sys.exit(main())
