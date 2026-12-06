"""
把资料文件头里的日期统一成 YYYY-MM-DD,用于历史回测时按 before_date 过滤。

原则:拿不准的时候取"最晚可能的日期"(保守),宁可让回测少用一张卡片,也不能用到打分日之后才发表的内容。
- 2026-09-18            → 原样
- 1995(年度)            → 1996-03-31(某年的致股东信,在次年 2~3 月发表)
- 只有年份,或标题里有多个年份(比如 "2006 2018" 的合集) → 取最大的年份,记为当年 12-31
- 都没有                → 空字符串,由调用方处理
"""

import re


def to_iso(date: str, title: str = "") -> tuple[str, str]:
    """返回 (YYYY-MM-DD, 依据)。依据是 exact / annual_letter / year_only / unknown。"""
    s = str(date or "").strip()
    m = re.fullmatch(r"(\d{4})-(\d{2})-(\d{2})", s)
    if m:
        return s, "exact"
    m = re.fullmatch(r"(\d{4})\s*\(年度\)", s)
    if m:
        return f"{int(m.group(1)) + 1}-03-31", "annual_letter"
    m = re.fullmatch(r"(\d{4})-(\d{2})", s)
    if m:
        return f"{s}-28", "month_only"
    years = [int(y) for y in re.findall(r"(?<!\d)((?:19|20)\d{2})(?!\d)", f"{s} {title}")]
    if years:
        return f"{max(years)}-12-31", "year_only"
    return "", "unknown"


UNKNOWN_DATE_INT = 99991231


def to_int(iso: str) -> int:
    """2026-09-18 → 20260918。Chroma 只能对数字做大小比较,所以过滤时用这个。
    没有日期的返回 99991231:按 before_date 过滤时一律被排除,宁可少用,不能用到未来的内容。"""
    return int(iso.replace("-", "")) if iso else UNKNOWN_DATE_INT
