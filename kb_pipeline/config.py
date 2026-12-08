"""
知识库的全部设置都在这里。按你们的实际情况改这个文件即可,其他脚本不用动。
"""

import os
from pathlib import Path

from dotenv import load_dotenv

# ---------------- 路径 ----------------
# 用仓库根目录的绝对路径,这样从任何目录运行、或被 src/ 下的代码 import 时都能找到文件
REPO_ROOT = Path(__file__).resolve().parents[1]
ROOT = REPO_ROOT / "knowledge_base"
load_dotenv(REPO_ROOT / ".env")
MD_DIR = ROOT / "md"              # 去重后的 md 文件,按人物分文件夹,见 README
# 向量库存放位置。可用环境变量 KB_CHROMA_DIR 改到别处,比如仓库约定的 data/vectordb/。Windows 上路径含中文时,
# chromadb 读不了原文切块的 HNSW 索引(卡片库小,不受影响),要放到纯英文路径。
CHROMA_DIR = Path(os.environ["KB_CHROMA_DIR"]).resolve() if os.environ.get("KB_CHROMA_DIR") else ROOT / "chroma_db"
CARDS_DIR = ROOT / "cards"        # 卡片文件(审核后的 .yaml)
CARDS_RAW = CARDS_DIR / "extracted" / "cards_raw.jsonl"          # 模型提取的原始结果
CARDS_PROGRESS = CARDS_DIR / "extracted" / "progress.txt"        # 已处理的段落,用于断点续跑
CARDS_FOR_REVIEW = CARDS_DIR / "extracted" / "cards_for_review.yaml"  # 待人工审核

# md 文件夹名 → 人物。不在表里的文件夹记为"其他"
PERSON_FOLDERS = {"buffett": "巴菲特", "munger": "芒格", "duan": "段永平"}
PERSON_PREFIX = {"巴菲特": "bf", "芒格": "mg", "段永平": "dy", "格雷厄姆": "gr", "其他": "ot"}

# 说话人的各种写法 → 统一的人物名。模型有时会写"巴菲特(段永平转述)""Charlie Munger"等,导出时统一
PERSON_ALIASES = {
    "巴菲特": ["巴菲特", "沃伦·巴菲特", "沃伦巴菲特", "warren buffett", "buffett", "warren e. buffett"],
    "芒格": ["芒格", "查理·芒格", "查理芒格", "charlie munger", "munger", "charles munger", "charles t. munger"],
    "段永平": ["段永平", "大道", "大道无形我有型", "duan yongping"],
    "格雷厄姆": ["格雷厄姆", "本杰明·格雷厄姆", "benjamin graham", "graham", "ben graham"],
}

# ---------------- 知识库版本 ----------------
# 用来区分"用哪一版知识库打的分"。改了卡片或检索规则后,把前半部分的日期改一下;
# 后半部分是卡片文件内容的哈希,卡片有任何改动都会自动变化。
KB_VERSION_BASE = "kb-2026-12-06"


def _cards_hash() -> str:
    import hashlib
    h = hashlib.sha1()
    for p in sorted(CARDS_DIR.glob("*.yaml")):
        h.update(p.read_bytes().replace(b"\r\n", b"\n"))  # same hash on Windows (CRLF checkout) and Linux/Mac
    return h.hexdigest()[:8]


KB_VERSION = f"{KB_VERSION_BASE}-{_cards_hash()}"

# 没有原文出处(比如书)的卡片,按人物给一个保守的发表日期:取能确定的最晚日期
DEFAULT_PERSON_DATE = {"格雷厄姆": "1973-12-31", "茨威格": "2003-12-31", "巴菲特": "1984-12-31"}

# 团队规则:各人物最晚只用到哪一天发表的资料。检索时一律过滤,和 before_date 无关。
# 巴菲特 2026 年的两封信(卸任董事长的信、感恩节信)不在框架范围内,所以截到 2025 年底。
PERSON_MAX_DATE = {"巴菲特": "2025-12-31"}

# ---------------- 子项和视角(与 value_lens skill 一致) ----------------
SUBSCORES = ["moat", "management", "financials", "valuation", "risk", "understandability"]
LENSES = ["buffett", "munger", "duan"]

# ---------------- 原文切块 ----------------
CHUNK_SIZE = 600      # 每块大约多少字符
CHUNK_OVERLAP = 100   # 相邻块重叠多少字符(按句子截取)

# ---------------- 向量模型 ----------------
# "bge-m3":本地免费,支持中英文,首次运行下载约 2GB,CPU 上处理 1500 万字会很慢(可能要数小时),有 GPU 会快很多
# "openai":需要 OPENAI_API_KEY 环境变量,速度快,费用很低
EMBEDDING = "bge-m3"
EMBEDDING_DEVICE = "auto"  # auto:自动选择(Apple 芯片用 mps,NVIDIA 显卡用 cuda,否则 cpu);mps 出错时改成 "cpu"
OPENAI_EMBEDDING_MODEL = "text-embedding-3-small"

RAW_COLLECTION = "raw_chunks"
CARDS_COLLECTION = "principle_cards"

# ---------------- 卡片提取用的大模型 ----------------
# 需要 ANTHROPIC_API_KEY 环境变量。模型名见 https://docs.claude.com/en/docs/about-claude/models/overview
LLM_MODEL = "claude-sonnet-5-5"
EXTRACT_WINDOW = 6000         # 每次交给模型的原文长度(字符)
MAX_CARDS_PER_WINDOW = 3

# ---------------- 检索 ----------------
CARD_DISTANCE_THRESHOLD = 0.52  # 最相关卡片的距离超过这个值,就转去查原文。0.52 是用实际查询测试后定的
DEDUP_DISTANCE = 0.12          # 同一人物的两张卡片距离小于这个值,视为重复


_EF = None


def get_embedding_function():
    """返回 Chroma 用的向量模型。建库和查询必须用同一个。只加载一次,多个集合共用。"""
    global _EF
    if _EF is None:
        _EF = _make_embedding_function()
    return _EF


def _make_embedding_function():
    from chromadb.utils import embedding_functions as ef

    if EMBEDDING == "bge-m3":
        device = EMBEDDING_DEVICE
        if device == "auto":
            import torch
            device = "mps" if torch.backends.mps.is_available() else "cuda" if torch.cuda.is_available() else "cpu"
        print(f"向量模型:BAAI/bge-m3,设备:{device}")
        return ef.SentenceTransformerEmbeddingFunction(
            model_name="BAAI/bge-m3", device=device, normalize_embeddings=True
        )
    if EMBEDDING == "openai":
        import os
        return ef.OpenAIEmbeddingFunction(
            api_key=os.environ["OPENAI_API_KEY"], model_name=OPENAI_EMBEDDING_MODEL
        )
    raise ValueError(f"未知的 EMBEDDING 设置: {EMBEDDING}")


def get_client():
    import chromadb
    CHROMA_DIR.mkdir(parents=True, exist_ok=True)
    return chromadb.PersistentClient(path=str(CHROMA_DIR))
