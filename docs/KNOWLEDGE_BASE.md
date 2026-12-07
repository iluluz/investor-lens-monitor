# 知识库与检索接口:进展与对接说明

> 15.071 The AI Edge · Project 2 · 负责人:Jack · 更新于 2026-12-06
> 截止:12 月 8 日提交,12 月 9 日 Demo Day

## 1. 这个模块做什么,和其他部分怎么分工

value_lens 借鉴巴菲特、芒格、段永平的投资体系,对股票池(`data/universe.csv` 中的 24 家公司)的 6 个子项打分,再按三人的权重和否决规则得出三个视角的结论。规则见 `docs/value_lens.md`。

| 部分 | 负责 | 说明 |
| --- | --- | --- |
| value_lens 规则 | Jack | `docs/value_lens.md`,规则修改在这里讨论定稿 |
| 知识库与检索接口 `search_kb` | Jack | 本文档 |
| 数据(SEC XBRL、FR Y-9C、价格、美债等) | lulu | 格式见 `docs/data_contract.md` |
| 财务质量、估值的代码打分 | lulu | |
| 准备输入材料、调用模型、执行权重和否决规则 | lulu | 定性子项的卡片通过 `search_kb` 获取 |

向量模型是 BAAI/bge-m3:建库和查询用的是同一个模型,`search_kb` 会自动用它把查询转成向量。

知识库只提供"依据",不打分:定性子项(护城河、管理层、风险、可理解性)由模型打分时,`search_kb` 提供相关的原则卡片,模型在结论里引用卡片的 `card_id`。

## 2. 当前进展

| 步骤 | 状态 | 结果 |
| --- | --- | --- |
| 资料收集与去重 | 完成 | 122 份 md 资料,1,460 万字符 |
| 原文切块入库 | 完成 | 32,761 块,每块约 600 字符,相邻块重叠约 18%;向量模型为 bge-m3 |
| 卡片提取 | 完成 | Claude 从 2,826 段原文中提取 6,292 张卡片;说话人是网友或其他人的 273 张已排除 |
| 筛选核心卡片 | 完成 | 聚类后按"出现在几份资料里"排序,按人物 × 子项分配名额,再由 Claude 把每类合写成一张 |
| 人工补缺与入库 | 完成 | 262 张:巴菲特 87、芒格 69、段永平 77,另有《聪明的投资者》中格雷厄姆 21 张、茨威格 8 张 |
| 检索与阈值校准 | 完成 | 按视角优先查本人的卡片;阈值 0.52 |
| 卡片日期、`before_date` 过滤、`KB_VERSION` | 完成 | 按 lulu 在 `value_lens_reply_jack.md` 第四部分提出的要求 |
| 人工审核核心卡片 | 进行中 | 审核后重新运行 `build_cards_index.py` 即可,接口不变 |

API 费用合计约 30~60 美元。只有提取和合写卡片调用了 API;切块、向量化、检索都在本地运行。

## 3. 整体结构

```
原始资料(md,不进仓库)
   │  prepare_md.py:加文件头(人物、标题、日期、是否一手资料)
   ▼
knowledge_base/md/
   ├─ build_raw_index.py ──────────────► 原文层 raw_chunks(32,761 块):兜底、核对原话
   └─ extract_cards.py(Claude)→ 6,292 张卡片
        │  curate_cards.py:聚类 → 筛选 → Claude 合写
        ▼
      knowledge_base/cards/cards_core.yaml(进仓库)
        │  add_dates.py:补发表日期
        │  build_cards_index.py:向量化、去重
        ▼
      卡片层 principle_cards(262 张) ◄── search_kb 检索这一层
```

## 4. 检索接口 `search_kb`

### 4.1 调用方式

```python
from src.kb import search_kb, KB_VERSION

cards = search_kb(
    "毛利率连续三年下滑,主要竞争对手在降价抢份额",
    applies_to="moat",          # 子项
    per_person=1,               # 巴菲特、芒格、段永平各 1 张,共 3 张
    before_date="2026-09-30",   # 历史回测时传打分日期;实时打分不传
)
```

| 参数 | 说明 |
| --- | --- |
| `query` | 用分析语言描述公司的情况。写"高杠杆、债务风险"这类原则性的说法,比照搬财报原文的命中率高 |
| `applies_to` | `moat` / `management` / `financials` / `valuation` / `risk` / `understandability`。先按子项过滤,再按语义相似度排序 |
| `per_person` | **建议打分时用 1**:每个子项 3 张,一人一张,保证每个视角都有本人的卡片可以引用(value_lens 第 5 节第 6 步要求) |
| `lens` | 只要某个视角的卡片,`buffett` / `munger` / `duan`。先查本人的,不够再用其他人标了这个视角的卡片补足(比如巴菲特视角会用到格雷厄姆的卡片) |
| `k` | 不用 `per_person` 时返回几张,默认 3 |
| `before_date` | `YYYY-MM-DD`。只返回发表日期不晚于这一天的卡片 |

### 4.2 返回字段

每张卡片是一个 dict:

| 字段 | 说明 |
| --- | --- |
| `card_id` | 例如 `bf-1d8b3084`,前缀表示人物:bf 巴菲特、mg 芒格、dy 段永平、gr 格雷厄姆、ii 《聪明的投资者》 |
| `person` | 巴菲特 / 芒格 / 段永平 / 格雷厄姆 / 茨威格 |
| `principle` | 原则,一句话 |
| `explanation` | 解释,两到四句话 |
| `when_to_use` | 适用场景 |
| `source` | 出处,例如"伯克希尔 2000 年致股东的信" |
| `quote` | 原话,不超过 60 个字符,已核对过原文;可能为空 |
| `date` | 发表日期 `YYYY-MM-DD`,规则见 4.3 |
| `url` | 出处链接,来自 `data/sources.csv` 的 `source_url` 列;没填的资料为空 |
| `support` | 例如"在 16 份资料中出现,共 16 张相似卡片" |
| `applies_to` | 子项列表 |
| `distance` | 和查询的距离,越小越相关。切题的卡片一般在 0.38~0.52 之间 |
| `kb_version` | 和 `KB_VERSION` 相同 |

模型引用原话时,只能用 `quote` 字段,不能自己编;`quote` 为空就不引原话。

### 4.3 日期与 `before_date`

每张卡片的 `date` 按以下规则确定。原则是:**拿不准时取最晚可能的日期**,宁可让回测少用一张卡片,也不能用到打分日之后才发表的内容。

| 资料的日期信息 | 卡片日期 |
| --- | --- |
| 有具体日期,如 `2026-09-18` | 原样 |
| 某年的致股东信,如 1995 年的信 | 次年 3 月 31 日(信在次年 2~3 月发表) |
| 只有年份,或标题里有多个年份(比如 2006~2018 的博客合集) | 最大年份的 12 月 31 日 |
| 《聪明的投资者》 | 格雷厄姆 1973-12-31(第 4 版),巴菲特 1984-12-31(序言和附录),茨威格 2003-12-31(评注) |
| 定不出日期 | 历史回测时一律排除 |

**合写的核心卡片**由多张相似卡片合成,日期取其中**最早**的那份资料的日期:这个原则最早在那时就已经公开了。

回测区间是 2026 年 7~12 月,真正会被过滤掉的只有这段时间发表的资料。

**团队规则:巴菲特的资料只用到 2025 年底。** 巴菲特 2026 年的两封信(2026-09-18 卸任董事长的信、2026 年感恩节信)不在框架范围内,`search_kb` 和 `search_raw` 无论是否传 `before_date`,都会排除巴菲特 2025-12-31 之后的内容。这条规则在 `kb_pipeline/config.py` 的 `PERSON_MAX_DATE` 里,不需要重建向量库。

### 4.4 `KB_VERSION`

格式为 `kb-2026-12-06-9cdaa03c`:前半部分是手动设定的日期(在 `kb_pipeline/config.py` 里改),后半部分是卡片文件内容的哈希,**卡片有任何改动都会自动变化**。打分结果里请记录这个值,用来区分是哪一版知识库打的分。

### 4.5 原文层(可选)

```python
from src.kb import retrieve_for_subscore, search_raw
```

`retrieve_for_subscore` 在最相关卡片的距离超过 0.52 时,会另外附上该人物的几段原文。**本地没有原文库时,它照常返回卡片**,并标记 `raw_unavailable: True`。原文层里段永平博客混有评论区内容,所以原文只用来核对,不能直接当作本人观点引用。打分流程用 `search_kb` 就够了。

## 5. 仓库里有什么,没有什么

| 内容 | 是否进仓库 |
| --- | --- |
| `kb_pipeline/` 全部脚本、`src/kb/__init__.py`(转发接口) | 是 |
| `knowledge_base/cards/cards_core.yaml`、`cards_intelligent_investor.yaml` | 是 |
| `data/sources.csv`(资料清单,不含正文) | 是 |
| `docs/` 下的 value_lens 规则、讨论记录和本文档 | 是 |
| `knowledge_base/md/`、`data/raw/`(资料全文) | 否,涉及版权 |
| `knowledge_base/chroma_db/`(向量库)、`knowledge_base/cards/extracted/`(中间结果) | 否,可以重建 |

## 6. 在本地用上知识库

### 6.1 只用卡片层(打分只需要这一层,约 10 分钟)

```bash
git pull
pip install -r kb_pipeline/requirements.txt
python kb_pipeline/build_cards_index.py                 # 首次会下载 bge-m3 模型(约 2.2GB)
python kb_pipeline/retrieve.py "公司负债率很高,靠借钱扩张" --lens munger --sub financials
```

`kb_pipeline/` 和仓库其他代码用的是同一个 Python 环境。`src/kb/__init__.py` 会把 `kb_pipeline/` 加到 `sys.path`,所以那里的模块名(`config`、`common`、`retrieve`)会成为顶层模块。仓库其他代码都用 `src.common...` 这种完整路径导入,不会冲突。

### 6.2 需要原文层

从 Google Drive 下载 `chroma_db.zip`,解压到 `knowledge_base/chroma_db/`,再运行一次 `build_cards_index.py`。如果想放在仓库约定的 `data/vectordb/`,解压到那里,并设置环境变量 `KB_CHROMA_DIR=data/vectordb`(在 import `src.kb` 之前设置;如果你们的代码用 python-dotenv 加载 `.env`,写进 `.env` 即可),所有脚本和 `search_kb` 都会使用这个位置。这要求 chromadb 版本和建库时一致,所以 `kb_pipeline/requirements.txt` 里要写死版本号。

## 7. 已知限制

- **阈值 0.52 只用 14 个查询校准过。** 接入打分后会根据实际查询的距离再调。
- **段永平的资料集中在几份大合集里**,所以他的卡片 `support` 里"出现在几份资料"的数字普遍偏小,不代表这些原则不重要。
- **卡片是通用原则,没有针对具体行业。** 核电(CEG、OKLO、CCJ、LEU)、半导体等行业的判断依据主要来自财务数据和近期事件,卡片提供的是思考框架。
- **核心卡片还在人工审核。** 审核后重新运行 `add_dates.py` 和 `build_cards_index.py`,接口不变,`KB_VERSION` 会自动变化。

## 8. 接下来的安排

| 时间 | 事项 | 负责 |
| --- | --- | --- |
| 12/6 | 合并知识库分支;在 Drive 上共享 `chroma_db.zip` | Jack |
| 12/6 | 确认 `value_lens_issues_jack.md` 中 4 处规则的修改,更新 `value_lens.md` | Jack |
| 12/7 | `score.py` 接入 `search_kb`,先跑通 NVDA、JPM、MU,再跑全部 24 家 | lulu |
| 12/7 | 加上定性子项后,比较行业内 IC 是否明显高于"公式版"的 0.15 | lulu、Jack |
| 12/7 | 核心卡片审核完成 | 全组 |
| 12/8 | 幻灯片与视频中"知识库与三视角评分"部分 | Jack |
