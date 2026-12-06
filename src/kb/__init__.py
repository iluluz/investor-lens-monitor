"""
知识库检索接口,供打分代码调用:

    from src.kb import search_kb, KB_VERSION

    cards = search_kb("毛利率连续下滑,竞争对手在降价", applies_to="moat", per_person=1,
                      before_date="2026-09-30")   # 历史回测时传打分日期;实时打分不传

实现代码在仓库根目录的 kb_pipeline/ 里(建库脚本和检索放在一起,方便维护),这里只是转发。
本地需要先建好卡片库:python kb_pipeline/build_cards_index.py。字段说明见 docs/KNOWLEDGE_BASE.md。
"""

import sys
from pathlib import Path

_KB_DIR = Path(__file__).resolve().parents[2] / "kb_pipeline"
if str(_KB_DIR) not in sys.path:
    sys.path.insert(0, str(_KB_DIR))

from retrieve import search_kb, search_raw, retrieve_for_subscore  # noqa: E402
from config import KB_VERSION, SUBSCORES, LENSES  # noqa: E402

__all__ = ["search_kb", "search_raw", "retrieve_for_subscore", "KB_VERSION", "SUBSCORES", "LENSES"]
