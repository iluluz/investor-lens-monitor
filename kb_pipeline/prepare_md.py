"""
第 0 步:整理原始 md 文件,生成文件头,复制到 knowledge_base/md/。原始文件不会被修改。

分两步运行:
    python prepare_md.py scan    # 扫描 data/raw,根据文件名推断标题、日期、资料类型,生成 data/sources.csv
    (用 Excel 或 VS Code 打开 sources.csv 检查,改错的地方)
    python prepare_md.py apply   # 按 sources.csv 给每个文件加上文件头,复制到 knowledge_base/md/
"""

import csv
import re
import sys
from pathlib import Path

import config

RAW_DIR = Path("data/raw")
SOURCES_CSV = Path("data/sources.csv")

# 原始文件夹名 → knowledge_base/md 下的文件夹名(和 config.PERSON_FOLDERS 对应)
FOLDER_MAP = {"巴菲特": "buffett", "芒格": "munger", "段永平": "duan"}

# 文件名里出现这些词,默认判为二手资料(他人写的或整理的)。只是初判,以你在 CSV 里的修改为准
SECONDARY_HINTS = ["传记", "笔记", "网友", "总结", "解读", "评论", "书评", "整理", "Snowball", "biography", "notes"]

COLUMNS = ["file", "person", "title", "date", "source_type", "source_url", "chars", "has_page_marks", "note"]


def infer(path: Path) -> dict:
    rel = path.relative_to(RAW_DIR)
    folder = rel.parts[0] if len(rel.parts) > 1 else ""
    stem = path.stem
    text = path.read_text(encoding="utf-8", errors="ignore")

    date = ""
    m = re.search(r"(19|20)\d{2}[01]\d[0-3]\d", stem)          # 20260918
    if m:
        s = m.group(0)
        date = f"{s[:4]}-{s[4:6]}-{s[6:]}"
    else:
        m = re.search(r"(19|20)\d{2}", stem)                    # 1995
        if m:
            date = m.group(0)

    title = re.sub(r"[-_]+", " ", stem).strip()
    if "致股东的信" in stem and len(date) == 4:
        title = f"伯克希尔 {date} 年致股东的信"
        date = f"{date}(年度)"

    hits = [h for h in SECONDARY_HINTS if h.lower() in stem.lower()]
    notes = []
    if hits:
        notes.append(f"文件名含\"{hits[0]}\",初判为二手资料,请确认")
    if len(text) < 300:
        notes.append("内容很短,检查是否转换失败")
    if text.count("�") > 20:
        notes.append("有较多乱码")
    if not date:
        notes.append("文件名中没有日期,建议补上")

    return {
        "file": str(rel),
        "person": {"巴菲特": "巴菲特", "芒格": "芒格", "段永平": "段永平"}.get(folder, "其他"),
        "title": title,
        "date": date,
        "source_type": "secondary" if hits else "primary",
        "source_url": "",
        "chars": len(text),
        "has_page_marks": "是" if re.search(r"<!--\s*page", text, re.I) else "否",
        "note": ";".join(notes),
    }


def scan():
    files = sorted(p for p in RAW_DIR.rglob("*.md") if p.is_file())
    rows = [infer(p) for p in files]
    SOURCES_CSV.parent.mkdir(parents=True, exist_ok=True)
    with open(SOURCES_CSV, "w", encoding="utf-8-sig", newline="") as f:   # utf-8-sig 让 Excel 正确显示中文
        w = csv.DictWriter(f, fieldnames=COLUMNS)
        w.writeheader()
        w.writerows(rows)

    by_person = {}
    for r in rows:
        by_person.setdefault(r["person"], [0, 0])
        by_person[r["person"]][0] += 1
        by_person[r["person"]][1] += r["chars"]
    print(f"扫描到 {len(rows)} 个 md 文件 → {SOURCES_CSV}")
    for k, (n, c) in by_person.items():
        print(f"  {k}:{n} 个文件,{c:,} 字符")
    flagged = [r for r in rows if r["note"]]
    print(f"\n需要看一下的文件:{len(flagged)} 个")
    for r in flagged:
        print(f"  {r['file']}:{r['note']}")
    print("\n下一步:打开 sources.csv,重点检查 source_type、title、date 三列,改完保存,再运行 python prepare_md.py apply")


def strip_front_matter(text: str) -> str:
    if text.startswith("---"):
        parts = text.split("\n---", 1)
        if len(parts) == 2:
            return parts[1].lstrip("-\n")
    return text


def yaml_str(s: str) -> str:
    s = str(s).replace('"', "'")
    return f'"{s}"'


def apply():
    if not SOURCES_CSV.exists():
        sys.exit("找不到 data/sources.csv,请先运行 python prepare_md.py scan")
    with open(SOURCES_CSV, encoding="utf-8-sig") as f:
        rows = list(csv.DictReader(f))

    n = 0
    for r in rows:
        src = RAW_DIR / r["file"]
        if not src.exists():
            print(f"找不到 {src},跳过")
            continue
        if r["source_type"] not in ("primary", "secondary"):
            print(f"{r['file']} 的 source_type 必须是 primary 或 secondary,当前是 {r['source_type']!r},跳过")
            continue
        rel = Path(r["file"])
        folder = FOLDER_MAP.get(rel.parts[0], "other") if len(rel.parts) > 1 else "other"
        dst = config.MD_DIR / folder / rel.name
        dst.parent.mkdir(parents=True, exist_ok=True)

        header = "\n".join([
            "---",
            f"person: {yaml_str(r['person'])}",
            f"title: {yaml_str(r['title'])}",
            f"date: {yaml_str(r['date'])}",
            f"source_type: {r['source_type']}",
            f"source_url: {yaml_str(r['source_url'])}",
            f"raw_file: {yaml_str(r['file'])}",
            "---",
            "",
        ])
        body = strip_front_matter(src.read_text(encoding="utf-8", errors="ignore"))
        dst.write_text(header + body, encoding="utf-8")
        n += 1
    print(f"已处理 {n} 个文件 → {config.MD_DIR}/")
    print("下一步:运行 python build_raw_index.py --dry-run 检查切块效果")


if __name__ == "__main__":
    cmd = sys.argv[1] if len(sys.argv) > 1 else ""
    if cmd == "scan":
        scan()
    elif cmd == "apply":
        apply()
    else:
        print(__doc__)
