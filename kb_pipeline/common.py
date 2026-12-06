"""
读取 md 文件、切块。不依赖任何第三方库(只用到 PyYAML 解析文件头)。
"""

from __future__ import annotations

import re
from dataclasses import dataclass, field
from pathlib import Path

import yaml

import config

PAGE_MARK = re.compile(r"^\s*<!--\s*page:?\s*(\d+)\s*-->\s*$", re.IGNORECASE)
HEADING = re.compile(r"^(#{1,6})\s+(.*)$")
SENT_END = re.compile(r"(?<=[。！？!?；;])|(?<=[.!?])(?=\s)")  # 英文句间空格保留在下一句开头,拼回去时不会粘连


@dataclass
class Para:
    text: str
    heading: str
    page: int  # -1 表示没有页码


@dataclass
class Doc:
    doc_id: str
    path: Path
    person: str
    title: str
    date: str
    source_type: str  # primary(本人一手)或 secondary(他人整理、传记)
    url: str
    paras: list[Para] = field(default_factory=list)

    @property
    def text(self) -> str:
        return "\n\n".join(p.text for p in self.paras)


def _split_front_matter(raw: str) -> tuple[dict, str]:
    if raw.startswith("---"):
        parts = raw.split("\n---", 1)
        if len(parts) == 2:
            try:
                meta = yaml.safe_load(parts[0][3:]) or {}
            except yaml.YAMLError:
                meta = {}
            return (meta if isinstance(meta, dict) else {}), parts[1].lstrip("-\n")
    return {}, raw


def load_doc(path: Path, md_dir: Path = config.MD_DIR) -> Doc:
    raw = path.read_text(encoding="utf-8", errors="ignore")
    meta, body = _split_front_matter(raw)
    rel = path.relative_to(md_dir)
    folder = rel.parts[0] if len(rel.parts) > 1 else ""
    person = meta.get("person") or config.PERSON_FOLDERS.get(folder, "其他")
    doc_id = re.sub(r"[^\w\-]+", "_", str(rel.with_suffix("")).replace("/", "__").replace("\\", "__"))

    doc = Doc(
        doc_id=doc_id,
        path=path,
        person=str(person),
        title=str(meta.get("title") or path.stem),
        date=str(meta.get("date") or ""),
        source_type=str(meta.get("source_type") or "primary"),
        url=str(meta.get("source_url") or meta.get("url") or ""),
    )

    heading, page, buf = "", -1, []

    def flush():
        text = "\n".join(buf).strip()
        if text:
            doc.paras.append(Para(text, heading, page))
        buf.clear()

    for line in body.splitlines():
        m = PAGE_MARK.match(line)
        if m:
            flush()
            page = int(m.group(1))
            continue
        h = HEADING.match(line)
        if h:
            flush()
            heading = h.group(2).strip()
            continue
        if not line.strip():
            flush()
            continue
        buf.append(line.rstrip())
    flush()
    return doc


def load_docs(md_dir: Path = config.MD_DIR) -> list[Doc]:
    files = sorted(p for p in md_dir.rglob("*.md") if p.is_file())
    return [load_doc(p, md_dir) for p in files]


def _split_long(text: str, size: int) -> list[str]:
    """把超长段落按句子拆开,单句仍超长就硬切。"""
    sents = [s for s in SENT_END.split(text) if s and s.strip()]
    out, cur = [], ""
    for s in sents:
        if len(s) > size:
            if cur:
                out.append(cur)
                cur = ""
            out.extend(s[i:i + size] for i in range(0, len(s), size))
        elif len(cur) + len(s) > size and cur:
            out.append(cur)
            cur = s
        else:
            cur += s
    if cur:
        out.append(cur)
    return [s.strip() for s in out if s.strip()]


_SENT_BOUNDARY = re.compile(r"[。！？!?；;.][\"'”’)）」]*\s+|[。！？；][”’）」]*|\n+")


def _tail(text: str, n: int) -> str:
    """取文本末尾约 n 个字符作为下一块的重叠部分,从句子开头截起。

    在末尾 2n 个字符里找句子边界,选重叠长度最接近 n 的那个(至少 0.3n,最多 2n)。
    英文长句可能找不到边界,这时退回到单词边界,保证不会从半个单词开始。
    """
    if n <= 0:
        return ""
    if len(text) <= n:
        return text
    window = text[-2 * n:]
    best, best_gap = None, None
    for m in _SENT_BOUNDARY.finditer(window):
        carry = len(window) - m.end()
        if 0.3 * n <= carry <= 2 * n:
            gap = abs(carry - n)
            if best_gap is None or gap < best_gap:
                best, best_gap = m.end(), gap
    if best is not None:
        return window[best:].strip()
    tail = text[-n:]
    sp = tail.find(" ")
    return tail[sp + 1:].strip() if 0 <= sp < 0.3 * n else tail.strip()


@dataclass
class Chunk:
    text: str
    heading: str
    page_start: int
    page_end: int


def chunk_doc(doc: Doc, size: int = config.CHUNK_SIZE, overlap: int = config.CHUNK_OVERLAP) -> list[Chunk]:
    # 超过一块大小的段落先按句子拆开,避免一块里塞进一整个超长段落
    pieces: list[Para] = []
    for p in doc.paras:
        if len(p.text) > size:
            pieces.extend(Para(t, p.heading, p.page) for t in _split_long(p.text, size))
        else:
            pieces.append(p)

    chunks: list[Chunk] = []
    cur: list[Para] = []
    cur_len = 0
    has_new = False  # cur 里除了上一块带过来的重叠部分,是否还有新内容

    def emit():
        nonlocal cur, cur_len, has_new
        if not cur or not has_new:
            return
        pages = [p.page for p in cur if p.page >= 0]
        chunks.append(Chunk(
            text="\n\n".join(p.text for p in cur),
            heading=next((p.heading for p in cur if p.heading), ""),
            page_start=min(pages) if pages else -1,
            page_end=max(pages) if pages else -1,
        ))
        carry = _tail(chunks[-1].text, overlap)
        last = cur[-1]
        cur = [Para(carry, last.heading, last.page)] if carry else []
        cur_len = len(carry)
        has_new = False

    for p in pieces:
        if cur_len + len(p.text) > size and has_new:
            emit()
        cur.append(p)
        cur_len += len(p.text) + 2
        has_new = True
    emit()
    return chunks


def normalize(s: str) -> str:
    """用于比对引文:去掉空白和常见标点差异。"""
    s = re.sub(r"\s+", "", s)
    table = str.maketrans({
        "“": '"', "”": '"', "‘": "'", "’": "'",
        "，": ",", "：": ":", "（": "(", "）": ")", "；": ";",
    })
    return s.translate(table)
