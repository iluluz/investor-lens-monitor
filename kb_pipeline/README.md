# 知识库建库流程

把去重后的 md 资料变成两层向量库:

| 集合 | 内容 | 用途 |
| --- | --- | --- |
| `principle_cards` | 原则卡片 | skill 打分时的主要检索来源 |
| `raw_chunks` | 原文切块 | 核对原话、补充细节、卡片没覆盖到时兜底 |

## 放在哪里、怎么运行

把整个 `kb_pipeline` 文件夹放在项目根目录,**所有命令都在项目根目录运行**,例如 `python kb_pipeline/prepare_md.py scan`。下文为简洁省略了 `kb_pipeline/` 前缀。

## 0. 整理原始文件

原始 md 放在 `data/raw/巴菲特`、`data/raw/芒格`、`data/raw/段永平` 下即可,不用手动改。

```bash
python prepare_md.py scan    # 根据文件名推断标题、日期、是否一手资料,生成 data/sources.csv
# 打开 data/sources.csv 检查并修改,保存
python prepare_md.py apply   # 加上文件头,复制到 knowledge_base/md/,原始文件不变
```

## 安装依赖

```bash
pip install -r requirements.txt
export ANTHROPIC_API_KEY=...      # 提取卡片时需要
# 如果在 config.py 里把 EMBEDDING 改成 "openai",还需要 export OPENAI_API_KEY=...
```

把 md 文件按人物放好:

```
knowledge_base/
├── md/
│   ├── buffett/      巴菲特的资料
│   ├── munger/       芒格的资料
│   ├── duan/         段永平的资料
│   └── other/        其他(格雷厄姆等),人物记为"其他"
└── cards/
    └── cards_intelligent_investor.yaml   已做好的 36 张卡片,从 sample_cards/ 复制过来
```

**每个 md 文件开头建议加一段文件头**(可选,但强烈建议,否则标题用文件名、日期为空、默认当作一手资料):

```markdown
---
title: 1999 年致股东的信
date: 2000-03-01
source_type: primary      # primary = 本人写的或说的;secondary = 传记、他人整理、网友总结
source_url: https://...
---
```

**页码(可选):** 如果想让卡片和原文能精确到页,在 md 里每页开头加一行 `<!-- page: 12 -->`。没有页码也能用,只是定位粗一些。

所有设置都在 `config.py`,包括切块大小、向量模型、提取用的大模型。

## 1. 检查切块效果

```bash
python build_raw_index.py --dry-run
```

会显示总字数、切出多少块,以及前几个文件的前两块。看一下切块是否合理:有没有大段页眉页脚、乱码、目录混进来。有就回去清理 md 再跑。

## 2. 原文入库

```bash
python build_raw_index.py
```

- 1500 万字大约切成 2.5 万块左右。
- 用本地 bge-m3 在 CPU 上跑会很慢,可能要数小时。可以先用 `--person 段永平` 只跑一个人的资料测试;有 NVIDIA 显卡把 `config.py` 里的 `EMBEDDING_DEVICE` 改成 `"cuda"`;也可以改用 OpenAI 的向量模型。
- 中途中断没关系,重新运行会跳过已入库的文件。
- 改了 md 内容后想全部重建,加 `--rebuild`。

**时间紧可以跳过这一步**,只做卡片层,skill 也能正常工作,只是没有原文兜底。

## 3. 提取卡片

```bash
python extract_cards.py --dry-run                          # 看要处理多少段、提示词是什么
python extract_cards.py --person 巴菲特 --max-windows 5     # 试跑 5 段,检查卡片质量
python extract_cards.py                                    # 正式跑
```

- 每 6000 字左右一段交给模型,每段最多提取 3 张卡片,没有合适的原则就不提取。
- **默认只处理一手资料**(文件头里 `source_type` 不是 `secondary` 的)。传记和他人整理的资料容易把作者的观点当成本人的,加 `--include-secondary` 才会处理。
- 模型给的引文会自动核对:原文里找不到的引文会被删掉,并在 `review_notes` 里注明。
- **先试跑,再全量。** 全部一手资料可能有上千段,建议先挑几封股东信和几篇段永平的帖子试跑,看卡片质量满意再全量跑。
- 中断后重新运行会从断点继续。

结果在 `knowledge_base/cards/extracted/cards_for_review.yaml`。

## 3.5 筛选核心卡片

全量提取会得到几千张卡片,其中大量是同一原则在不同场合的重复表述,人工审核不过来。用 `curate_cards.py` 筛出 100~300 张核心卡片:

```bash
python curate_cards.py                # 聚类并挑选(本地运行,不花钱)
python curate_cards.py --synthesize   # 可选:调用模型把每类合写成一张更完整的卡片(约几美元)
```

- 意思相近的卡片聚成一类,一类代表一个原则。**出现在越多不同资料里的原则越核心**,一份资料里反复出现只算一次。
- 每人的名额在脚本开头的 `QUOTA` 里(默认巴菲特 80、芒格 60、段永平 80),按 6 个子项分配保底名额,保证每个视角、每个子项都有卡片。
- 输出 `extracted/core_candidates.yaml`(核心卡片,每张带 `support`:出现在几份资料里,和 `also_sources`:其他出处),以及 `extracted/cluster_report.csv`(所有类,可以看哪些入选、哪些落选)。
- 类分得太粗或太细,调整脚本开头的 `CLUSTER_DISTANCE`。向量会缓存,重跑很快。

审核 `core_candidates.yaml` 后另存为 `knowledge_base/cards/cards_core.yaml`。

## 4. 人工审核卡片

打开 `cards_for_review.yaml`,逐张检查后**另存到 `knowledge_base/cards/` 目录下**(比如 `cards_buffett.yaml`)。只有这个目录下的 `.yaml` 会入库,`extracted/` 子目录不会。

审核时看这几点:

- **原则是否能迁移到分析其他公司。** 只适用于某一年、某一笔交易的,删掉。
- **是不是本人的观点。** `person` 是不是对的;转述别人的,改成被转述的人。
- **子项和视角是否合理。** `applies_to` 最多两个。
- **有没有重复。** 不用逐张对比,入库时会自动合并意思几乎相同的卡片,见下一步。
- **review_notes 里有提示的,重点看。**

## 5. 卡片入库

```bash
python build_cards_index.py
```

- 每次运行都清空后重建,YAML 里的修改都会同步。
- 同一人物的两张卡片意思几乎相同时(距离小于 `DEDUP_DISTANCE`),只保留第一张,另一张的出处记到 `also_sources`。被合并的卡片列在 `knowledge_base/cards/dedup_report.csv`,可以复核。
- 最后会打印每个子项有多少张卡片,**哪个子项卡片少,就知道下一批该补什么**。

## 6. 检索

```bash
python retrieve.py "这家公司业务很好,但市盈率处于十年最高,现在买是否合理" --lens buffett --sub valuation
python retrieve.py "管理层多次在高位回购股票" --lens munger --sub management --show-raw
```

skill 的调用代码里直接用:

```python
from retrieve import retrieve_for_subscore, source_passage

res = retrieve_for_subscore("公司毛利率连续三年下滑,竞争对手在降价", lens="duan", subscore="moat")
res["cards"]      # 卡片,按相关度排序,每张有 id、text、meta(出处等)、distance
res["fallback"]   # True 表示卡片都不够相关,已转查原文
res["raw"]        # 兜底查到的原文块
source_passage(res["cards"][0])  # 从卡片跳到对应的原文段落,用于核对原话
```

### 校准阈值

`config.py` 里的 `CARD_DISTANCE_THRESHOLD`(默认 0.5)和 `DEDUP_DISTANCE`(默认 0.12)都要按你们用的向量模型调整:

1. 准备 10 个典型查询,用 `retrieve.py` 查,记下最相关卡片的距离。
2. 看哪些结果是对的、哪些是勉强凑上的,阈值设在两者之间。
3. 去重阈值同理:看 `dedup_report.csv` 里被合并的卡片,有误合并就调小。

## 不要提交到 GitHub 的内容

在 `.gitignore` 里加上:

```
knowledge_base/md/
knowledge_base/chroma_db/
knowledge_base/cards/extracted/
```

仓库里可以放:这些脚本、你们自己写的卡片 YAML、README。

## 文件说明

| 文件 | 作用 |
| --- | --- |
| `config.py` | 所有设置 |
| `common.py` | 读取 md、切块 |
| `build_raw_index.py` | 原文切块入库 |
| `extract_cards.py` | 用大模型提取卡片 |
| `curate_cards.py` | 从全部卡片中筛选核心卡片 |
| `build_cards_index.py` | 卡片入库、去重 |
| `retrieve.py` | 两步检索 |
| `sample_cards/cards_intelligent_investor.yaml` | 已做好的 36 张卡片 |
